"""Volume profile: where volume traded, by price, over a session or a range of sessions.

Built from 1-minute candles (5-minute for long ranges): each candle's volume is spread evenly over the price rows its high-low range covers.
That is the standard way to build a profile without tick data, and it is accurate enough for the levels traders use:

  POC  point of control: the price row with the most volume (the fairest price of the period)
  VAH / VAL  value area high / low: the band around the POC holding 70% of the volume, grown one row at a time toward the heavier side
  HVN  high-volume node: a local peak in the profile; price tends to slow down and stall there (acceptance, support / resistance)
  LVN  low-volume node: a local trough; price tends to move quickly through it, and it often separates two areas of balance

read() turns the profile and today's price into plain sentences (inside or outside value, the nearest nodes above and below).
"""
import math

import numpy as np
import pandas as pd

VALUE_AREA = 0.70
NICE = (0.05, 0.1, 0.2, 0.25, 0.5, 1, 2, 2.5, 5, 10, 20, 25, 50, 100, 200, 250, 500)
HVN_X, LVN_X = 1.25, 0.6        # a node must stand out from the profile's median row volume by these factors


def step_for(lo, hi, rows=80):
    """A round row height so the range splits into about `rows` rows (never below the NSE tick of 0.05)."""
    raw = max((hi - lo) / max(rows, 1), 0.05)
    return next((s for s in NICE if s >= raw), NICE[-1])


def _rows(lo, hi, step):
    a, b = math.floor(lo / step + 1e-9), math.floor(hi / step + 1e-9)        # row r covers [r*step, (r+1)*step)
    return a, max(b, a)


def build(df, rows=80, step=None):
    """df = candles [open, high, low, close, volume].  -> profile dict, or None if there is no volume."""
    if df is None or len(df) == 0 or float(df["volume"].sum()) <= 0:
        return None
    lo, hi = float(df["low"].min()), float(df["high"].max())
    step = step or step_for(lo, hi, rows)
    base, top = _rows(lo, hi, step)
    vol = np.zeros(top - base + 1)
    for h, l, v in zip(df["high"].to_numpy(float), df["low"].to_numpy(float), df["volume"].to_numpy(float)):
        if v <= 0:
            continue
        i0, i1 = _rows(l, h, step)
        i0, i1 = i0 - base, i1 - base
        vol[i0:i1 + 1] += v / (i1 - i0 + 1)
    price = (np.arange(len(vol)) + base) * step
    total = float(vol.sum())
    poc_i = int(np.argmax(vol))
    lo_i, hi_i, acc = poc_i, poc_i, vol[poc_i]
    while acc < VALUE_AREA * total and (lo_i > 0 or hi_i < len(vol) - 1):
        up = vol[hi_i + 1] if hi_i + 1 < len(vol) else -1
        dn = vol[lo_i - 1] if lo_i > 0 else -1
        if up >= dn:
            hi_i += 1
            acc += up
        else:
            lo_i -= 1
            acc += dn
    hvn, lvn = nodes(price, vol)
    return {"step": step, "levels": [{"price": round(float(p), 2), "vol": round(float(v))} for p, v in zip(price, vol)],
            "poc": round(float(price[poc_i]), 2), "vah": round(float(price[hi_i]), 2), "val": round(float(price[lo_i]), 2),
            "hvn": hvn, "lvn": lvn, "total": round(total), "high": hi, "low": lo,
            "from": str(df.index[0])[:16], "to": str(df.index[-1])[:16], "sessions": len(set(pd.DatetimeIndex(df.index).date))}


def nodes(price, vol, keep=5):
    """HVN = local peaks well above the median row; LVN = local troughs well below it, lying between two heavier areas."""
    if len(vol) < 7:
        return [], []
    k = np.array([1, 2, 3, 2, 1], float) / 9
    sm = np.convolve(vol, k, mode="same")
    med = float(np.median(sm[sm > 0])) if (sm > 0).any() else 0
    hv, lv = [], []
    for i in range(2, len(sm) - 2):
        w = sm[i - 2:i + 3]
        if sm[i] == w.max() and sm[i] >= HVN_X * med and sm[i] > 0:
            hv.append(i)
        if sm[i] == w.min() and sm[i] <= LVN_X * med and sm[:i].max() > med and sm[i + 1:].max() > med:
            lv.append(i)
    hv = [max(g, key=lambda i: sm[i]) for g in _groups(hv)]                 # a flat top or a flat gap is ONE node, not a row per tick
    lv = [g[len(g) // 2] for g in _groups(lv)]
    hv = sorted(hv, key=lambda i: -sm[i])[:keep]
    lv = sorted(lv, key=lambda i: sm[i])[:keep]
    mk = lambda i: {"price": round(float(price[i]), 2), "vol": round(float(vol[i]))}
    return sorted((mk(i) for i in hv), key=lambda x: x["price"]), sorted((mk(i) for i in lv), key=lambda x: x["price"])


def _groups(ix, gap=2):
    """Runs of row indexes no more than `gap` rows apart."""
    out = []
    for i in sorted(ix):
        if out and i - out[-1][-1] <= gap:
            out[-1].append(i)
        else:
            out.append([i])
    return out


def by_session(df):
    """{date: candles of that session}"""
    d = pd.DatetimeIndex(df.index).date
    return {k: df[d == k] for k in sorted(set(d))}


def read(p, price, prev=None):
    """Plain sentences about where price sits in the profile.  prev = the previous session's profile (its POC / VAH / VAL are common references)."""
    if not p or price is None:
        return {"position": None, "lines": []}
    vah, val, poc = p["vah"], p["val"], p["poc"]
    lines = []
    if price > vah:
        pos = "above value"
        lines.append(f"Price {price:,.2f} is above the value area ({val:,.2f}-{vah:,.2f}). Holding above {vah:,.2f} means the market accepts higher "
                     f"prices; a fall back inside value often rotates to the POC {poc:,.2f} (traders' 80% rule of thumb).")
    elif price < val:
        pos = "below value"
        lines.append(f"Price {price:,.2f} is below the value area ({val:,.2f}-{vah:,.2f}). Staying below {val:,.2f} means sellers are in control; "
                     f"a move back inside value often rotates up to the POC {poc:,.2f}.")
    else:
        pos = "inside value"
        lines.append(f"Price {price:,.2f} is inside the value area ({val:,.2f}-{vah:,.2f}): balance. Rotation between the edges is the default; "
                     f"the edges, not the middle, are where trades are found.")
    above = [n for n in p["hvn"] if n["price"] > price]
    below = [n for n in p["hvn"] if n["price"] < price]
    if above:
        lines.append(f"Nearest heavy volume above: {above[0]['price']:,.2f} (HVN). Price tends to slow down or stall there.")
    if below:
        lines.append(f"Nearest heavy volume below: {below[-1]['price']:,.2f} (HVN). It tends to act as support.")
    thin = sorted(p["lvn"], key=lambda n: abs(n["price"] - price))[:1]
    if thin:
        n = thin[0]
        lines.append(f"Thin volume at {n['price']:,.2f} (LVN): price tends to move quickly through it, and a hold or rejection there decides "
                     f"which balance area comes next.")
    if prev:
        side = "above" if price > prev["vah"] else "below" if price < prev["val"] else "inside"
        lines.append(f"Against the previous session's value ({prev['val']:,.2f}-{prev['vah']:,.2f}, POC {prev['poc']:,.2f}) price is {side}"
                     + (": an initiative move." if side != "inside" else ": no new information yet."))
    return {"position": pos, "lines": lines}
