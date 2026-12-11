"""Trader setups: the 20 classic candlestick patterns, plus 20-day breakouts and pullbacks to a rising average, found on daily candles.

A bare candle shape is mostly noise, so a pattern only counts when it has context:
  reversal patterns  need a real move before them (6% or more away from the 20-day extreme, on the right side of the 50-day average)
                     AND must form at a level: the 200-day or 50-day average, or the prior 60-session low (bullish) / high (bearish)
  continuation       need an established trend (price above 50-day above 200-day, or the reverse)
  breakout           close above the highest high of the previous 20 sessions on 1.5 x average volume, in an uptrend
  pullback           a rising 50-day, price dipping to the 20-day or 50-day average and closing back above it, RSI cooled to 55 or lower
A signal is live for 3 sessions.  It is Fresh on the day it forms, Confirmed once a later close goes beyond the pattern (above its high for
bullish ones, below its low for bearish ones), and dropped if a later close goes the other way.  Bullish signals carry a reference stop (below
the pattern's low less half an ATR) and are skipped when that is more than 10% away.  Bearish ones are weakness warnings, not trades.

analyze_df(df)      the best signal for one stock, or None
shapes_at(o,h,l,c,i,atr)  raw candidate patterns ending at bar i (no context): used by the tests
build_tiers(...)    best 10 per market-cap tier, bullish and bearish kept apart
publish(cache)      writes tr:index  {tiers: bullish, warn: bearish}

Technical research for education, not personal advice.
"""
import numpy as np

from . import goldencross as gcx
from . import indicators as ix

MIN_ROWS = 230
LIVE = 3                    # a signal is shown for this many sessions (the pattern's last candle is bar -1, -2 or -3)
MOVE_BEFORE = 0.06          # a reversal needs this much movement into the pattern
LEVEL_ATR = 1.0             # "at a level" = the pattern's extreme within this many ATRs of it
SWING_LOOK = 60
BRK_LOOK, BRK_VOL = 20, 1.5
STOP_ATR = 0.5
MAX_RISK = 10.0
TOP_N = 10

BULL = ("Hammer", "Inverted Hammer", "Bullish Engulfing", "Morning Star", "Piercing Line", "Bullish Harami", "Three White Soldiers",
        "Rising Three Methods", "Dragonfly Doji", "Tweezer Bottom")
BEAR = ("Shooting Star", "Hanging Man", "Bearish Engulfing", "Evening Star", "Dark Cloud Cover", "Bearish Harami", "Three Black Crows",
        "Falling Three Methods", "Gravestone Doji", "Tweezer Top")
BASE = {"Bullish Engulfing": 18, "Bearish Engulfing": 18, "Morning Star": 18, "Evening Star": 18, "Three White Soldiers": 18, "Three Black Crows": 18,
        "Hammer": 14, "Shooting Star": 14, "Piercing Line": 14, "Dark Cloud Cover": 14, "Rising Three Methods": 14, "Falling Three Methods": 14,
        "Inverted Hammer": 10, "Hanging Man": 10, "Bullish Harami": 10, "Bearish Harami": 10, "Dragonfly Doji": 10, "Gravestone Doji": 10,
        "Tweezer Bottom": 10, "Tweezer Top": 10, "Breakout": 16, "Pullback": 14}
ABOUT = {
    "Hammer": "Long lower wick after a fall: sellers pushed down, buyers took it back.",
    "Inverted Hammer": "Long upper wick after a fall: buyers tried to lift price; needs a follow-through close.",
    "Bullish Engulfing": "A green candle that swallows the prior red one: buyers took over.",
    "Morning Star": "Big red candle, a small pause, then a big green one: the fall has stalled.",
    "Piercing Line": "Green candle closing above the middle of the prior red one.",
    "Bullish Harami": "A small green candle inside the prior big red one: selling is fading.",
    "Three White Soldiers": "Three steady green candles in a row: strong buying.",
    "Rising Three Methods": "A pause of small candles inside a big green one, then a new push up.",
    "Dragonfly Doji": "Opened and closed at the high after a deep dip: sellers failed.",
    "Tweezer Bottom": "Two candles with the same low: that level held twice.",
    "Shooting Star": "Long upper wick after a rise: buyers pushed up but sellers took it back.",
    "Hanging Man": "Long lower wick after a rise: a warning that selling is appearing.",
    "Bearish Engulfing": "A red candle that swallows the prior green one: sellers took over.",
    "Evening Star": "Big green candle, a small pause, then a big red one: the rise has stalled.",
    "Dark Cloud Cover": "Red candle closing below the middle of the prior green one.",
    "Bearish Harami": "A small red candle inside the prior big green one: buying is fading.",
    "Three Black Crows": "Three steady red candles in a row: strong selling.",
    "Falling Three Methods": "A pause of small candles inside a big red one, then a new push down.",
    "Gravestone Doji": "Opened and closed at the low after a spike up: buyers failed.",
    "Tweezer Top": "Two candles with the same high: that level held twice.",
    "Breakout": "Closed above the highest high of the last 20 sessions on heavy volume.",
    "Pullback": "A dip to a rising average that held, in an established uptrend.",
}


