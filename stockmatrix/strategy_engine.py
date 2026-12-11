"""Multi-horizon strategy router.

run(symbol, horizon, risk, md, fund=None) -> JSON-safe dict:
  verdict, score_pct, strategies[{name, score_pct, signals[...]}], zones (risk_zones), sip (long-term), warnings, ...

Four horizons, each a bundle of rule-based strategies that score a LONG setup (the app is long-only: a low score reads AVOID):
  swing      daily     volatility contraction (VCP), 20-EMA pullback, RSI divergence
  positional daily+wk  52-week-high breakout, Weinstein stage analysis
  quarterly  weekly    post-earnings drift (PEAD), sector rotation, weekly trend
  longterm   wk+month  GARP, quality compounding, dynamic SIP zones
Every signal is PASS / PART (half credit) / FAIL / N/A (no data or no trigger: excluded from the score).
Scores are rule-of-thumb heuristics, not backtested edges or predictions.
"""
import numpy as np
import pandas as pd

from . import indicators as ind
from . import risk_zones
from .marketdata import SECTOR_INDEX, sector_for

HORIZONS = {
    "swing": {"label": "Swing (days to weeks)", "tf": "daily candles", "size": 1.0, "fund_gate": True, "high_risk": False},
    "positional": {"label": "1–3 months", "tf": "daily and weekly candles", "size": 1.0, "fund_gate": True, "high_risk": False},
    "quarterly": {"label": "3–6 months (results and events)", "tf": "weekly candles + results", "size": 1.0, "fund_gate": True, "high_risk": False, "min_cov": 0.5},
    "longterm": {"label": "Long-term (1 year and beyond)", "tf": "weekly and monthly candles + fundamentals", "size": 1.5, "fund_gate": True, "high_risk": False, "min_cov": 0.5},
}
RISK_PROFILES = {
    "Conservative": {"buy_pct": 70, "watch_pct": 50, "base_position_pct": 2.0, "min_fund_pct": 60,
                     "about": "Capital protection first: higher score needed, quality gate, small positions, tighter stops."},
    "Moderate": {"buy_pct": 60, "watch_pct": 45, "base_position_pct": 4.0, "min_fund_pct": 45,
                 "about": "Balanced: standard thresholds and position sizes."},
    "Aggressive": {"buy_pct": 50, "watch_pct": 40, "base_position_pct": 8.0, "min_fund_pct": 0,
                   "about": "Growth first: lower score accepted, no quality gate, larger positions, wider stops."},
}
MIN_COVERAGE = 0.6                      # share of a horizon's weight that must have data, else "INSUFFICIENT DATA"


def S(name, status, detail, w=1.0):
    return {"name": name, "status": status, "detail": detail, "weight": w}


NA = lambda name, why, w=1.0: S(name, "N/A", why, w)
# An event rule that was checked and simply did not fire ("no divergence") is NO SIGNAL: the data was there (it counts toward coverage), but the
# absence of an event is neither good nor bad, so it is left out of the score instead of scoring zero.  A rule that fired the wrong way is a FAIL.
NT = lambda name, why, w=1.0: S(name, "NONE", why, w)
UNSCORED = ("N/A", "NONE")
f2 = lambda v: f"{v:,.2f}"


def _score(signals):
    got = sum(s["weight"] * {"PASS": 1.0, "PART": 0.5}.get(s["status"], 0.0) for s in signals if s["status"] not in UNSCORED)
    mx = sum(s["weight"] for s in signals if s["status"] not in UNSCORED)
    return (100.0 * got / mx if mx else None), mx


def strategy(name, signals, weight=1.0):
    sc, mx = _score(signals)
    return {"name": name, "score_pct": None if sc is None else round(sc, 1), "signals": signals, "weight": weight, "covered_weight": mx,
            "answered_weight": sum(s["weight"] for s in signals if s["status"] != "N/A"),       # checked, even if no signal: counts as data
            "total_weight": sum(s["weight"] for s in signals)}


# =========================================================================== shared helpers
def liquidity_sweep(df, lookback=20, scan=8):
    """Stop-run detection.  Bullish: a bar pierced the lowest low of the prior `lookback` bars but closed back above it.
    Bearish: pierced the highest high but closed back below.  -> (kind|None, bar position, level, confirmed)"""
    found = None
    for i in range(max(lookback, len(df) - scan), len(df)):
        prior = df.iloc[i - lookback:i]
        b = df.iloc[i]
        lo, hi = prior["low"].min(), prior["high"].max()
        if b["low"] < lo and b["close"] > lo:
            found = ("bull", i, float(lo))
        elif b["high"] > hi and b["close"] < hi:
            found = ("bear", i, float(hi))
    if not found:
        return None, None, None, False
    kind, i, lvl = found
    confirmed = bool(kind == "bull" and df["close"].iloc[-1] > df["high"].iloc[i]) or bool(kind == "bear" and df["close"].iloc[-1] < df["low"].iloc[i])
    return kind, i, lvl, confirmed


