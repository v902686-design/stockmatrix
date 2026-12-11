"""Smart-money setups on daily candles: liquidity sweep, break of structure, order block and price gap (fair value gap), ranked by how many agree.

Definitions used here (all rule-based reads of the chart, not predictions; swings are 3-bar pivots at least 1 ATR apart):
  break of structure   the first close beyond the last confirmed swing high (bullish) or swing low (bearish), within the last 10 sessions
  liquidity sweep      a wick through the last confirmed swing low (high) by 0.1 ATR or more that closes back inside, in the 15 sessions up to the break
  order block          the last down candle (up candle for bearish) before the push that made the break, if that push cleared its high by 1 ATR;
                       its high-to-low range is the zone.  It is dropped once a close is beyond the far side of the zone.
  price gap            three candles where the first one's high is below the third one's low (bullish; reversed for bearish) by 0.5 ATR or more.
                       The empty space is the zone, and it is dropped once price has traded through all of it.
A setup needs the break plus at least one zone (order block or gap) and the price either inside the zone ("In zone") or at most 4 ATR above it
("Awaiting retest").  The stop is beyond the zone (and the sweep's wick) less half an ATR and must be within 10% of the price.  The bearish
side is the same logic on mirrored prices, shown as warnings.

analyze_df(df)       the best bullish or bearish setup for one stock, or None
build_tiers(...)     best 10 per market-cap tier
publish(cache)       writes sm:index  {tiers: bullish, warn: bearish}

Technical research for education, not personal advice.
"""
import numpy as np

from . import candles as cd
from . import indicators as ix
from . import structure as st

MIN_ROWS = 230
PIVOT, SWING_ATR = 3, 1.0
BOS_WINDOW, SWEEP_WINDOW, OB_LOOK = 10, 15, 12
SWEEP_ATR, IMPULSE_ATR, GAP_ATR = 0.1, 1.0, 0.5
ZONE_PAD, MAX_AWAIT = 0.25, 4.0
STOP_ATR, MAX_RISK = 0.5, 10.0
TOP_N = 10
PRICE_KEYS = ("price", "stop", "t1", "t2", "target_swing", "bos_level", "sweep_level", "sweep_ref", "zone_lo", "zone_hi")


def _r(x, d=2):
    return None if x is None else round(float(x), d)


def _bull(df, k=None):
    """The best bullish setup on this frame, in its own coordinates (k is the mirror constant when the frame is mirrored; only used to size risk)."""
    px = (lambda x: x) if k is None else (lambda x: k - x)
    o, h, l, c, v = (df[x].to_numpy(float) for x in ("open", "high", "low", "close", "volume"))
    n = len(c)
    atr = ix.atr(df).to_numpy(float)
    if not np.isfinite(atr[-1]) or atr[-1] <= 0:
        return None
    sw = st.swings(df, PIVOT, PIVOT, SWING_ATR)
    avg20 = ix.sma(df["volume"], 20).to_numpy(float)
    best = None
    for b in range(n - 1, n - 2 - BOS_WINDOW, -1):                                   # ---- break of structure: the most recent one wins
        hs = [s for s in sw if s[1] == "H" and s[0] <= b - PIVOT and not (c[s[0] + 1:b] > s[2]).any()]
        hs = [s for s in hs if c[b] > s[2]]
        if not hs:
            continue
        H = hs[-1]
        a = atr[b]
        if not np.isfinite(a) or a <= 0:
            continue
        sweep = None                                                                  # ---- liquidity sweep before the break
        for j in range(b, max(b - SWEEP_WINDOW, 0) - 1, -1):
            lows = [s for s in sw if s[1] == "L" and s[0] <= j - PIVOT]
            if lows and l[j] < lows[-1][2] - SWEEP_ATR * a and c[j] > lows[-1][2]:
                sweep = (j, float(l[j]), float(lows[-1][2]))
                break
        ob = None                                                                     # ---- order block: last down candle before the push
        lo_k = max(0, b - OB_LOOK, (sweep[0] + 1) if sweep else 0)      # the sweep candle itself is the sweep, not the block
        for kk in range(b - 1, lo_k - 1, -1):
            if c[kk] < o[kk] and c[kk + 1:b + 1].max() - h[kk] >= IMPULSE_ATR * a and not (c[b + 1:] < l[kk]).any():
                ob = (kk, float(l[kk]), float(h[kk]))
                break
        gap = None                                                                    # ---- price gap (fair value gap)
        for i in range(min(b + 1, n - 2), max(lo_k, 1) - 1, -1):
            if h[i - 1] < l[i + 1] and l[i + 1] - h[i - 1] >= GAP_ATR * atr[i] and not (l[i + 2:] <= h[i - 1]).any():
                gap = (i, float(h[i - 1]), float(l[i + 1]))
                break
        zone = ob or gap
        if zone is None:
            continue
        zlo, zhi = zone[1], zone[2]
        p = float(c[-1])
        if p < zlo - ZONE_PAD * atr[-1]:
            continue                                                                  # price has fallen through the zone: the idea is dead
        stage = "In zone" if p <= zhi + ZONE_PAD * atr[-1] else "Awaiting retest" if p - zhi <= MAX_AWAIT * atr[-1] else None
        if stage is None:
            continue
        stop = min(zlo, sweep[1] if sweep else zlo) - STOP_ATR * atr[-1]
        risk = abs(px(stop) - px(p)) / px(p) * 100
        if not (stop < p and 0 < risk <= MAX_RISK):
            continue
        above = [s[2] for s in sw if s[1] == "H" and s[2] > p]
        vol_x = float(v[b] / avg20[b - 1]) if b > 0 and np.isfinite(avg20[b - 1]) and avg20[b - 1] > 0 else 1.0
        elems = ["Break of structure"] + (["Liquidity sweep"] if sweep else []) + (["Order block"] if ob else []) + (["Price gap"] if gap else [])
        rec = {"elements": elems, "stage": stage, "bos_level": float(H[2]), "bos_age": int(n - 1 - b), "sweep_level": sweep[1] if sweep else None,
               "sweep_ref": sweep[2] if sweep else None, "sweep_age": int(n - 1 - sweep[0]) if sweep else None, "ob": bool(ob), "gap": bool(gap),
               "zone_kind": "Order block" if ob else "Price gap", "zone_lo": zlo, "zone_hi": zhi, "price": p, "stop": float(stop), "risk": risk,
               "t1": p + (p - stop), "t2": p + 2 * (p - stop), "target_swing": float(min(above)) if above else None, "vol_x": vol_x, "date": str(df.index[b])[:10]}
        if best is None or len(elems) > len(best["elements"]):
            best = rec
        break                                                                         # the most recent break is the one that matters
    return best


