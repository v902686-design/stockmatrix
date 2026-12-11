"""Early reversal screen: price has just closed back above the 50-day average while the long-term structure is still recovering
(50-day below 200-day), with room left before the 200-day and volume behind the move.

analyze_df(df)       metrics for one stock, or None when it does not qualify
score / flags / row_for / breakdown
build_tiers(...)     best 10 per market-cap tier (same tiers and liquidity floors as the other Market lists)
publish(cache)       writes er:index

Rules (all must hold):
  1. 50-day average below the 200-day average.
  2. The last close is above the 50-day and the stock was at or below it within the 3 sessions before the crossover (crossed up in the last 0-3 sessions).
  3. Price is still below the 200-day, with 5% to 15% room to it.
  4. The crossover candle closed in the upper half of its range on at least 1.5x the prior 20-day average volume.
  5. RSI(14) between 48 and 68 and higher than three sessions ago.
  6. The 50-day is flat or curling up; a 50-day still falling by more than 2% in five sessions is a freefall and is excluded.
  7. The traded-value floor of the other lists.  Companies whose fundamental score is known and below 35% are dropped (balance sheet or earnings in
     acute weakness); a catalyst line is shown when the growth or quality checks pass.

Technical research for education, not personal advice.
"""
import numpy as np

from . import goldencross as gcx
from . import indicators as ix

CROSS_MAX = 3            # sessions since the 50-day crossover that still count
HEAD_MIN, HEAD_MAX = 5.0, 15.0     # % room to the 200-day
VOL_OK, VOL_STRONG = 1.5, 2.5
RSI_LO, RSI_HI = 48.0, 68.0
FALL_5D = -2.0           # % change of the 50-day over 5 sessions below which it is a freefall
FUND_FLOOR = 35.0        # drop a company whose known fundamental score is below this
TOP_N = 10
STOP_ATR = 0.5


def _r(x, d=2):
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else round(float(x), d)


def analyze_df(df):
    if df is None or len(df) < gcx.MIN_ROWS:
        return None
    cs = df["close"]
    c, h, lo, v = (df[k].to_numpy(float) for k in ("close", "high", "low", "volume"))
    n = len(c)
    s50, s200 = ix.sma(cs, 50), ix.sma(cs, 200)
    a50, a200 = s50.to_numpy(float), s200.to_numpy(float)
    if not (np.isfinite(a50[-1]) and np.isfinite(a200[-1])) or a50[-1] >= a200[-1]:
        return None
    if c[-1] <= a50[-1] or c[-1] >= a200[-1]:
        return None
    head = (a200[-1] / c[-1] - 1) * 100
    if not HEAD_MIN <= head <= HEAD_MAX:
        return None
    below = np.where(np.isfinite(a50), c <= a50, False)
    idx = np.flatnonzero(below)
    if len(idx) == 0:
        return None
    cross = int(idx[-1]) + 1
    since = n - 1 - cross
    if since > CROSS_MAX or cross < 21:
        return None
    ref = v[cross - 20:cross].mean()
    vx = float(v[cross] / ref) if ref else None
    rng = h[cross] - lo[cross]
    pos = float((c[cross] - lo[cross]) / rng) if rng > 0 else 0.5
    if vx is None or vx < VOL_OK or pos < 0.5:
        return None
    rs = ix.rsi(cs).to_numpy(float)
    if not (np.isfinite(rs[-1]) and np.isfinite(rs[-4])) or not RSI_LO <= rs[-1] <= RSI_HI or rs[-1] <= rs[-4]:
        return None
    sl5 = (a50[-1] / a50[-6] - 1) * 100 if np.isfinite(a50[-6]) else None
    sl5p = (a50[-6] / a50[-11] - 1) * 100 if np.isfinite(a50[-11]) else None
    if sl5 is None or sl5p is None or sl5 < FALL_5D:
        return None
    if sl5 >= 0.3:
        state = "Rising"
    elif sl5 >= -0.3:
        state = "Flat"
    elif sl5 > sl5p:
        state = "Curling up"
    else:
        return None                       # still falling at the same or a faster pace
    a200_15 = a200[-16] if n > 16 and np.isfinite(a200[-16]) else None
    swing = float(lo[-10:].min())
    prior_low = float(lo[-60:-20].min()) if n >= 60 else None
    gap = (a50[-1] / a200[-1] - 1) * 100
    gap10 = (a50[-11] / a200[-11] - 1) * 100 if np.isfinite(a200[-11]) and np.isfinite(a50[-11]) else None
    return {"price": float(c[-1]), "sma50": _r(a50[-1]), "sma200": _r(a200[-1]), "since": since, "cross_date": str(df.index[cross])[:10],
            "headroom": _r(head, 1), "vol_x": _r(vx), "close_pos": _r(pos), "rsi": _r(float(rs[-1]), 1), "rsi_prev": _r(float(rs[-4]), 1),
            "slope50": _r(sl5), "state50": state, "gap50": _r(gap), "gap_closing": bool(gap10 is not None and gap > gap10),
            "slope200": None if a200_15 is None else _r((a200[-1] / a200_15 - 1) * 100), "swing_low": _r(swing),
            "higher_low": bool(prior_low is not None and swing > prior_low), "adx": _r(float(ix.adx(df).iloc[-1]), 1),
            "atr": _r(float(ix.atr(df).iloc[-1])), "adv_cr": round(float((c * v)[-20:].mean()) / 1e7, 2)}