def zigzag(df, left=4, right=4):
    """Alternating swing points [(pos, 'H'|'L', price)] oldest first; consecutive same-type points keep the more extreme one."""
    pts = [(i, "H", float(df["high"].iloc[i])) for i in ind.pivots(df["high"], left, right, "high")] + \
          [(i, "L", float(df["low"].iloc[i])) for i in ind.pivots(df["low"], left, right, "low")]
    pts.sort()
    out = []
    for p in pts:
        if out and out[-1][1] == p[1]:
            if (p[1] == "H" and p[2] > out[-1][2]) or (p[1] == "L" and p[2] < out[-1][2]):
                out[-1] = p
        else:
            out.append(p)
    return out


def pullback_depths(df, lookback=140):
    """Depth of each pullback (swing high -> next swing low) in the recent window, oldest first, as fractions."""
    zz = zigzag(df.iloc[-lookback:])
    return [(h[2] - l_[2]) / h[2] for h, l_ in zip(zz, zz[1:]) if h[1] == "H" and l_[1] == "L" and h[2] > 0]


def weinstein_stage(weekly):
    """Stan Weinstein stage from the 30-week moving average.  -> (stage 1-4, description, metrics)"""
    c = weekly["close"]
    ma = ind.sma(c, 30)
    if len(c) < 45 or not np.isfinite(ma.iloc[-1]) or not np.isfinite(ma.iloc[-11]):
        return None, "needs at least 45 weekly candles", {}
    slope = ma.iloc[-1] / ma.iloc[-11] - 1                      # 10-week slope of the 30-week MA
    above = c.iloc[-1] / ma.iloc[-1] - 1
    # what came before a flat patch: has the average risen a lot from its own 2-year low (an advance happened), or not?
    prior_run = float(ma.iloc[-1] / ma.dropna().iloc[-104:].min() - 1)
    flat = abs(slope) <= 0.005
    m = {"ma30": round(float(ma.iloc[-1]), 2), "ma_slope_10w_pct": round(float(slope) * 100, 2), "price_vs_ma_pct": round(float(above) * 100, 2)}
    if above > 0 and slope > 0.005:
        return 2, "Stage 2: advancing (price above a rising 30-week average)" + (" - extended" if above > 0.35 else ""), m
    if above < 0 and slope < -0.005:
        return 4, "Stage 4: declining (price below a falling 30-week average)", m
    if flat:
        return (3, "Stage 3: topping (flat average after a big run-up)", m) if prior_run > 0.3 else (1, "Stage 1: basing (flat average, no clear trend)", m)
    if above >= 0:
        return 3, "Stage 3: topping (price above a flattening/falling average)", m
    return 1, "Stage 1: basing (price below a rising/flat average)", m


# =========================================================================== 3. SWING
def strat_vcp(ctx):
    d = ctx["d"]
    x = ind.add_indicators(d)
    if len(x) < 220:
        return strategy("Volatility contraction (VCP)", [NA("Data", "needs about 220 daily candles", 6.5)])
    sg = []
    depths = pullback_depths(x)[-4:]
    n = 0
    for a_, b_ in zip(reversed(depths[:-1]), reversed(depths[1:])):          # walk back from the newest pullback
        if b_ < a_ * 0.9:
            n += 1
        else:
            break
    txt = " > ".join(f"{p * 100:.0f}%" for p in depths) if depths else "no clear pullbacks"
    sg.append(S("Contracting pullbacks", "PASS" if n >= 2 else ("PART" if n == 1 else "FAIL"), f"pullback depths {txt}", 2.0))
    last8 = x.iloc[-8:]
    tight = float((last8["high"].max() - last8["low"].min()) / x["close"].iloc[-1])
    sg.append(S("Tight recent range", "PASS" if tight <= 0.06 else ("PART" if tight <= 0.10 else "FAIL"), f"last 8 days range is {tight * 100:.1f}% of price", 1.0))
    v10, v50 = float(x["volume"].iloc[-10:].mean()), float(x["volume"].iloc[-60:-10].mean())
    sg.append(S("Volume dry-up", "PASS" if v10 < 0.8 * v50 else ("PART" if v10 < v50 else "FAIL"), f"10-day volume is {v10 / v50 * 100:.0f}% of the prior 50-day average" if v50 else "no volume", 1.0))
    c, s50, s200 = float(x["close"].iloc[-1]), float(x["sma_50"].iloc[-1]), float(x["sma_200"].iloc[-1])
    rising = bool(x["sma_200"].iloc[-1] > x["sma_200"].iloc[-21])
    sg.append(S("Stage-2 trend filter", "PASS" if c > s50 > s200 and rising else ("PART" if c > s50 else "FAIL"), f"price {f2(c)}, 50-SMA {f2(s50)}, 200-SMA {f2(s200)}{' rising' if rising else ' not rising'}", 1.5))
    hi = float(x["high"].iloc[-252:].max())
    sg.append(S("Close to the pivot / 52-week high", "PASS" if c >= 0.95 * hi else ("PART" if c >= 0.88 * hi else "FAIL"), f"price is {c / hi * 100:.0f}% of the 52-week high {f2(hi)}", 1.0))
    bw = ind.bollinger(x["close"])["bandwidth"].dropna().iloc[-120:]
    if len(bw) >= 60:
        pr = float((bw <= bw.iloc[-1]).mean() * 100)                         # where today's band width sits among the last 120 days (low = squeezed)
        sg.append(S("Bollinger squeeze", "PASS" if pr <= 20 else ("PART" if pr <= 40 else "FAIL"), f"band width is tighter than {100 - pr:.0f}% of the last 120 days", 1.0))
    return strategy("Volatility contraction (VCP)", sg)