def _r(x, d=2):
    return round(float(x), d)


# ------------------------------------------------------------------------------------------------ candle geometry
def shapes_at(o, h, l, c, i, atr):
    """Candidate patterns whose LAST candle is bar i, as (name, bias, candles, need).  need = the context the pattern requires:
    'down' / 'up' (a prior move, for reversals) or 'uptrend' / 'downtrend' (for continuations).  Shape only, no context checks."""
    out = []
    body = lambda k: abs(c[k] - o[k])
    rng = lambda k: h[k] - l[k]
    top = lambda k: max(o[k], c[k])
    bot = lambda k: min(o[k], c[k])
    green = lambda k: c[k] > o[k]
    red = lambda k: c[k] < o[k]
    lng = lambda k: rng(k) > 0 and body(k) >= 0.6 * rng(k) and body(k) >= 0.6 * atr
    sml = lambda k: rng(k) > 0 and body(k) <= 0.35 * rng(k)
    mid = lambda k: (o[k] + c[k]) / 2
    r0, b0 = rng(i), body(i)
    uw, lw = h[i] - top(i), bot(i) - l[i]
    if r0 >= 0.7 * atr:                                                                   # ---- one candle
        if b0 >= 0.05 * r0 and lw >= 2 * b0 and uw <= max(0.3 * b0, 0.1 * r0):
            out += [("Hammer", "bull", 1, "down"), ("Hanging Man", "bear", 1, "up")]
        if b0 >= 0.05 * r0 and uw >= 2 * b0 and lw <= max(0.3 * b0, 0.1 * r0):
            out += [("Inverted Hammer", "bull", 1, "down"), ("Shooting Star", "bear", 1, "up")]
        if b0 <= 0.1 * r0 and lw >= 0.6 * r0 and uw <= 0.1 * r0:
            out.append(("Dragonfly Doji", "bull", 1, "down"))
        if b0 <= 0.1 * r0 and uw >= 0.6 * r0 and lw <= 0.1 * r0:
            out.append(("Gravestone Doji", "bear", 1, "up"))
    if i >= 1:                                                                            # ---- two candles
        p = i - 1
        if red(p) and green(i) and o[i] <= c[p] and c[i] >= o[p] and b0 > body(p) and body(p) >= 0.3 * atr:
            out.append(("Bullish Engulfing", "bull", 2, "down"))
        if green(p) and red(i) and o[i] >= c[p] and c[i] <= o[p] and b0 > body(p) and body(p) >= 0.3 * atr:
            out.append(("Bearish Engulfing", "bear", 2, "up"))
        if lng(p) and red(p) and green(i) and o[i] <= c[p] and mid(p) < c[i] < o[p]:
            out.append(("Piercing Line", "bull", 2, "down"))
        if lng(p) and green(p) and red(i) and o[i] >= c[p] and o[p] < c[i] < mid(p):
            out.append(("Dark Cloud Cover", "bear", 2, "up"))
        if lng(p) and red(p) and green(i) and b0 <= 0.6 * body(p) and bot(i) >= c[p] and top(i) <= o[p]:
            out.append(("Bullish Harami", "bull", 2, "down"))
        if lng(p) and green(p) and red(i) and b0 <= 0.6 * body(p) and bot(i) >= o[p] and top(i) <= c[p]:
            out.append(("Bearish Harami", "bear", 2, "up"))
        if red(p) and green(i) and abs(l[i] - l[p]) <= 0.15 * atr and body(p) >= 0.3 * atr and b0 >= 0.3 * atr:
            out.append(("Tweezer Bottom", "bull", 2, "down"))
        if green(p) and red(i) and abs(h[i] - h[p]) <= 0.15 * atr and body(p) >= 0.3 * atr and b0 >= 0.3 * atr:
            out.append(("Tweezer Top", "bear", 2, "up"))
    if i >= 2:                                                                            # ---- three candles
        a, b = i - 2, i - 1
        if lng(a) and red(a) and sml(b) and body(b) <= 0.4 * body(a) and top(b) <= c[a] + 0.1 * atr and green(i) and c[i] > mid(a) and b0 >= 0.5 * body(a):
            out.append(("Morning Star", "bull", 3, "down"))
        if lng(a) and green(a) and sml(b) and body(b) <= 0.4 * body(a) and bot(b) >= c[a] - 0.1 * atr and red(i) and c[i] < mid(a) and b0 >= 0.5 * body(a):
            out.append(("Evening Star", "bear", 3, "up"))
        g3 = all(green(k) and body(k) >= 0.5 * rng(k) and body(k) >= 0.4 * atr and h[k] - c[k] <= 0.3 * body(k) for k in (a, b, i))
        if g3 and o[a] < o[b] <= c[a] and o[b] < o[i] <= c[b] and c[a] < c[b] < c[i]:
            out.append(("Three White Soldiers", "bull", 3, "uptrend"))
        r3 = all(red(k) and body(k) >= 0.5 * rng(k) and body(k) >= 0.4 * atr and c[k] - l[k] <= 0.3 * body(k) for k in (a, b, i))
        if r3 and o[a] > o[b] >= c[a] and o[b] > o[i] >= c[b] and c[a] > c[b] > c[i]:
            out.append(("Three Black Crows", "bear", 3, "downtrend"))
    if i >= 4:                                                                            # ---- five candles
        a, mids = i - 4, (i - 3, i - 2, i - 1)
        inside = all(h[k] <= h[a] and l[k] >= l[a] and body(k) <= 0.5 * body(a) for k in mids)
        if lng(a) and green(a) and inside and all(c[k] <= c[a] for k in mids) and green(i) and c[i] > c[a] and b0 >= 0.5 * body(a):
            out.append(("Rising Three Methods", "bull", 5, "uptrend"))
        if lng(a) and red(a) and inside and all(c[k] >= c[a] for k in mids) and red(i) and c[i] < c[a] and b0 >= 0.5 * body(a):
            out.append(("Falling Three Methods", "bear", 5, "downtrend"))
    return out