def score(m):
    p = 0
    p += 12 if m["since"] <= 1 else 8
    vx = m["vol_x"] or 0
    p += 20 if vx >= VOL_STRONG else 15
    p += 10 if m["close_pos"] >= 0.75 else 6
    r = m["rsi"]
    p += 12 if 52 <= r <= 62 else 8
    p += {"Rising": 12, "Flat": 8, "Curling up": 5}[m["state50"]]
    p += 12 if m["headroom"] >= 8 else 8
    p += 8 if m["higher_low"] else 0
    s2 = m["slope200"]
    p += 0 if s2 is None else 6 if s2 >= -0.5 else 2
    return min(100, round(p / 92 * 100))


def flags(m):
    out = []
    if not m["higher_low"]:
        out.append("no higher low yet")
    if m["slope200"] is not None and m["slope200"] < -2:
        out.append("200-day falling fast")
    if m["state50"] == "Curling up":
        out.append("50-day still falling, only slower")
    if m["vol_x"] < 2:
        out.append("volume only just above the bar")
    return out


def row_for(rec, meta, tier, fund_pct=None, catalyst=None):
    s = score(rec)
    conv = s if fund_pct is None else round(0.7 * s + 0.3 * fund_pct)
    atr = rec["atr"] or 0
    stop = max(rec["swing_low"], rec["sma50"] - STOP_ATR * atr)        # the tighter (higher) of the recent swing low and the 50-day less half an ATR
    stop = min(stop, rec["price"] * 0.995)
    risk = rec["price"] - stop
    reward = rec["sma200"] - rec["price"]
    flg = flags(rec)
    if fund_pct is not None and fund_pct < 50:
        flg = ["fundamentals below par"] + flg
    return {**rec, "symbol": meta["symbol"], "name": meta.get("name") or meta["symbol"], "sector": meta.get("sector", ""), "mcap": meta.get("mcap"),
            "tier": tier, "tech": s, "score10": max(1.0, round(conv / 10, 1)), "fund": fund_pct, "catalyst": catalyst, "conviction": conv, "flags": flg,
            "stop": round(stop, 2), "risk_pct": round(risk / rec["price"] * 100, 1), "rr": round(reward / risk, 1) if risk > 0 else None}


