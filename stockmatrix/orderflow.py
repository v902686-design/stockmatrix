"""Order flow: footprint bars, delta and the signals traders read from them.

Two sources, never mixed in one bar, and always labelled:
  live      prints recorded from the Upstox live feed by flowrecorder.py.  Each print's side comes from the quote rule (traded at or above the
            ask = an aggressive buyer, at or below the bid = an aggressive seller, in between = the tick rule).  The feed sends snapshots, not
            every trade, so one print can hold several trades; their side is still right on almost every snapshot.
  estimate  1-minute candles split by where the close sits in the range (a close at the high = mostly buying).  Good enough for delta and
            delta divergence; NOT good enough for imbalances, absorption or exhaustion, which need volume by side at each price.  Those
            signals are simply not produced from an estimate, rather than produced wrong.

Footprint: each bar (5 minutes by default) lists, per price row, the volume sold at the bid (aggressive sellers) and bought at the ask
(aggressive buyers); delta = buys - sells.

Signals (live only unless marked):
  Imbalance          diagonal, as footprint charts read it: buys at a price >= 3x the sells one row lower (buy imbalance), or sells at a price
                     >= 3x the buys one row higher (sell imbalance)
  Stacked imbalance  3+ imbalances of one side on consecutive rows: a zone where one side took control.  Buy stacks tend to act as support
                     later, sell stacks as resistance
  Absorption         heavy aggressive selling at the bar's low (or buying at its high), yet the bar closes away from that extreme: passive
                     orders soaked it up.  Absorption at a low is bullish, at a high bearish
  Exhaustion         the bar's extreme row trades almost nothing after a run: the aggressive side ran out.  Exhaustion at a high is bearish,
                     at a low bullish
  Delta divergence   (live and estimate) a new high on negative delta, or a new low on positive delta: the move is not backed by aggression
"""
import math
from collections import defaultdict

import numpy as np
import pandas as pd

from .volprofile import step_for

RATIO = 3.0            # diagonal imbalance ratio (300%)
STACK = 3              # rows in a stacked imbalance
ABSORB_SHARE = 0.25    # share of the bar's aggressive volume on that side traded at the extreme rows
EXHAUST_SHARE = 0.10   # the extreme row trades less than this share of the bar's busiest row


def _side_rows(step, lo, hi):
    a, b = math.floor(lo / step + 1e-9), math.floor(hi / step + 1e-9)
    return range(a, max(a, b) + 1)


def from_prints(prints, bar_minutes=5, step=None):
    """prints = DataFrame[ts, price, qty, side(+1 buy, -1 sell, 0 unknown)] -> list of footprint bars (live)."""
    if prints is None or len(prints) == 0:
        return []
    p = prints.copy()
    p["ts"] = pd.to_datetime(p["ts"])
    step = step or step_for(float(p["price"].min()), float(p["price"].max()), 60)
    p["bar"] = p["ts"].dt.floor(f"{bar_minutes}min")
    bars = []
    for t, g in p.groupby("bar", sort=True):
        rows = defaultdict(lambda: [0.0, 0.0])
        for price, qty, side in zip(g["price"].to_numpy(float), g["qty"].to_numpy(float), g["side"].to_numpy(int)):
            r = rows[round(price / step)]
            if side > 0:
                r[1] += qty
            elif side < 0:
                r[0] += qty
            else:                                            # unknown side: split, so it adds volume without inventing delta
                r[0] += qty / 2
                r[1] += qty / 2
        bars.append(_bar(t, float(g["price"].iloc[0]), float(g["price"].max()), float(g["price"].min()), float(g["price"].iloc[-1]), rows, step, "live"))
    return _cum(bars)


def from_candles(df, bar_minutes=5, step=None):
    """1-minute candles -> estimated footprint bars (close location splits buys and sells)."""
    if df is None or len(df) == 0:
        return []
    step = step or step_for(float(df["low"].min()), float(df["high"].max()), 60)
    d = df.copy()
    d["bar"] = pd.DatetimeIndex(d.index).floor(f"{bar_minutes}min")
    bars = []
    for t, g in d.groupby("bar", sort=True):
        rows = defaultdict(lambda: [0.0, 0.0])
        for o, h, l_, c, v in g[["open", "high", "low", "close", "volume"]].to_numpy(float):
            if v <= 0:
                continue
            buy = v * ((c - l_) / (h - l_) if h > l_ else 0.5)
            rr = list(_side_rows(step, l_, h))
            for r in rr:
                rows[r][1] += buy / len(rr)
                rows[r][0] += (v - buy) / len(rr)
        bars.append(_bar(t, float(g["open"].iloc[0]), float(g["high"].max()), float(g["low"].min()), float(g["close"].iloc[-1]), rows, step, "estimate"))
    return _cum(bars)