def strat_mean_reversion(ctx):
    """A short, sharp dip inside an uptrend.  Only appears when such a dip has happened in the last 5 sessions (otherwise None: not applicable)."""
    x = ind.add_indicators(ctx["d"])
    if len(x) < 220:
        return None
    c = x["close"]
    s200 = float(x["sma_200"].iloc[-1])
    low_rsi = float(x["rsi_14"].iloc[-5:].min())
    if not (c.iloc[-1] > s200 and low_rsi <= 35):
        return None
    rising = bool(x["sma_200"].iloc[-1] > x["sma_200"].iloc[-21])
    sg = [S("Dip inside an uptrend", "PASS" if rising else "PART", f"price {f2(float(c.iloc[-1]))} is above the 200-day average {f2(s200)}" + ("" if rising else ", but that average is not rising"), 1.5),
          S("Oversold", "PASS" if low_rsi <= 30 else "PART", f"RSI fell to {low_rsi:.0f} in the last 5 sessions (30 or lower is deeply oversold)", 2.0)]
    green = bool(c.iloc[-1] > x["open"].iloc[-1] and c.iloc[-1] > c.iloc[-2])
    sg.append(S("Recovery candle", "PASS" if green else "FAIL", "latest candle closed green and above the previous close" if green else "no green recovery candle yet: wait for it", 1.5))
    fall = float(1 - c.iloc[-1] / c.iloc[-11:].max())
    sg.append(S("Not a free fall", "PASS" if fall <= 0.10 else ("PART" if fall <= 0.15 else "FAIL"), f"price is {fall * 100:.0f}% below its 10-day high", 1.0))
    r_now = float(x["rsi_14"].iloc[-1])
    sg.append(S("RSI turning up", "PASS" if r_now > low_rsi + 3 else "FAIL", f"RSI {r_now:.0f} now vs low {low_rsi:.0f}", 1.0))
    return strategy("Mean reversion (dip in an uptrend)", sg)


def strat_ema_pullback(ctx):
    x = ind.add_indicators(ctx["d"])
    if len(x) < 60:
        return strategy("20-EMA pullback", [NA("Data", "needs about 60 daily candles", 5.5)])
    e20, e50 = x["ema_20"], x["ema_50"]
    c, lo3 = float(x["close"].iloc[-1]), float(x["low"].iloc[-3:].min())
    sg = []
    up = bool(e20.iloc[-1] > e50.iloc[-1] and c > x["sma_50"].iloc[-1] and e20.iloc[-1] > e20.iloc[-6])
    sg.append(S("Uptrend in place", "PASS" if up else "FAIL", f"20-EMA {f2(float(e20.iloc[-1]))} vs 50-EMA {f2(float(e50.iloc[-1]))}", 1.5))
    touched = lo3 <= e20.iloc[-1] * 1.005
    if c < e20.iloc[-1] * 0.995:
        sg.append(S("Pullback to the 20-EMA", "FAIL", f"close {f2(c)} is below the 20-EMA: support lost", 2.0))
    elif touched:
        sg.append(S("Pullback to the 20-EMA", "PASS", f"tested the 20-EMA ({f2(float(e20.iloc[-1]))}) in the last 3 days and held", 2.0))
    elif c > e20.iloc[-1] * 1.05:
        sg.append(S("Pullback to the 20-EMA", "PART", f"price is {(c / e20.iloc[-1] - 1) * 100:.1f}% above the 20-EMA: extended, wait for a pullback", 2.0))
    else:
        sg.append(S("Pullback to the 20-EMA", "PART", "close to the 20-EMA but it has not touched it", 2.0))
    r = float(x["rsi_14"].iloc[-1])
    sg.append(S("RSI in a healthy pullback zone", "PASS" if 40 <= r <= 60 else ("PART" if 60 < r <= 70 else "FAIL"), f"RSI {r:.0f}", 1.0))
    conf = bool(c > x["high"].iloc[-2])
    sg.append(S("Bullish confirmation", "PASS" if conf else "PART", "close above yesterday's high" if conf else "no close above yesterday's high yet", 1.0))
    return strategy("20-EMA pullback", sg)


