"""Golden crossover screen: 50-day average crossing above the 200-day, filtered for volume, liquidity and trend quality.

analyze_df(df)  -> metrics for one stock, or None when it does not qualify
publish(cache)  -> ranks stocks by market cap (SEBI style: top 100 large, next 150 mid, rest small) and keeps the best 10 per tier

Score (technical, 0-100):  cross and trend 35  |  volume and liquidity 20  |  momentum and extension 30  (scaled from 85).
Conviction = 70% technical + 30% fundamental score when a fundamental score is available.
A technical screen for research, not advice.
"""
import time

import pandas as pd

from . import indicators as ix

WINDOW = 20          # a cross within this many sessions is "fresh"
POST_MAX = 60        # up to this many sessions after the cross still counts as post-cross structure
SLOPE_N = 15         # sessions over which the 200-day average slope is measured
MIN_ROWS = 230
TOP_N = 10
LARGE_N, MID_N = 100, 250                     # market-cap rank cut-offs
FLOOR_CR = {"large": 10.0, "mid": 3.0, "small": 1.0}      # minimum 20-day average traded value, Rs crore a day
ATR_MULT = {"large": 2.0, "mid": 2.5, "small": 3.0}       # volatility buffer for the risk distance
TIERS = ("large", "mid", "small")
TIER_LABEL = {"large": "Large cap", "mid": "Mid cap", "small": "Small cap"}


def _f(x):
    return None if x is None or pd.isna(x) else float(x)


def analyze_df(df, window=WINDOW, post_max=POST_MAX, slope_n=SLOPE_N):
    """Metrics for a stock that has crossed up within `post_max` sessions and still holds the structure; else None."""
    if df is None or len(df) < MIN_ROWS:
        return None
    c, v = df["close"], df["volume"]
    s50, s200 = ix.sma(c, 50), ix.sma(c, 200)
    above = (s50 > s200) & s200.notna()
    if not bool(above.iloc[-1]):
        return None
    flips = above & ~above.shift(1, fill_value=False) & s200.shift(1).notna()
    idx = [i for i, f in enumerate(flips.tolist()) if f]
    if not idx:
        return None
    since = len(df) - 1 - idx[-1]
    if since > post_max:
        return None
    price = float(c.iloc[-1])
    if price <= float(s200.iloc[-1]) or price <= 0:
        return None
    slope = (float(s200.iloc[-1]) / float(s200.iloc[-1 - slope_n]) - 1) * 100 if _f(s200.iloc[-1 - slope_n]) else None
    if slope is None or slope < 0:
        return None
    vol20 = v.rolling(20).mean().shift(1)
    ratio = (v / vol20.replace(0, float("nan")))
    ci = idx[-1]
    burst = _f(ratio.iloc[ci:min(ci + 6, len(df))].max())            # volume on the cross day and the five sessions after
    a = _f(ix.atr(df).iloc[-1])
    return {"price": price, "sma50": float(s50.iloc[-1]), "sma200": float(s200.iloc[-1]), "since": since,
            "cross_date": str(df.index[ci])[:10], "slope200": round(slope, 2), "vol_x": None if burst is None else round(burst, 2),
            "vol_now_x": None if _f(ratio.iloc[-1]) is None else round(float(ratio.iloc[-1]), 2),
            "rsi": _f(ix.rsi(c).iloc[-1]), "adx": _f(ix.adx(df).iloc[-1]), "atr": a, "atr_pct": None if not a else round(a / price * 100, 2),
            "adv_cr": round(float((c * v).tail(20).mean()) / 1e7, 2), "above50": price > float(s50.iloc[-1]),
            "ext_atr": None if not a else round((price - float(s50.iloc[-1])) / a, 2)}


