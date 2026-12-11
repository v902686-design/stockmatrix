"""Higher Top, Higher Bottom screen: stocks whose swing structure is stepping up, with trend, volume and momentum behind it.

A swing is a confirmed pivot (5 bars each side on the daily chart) that moved at least 1.5 x ATR from the previous opposite swing,
so small wiggles are ignored.  A stock qualifies when ALL of these hold:
  structure   H2 > H1, L2 > L1, and the pullback low since H2 (L3) has not broken L2
  weekly      the same stepping-up structure on weekly bars (3-bar pivots) and a close above the 30-week average
  trend       close > 20-day EMA > 50-day > 200-day, and the 50-day is higher than 20 sessions ago
  volume      average volume on the last up-leg is above the average on the pullback that followed it
  momentum    ADX(14) >= 20 and RSI(14) has stayed at or above 45 for the last 20 sessions
  risk        the invalidation line (L2 less half an ATR) is no more than 10% below the price
A close back above H2 on at least 1.5 x average volume within the last 10 sessions is shown as a confirmed breakout and ranks higher.

analyze_df(df)    metrics for one stock, or None when it does not qualify
build_tiers(...)  best 10 per market-cap tier (same tiers and liquidity floors as the other Market lists)
publish(cache)    writes hh:index

Technical research for education, not personal advice.
"""
import numpy as np

from . import goldencross as gcx
from . import indicators as ix

MIN_ROWS = 230
LEFT = RIGHT = 5            # daily pivot bars each side (a pivot is confirmed 5 sessions late)
W_LEFT = W_RIGHT = 3        # weekly pivot bars
SWING_ATR = 1.5             # minimum swing size, in ATRs
MAX_AGE = 100               # the latest swing high and low must be this recent (sessions)
ADX_MIN, RSI_FLOOR, RSI_WINDOW = 20, 45, 20
VOL_BRK, BRK_WINDOW = 1.5, 10
STOP_ATR = 0.5
MAX_RISK = 10.0
NEAR_H2 = 3.0
TOP_N = 10


def swings(df, left=LEFT, right=RIGHT, k=SWING_ATR):
    """Alternating confirmed swings [(index, 'H'|'L', price)], oldest first.
    Two highs in a row keep the higher; two lows in a row keep the lower; a swing smaller than k x ATR from the one before is dropped."""
    hi, lo = df["high"].to_numpy(float), df["low"].to_numpy(float)
    atr = ix.atr(df).to_numpy(float)
    ev = sorted([(i, "H", hi[i]) for i in ix.pivots(df["high"], left, right, "high")] + [(i, "L", lo[i]) for i in ix.pivots(df["low"], left, right, "low")])
    kept = []
    for i, kind, p in ev:
        if not kept:
            kept.append((i, kind, p))
            continue
        j, kk, q = kept[-1]
        if kk == kind:
            if (kind == "H" and p > q) or (kind == "L" and p < q):
                kept[-1] = (i, kind, p)
        elif np.isfinite(atr[i]) and abs(p - q) >= k * atr[i]:
            kept.append((i, kind, p))
    return kept


def _last_two(sw, kind):
    pts = [s for s in sw if s[1] == kind]
    return (pts[-2], pts[-1]) if len(pts) >= 2 else (None, None)


def weekly_ok(df):
    """Weekly bars show higher top and higher bottom, with the close above the 30-week average."""
    try:
        w = ix.resample(df, "W-FRI")
    except Exception:
        return False
    if len(w) < 40:
        return False
    sw = swings(w, W_LEFT, W_RIGHT, 1.0)
    h1, h2 = _last_two(sw, "H")
    l1, l2 = _last_two(sw, "L")
    if h1 is None or l1 is None:
        return False
    s30 = ix.sma(w["close"], 30).iloc[-1]
    return bool(h2[2] > h1[2] and l2[2] > l1[2] and np.isfinite(s30) and w["close"].iloc[-1] > s30)


def _r(x, d=2):
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else round(float(x), d)