def strat_rsi_divergence(ctx):
    x = ind.add_indicators(ctx["d"])
    if len(x) < 80:
        return strategy("RSI divergence", [NA("Data", "needs about 80 daily candles", 2.0)])
    w = x.iloc[-90:]
    lows, highs = ind.pivots(w["close"], 3, 3, "low"), ind.pivots(w["close"], 3, 3, "high")
    ev = []
    if len(lows) >= 2:
        a, b = lows[-2], lows[-1]
        if w["close"].iloc[b] < w["close"].iloc[a] and w["rsi_14"].iloc[b] > w["rsi_14"].iloc[a] + 2:
            ev.append((b, "bull", f"price made a lower low ({f2(float(w['close'].iloc[b]))}) while RSI made a higher low ({w['rsi_14'].iloc[b]:.0f} vs {w['rsi_14'].iloc[a]:.0f})"))
    if len(highs) >= 2:
        a, b = highs[-2], highs[-1]
        if w["close"].iloc[b] > w["close"].iloc[a] and w["rsi_14"].iloc[b] < w["rsi_14"].iloc[a] - 2:
            ev.append((b, "bear", f"price made a higher high ({f2(float(w['close'].iloc[b]))}) while RSI made a lower high ({w['rsi_14'].iloc[b]:.0f} vs {w['rsi_14'].iloc[a]:.0f})"))
    if not ev:
        return strategy("RSI divergence", [NT("RSI divergence", "no divergence between the last two swing points: no trigger", 2.0)])
    _, kind, txt = max(ev)                                                     # the most recent one
    return strategy("RSI divergence", [S("RSI divergence", "PASS" if kind == "bull" else "FAIL", ("bullish: " if kind == "bull" else "bearish: ") + txt, 2.0)])


# =========================================================================== 4. POSITIONAL
def _rs(stock, bench, bars):
    """Relative strength: stock return minus benchmark return over `bars` daily bars, in percentage points."""
    if bench is None or len(stock) <= bars or len(bench) <= bars:
        return None
    s = stock["close"].iloc[-1] / stock["close"].iloc[-bars - 1] - 1
    b = bench["close"].iloc[-1] / bench["close"].iloc[-bars - 1] - 1
    return float((s - b) * 100)


def strat_breakout52(ctx):
    d = ctx["d"]
    if len(d) < 260:
        return strategy("52-week-high breakout", [NA("Data", "needs about 260 daily candles", 4.5)])
    prior = float(d["high"].iloc[-253:-1].max())
    c = float(d["close"].iloc[-1])
    v50 = float(d["volume"].iloc[-51:-1].mean()) or 1.0
    recent_break = bool((d["close"].iloc[-5:] >= prior * 0.999).any()) if c >= prior * 0.97 else False
    sg = []
    if c >= prior:
        sg.append(S("52-week-high breakout", "PASS", f"close {f2(c)} is at/above the prior 52-week high {f2(prior)}", 2.0))
    elif c >= 0.95 * prior:
        sg.append(S("52-week-high breakout", "PART", f"price is within {(1 - c / prior) * 100:.1f}% of the 52-week high {f2(prior)}: not yet broken", 2.0))
    else:
        sg.append(S("52-week-high breakout", "FAIL", f"price is {(1 - c / prior) * 100:.0f}% below the 52-week high {f2(prior)}", 2.0))
    if recent_break or c >= prior:
        vm = float(d["volume"].iloc[-3:].max()) / v50
        sg.append(S("Volume confirmation", "PASS" if vm >= 1.5 else ("PART" if vm >= 1.0 else "FAIL"), f"peak volume in the last 3 days is {vm:.1f}x the 50-day average", 1.5))
    else:
        sg.append(NA("Volume confirmation", "no breakout to confirm", 1.5))
    rs = _rs(d, ctx.get("nifty"), 126)
    sg.append(NA("Strength vs Nifty 50 (6 months)", "Nifty data unavailable", 1.0) if rs is None else
              S("Strength vs Nifty 50 (6 months)", "PASS" if rs > 5 else ("PART" if rs > -5 else "FAIL"), f"{rs:+.1f} percentage points vs the index", 1.0))
    rk = ctx.get("rs_rank")
    if rk:
        sg.append(S("Strength rank among all stocks", "PASS" if rk["rating"] >= 80 else ("PART" if rk["rating"] >= 60 else "FAIL"),
                    f"rating {rk['rating']} of 99: stronger than about {rk['rating']}% of {rk['n']} stocks over 3, 6 and 12 months", 1.0))
    adx_v = ind.adx(d).iloc[-1]
    if adx_v == adx_v:
        sg.append(S("Trend strength (ADX)", "PASS" if adx_v >= 25 else ("PART" if adx_v >= 20 else "FAIL"), f"ADX {adx_v:.0f}: {'trending' if adx_v >= 25 else 'weak trend' if adx_v >= 20 else 'no clear trend'} (25 or more is trending)", 1.0))
    return strategy("52-week-high breakout", sg)


