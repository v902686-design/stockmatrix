"""Dynamic price levels: three staged Buy zones, two Trim levels and a hard Full-Exit line.

Method (same for every horizon, only the numbers change):
 1. Volatility unit = ATR on the horizon's own timeframe (3-min for scalping ... weekly for long-term).
 2. Buy zones start from an ATR ladder below the current price, then snap to a nearby structural support
    (moving averages, VWAP, swing lows, lower Bollinger band) when one lies within 0.35 ATR.
 3. Full exit sits a further ATR multiple below the deepest buy zone: one hard line, so a position can never become a bag.
 4. Trims are reward-to-risk targets from the allocation-weighted average entry, snapped to a nearby resistance.
 5. The risk profile moves the knobs: conservative buys deeper, stops tighter, books profit sooner and puts more
    capital in the deepest zone; aggressive does the opposite.
Guaranteed ordering (unit-tested on random data):  exit < buy3 < buy2 < buy1 < price < trim1 < trim2, all positive.
"""
import numpy as np

from . import indicators as ind

# per horizon: ATR steps for the three buy zones, stop distance (ATR) beyond the deepest zone, ATR timeframe label
HORIZON_CFG = {
    "scalping": {"steps": (0.4, 0.8, 1.2), "stop": 0.8, "tf": "3-minute"},
    "intraday": {"steps": (0.5, 1.0, 1.5), "stop": 1.0, "tf": "5-minute"},
    "swing": {"steps": (0.6, 1.2, 2.0), "stop": 1.2, "tf": "daily"},
    "positional": {"steps": (1.0, 2.0, 3.0), "stop": 1.5, "tf": "daily"},
    "quarterly": {"steps": (1.5, 3.0, 4.5), "stop": 2.0, "tf": "weekly"},
    "longterm": {"steps": (2.0, 4.0, 6.0), "stop": 2.5, "tf": "weekly"},
}
RISK_CFG = {
    "Conservative": {"entry_k": 1.15, "stop_k": 0.8, "trims": (1.5, 2.5), "alloc": (30, 30, 40)},
    "Moderate": {"entry_k": 1.0, "stop_k": 1.0, "trims": (2.0, 3.5), "alloc": (40, 30, 30)},
    "Aggressive": {"entry_k": 0.85, "stop_k": 1.25, "trims": (2.5, 4.5), "alloc": (50, 30, 20)},
}


def _anchors(x, price, year_bars):
    """Named support / resistance candidates from an indicator-enriched frame."""
    last = x.iloc[-1]
    sup, res = {}, {}
    for col, name in (("ema_20", "20-EMA"), ("ema_21", "21-EMA"), ("ema_50", "50-EMA"), ("sma_50", "50-SMA"), ("sma_200", "200-SMA"),
                      ("bb_lower", "lower Bollinger band"), ("vwap", "VWAP")):
        if col in x and np.isfinite(last.get(col, np.nan)):
            (sup if last[col] < price else res)[name] = float(last[col])
    for kind, store, label in (("low", sup, "swing low"), ("high", res, "swing high")):
        for i in ind.pivots(x[kind].iloc[-250:], 3, 3, kind)[-3:]:
            v = float(x[kind].iloc[-250:].iloc[i])
            if (kind == "low" and v < price) or (kind == "high" and v > price):
                store[f"{label} {x.index[-250:][i]:%d %b}"] = v
    if "bb_upper" in x and np.isfinite(last.get("bb_upper", np.nan)) and last["bb_upper"] > price:
        res["upper Bollinger band"] = float(last["bb_upper"])
    if len(x) >= 20:
        hi = float(x["high"].iloc[-year_bars:].max())
        if hi > price:
            res["52-period high"] = hi
    return sup, res


