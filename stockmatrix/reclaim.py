"""200-day reclaim screen: price closes back above the 200-day average (after trading below it), with the 200-day flattening or rising,
volume behind the move and the 50-day average turning up.  The golden crossover (50-day above 200-day) may or may not have happened yet;
the screen shows where it stands.

analyze_df(df)       metrics for one stock, or None when it does not qualify
build_tiers(...)     best 10 per market-cap tier (same tiers and liquidity floors as the other Market lists)
publish(cache)       writes rc:index

Technical research for education, not personal advice.
"""
import numpy as np

from . import goldencross as gcx
from . import indicators as ix

POST_MAX = 30            # sessions since the reclaim that still count
MIN_BELOW = 10           # sessions spent below the 200-day in the 30 before the reclaim (otherwise it was only a dip)
FRESH = 5
SLOPE_N = 15
MIN_SLOPE = -1.0         # % change of the 200-day over SLOPE_N sessions; steeper falls are excluded
MAX_EXT = 15.0           # % above the 200-day; further than this is chasing
VOL_OK, VOL_STRONG = 1.5, 2.0
TOP_N = 10


def _r(x, d=2):
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else round(float(x), d)


def analyze_df(df):
    if df is None or len(df) < gcx.MIN_ROWS:
        return None
    cs = df["close"]
    c, lo, v = (df[k].to_numpy(float) for k in ("close", "low", "volume"))
    n = len(c)
    s50, s200 = ix.sma(cs, 50), ix.sma(cs, 200)
    a200, a50 = s200.to_numpy(float), s50.to_numpy(float)
    if not np.isfinite(a200[-1]) or c[-1] <= a200[-1]:
        return None
    below = np.where(np.isfinite(a200), c <= a200, False)
    idx = np.flatnonzero(below)
    if len(idx) == 0:
        return None
    cross = int(idx[-1]) + 1
    since = n - 1 - cross
    if since > POST_MAX or int(below[max(0, cross - 30):cross].sum()) < MIN_BELOW:
        return None
    slope = (a200[-1] / a200[-1 - SLOPE_N] - 1) * 100 if np.isfinite(a200[-1 - SLOPE_N]) else None
    ext = (c[-1] / a200[-1] - 1) * 100
    if slope is None or slope < MIN_SLOPE or ext > MAX_EXT:
        return None
    ref = v[max(0, cross - 20):cross].mean()
    vx = float(v[cross:min(cross + 3, n)].max() / ref) if ref else None
    retest = since >= FRESH and float(lo[-5:].min()) <= a200[-1] * 1.03
    rising50 = bool(np.isfinite(a50[-1]) and np.isfinite(a50[-6]) and a50[-1] > a50[-6])
    gap = (a50[-1] / a200[-1] - 1) * 100
    return {"price": float(c[-1]), "sma50": _r(a50[-1]), "sma200": _r(a200[-1]), "since": since,
            "stage": "Fresh reclaim" if since <= FRESH else "Retest" if retest else "Holding",
            "slope200": _r(slope), "vol_x": _r(vx), "above50": bool(c[-1] > a50[-1]), "rising50": rising50,
            "golden": bool(gap > 0), "gap50": _r(gap), "rsi": _r(float(ix.rsi(cs).iloc[-1]), 1), "adx": _r(float(ix.adx(df).iloc[-1]), 1),
            "atr": _r(float(ix.atr(df).iloc[-1])), "ext": _r(ext, 1), "adv_cr": round(float((c * v)[-20:].mean()) / 1e7, 2),
            "cross_date": str(df.index[cross])[:10]}


def score(m):
    p = 15
    vx = m["vol_x"] or 0
    p += 15 if vx >= VOL_STRONG else 11 if vx >= VOL_OK else 6 if vx >= 1.2 else 0
    s = m["slope200"]
    p += 15 if s >= 1 else 10 if s >= 0 else 4
    p += 15 if (m["above50"] and m["rising50"]) else 8 if m["above50"] else 0
    r = m["rsi"]
    p += 0 if r is None else 10 if 55 <= r <= 70 else 6 if (50 <= r < 55 or 70 < r <= 75) else 0
    a = m["adx"] or 0
    p += 8 if a >= 20 else 4 if a >= 15 else 0
    e = m["ext"]
    p += 10 if e <= 8 else 6 if e <= 12 else 3
    p += 7 if (m["since"] >= 3 or m["stage"] == "Retest") else 0
    return min(100, round(p / 95 * 100))


def flags(m):
    out = []
    if (m["vol_x"] or 0) < VOL_OK:
        out.append("needs volume confirmation")
    if m["slope200"] < -0.2:
        out.append("200-day still falling")
    if m["ext"] > 10:
        out.append("extended above the 200-day")
    if not m["above50"]:
        out.append("below the 50-day")
    return out


def row_for(rec, meta, tier, fund_pct=None, catalyst=None):
    s = score(rec)
    conv = s if fund_pct is None else round(0.7 * s + 0.3 * fund_pct)
    atr_stop = rec["price"] - gcx.ATR_MULT[tier] * rec["atr"] if rec["atr"] else None
    inv = max(rec["sma200"], atr_stop) if atr_stop else rec["sma200"]       # the tighter (higher) of the two lines
    return {**rec, "symbol": meta["symbol"], "name": meta.get("name") or meta["symbol"], "sector": meta.get("sector", ""), "mcap": meta.get("mcap"),
            "tier": tier, "tech": s, "fund": fund_pct, "catalyst": catalyst, "conviction": conv, "flags": flags(rec),
            "invalidation": round(inv, 2), "risk_pct": round((rec["price"] - inv) / rec["price"] * 100, 1), "atr_mult": gcx.ATR_MULT[tier]}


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
            if r.get("v", 0) >= 2 and r.get("rc"):
                recs[u["symbol"]] = r["rc"]
    fl = {u["symbol"]: cache.get(f"gcfund:{u['symbol']}") for u in uni}
    out = {"built": now or _t.time(), "scanned": scanned, "market_ok": cache.get("rc:market"),
           "tiers": build_tiers(recs, uni, {k: v for k, v in fl.items() if v}, enrich)}
    cache.set("rc:index", out, 5 * 86400)
    return out