def _bar(t, o, h, l_, c, rows, step, mode):
    keys = sorted(rows)
    lv = [{"price": round(k * step, 2), "sell": round(rows[k][0]), "buy": round(rows[k][1])} for k in keys]
    vol = sum(x["sell"] + x["buy"] for x in lv)
    delta = sum(x["buy"] - x["sell"] for x in lv)
    poc = max(lv, key=lambda x: x["sell"] + x["buy"])["price"] if lv else None
    return {"t": str(t)[:16], "open": o, "high": h, "low": l_, "close": c, "rows": lv, "volume": vol, "delta": delta,
            "delta_pct": round(100 * delta / vol, 1) if vol else 0.0, "poc": poc, "step": step, "mode": mode}


def _cum(bars):
    run = 0
    for b in bars:
        run += b["delta"]
        b["cum_delta"] = run
    return bars


# ------------------------------------------------------------------------------------------------- signals
def imbalances(bar, ratio=RATIO):
    """Diagonal imbalances in one bar -> rows marked 'buy_imb' / 'sell_imb' (in place) and the list of (price, side)."""
    rows = bar["rows"]
    if not rows:
        return []
    avg = np.mean([r["buy"] + r["sell"] for r in rows]) or 1
    floor_v = 0.25 * avg
    out = []
    for i, r in enumerate(rows):
        below = rows[i - 1] if i > 0 else None
        above = rows[i + 1] if i + 1 < len(rows) else None
        r["buy_imb"] = bool(below and r["buy"] >= floor_v and r["buy"] >= ratio * max(below["sell"], 1e-9) and (below["sell"] > 0 or r["buy"] >= avg))
        r["sell_imb"] = bool(above and r["sell"] >= floor_v and r["sell"] >= ratio * max(above["buy"], 1e-9) and (above["buy"] > 0 or r["sell"] >= avg))
        if r["buy_imb"]:
            out.append((r["price"], "buy"))
        if r["sell_imb"]:
            out.append((r["price"], "sell"))
    return out


def stacks(bar, n=STACK):
    """Runs of n+ consecutive rows with same-side imbalance -> [{'side','low','high','rows'}]."""
    res = []
    for side in ("buy", "sell"):
        run = []
        for r in bar["rows"] + [None]:
            if r is not None and r.get(f"{side}_imb"):
                run.append(r["price"])
                continue
            if len(run) >= n:
                res.append({"side": side, "low": min(run), "high": max(run), "rows": len(run)})
            run = []
    return res


def absorption(bar):
    """Heavy aggressive volume at an extreme that failed to move price: -> 'bull' (sellers absorbed at the low), 'bear', or None."""
    rows, rng = bar["rows"], bar["high"] - bar["low"]
    if len(rows) < 4 or rng <= 0:
        return None
    tot_s, tot_b = sum(r["sell"] for r in rows) or 1, sum(r["buy"] for r in rows) or 1
    low2, high2 = rows[:2], rows[-2:]
    sold_low, bought_high = sum(r["sell"] for r in low2), sum(r["buy"] for r in high2)
    if sold_low / tot_s >= ABSORB_SHARE and sold_low > sum(r["buy"] for r in low2) and bar["close"] >= bar["low"] + 0.5 * rng:
        return {"side": "bull", "price": low2[0]["price"], "volume": round(sold_low)}
    if bought_high / tot_b >= ABSORB_SHARE and bought_high > sum(r["sell"] for r in high2) and bar["close"] <= bar["high"] - 0.5 * rng:
        return {"side": "bear", "price": high2[-1]["price"], "volume": round(bought_high)}
    return None