# ------------------------------------------------------------------------------------------------ context
def _prior(need, ref, c, h, l, s50, s200):
    """Does the market before the pattern (bar ref) satisfy `need`?"""
    if ref < 20 or not np.isfinite([s50[ref], s200[ref]]).all():
        return False
    if need == "down":
        return c[ref] < s50[ref] and h[ref - 20:ref + 1].max() / c[ref] - 1 >= MOVE_BEFORE
    if need == "up":
        return c[ref] > s50[ref] and c[ref] / l[ref - 20:ref + 1].min() - 1 >= MOVE_BEFORE
    if need == "uptrend":
        return c[ref] > s50[ref] > s200[ref]
    return c[ref] < s50[ref] < s200[ref]


def _level(bias, s, i, h, l, atr, s50, s200):
    """The level a reversal formed at, or None.  Bullish: where its low is; bearish: where its high is."""
    if bias == "bull":
        ext = l[s:i + 1].min()
        found = [("200-day average", s200[i]), ("50-day average", s50[i])]
        if s - SWING_LOOK >= 0:
            found.append(("prior 60-day low", l[s - SWING_LOOK:s].min()))
    else:
        ext = h[s:i + 1].max()
        found = [("200-day average", s200[i]), ("50-day average", s50[i])]
        if s - SWING_LOOK >= 0:
            found.append(("prior 60-day high", h[s - SWING_LOOK:s].max()))
    best = min(((abs(ext - lv), nm) for nm, lv in found if np.isfinite(lv)), default=None)
    return best[1] if best and best[0] <= LEVEL_ATR * atr else None


def score(m):
    """0-100: pattern strength 18, level 20, move before 10, volume 15, confirmation 15, risk 15, long-term trend 7."""
    p = BASE.get(m["pattern"], 10)
    p += {"200-day average": 20, "50-day average": 16, "prior 60-day low": 13, "prior 60-day high": 13, "20-day average": 14, "trend": 12, "20-day high": 14}.get(m["level"], 8)
    p += 10 if m["move"] >= 15 else 7 if m["move"] >= 10 else 4
    p += 15 if m["vol_x"] >= 2 else 12 if m["vol_x"] >= 1.5 else 8 if m["vol_x"] >= 1.2 else 3
    p += 15 if m["status"] == "Confirmed" else 6
    if m["bias"] == "bull":
        p += 15 if m["risk"] <= 3 else 12 if m["risk"] <= 5 else 8 if m["risk"] <= 8 else 4
    else:
        p += 8
    p += 7 if m["above200"] == (m["bias"] == "bull") else 0
    return min(100, int(p))