def analyze_df(df):
    if df is None or len(df) < MIN_ROWS:
        return None
    cs = df["close"]
    c, h, lo, v = (df[k].to_numpy(float) for k in ("close", "high", "low", "volume"))
    n = len(c)
    sw = swings(df)
    H1, H2 = _last_two(sw, "H")
    L1, L2 = _last_two(sw, "L")
    if H1 is None or L1 is None or not (H2[2] > H1[2] and L2[2] > L1[2]):
        return None
    if n - 1 - H2[0] > MAX_AGE or n - 1 - L2[0] > MAX_AGE:
        return None
    l3 = float(lo[H2[0]:].min())                                   # the pullback low since the latest swing high
    if l3 < L2[2]:
        return None                                                # the last higher bottom has been broken
    e20, s50, s200 = ix.ema(cs, 20).to_numpy(float), ix.sma(cs, 50).to_numpy(float), ix.sma(cs, 200).to_numpy(float)
    if not (np.isfinite([e20[-1], s50[-1], s200[-1], s50[-21]]).all() and c[-1] > e20[-1] > s50[-1] > s200[-1] and s50[-1] > s50[-21]):
        return None
    adx = float(ix.adx(df).iloc[-1])
    rsi = ix.rsi(cs)
    rsi_min = float(rsi.iloc[-RSI_WINDOW:].min())
    if not (adx >= ADX_MIN and rsi_min >= RSI_FLOOR):
        return None
    atr = float(ix.atr(df).iloc[-1])
    stop = L2[2] - STOP_ATR * atr
    risk = (c[-1] - stop) / c[-1] * 100
    if not (0 < risk <= MAX_RISK):
        return None
    prior = [s for s in sw if s[1] == "L" and s[0] < H2[0]]
    if not prior:
        return None
    up = v[prior[-1][0]:H2[0] + 1].mean()
    dn_end = L2[0] + 1 if L2[0] > H2[0] else n
    dn = v[H2[0] + 1:dn_end].mean() if dn_end > H2[0] + 1 else v[H2[0] + 1:].mean()
    if not (dn > 0 and up > dn):
        return None
    if not weekly_ok(df):
        return None

    avg20 = ix.sma(df["volume"], 20).to_numpy(float)
    brk_since = brk_vol = None
    for j in range(n - 1, n - 1 - BRK_WINDOW, -1):
        if j > 0 and c[j] > H2[2] >= c[j - 1] and np.isfinite(avg20[j - 1]) and avg20[j - 1] > 0 and v[j] >= VOL_BRK * avg20[j - 1]:
            brk_since, brk_vol = n - 1 - j, float(v[j] / avg20[j - 1])
            break
    to_h2 = (H2[2] / c[-1] - 1) * 100                                # +ve: room left to H2; -ve: already above it
    stage = "Breakout" if brk_since is not None else "Above H2" if c[-1] > H2[2] else "Near H2" if to_h2 <= NEAR_H2 else "Pullback"
    idx = df.index
    return {"price": float(c[-1]), "h1": _r(H1[2]), "h2": _r(H2[2]), "l1": _r(L1[2]), "l2": _r(L2[2]), "l3": _r(l3),
            "h2_date": str(idx[H2[0]])[:10], "l2_date": str(idx[L2[0]])[:10],
            "step_h": _r((H2[2] / H1[2] - 1) * 100, 1), "step_l": _r((L2[2] / L1[2] - 1) * 100, 1),
            "stage": stage, "to_h2": _r(to_h2, 1), "since": int(n - 1 - H2[0]), "brk_since": brk_since, "vol_x": _r(brk_vol),
            "vol_ratio": _r(up / dn), "rsi": _r(float(rsi.iloc[-1]), 1), "rsi_min": _r(rsi_min, 1), "adx": _r(adx, 1),
            "sma50": _r(s50[-1]), "sma200": _r(s200[-1]), "slope50": _r((s50[-1] / s50[-21] - 1) * 100, 1), "ext50": _r((c[-1] / s50[-1] - 1) * 100, 1),
            "atr": _r(atr), "stop": _r(stop), "risk": _r(risk, 1), "adv_cr": round(float((c * v)[-20:].mean()) / 1e7, 2), "weekly": True}


def score(m):
    """0-100: volume asymmetry 20, breakout 15, trend 20, momentum 20, risk 15, size of the steps 10."""
    p = 20 if m["vol_ratio"] >= 1.5 else 15 if m["vol_ratio"] >= 1.25 else 10
    p += 15 if m["brk_since"] is not None else 8 if m["to_h2"] <= NEAR_H2 else 4
    p += 10 + (10 if m["slope50"] >= 3 else 6 if m["slope50"] >= 1 else 3)
    p += (10 if m["adx"] >= 30 else 8 if m["adx"] >= 25 else 5) + (10 if m["rsi_min"] >= 50 else 6)
    p += 15 if m["risk"] <= 5 else 10 if m["risk"] <= 8 else 6
    s = min(m["step_h"], m["step_l"])
    p += 10 if s >= 3 else 6 if s >= 1 else 3
    return min(100, p)


def flags(m):
    out = []
    if m["brk_since"] is None and m["stage"] != "Above H2":
        out.append("no breakout above H2 yet")
    if m["ext50"] > 20:
        out.append("extended above the 50-day")
    if m["l3"] - m["l2"] < m["atr"]:
        out.append("pullback close to the last higher bottom")
    if m["risk"] > 8:
        out.append("wide stop")
    return out


def row_for(rec, meta, tier, fund_pct=None, catalyst=None):
    s = score(rec)
    conv = s if fund_pct is None else round(0.7 * s + 0.3 * fund_pct)
    return {**rec, "symbol": meta["symbol"], "name": meta.get("name") or meta["symbol"], "sector": meta.get("sector", ""), "mcap": meta.get("mcap"),
            "tier": tier, "tech": s, "score10": round(s / 10, 1), "fund": fund_pct, "catalyst": catalyst, "conviction": conv, "flags": flags(rec),
            "invalidation": rec["stop"], "risk_pct": rec["risk"]}


def build_tiers(records, universe, fund_lookup=None, enrich=None, top=TOP_N, shortlist=15):
    ranked = sorted((u for u in universe if u.get("mcap")), key=lambda u: -u["mcap"])
    tiers = {t: [] for t in gcx.TIERS}
    fl = fund_lookup or {}
    for rank, u in enumerate(ranked, 1):
        rec, t = records.get(u["symbol"]), gcx.tier_of(rank)
        if rec and rec["adv_cr"] >= gcx.FLOOR_CR[t]:
            f = fl.get(u["symbol"]) or {}
            tiers[t].append(row_for(rec, u, t, f.get("pct"), f.get("catalyst")))
    key = lambda r: (-r["conviction"], r["symbol"])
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
            if r.get("v", 0) >= 2 and r.get("hh"):
                recs[u["symbol"]] = r["hh"]
    fl = {u["symbol"]: cache.get(f"gcfund:{u['symbol']}") for u in uni}
    out = {"built": now or _t.time(), "scanned": scanned, "tiers": build_tiers(recs, uni, {k: v for k, v in fl.items() if v}, enrich)}
    cache.set("hh:index", out, 5 * 86400)
    return out