def breakdown(r):
    """Plain-language set-up text for one row: base, entry/invalidation, and what the 200-day is likely to do."""
    when = "today" if r["since"] == 0 else f"{r['since']} session{'s' if r['since'] != 1 else ''} ago"
    low = ("A higher low is in place (the last 10 sessions bottomed above the lows of the previous 40), which is the sign of a base forming."
           if r["higher_low"] else "No higher low yet: the recent low is not above the lows of the previous 40 sessions, so this is an earlier, less proven base.")
    base = (f"The 50-day (Rs {r['sma50']:,.2f}) sits {abs(r['gap50']):.1f}% below the 200-day (Rs {r['sma200']:,.2f}) and is {r['state50'].lower()}. {low}")
    entry = (f"Closed above the 50-day {when} on {r['vol_x']:.1f}x average volume, in the upper {100 - r['close_pos'] * 100:.0f}% of the day's range, with RSI {r['rsi']:.0f} "
             f"(three sessions ago {r['rsi_prev']:.0f}). Entry zone: holding above Rs {r['sma50']:,.2f}.")
    risk = (f"Invalidation: a close below Rs {r['stop']:,.2f} ({r['risk_pct']:.1f}% under price), the tighter of the 10-session swing low (Rs {r['swing_low']:,.2f}) and the 50-day less half an ATR. "
            f"First resistance is the 200-day at Rs {r['sma200']:,.2f}, {r['headroom']:.1f}% above price, which is "
            + (f"about {r['rr']:.1f}x the distance to the stop." if r["rr"] else "not measurable against the stop."))
    s2 = r["slope200"]
    if s2 is None:
        wall = "The 200-day slope could not be measured."
    elif s2 < -1:
        wall = (f"The 200-day is still falling ({s2:+.1f}% over 15 sessions), so it is likely to act as resistance: expect a pause or rejection there before any golden crossover.")
    elif s2 <= 0.3:
        wall = (f"The 200-day is nearly flat ({s2:+.1f}%), so it is a firm but beatable ceiling; the gap to the 50-day is "
                f"{'closing' if r['gap_closing'] else 'not closing yet'}, which is what a future golden crossover needs.")
    else:
        wall = f"The 200-day is rising ({s2:+.1f}%), so it may give way more easily; a golden crossover is plausible if the 50-day keeps climbing."
    return {"base": base, "entry": entry, "risk": risk, "wall": wall}


def build_tiers(records, universe, fund_lookup=None, enrich=None, top=TOP_N, shortlist=15):
    ranked = sorted((u for u in universe if u.get("mcap")), key=lambda u: -u["mcap"])
    tiers = {t: [] for t in gcx.TIERS}
    fl = fund_lookup or {}
    for rank, u in enumerate(ranked, 1):
        rec, t = records.get(u["symbol"]), gcx.tier_of(rank)
        if rec and rec["adv_cr"] >= gcx.FLOOR_CR[t]:
            f = fl.get(u["symbol"]) or {}
            tiers[t].append(row_for(rec, u, t, f.get("pct"), f.get("catalyst")))
    key = lambda r: (-r["conviction"], r["since"])
    for t in gcx.TIERS:
        tiers[t].sort(key=key)
        if enrich:
            head, rest = tiers[t][:shortlist], tiers[t][shortlist:]
            for r in head:
                if r["fund"] is None:
                    f = enrich(r["symbol"])
                    if f:
                        r.update(row_for(r, r, t, f.get("pct"), f.get("catalyst")))
            head.sort(key=key)
            tiers[t] = head + rest
        tiers[t] = [r for r in tiers[t] if r["fund"] is None or r["fund"] >= FUND_FLOOR][:top]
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
            if r.get("v", 0) >= 2 and r.get("er"):
                recs[u["symbol"]] = r["er"]
    fl = {u["symbol"]: cache.get(f"gcfund:{u['symbol']}") for u in uni}
    out = {"built": now or _t.time(), "scanned": scanned, "tiers": build_tiers(recs, uni, {k: v for k, v in fl.items() if v}, enrich)}
    cache.set("er:index", out, 5 * 86400)
    return out