def strat_weinstein(ctx):
    w = ctx["w"]
    stage, desc, m = weinstein_stage(w)
    if stage is None:
        return strategy("Weinstein stage analysis", [NA("Stage", desc, 4.0)])
    status = {2: "PASS", 1: "PART", 3: "FAIL", 4: "FAIL"}[stage]
    sg = [S("Market stage", status, desc, 2.0)]
    up_v = float(w["volume"].iloc[-10:][w["close"].diff().iloc[-10:] > 0].sum())
    dn_v = float(w["volume"].iloc[-10:][w["close"].diff().iloc[-10:] <= 0].sum())
    ratio = up_v / dn_v if dn_v else 9.9
    sg.append(S("Accumulation (up-week vs down-week volume)", "PASS" if ratio >= 1.2 else ("PART" if ratio >= 0.9 else "FAIL"), f"up-week volume is {ratio:.1f}x down-week volume over 10 weeks", 1.0))
    ext = m["price_vs_ma_pct"]
    sg.append(S("Not over-extended", "PASS" if ext <= 25 else ("PART" if ext <= 40 else "FAIL"), f"price is {ext:.0f}% above the 30-week average", 1.0))
    return strategy("Weinstein stage analysis", sg)


# =========================================================================== 5. QUARTERLY / EVENT
def _quarter_end(label):
    try:
        return (pd.to_datetime(str(label), format="%b %Y") + pd.offsets.MonthEnd(0)).normalize()
    except (ValueError, TypeError):
        return None


def strat_pead(ctx):
    D, d = ctx.get("D"), ctx["d"]
    if not D:
        return strategy("Post-earnings drift (PEAD)", [NA("Results", "no quarterly results available", 4.0)])
    from . import core
    q, heads = D.get("q", {}), D.get("qh", [])
    npq = core.row(q, "Net Profit") or []
    if D.get("pead_qh") and len(D["pead_qh"]) >= len(heads):          # longer history assembled by service.with_quarter_history
        heads, npq = D["pead_qh"], D["pead_np"]
    if len(npq) < 9 or len(heads) < 9:
        return strategy("Post-earnings drift (PEAD)", [NA("Results", f"needs 9 quarters of results; {len(npq)} available so far (history builds up over time)", 4.0)])
    yoy = []
    for k in range(1, 6):
        base = npq[-k - 4]
        yoy.append(None if not base or base <= 0 or npq[-k] is None else (npq[-k] / base - 1) * 100)
    if yoy[0] is None or any(v is None for v in yoy[1:]):
        return strategy("Post-earnings drift (PEAD)", [NA("Results", "profit history has gaps or losses; surprise not measurable", 4.0)])
    surprise = yoy[0] - float(np.mean(yoy[1:]))
    sg = [S("Earnings surprise (proxy)", "PASS" if surprise >= 5 else ("PART" if surprise >= 0 else "FAIL"),
            f"latest quarter profit growth {yoy[0]:+.0f}% YoY vs {np.mean(yoy[1:]):+.0f}% average of the previous four ({surprise:+.0f} points)", 2.0)]
    qe = _quarter_end(heads[-1])
    if qe is None:
        sg.append(NA("Post-result drift", "could not date the quarter", 2.0))
        return strategy("Post-earnings drift (PEAD)", sg)
    ann = qe + pd.Timedelta(days=45)                                         # results are due within 45 days of quarter end
    after = d[d.index >= ann]
    days_since = (d.index[-1] - ann).days
    if len(after) < 3:
        sg.append(NA("Post-result drift", f"results are due around {ann:%d %b %Y}: too early to measure drift", 2.0))
    elif days_since > 100:
        sg.append(NA("Post-result drift", f"the {heads[-1]} results are {days_since} days old: the drift window has passed", 2.0))
    else:
        base = float(d["close"][d.index <= ann].iloc[-1]) if (d.index <= ann).any() else float(after["close"].iloc[0])
        drift = (float(d["close"].iloc[-1]) / base - 1) * 100
        sg.append(S("Post-result drift", "PASS" if drift > 3 and surprise >= 0 else ("PART" if drift > 0 else "FAIL"),
                    f"price is {drift:+.1f}% since the approximate result date ({ann:%d %b}; exact dates are not in the data)", 2.0))
    return strategy("Post-earnings drift (PEAD)", sg)


def strat_sector_rotation(ctx):
    d, nifty = ctx["d"], ctx.get("nifty")
    sector = ctx.get("sector")
    sg = []
    si = ctx.get("sector_index")
    if nifty is None or si is None or sector is None:
        why = "sector could not be identified" if sector is None else "sector index candles unavailable"
        return strategy("Sector rotation", [NA("Sector strength", why, 2.0), NA("Stock vs its sector", why, 1.5)])
    rs_sector = _rs(si, nifty, 63)
    rs_stock = _rs(d, si, 63)
    if rs_sector is None or rs_stock is None:
        return strategy("Sector rotation", [NA("Sector strength", "not enough index history", 2.0)])
    sg.append(S("Sector strength", "PASS" if rs_sector > 2 else ("PART" if rs_sector > -2 else "FAIL"), f"{sector} index is {rs_sector:+.1f} points vs Nifty 50 over 3 months", 2.0))
    sg.append(S("Stock vs its sector", "PASS" if rs_stock > 2 else ("PART" if rs_stock > -2 else "FAIL"), f"stock is {rs_stock:+.1f} points vs the {sector} index over 3 months", 1.5))
    return strategy("Sector rotation", sg)


