"""Relative strength rating: how a stock's price momentum ranks against every other stock in the scanned list (1 = weakest, 99 = strongest).

returns(df)        -> {'r3','r6','r12'} percentage returns for one stock (3 months, 6 months, 12 months excluding the last month), or None
ratings(returns)   -> {symbol: {'rating','p3','p6','p12','n'}} percentile ranks; the rating weights 3M 40%, 6M 30%, 12M-ex-1M 30%
publish(cache)     -> builds the ratings from the nightly scan's saved records and keeps them for 3 days
lookup(cache, sym) -> one stock's rating, or None (no ranking built yet, or too few stocks ranked to mean anything)

The ranking is only as wide as the scanned list, so it is not published unless at least MIN_N stocks have returns.
A momentum ranking for study, not advice.
"""
import bisect
import time

BARS = {"r3": 63, "r6": 126}
SKIP, LONG = 21, 252                       # 12-month return skips the most recent month
W = {"p3": 0.4, "p6": 0.3, "p12": 0.3}
MIN_N = 50
KEY = "rs:index"


def returns(df):
    if df is None or len(df) < LONG + 1:
        return None
    c = df["close"].to_numpy(float)
    if (c[-LONG - 1:] <= 0).any():
        return None
    out = {k: round((c[-1] / c[-n - 1] - 1) * 100, 2) for k, n in BARS.items()}
    out["r12"] = round((c[-SKIP - 1] / c[-LONG - 1] - 1) * 100, 2)
    return out


def _pct_rank(vals):
    """Percentile (0-100) of each value among all values: the share of stocks it beats, ties counted half."""
    s = sorted(vals.values())
    n = len(s)
    return {k: round(100 * (bisect.bisect_left(s, v) + 0.5 * (bisect.bisect_right(s, v) - bisect.bisect_left(s, v))) / n, 1) for k, v in vals.items()}


def ratings(rets):
    """rets {symbol: {'r3','r6','r12'}} -> ratings, or {} when there are fewer than MIN_N stocks."""
    rets = {k: v for k, v in rets.items() if v and all(v.get(x) is not None for x in ("r3", "r6", "r12"))}
    if len(rets) < MIN_N:
        return {}
    p = {m: _pct_rank({s: r[m] for s, r in rets.items()}) for m in ("r3", "r6", "r12")}
    out = {}
    for s in rets:
        comp = W["p3"] * p["r3"][s] + W["p6"] * p["r6"][s] + W["p12"] * p["r12"][s]
        out[s] = {"rating": max(1, min(99, int(round(comp)))), "p3": p["r3"][s], "p6": p["r6"][s], "p12": p["r12"][s], "n": len(rets)}
    return out


def publish(cache, now=None):
    from . import sectorindex
    idx = sectorindex.load_index(cache)
    if not idx:
        return None
    rets = {}
    for recs in idx["sectors"].values():
        for u in recs:
            r = cache.get(f"gcrec:{u['symbol']}")
            if r and r.get("rs"):
                rets[u["symbol"]] = r["rs"]
    out = ratings(rets)
    if not out:
        return None
    cache.set(KEY, {"built": now or time.time(), "n": len(out), "ratings": out}, 3 * 86400)
    return out


def lookup(cache, symbol):
    try:
        got = cache.get(KEY)
    except Exception:
        return None
    return ((got or {}).get("ratings") or {}).get(str(symbol).upper())