def exhaustion(bar, prev):
    """The extreme row trades almost nothing after a push in that direction -> 'bear' (buyers ran out at the high), 'bull', or None."""
    rows = bar["rows"]
    if len(rows) < 4 or prev is None:
        return None
    busiest = max(r["buy"] + r["sell"] for r in rows) or 1
    top, bot = rows[-1], rows[0]
    if bar["high"] > prev["high"] and top["buy"] <= EXHAUST_SHARE * busiest and rows[-2]["buy"] < rows[-3]["buy"]:
        return {"side": "bear", "price": top["price"]}
    if bar["low"] < prev["low"] and bot["sell"] <= EXHAUST_SHARE * busiest and rows[1]["sell"] < rows[2]["sell"]:
        return {"side": "bull", "price": bot["price"]}
    return None


def divergence(bars, i, look=6):
    """Bar i makes a new high (low) of the last `look` bars on negative (positive) delta."""
    if i < 2:
        return None
    w = bars[max(0, i - look):i]
    b = bars[i]
    if b["high"] > max(x["high"] for x in w) and b["delta"] < 0:
        return {"side": "bear", "price": b["high"]}
    if b["low"] < min(x["low"] for x in w) and b["delta"] > 0:
        return {"side": "bull", "price": b["low"]}
    return None


WHAT = {
    "stacked": ("Stacked {side} imbalance {low:,.2f}-{high:,.2f} ({rows} rows)",
                {"buy": "Buyers lifted the offer on {rows} levels in a row: a zone where buyers took control. It tends to act as support on a retest.",
                 "sell": "Sellers hit the bid on {rows} levels in a row: a zone where sellers took control. It tends to act as resistance on a retest."}),
    "absorption": ("Absorption at {price:,.2f}",
                   {"bull": "Heavy selling hit the bid at the low, yet the bar closed in its upper half: passive buyers absorbed it. Bullish while {price:,.2f} holds.",
                    "bear": "Heavy buying lifted the offer at the high, yet the bar closed in its lower half: passive sellers absorbed it. Bearish while {price:,.2f} caps."}),
    "exhaustion": ("Exhaustion at {price:,.2f}",
                   {"bear": "The push to a new high traded almost nothing at the top: buyers ran out. Watch for a turn down.",
                    "bull": "The push to a new low traded almost nothing at the bottom: sellers ran out. Watch for a turn up."}),
    "divergence": ("Delta divergence at {price:,.2f}",
                   {"bear": "A new high on negative delta: the move up was not backed by aggressive buying.",
                    "bull": "A new low on positive delta: the move down was not backed by aggressive selling."}),
}


def signals(bars):
    """All signals, newest last.  Imbalance, absorption and exhaustion only on live bars."""
    out = []
    for i, b in enumerate(bars):
        found = []
        if b["mode"] == "live":
            imbalances(b)
            found += [("stacked", s["side"], s) for s in stacks(b)]
            a = absorption(b)
            if a:
                found.append(("absorption", a["side"], a))
            e = exhaustion(b, bars[i - 1] if i else None)
            if e:
                found.append(("exhaustion", e["side"], e))
        d = divergence(bars, i)
        if d:
            found.append(("divergence", d["side"], d))
        for kind, side, info in found:
            head, body = WHAT[kind]
            fmt = {**info, "side": side}
            out.append({"t": b["t"], "kind": kind, "side": side, "bias": "bull" if side in ("buy", "bull") else "bear",
                        "title": head.format(**fmt), "text": body[side].format(**fmt), "mode": b["mode"],
                        "price": info.get("price", info.get("low"))})
    return out


def summary(bars, sigs):
    """A few sentences on the session's flow."""
    if not bars:
        return []
    last, mode = bars[-1], bars[-1]["mode"]
    cd, vol = last["cum_delta"], sum(b["volume"] for b in bars) or 1
    lines = [f"Cumulative delta {cd:+,.0f} ({100 * cd / vol:+.1f}% of volume): "
             + ("aggressive buyers dominated." if cd > 0.05 * vol else "aggressive sellers dominated." if cd < -0.05 * vol else "neither side dominated.")]
    if mode == "estimate":
        lines.append("Estimated from 1-minute candles: delta is approximate, and imbalances, absorption and exhaustion need recorded live data.")
    zones = [s for s in sigs if s["kind"] == "stacked"]
    if zones:
        z = zones[-1]
        lines.append(f"Latest stacked imbalance: {z['title'].split(' imbalance ')[1]} ({'support' if z['side'] == 'buy' else 'resistance'} on a retest).")
    return lines