def score(m):
    """0-100: break 20 (+5 if within 3 sessions), sweep 20, order block 15, gap 10, trend 10, volume on the break 12, stage 10, risk 10."""
    p = 20 + (5 if m["bos_age"] <= 3 else 0) + (20 if m["sweep_level"] is not None else 0) + (15 if m["ob"] else 0) + (10 if m["gap"] else 0)
    p += 10 if m["with_trend"] else 0
    p += 12 if m["vol_x"] >= 1.8 else 8 if m["vol_x"] >= 1.3 else 3
    p += 10 if m["stage"] == "In zone" else 5
    p += 10 if m["risk"] <= 3 else 7 if m["risk"] <= 6 else 4
    return min(100, int(p))


def flags(m):
    out = []
    if m["stage"] == "Awaiting retest":
        out.append("price has not come back to the zone yet")
    if m["vol_x"] < 1.3:
        out.append("break on light volume")
    if m["bias"] == "bull" and not m["with_trend"]:
        out.append("below the 200-day average")
    if m["bias"] == "bear" and not m["with_trend"]:
        out.append("above the 200-day average")
    if len(m["elements"]) < 3:
        out.append("only two signals agree")
    return out


def analyze_df(df):
    """The setup with the most signals in agreement, or None.  Bullish and bearish are both looked for; the stronger one is returned."""
    if df is None or len(df) < MIN_ROWS:
        return None
    cs = df["close"]
    s200, rsi = ix.sma(cs, 200).to_numpy(float), ix.rsi(cs).to_numpy(float)
    if not np.isfinite([s200[-1], rsi[-1]]).all():
        return None
    k = float(df["high"].max()) * 2
    mir = df.assign(open=k - df["open"], high=k - df["low"], low=k - df["high"], close=k - df["close"])
    out = []
    for bias, frame, kk in (("bull", df, None), ("bear", mir, k)):
        rec = _bull(frame, kk)
        if not rec:
            continue
        if kk is not None:                                                            # back to real prices
            rec = {**rec, **{x: (None if rec[x] is None else k - rec[x]) for x in PRICE_KEYS}}
            rec["zone_lo"], rec["zone_hi"] = rec["zone_hi"], rec["zone_lo"]
        p = float(df["close"].iloc[-1])
        rec.update({"bias": bias, "with_trend": bool(p > s200[-1]) if bias == "bull" else bool(p < s200[-1]), "rsi": round(float(rsi[-1]), 1),
                    "atr": round(float(ix.atr(df).iloc[-1]), 2), "adv_cr": round(float((df["close"] * df["volume"]).iloc[-20:].mean()) / 1e7, 2)})
        rec = {x: (round(y, 2) if isinstance(y, float) else y) for x, y in rec.items()}
        rec["score"] = score(rec)
        rec["above200"] = bool(p > s200[-1])
        out.append(rec)
    if not out:
        return None
    out.sort(key=lambda m: (-m["score"], m["bos_age"]))
    return out[0]


def row_for(rec, meta, tier, fund_pct=None, catalyst=None):
    s = rec["score"]
    conv = s if fund_pct is None else round(0.7 * s + 0.3 * fund_pct)
    return {**rec, "symbol": meta["symbol"], "name": meta.get("name") or meta["symbol"], "sector": meta.get("sector", ""), "mcap": meta.get("mcap"),
            "tier": tier, "tech": s, "score10": round(s / 10, 1), "fund": fund_pct, "catalyst": catalyst, "conviction": conv, "flags": flags(rec),
            "invalidation": rec["stop"], "risk_pct": rec["risk"]}


def build_tiers(records, universe, bias, fund_lookup=None, enrich=None, top=TOP_N, shortlist=15):
    return cd.build_tiers(records, universe, bias, fund_lookup, enrich, top, shortlist, row=row_for)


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
            if r.get("v", 0) >= 2 and r.get("sm"):
                recs[u["symbol"]] = r["sm"]
    fl = {k: v for k, v in ((u["symbol"], cache.get(f"gcfund:{u['symbol']}")) for u in uni) if v}
    out = {"built": now or _t.time(), "scanned": scanned, "tiers": build_tiers(recs, uni, "bull", fl, enrich), "warn": build_tiers(recs, uni, "bear", fl)}
    cache.set("sm:index", out, 5 * 86400)
    return out