def strat_weekly_trend(ctx):
    w = ctx["w"]
    if len(w) < 45:
        return strategy("Weekly trend", [NA("Data", "needs about 45 weekly candles", 1.5)])
    c, m10, m40 = float(w["close"].iloc[-1]), float(ind.sma(w["close"], 10).iloc[-1]), float(ind.sma(w["close"], 40).iloc[-1])
    ok = c > m10 > m40
    return strategy("Weekly trend", [S("Price > 10-week > 40-week average", "PASS" if ok else ("PART" if c > m40 else "FAIL"),
                                       f"price {f2(c)}, 10-wk {f2(m10)}, 40-wk {f2(m40)}", 1.5)])


# =========================================================================== 6. LONG TERM
def strat_garp(ctx):
    snap = ctx["snapshot"]
    g = snap.get("growth_pct")
    if g is None:
        g = snap.get("eps_cagr_3y") if snap.get("eps_cagr_3y") is not None else snap.get("profit_cagr_3y")
    yrs = snap.get("growth_years") or (3 if g is not None else None)
    state, pe, peg = snap.get("growth_state"), snap.get("pe"), snap.get("peg")
    sg = []
    if g is not None:
        span = f"{yrs}-yr" if yrs else "multi-year"
        sg.append(S(f"Earnings growth ({span} CAGR)", "PASS" if g >= 15 else ("PART" if g >= 10 else "FAIL"), f"{g:.1f}% a year", 1.5))
    elif state in ("loss", "declining"):
        sg.append(S("Earnings growth", "FAIL", "the company is loss-making in its latest year" if state == "loss" else "earnings are shrinking", 1.5))
    elif state == "recovering":
        sg.append(S("Earnings growth", "PART", "profit has just turned positive after a loss, so a growth rate is not meaningful yet", 1.5))
    else:
        sg.append(NA("Earnings growth", "yearly results unavailable", 1.5))
    if peg is not None:
        sg.append(S("PEG ratio (P/E / growth)", "PASS" if peg < 1 else ("PART" if peg < 1.5 else "FAIL"), f"P/E {pe:.1f} / growth {g:.1f} = PEG {peg:.2f} (under 1 is cheap for its growth)", 2.0))
    elif state in ("loss", "declining"):
        sg.append(S("PEG ratio", "FAIL", "no PEG because earnings are shrinking or negative: you would be paying for growth that is not there", 2.0))
    elif state == "recovering":
        sg.append(S("PEG ratio", "PART", "not meaningful while earnings recover from a loss", 2.0))
    else:
        sg.append(NA("PEG ratio", "needs a positive P/E and positive growth", 2.0))
    return strategy("Growth at a reasonable price (GARP)", sg)


def strat_quality(ctx):
    snap = ctx["snapshot"]
    sg = []
    for key, label in (("roe", "ROE"), ("roce", "ROCE")):
        v = snap.get(key)
        sg.append(NA(label, f"{label} unavailable", 1.0) if v is None else S(label, "PASS" if v >= 15 else ("PART" if v >= 10 else "FAIL"), f"{v:.1f}% (15%+ is strong)", 1.0))
    de = snap.get("debt_to_equity")
    sg.append(NA("Debt to equity", "unavailable (common for banks)", 1.0) if de is None else
              S("Debt to equity", "PASS" if de <= 0.5 else ("PART" if de <= 1.0 else "FAIL"), f"{de:.2f}", 1.0))
    fp = snap.get("fund_pct")
    sg.append(NA("Overall fundamental score", "unavailable", 1.5) if fp is None else
              S("Overall fundamental score", "PASS" if fp >= 70 else ("PART" if fp >= 50 else "FAIL"), f"{fp:.0f}% ({snap.get('fund_label')})", 1.5))
    return strategy("Quality compounding", sg, 1.2)