def compute_zones(df, horizon, risk, price=None):
    """df: OHLCV frame of the horizon's primary timeframe (indicators are added here).  -> dict, see keys below."""
    cfg, rk = HORIZON_CFG[horizon], RISK_CFG[risk]
    intraday = horizon in ("scalping", "intraday")
    x = ind.add_indicators(df, intraday=intraday)
    price = float(price if price is not None else x["close"].iloc[-1])
    a = float(x["atr_14"].iloc[-1])
    notes = []
    if not np.isfinite(a) or a <= 0:
        a = price * 0.01
        notes.append("Not enough candles for a reliable ATR; a 1% volatility unit was used.")
    year_bars = {"scalping": 600, "intraday": 600, "swing": 252, "positional": 252, "quarterly": 52, "longterm": 52}[horizon]
    sup, res = _anchors(x, price, year_bars)

    # ---- buy zones: ATR ladder, snapped to structure, forced strictly descending
    names, levels = [], []
    for step in cfg["steps"]:
        raw = float(price - step * a * rk["entry_k"])
        name = f"{step * rk['entry_k']:.2f} ATR below price"
        if sup:
            nm, v = min(sup.items(), key=lambda kv: abs(kv[1] - raw))
            if abs(v - raw) <= 0.35 * a:
                raw, name = v, nm
        names.append(name)
        levels.append(raw)
    for i in range(3):
        cap = price - 0.1 * a if i == 0 else levels[i - 1] - 0.25 * a
        if levels[i] > cap:
            levels[i], names[i] = cap, f"{cfg['steps'][i] * rk['entry_k']:.2f} ATR below price"
    exit_px = float(levels[2] - cfg["stop"] * rk["stop_k"] * a)
    floor = 0.01 * price
    if exit_px < floor:                                   # extreme volatility: spread the zones evenly between price and the floor
        exit_px = floor
        gap = (price - exit_px) / 4
        levels = [price - gap * (i + 1) for i in range(3)]
        names = ["evenly spaced (volatility extreme)"] * 3
        notes.append("Volatility is extreme relative to price; levels were compressed. Treat with extra caution.")
    alloc = rk["alloc"]
    levels = [float(v) for v in levels]
    avg_entry = float(sum(l * w for l, w in zip(levels, alloc)) / sum(alloc))
    risk_ps = avg_entry - exit_px

    # ---- trims: R multiples from the average entry, snapped to a nearby resistance
    trims, t_names = [], []
    for m in rk["trims"]:
        t, nm = float(avg_entry + m * risk_ps), f"{m:.1f}R target"
        near = [(n, v) for n, v in res.items() if abs(v - t) <= 0.5 * a and v > price + 0.5 * a]
        if near:
            nm, t = min(near, key=lambda kv: abs(kv[1] - t))
        trims.append(t)
        t_names.append(nm)
    trims[0] = max(trims[0], price + 0.5 * a)
    trims[1] = max(trims[1], trims[0] + 0.5 * a)
    if t_names[1] == t_names[0] or trims[1] == trims[0] + 0.5 * a:
        t_names[1] = f"{rk['trims'][1]:.1f}R target" if trims[1] != trims[0] + 0.5 * a else "next step above Trim 1"

    pct = lambda v: round((v / price - 1) * 100, 2)
    out = {
        "price": round(price, 2), "atr": round(float(a), 4), "atr_timeframe": cfg["tf"], "risk_profile": risk, "notes": notes,
        "entries": [{"label": f"Buy zone {i + 1}", "price": round(levels[i], 2), "pct_vs_price": pct(levels[i]), "allocation_pct": alloc[i], "basis": names[i]}
                    for i in range(3)],
        "trims": [{"label": f"Trim {i + 1}", "price": round(trims[i], 2), "pct_vs_price": pct(trims[i]), "basis": t_names[i]} for i in range(2)],
        "exit": {"label": "Full exit line", "price": round(exit_px, 2), "pct_vs_price": pct(exit_px), "basis": f"{cfg['stop'] * rk['stop_k']:.2f} ATR below Buy zone 3"},
        "avg_entry": round(avg_entry, 2), "risk_per_share": round(risk_ps, 2),
        "reward_risk": [round((t - avg_entry) / risk_ps, 2) if risk_ps > 0 else None for t in trims],
        "max_loss_pct_of_position": round(risk_ps / avg_entry * 100, 2) if avg_entry else None,
    }
    return out