def flags(m):
    out = []
    if m["status"] == "Fresh":
        out.append("not confirmed yet")
    if m["vol_x"] < 1.2:
        out.append("light volume")
    if m["bias"] == "bull" and m["risk"] > 8:
        out.append("wide stop")
    if m["bias"] == "bull" and not m["above200"]:
        out.append("below the 200-day average")
    if m["ext50"] > 15 and m["bias"] == "bull":
        out.append("extended above the 50-day")
    return out


# ------------------------------------------------------------------------------------------------ one stock
def analyze_df(df):
    """The best live signal for one stock, or None.  Returns a dict (see keys below)."""
    if df is None or len(df) < MIN_ROWS:
        return None
    cs = df["close"]
    o, h, l, c, v = (df[k].to_numpy(float) for k in ("open", "high", "low", "close", "volume"))
    n = len(c)
    atr_s = ix.atr(df).to_numpy(float)
    atr = atr_s[-1]
    if not np.isfinite(atr) or atr <= 0:
        return None
    e20, s50, s200 = (ix.ema(cs, 20).to_numpy(float), ix.sma(cs, 50).to_numpy(float), ix.sma(cs, 200).to_numpy(float))
    avg20 = ix.sma(df["volume"], 20).to_numpy(float)
    rsi = ix.rsi(cs).to_numpy(float)
    if not np.isfinite([s50[-1], s200[-1], rsi[-1]]).all():
        return None
    cands = []

    def add(name, bias, kind, i, s, level, stop, move, need=None):
        age = n - 1 - i
        hi, lo = h[s:i + 1].max(), l[s:i + 1].min()
        later = c[i + 1:]
        if bias == "bull":
            if (later < lo).any():
                return
            status = "Confirmed" if (later > hi).any() else "Fresh"
            risk = (c[-1] - stop) / c[-1] * 100
            if not (0 < risk <= MAX_RISK):
                return
        else:
            if (later > hi).any():
                return
            status = "Confirmed" if (later < lo).any() else "Fresh"
            risk = (stop - c[-1]) / c[-1] * 100
        vol_x = v[i] / avg20[i - 1] if i > 0 and np.isfinite(avg20[i - 1]) and avg20[i - 1] > 0 else 1.0
        m = {"pattern": name, "kind": kind, "bias": bias, "level": level, "age": age, "date": str(df.index[i])[:10], "status": status,
             "price": float(c[-1]), "stop": _r(stop), "risk": _r(risk, 1), "move": _r(move, 1), "vol_x": _r(vol_x),
             "t1": _r(c[-1] + (c[-1] - stop)) if bias == "bull" else None, "t2": _r(c[-1] + 2 * (c[-1] - stop)) if bias == "bull" else None,
             "rsi": _r(rsi[-1], 1), "sma50": _r(s50[-1]), "sma200": _r(s200[-1]), "ext50": _r((c[-1] / s50[-1] - 1) * 100, 1),
             "above200": bool(c[-1] > s200[-1]), "atr": _r(atr), "adv_cr": round(float((c * v)[-20:].mean()) / 1e7, 2), "about": ABOUT[name]}
        m["score"] = score(m)
        cands.append(m)

    for age in range(LIVE):
        i = n - 1 - age
        a = atr_s[i]
        if not np.isfinite(a) or a <= 0:
            continue
        for name, bias, k, need in shapes_at(o, h, l, c, i, a):
            s = i - k + 1
            ref = s - 1
            if ref < 0 or not _prior(need, ref, c, h, l, s50, s200):
                continue
            if need in ("down", "up"):
                level = _level(bias, s, i, h, l, a, s50, s200)
                if level is None:
                    continue
                move = ((h[ref - 20:ref + 1].max() / c[ref] - 1) if need == "down" else (c[ref] / l[ref - 20:ref + 1].min() - 1)) * 100
            else:
                level, move = "trend", abs(c[ref] / c[max(0, ref - 20)] - 1) * 100
            stop = l[s:i + 1].min() - STOP_ATR * a if bias == "bull" else h[s:i + 1].max() + STOP_ATR * a
            add(name, bias, "Candlestick", i, s, level, stop, move)
        # breakout: close above the previous 20 sessions' highest high, on volume, in an uptrend
        if i >= BRK_LOOK + 1 and np.isfinite(avg20[i - 1]) and avg20[i - 1] > 0:
            prev_hi = h[i - BRK_LOOK:i].max()
            if c[i] > prev_hi >= c[i - 1] and v[i] >= BRK_VOL * avg20[i - 1] and c[i] > s50[i] > s200[i] and s50[i] > s50[i - 20]:
                add("Breakout", "bull", "Breakout", i, i, "20-day high", prev_hi - 1.0 * a, (c[i] / c[i - 20] - 1) * 100)
        # pullback: rising 50-day, a dip to the 20- or 50-day average that held, RSI cooled
        if i >= 25 and c[i] > s50[i] > s200[i] and s50[i] > s50[i - 20] and np.isfinite(e20[i]):
            for nm, lv in (("20-day average", e20[i]), ("50-day average", s50[i])):
                tol = 0.5 * a
                if l[i] <= lv + tol and c[i] >= lv and c[i] > o[i] and rsi[i] <= 55 and np.nanmax(rsi[i - 15:i]) >= 60:
                    add("Pullback", "bull", "Pullback", i, i, nm, min(l[i - 2:i + 1].min(), lv) - STOP_ATR * a, (h[i - 15:i + 1].max() / c[i] - 1) * 100)
                    break
    if not cands:
        return None
    cands.sort(key=lambda m: (-m["score"], m["age"]))
    best = dict(cands[0])
    best["others"] = [{"pattern": m["pattern"], "bias": m["bias"]} for m in cands[1:4] if m["pattern"] != best["pattern"]]
    return best