def sip_zones(daily, monthly_amount=None):
    """Dynamic SIP: invest more when price is cheap versus trend, pause when overheated.  Zone = f(drawdown from 52w high, distance from 200-DMA)."""
    c = float(daily["close"].iloc[-1])
    hi = float(daily["high"].iloc[-252:].max())
    s200 = ind.sma(daily["close"], 200)
    d200 = float((c / s200.iloc[-1] - 1) * 100) if np.isfinite(s200.iloc[-1]) else None
    dd = (c / hi - 1) * 100
    zones = [("Deep value", 2.0, "30%+ below the 52-week high or 15%+ below the 200-DMA"),
             ("Discount", 1.5, "15-30% below the high or 5-15% below the 200-DMA"),
             ("Fair", 1.0, "within trend: -5% to +15% around the 200-DMA"),
             ("Extended", 0.5, "15-30% above the 200-DMA"),
             ("Overheated", 0.0, "30%+ above the 200-DMA: pause, hold the cash")]
    if dd <= -30 or (d200 is not None and d200 <= -15):
        cur = 0
    elif dd <= -15 or (d200 is not None and d200 <= -5):
        cur = 1
    elif d200 is None or d200 <= 15:
        cur = 2
    elif d200 <= 30:
        cur = 3
    else:
        cur = 4
    return {"current": zones[cur][0], "multiplier": zones[cur][1], "drawdown_from_high_pct": round(dd, 1),
            "vs_200dma_pct": None if d200 is None else round(d200, 1),
            "this_month_amount": None if not monthly_amount else round(monthly_amount * zones[cur][1], 2),
            "table": [{"zone": z, "multiplier": m, "rule": r, "amount": None if not monthly_amount else round(monthly_amount * m, 2), "current": i == cur}
                      for i, (z, m, r) in enumerate(zones)]}


def strat_lt_trend(ctx):
    d, m = ctx["d"], ctx["m"]
    sg = []
    if len(m) >= 11:
        c, ma = float(m["close"].iloc[-1]), float(ind.sma(m["close"], 10).iloc[-1])
        sg.append(S("Above the 10-month average", "PASS" if c > ma else "PART", f"price {f2(c)} vs 10-month average {f2(ma)} (long-term investors may still buy dips)", 1.0))
    s200 = ind.sma(d["close"], 200)
    if np.isfinite(s200.iloc[-1]):
        ext = (float(d["close"].iloc[-1]) / float(s200.iloc[-1]) - 1) * 100
        sg.append(S("Not overheated", "PASS" if ext <= 30 else "FAIL", f"price is {ext:+.0f}% from the 200-DMA (over +30% is stretched)", 1.0))
    return strategy("Long-term timing", sg or [NA("Data", "not enough history")], 0.8)


# =========================================================================== router
STRATEGIES = {
    "swing": [strat_vcp, strat_ema_pullback, strat_rsi_divergence, strat_mean_reversion],
    "positional": [strat_breakout52, strat_weinstein],
    "quarterly": [strat_pead, strat_sector_rotation, strat_weekly_trend],
    "longterm": [strat_garp, strat_quality, strat_lt_trend],
}


def gather(horizon, symbol, md, fund):
    """Collect exactly the candles/fundamentals a horizon needs.  Raises DataUnavailable with a user-facing reason."""
    ctx = {"symbol": symbol, "snapshot": ind.fundamentals_snapshot((fund or {}).get("D"), (fund or {}).get("res")), "D": (fund or {}).get("D")}
    if horizon == "swing":
        ctx["d"] = md.daily(symbol, 2)
        ctx["primary"] = ctx["d"]
    elif horizon == "positional":
        ctx["d"] = md.daily(symbol, 3)
        ctx["w"] = ind.resample(ctx["d"], "W-FRI")
        ctx["nifty"] = md.index_daily("^NSEI", 3)
        ctx["primary"] = ctx["d"]
    elif horizon == "quarterly":
        ctx["d"] = md.daily(symbol, 3)
        ctx["w"] = ind.resample(ctx["d"], "W-FRI")
        ctx["nifty"] = md.index_daily("^NSEI", 2)
        ctx["sector"] = sector_for((ctx["D"] or {}).get("cls_text"))
        ctx["sector_index"] = md.index_daily(SECTOR_INDEX[ctx["sector"]], 2) if ctx["sector"] else None
        ctx["primary"] = ctx["w"]
    elif horizon == "longterm":
        ctx["d"] = md.daily(symbol, 8)
        ctx["w"] = ind.resample(ctx["d"], "W-FRI")
        ctx["m"] = ind.resample(ctx["d"], "ME")
        ctx["primary"] = ctx["w"]
    else:
        raise ValueError(f"unknown horizon {horizon}")
    ctx["source_attrs"] = dict(ctx["d"].attrs)
    return ctx