def score(m, tier, window=WINDOW):
    """Technical score 0-100 and the plain-language flags behind it."""
    pts, flags = 0, []
    pts += 15 if m["since"] <= window else 8
    pts += 10 if m["above50"] else 0
    pts += 10 if m["slope200"] >= 1 else 6
    vx = m["vol_x"] or 0
    pts += 12 if vx >= 1.5 else 8 if vx >= 1.2 else 4 if vx >= 1.0 else 0
    if vx < 1.0:
        flags.append("weak volume on the cross")
    ok_liq = m["adv_cr"] >= FLOOR_CR[tier]
    pts += 8 if ok_liq else 0
    rsi = m["rsi"]
    pts += 0 if rsi is None else 10 if 50 <= rsi <= 70 else 5 if 70 < rsi <= 78 else 3 if 45 <= rsi < 50 else 0
    if rsi is not None and rsi > 78:
        flags.append("overheated (RSI above 78)")
    adx = m["adx"] or 0
    pts += 12 if adx >= 25 else 8 if adx >= 20 else 3 if adx >= 15 else 0
    if adx < 20:
        flags.append("weak trend strength (ADX below 20)")
    e = m["ext_atr"]
    pts += 0 if e is None else 8 if e <= 2 else 4 if e <= 3 else 0
    if e is not None and e > 3:
        flags.append("price is stretched above the 50-day average")
    return round(pts / 85 * 100), flags


def tier_of(rank):
    return "large" if rank <= LARGE_N else "mid" if rank <= MID_N else "small"


def row_for(rec, meta, tier, fund_pct=None):
    """One display row: metrics + score + risk levels for the tier."""
    tech, flags = score(rec, tier)
    conv = tech if fund_pct is None else round(0.7 * tech + 0.3 * fund_pct)
    mult = ATR_MULT[tier]
    return {**rec, "symbol": meta["symbol"], "name": meta.get("name") or meta["symbol"], "sector": meta.get("sector", ""), "mcap": meta.get("mcap"),
            "tier": tier, "tech": tech, "fund": fund_pct, "conviction": conv, "flags": flags,
            "invalidation": round(rec["sma200"], 2), "atr_stop": None if not rec["atr"] else round(rec["price"] - mult * rec["atr"], 2),
            "atr_mult": mult, "fresh": rec["since"] <= WINDOW}


def build_tiers(records, universe, fund_lookup=None, enrich=None, top=TOP_N, shortlist=15):
    """records {symbol: metrics}; universe [meta dicts with mcap].  -> {tier: [rows]} best first, at most `top` each."""
    ranked = sorted((u for u in universe if u.get("mcap")), key=lambda u: -u["mcap"])
    tiers = {t: [] for t in TIERS}
    for rank, u in enumerate(ranked, 1):
        rec = records.get(u["symbol"])
        t = tier_of(rank)
        if not rec or rec["adv_cr"] < FLOOR_CR[t]:
            continue
        tiers[t].append(row_for(rec, u, t, (fund_lookup or {}).get(u["symbol"])))
    for t in TIERS:
        tiers[t].sort(key=lambda r: (-r["conviction"], r["since"]))
        if enrich:                                           # fundamentals only for the shortlist, which is then ranked again and stays on top
            head, rest = tiers[t][:shortlist], tiers[t][shortlist:]
            for r in head:
                if r["fund"] is None:
                    f = enrich(r["symbol"])
                    if f is not None:
                        r.update(row_for(r, r, t, f))
            head.sort(key=lambda r: (-r["conviction"], r["since"]))
            tiers[t] = head + rest
        tiers[t] = tiers[t][:top]
    return tiers


def publish(cache, enrich=None, now=None):
    from . import sectorindex
    idx = sectorindex.load_index(cache)
    if not idx:
        return None
    universe = [r for recs in idx["sectors"].values() for r in recs]
    records = {}
    for u in universe:
        r = cache.get(f"gcrec:{u['symbol']}")
        if r and r.get("v") == 2 and r.get("gc"):
            records[u["symbol"]] = r["gc"]
    fl = {u["symbol"]: (cache.get(f"gcfund:{u['symbol']}") or {}).get("pct") for u in universe}
    tiers = build_tiers(records, universe, {k: v for k, v in fl.items() if v is not None}, enrich)
    out = {"built": now or time.time(), "scanned": sum(1 for u in universe if cache.get(f"gcrec:{u['symbol']}")), "tiers": tiers,
           "params": {"window": WINDOW, "post_max": POST_MAX, "slope_n": SLOPE_N}}
    cache.set("gc:index", out, 5 * 86400)
    return out