# ------------------------------------------------------------------------------------------------ lists
def row_for(rec, meta, tier, fund_pct=None, catalyst=None):
    s = rec["score"]
    conv = s if fund_pct is None else round(0.7 * s + 0.3 * fund_pct)
    return {**rec, "symbol": meta["symbol"], "name": meta.get("name") or meta["symbol"], "sector": meta.get("sector", ""), "mcap": meta.get("mcap"),
            "tier": tier, "tech": s, "score10": round(s / 10, 1), "fund": fund_pct, "catalyst": catalyst, "conviction": conv, "flags": flags(rec),
            "invalidation": rec["stop"], "risk_pct": rec["risk"]}


def build_tiers(records, universe, bias, fund_lookup=None, enrich=None, top=TOP_N, shortlist=15, row=None):
    row = row or row_for                                          # other short-term lists (smc.py) reuse the ranking with their own row builder
    ranked = sorted((u for u in universe if u.get("mcap")), key=lambda u: -u["mcap"])
    tiers = {t: [] for t in gcx.TIERS}
    fl = fund_lookup or {}
    for rank, u in enumerate(ranked, 1):
        rec, t = records.get(u["symbol"]), gcx.tier_of(rank)
        if rec and rec["bias"] == bias and rec["adv_cr"] >= gcx.FLOOR_CR[t]:
            f = fl.get(u["symbol"]) or {}
            tiers[t].append(row(rec, u, t, f.get("pct"), f.get("catalyst")))
    key = lambda r: (-r["conviction"], r["symbol"])
    for t in gcx.TIERS:
        tiers[t].sort(key=key)
        if enrich and bias == "bull":
            head, rest = tiers[t][:shortlist], tiers[t][shortlist:]
            for r in head:
                if r["fund"] is None:
                    f = enrich(r["symbol"])
                    if f:
                        r.update(row(r, {"symbol": r["symbol"], "name": r["name"], "sector": r["sector"], "mcap": r["mcap"]}, t, f.get("pct"), f.get("catalyst")))
            head.sort(key=key)
            tiers[t] = head + rest
        tiers[t] = tiers[t][:top]
    return tiers


def publish(cache, enrich=None, now=None):
    import time as _t
    from . import sectorindex
    idx = sectorindex.load_index(cache)
    if not idx:
        return None
    uni = [r for recs in idx["sectors"].values() for r in recs]
    recs, scanned = {}, 0
    for u in uni:
        r = cache.get(f"gcrec:{u['symbol']}")
        if r:
            scanned += 1
            if r.get("v", 0) >= 2 and r.get("cp"):
                recs[u["symbol"]] = r["cp"]
    fl = {k: v for k, v in ((u["symbol"], cache.get(f"gcfund:{u['symbol']}")) for u in uni) if v}
    out = {"built": now or _t.time(), "scanned": scanned,
           "tiers": build_tiers(recs, uni, "bull", fl, enrich), "warn": build_tiers(recs, uni, "bear", fl)}
    cache.set("tr:index", out, 5 * 86400)
    return out