def decide(horizon, risk, score, coverage, fund_pct, missing=()):
    """Score + risk profile + quality gate -> (verdict, reason)."""
    rp, hz = RISK_PROFILES[risk], HORIZONS[horizon]
    need = HORIZONS[horizon].get("min_cov", MIN_COVERAGE)   # results-driven horizons rely on fundamentals that build up over time
    if score is None or coverage < need:
        why = f" Missing: {', '.join(missing)}." if missing else ""
        return "INSUFFICIENT DATA", f"Only {coverage * 100:.0f}% of this horizon's checks had data ({need * 100:.0f}% needed).{why}"
    go = "ACCUMULATE" if horizon == "longterm" else "BUY / ENTER"
    if score >= rp["buy_pct"]:
        if hz["fund_gate"] and fund_pct is not None and fund_pct < rp["min_fund_pct"]:
            return "WATCH / WAIT", f"The set-up scores well, but fundamentals ({fund_pct:.0f}%) are below the {rp['min_fund_pct']}% a {risk} profile requires."
        return go, f"Score {_p(score)} meets the {risk} threshold of {rp['buy_pct']}%."
    if score >= rp["watch_pct"]:
        return "WATCH / WAIT", f"Score {_p(score)} is between the watch level ({rp['watch_pct']}%) and the {risk} buy level ({rp['buy_pct']}%)." + _edge(score, rp["buy_pct"], "buy")
    return "AVOID", f"Score {_p(score)} is below the {risk} watch level of {rp['watch_pct']}%." + _edge(score, rp["watch_pct"], "watch")


BORDER = 2.0


def _edge(score, level, word):
    """A label is a cliff: say so when the score sits within BORDER points of the next one, so 44.6 and 45.0 are not read as different stocks."""
    gap = level - score
    return f" Borderline: {gap:.1f} points short of the {word} level, so treat it as close to the next label, not far from it." if 0 < gap <= BORDER else ""


def _p(x):
    """44.6% stays 44.6%: rounding to a whole number printed 'Score 45% is below the watch level of 45%'."""
    return f"{round(float(x), 1):g}%"


def run(symbol, horizon, risk, md, fund=None, sip_amount=None, rs_rank=None):
    if horizon not in HORIZONS:
        raise ValueError(f"unknown horizon {horizon}")
    if risk not in RISK_PROFILES:
        raise ValueError(f"unknown risk profile {risk}")
    ctx = gather(horizon, symbol, md, fund)
    ctx["rs_rank"] = rs_rank
    strategies = [x for x in (fn(ctx) for fn in STRATEGIES[horizon]) if x]          # a strategy that is not applicable today returns None and is left out
    tot = sum(s["weight"] * s["total_weight"] for s in strategies) or 1.0
    cov_w = sum(s["weight"] * s.get("answered_weight", s["covered_weight"]) for s in strategies)
    scored = [s for s in strategies if s["score_pct"] is not None]
    den = sum(s["weight"] * s["covered_weight"] for s in scored)
    score = (sum(s["score_pct"] * s["weight"] * s["covered_weight"] for s in scored) / den) if scored and den else None
    for s_ in strategies:                                   # each strategy's real share of the overall score, so the arithmetic can be shown
        s_["share_pct"] = round(100 * s_["weight"] * s_["covered_weight"] / den, 1) if den and s_["score_pct"] is not None else 0.0
    score_math = (" + ".join(f"{s_['score_pct']:g} × {s_['share_pct']:g}%" for s_ in scored) + f" = {round(score, 1):g}%") if score is not None else None
    snap = ctx["snapshot"]
    missing = [f"{x['name']} ({x['detail']})" for st_ in strategies for x in st_["signals"] if x["status"] == "N/A"]
    verdict, reason = decide(horizon, risk, score, cov_w / tot, snap.get("fund_pct"), missing)
    hz, rp = HORIZONS[horizon], RISK_PROFILES[risk]
    warnings = []
    if hz["fund_gate"] and snap.get("fund_pct") is None:
        warnings.append("Fundamental data was unavailable, so the quality gate for your risk profile was not applied.")
    src = ctx["source_attrs"]
    if src.get("source") == "yahoo" or src.get("open_is_approximate"):
        warnings.append("Candle opening prices are approximated for this stock, which only affects the chart.")
    zones = risk_zones.compute_zones(ctx["primary"], horizon, risk)
    chart = ctx["primary"].iloc[-260:]
    return {
        "symbol": symbol, "horizon": horizon, "horizon_label": hz["label"], "timeframe": hz["tf"], "risk_profile": risk,
        "price": zones["price"], "verdict": verdict, "reason": reason, "score_pct": None if score is None else round(score, 1),
        "coverage_pct": round(100 * cov_w / tot, 0), "strategies": strategies, "zones": zones, "score_math": score_math,
        "thresholds": {"watch_pct": RISK_PROFILES[risk]["watch_pct"], "buy_pct": RISK_PROFILES[risk]["buy_pct"]},
        "suggested_max_position_pct": round(rp["base_position_pct"] * hz["size"], 2) if verdict in ("BUY / ENTER", "ACCUMULATE") else 0.0,
        "sip": sip_zones(ctx["d"], sip_amount) if horizon == "longterm" else None,
        "fundamentals": snap, "warnings": warnings, "sector": ctx.get("sector"),
        "data_source": src.get("source") or "unknown", "data_note": src.get("fallback_reason"),
        "as_of": str(ctx["d"].index[-1] if ctx.get("d") is not None and len(ctx["d"]) else chart.index[-1]),   # the last daily candle; a weekly bar carries its Friday date
        "chart": [[str(t), round(float(c), 2)] for t, c in zip(chart.index, chart["close"])],
    }
