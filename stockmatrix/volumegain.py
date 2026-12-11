"""Volume gainers: stocks that closed higher on volume well above their recent average (unusual buying interest).

analyze_df(df)       metrics for one stock, or None when it does not qualify
score / flags / row_for
build_tiers(...)     best N per market-cap tier (same tiers and liquidity floors as the other Market lists)
publish(cache)       writes vg:index

Rules (all must hold), on the last completed daily candle:
  1. Volume at least VOL_MIN times the average of the previous AVG_DAYS sessions (default 2x the 20-day average).
  2. Close up at least CHG_MIN % on the previous close (default 1%).
  3. The traded-value floor of the other lists (applied per size group in build_tiers).

The score then favours a bigger volume multiple, a close near the day's high, price above its 50-day and 200-day averages,
a close near the 52-week high and RSI that is not overheated.  Thresholds can be changed without editing code:
  STOCKMATRIX_VG_VOL_X     minimum volume multiple        (default 2.0)
  STOCKMATRIX_VG_MIN_CHG   minimum % gain on the day       (default 1.0)
  STOCKMATRIX_VG_AVG_DAYS  sessions in the volume average  (default 20)
  STOCKMATRIX_VG_TOP       stocks kept per size group      (default 15)
Uses the daily candles the market scan already fetches (Upstox), so it costs no extra request.
Technical research for education, not personal advice.
"""
import os
import time

import numpy as np

from . import goldencross as gcx
from . import indicators as ix


def _env(name, default, cast=float):
    try:
        return cast(os.environ.get(name, default))
    except (TypeError, ValueError):
        return cast(default)


VOL_MIN = _env("STOCKMATRIX_VG_VOL_X", 2.0)
CHG_MIN = _env("STOCKMATRIX_VG_MIN_CHG", 1.0)
AVG_DAYS = max(5, _env("STOCKMATRIX_VG_AVG_DAYS", 20, int))
TOP_N = max(1, _env("STOCKMATRIX_VG_TOP", 15, int))
MIN_ROWS = 60
VOL_STRONG, VOL_HUGE = 3.0, 5.0
CHASE_PCT = 10.0         # a one-day gain above this is flagged as chase risk
RSI_HOT = 80.0


def _r(x, d=2):
    return None if x is None or not np.isfinite(x) else round(float(x), d)


def analyze_df(df, vol_min=None, chg_min=None, avg_days=None):
    vol_min = VOL_MIN if vol_min is None else vol_min
    chg_min = CHG_MIN if chg_min is None else chg_min
    avg_days = AVG_DAYS if avg_days is None else avg_days
    if df is None or len(df) < max(MIN_ROWS, avg_days + 2):
        return None
    cs = df["close"]
    c, h, lo, v = (df[k].to_numpy(float) for k in ("close", "high", "low", "volume"))
    if not (np.isfinite(c[-1]) and np.isfinite(c[-2])) or c[-2] <= 0 or c[-1] <= 0:
        return None
    chg = (c[-1] / c[-2] - 1) * 100
    if chg < chg_min:
        return None
    ref = float(np.nanmean(v[-1 - avg_days:-1]))
    if not ref or not np.isfinite(ref) or not np.isfinite(v[-1]):
        return None
    vx = float(v[-1] / ref)
    if vx < vol_min:
        return None
    ref50 = float(np.nanmean(v[-51:-1])) if len(v) >= 51 else None
    rng = h[-1] - lo[-1]
    pos = float((c[-1] - lo[-1]) / rng) if rng > 0 else 1.0
    a50 = ix.sma(cs, 50).to_numpy(float)
    a200 = ix.sma(cs, 200).to_numpy(float) if len(c) >= 200 else None
    hi52 = float(np.nanmax(h[-252:]))
    rs = ix.rsi(cs).to_numpy(float)
    above = v[-6:-1] > ref                                    # how many of the five sessions before were also above average: building interest
    chg5 = (c[-1] / c[-6] - 1) * 100 if len(c) > 6 and c[-6] > 0 else None
    return {"price": float(c[-1]), "chg_pct": _r(chg), "chg5_pct": _r(chg5) if chg5 is not None else None, "vol": float(v[-1]), "vol_avg": round(ref),
            "vol_x": _r(vx), "vol_x50": _r(v[-1] / ref50) if ref50 else None, "prior_up_days": int(above.sum()), "close_pos": _r(pos),
            "turnover_cr": round(float(c[-1] * v[-1]) / 1e7, 2), "sma50": _r(a50[-1]),
            "sma200": None if a200 is None else _r(a200[-1]), "above50": bool(np.isfinite(a50[-1]) and c[-1] > a50[-1]),
            "above200": None if a200 is None or not np.isfinite(a200[-1]) else bool(c[-1] > a200[-1]),
            "from_high": _r((c[-1] / hi52 - 1) * 100, 1) if hi52 > 0 else None, "rsi": _r(float(rs[-1]), 1),
            "date": str(df.index[-1])[:10], "adv_cr": round(float((c * v)[-20:].mean()) / 1e7, 2), "avg_days": avg_days}


def score(m):
    p = 0
    vx = m["vol_x"] or 0
    p += 30 if vx >= VOL_HUGE else 24 if vx >= VOL_STRONG else 16
    ch = m["chg_pct"] or 0
    p += 15 if 2 <= ch <= CHASE_PCT else 10 if ch < 2 else 8
    pos = m["close_pos"] if m["close_pos"] is not None else 0.5
    p += 15 if pos >= 0.75 else 9 if pos >= 0.5 else 2
    p += 10 if m["above50"] else 0
    p += 10 if m["above200"] else 0 if m["above200"] is False else 4
    fh = m["from_high"]
    p += 0 if fh is None else 10 if fh >= -5 else 6 if fh >= -15 else 2
    r = m["rsi"]
    p += 0 if r is None else 10 if 50 <= r <= 72 else 6 if r < 50 or r <= RSI_HOT else 0
    return min(100, round(p))


def flags(m):
    out = []
    if m["close_pos"] is not None and m["close_pos"] < 0.5:
        out.append("closed in the lower half of the day's range")
    if (m["chg_pct"] or 0) > CHASE_PCT:
        out.append(f"up more than {CHASE_PCT:g}% in a day: chase risk")
    if m["rsi"] is not None and m["rsi"] > RSI_HOT:
        out.append(f"overheated (RSI above {RSI_HOT:g})")
    if m["above200"] is False:
        out.append("still below the 200-day")
    return out


def row_for(rec, meta, tier):
    s = score(rec)
    return {**rec, "symbol": meta["symbol"], "name": meta.get("name") or meta["symbol"], "sector": meta.get("sector", ""), "mcap": meta.get("mcap"),
            "tier": tier, "tech": s, "conviction": s, "score10": max(1.0, round(s / 10, 1)), "flags": flags(rec)}


def build_tiers(records, universe, top=None):
    top = TOP_N if top is None else top
    ranked = sorted((u for u in universe if u.get("mcap")), key=lambda u: -u["mcap"])
    tiers = {t: [] for t in gcx.TIERS}
    for rank, u in enumerate(ranked, 1):
        rec, t = records.get(u["symbol"]), gcx.tier_of(rank)
        if rec and rec["adv_cr"] >= gcx.FLOOR_CR[t]:
            tiers[t].append(row_for(rec, u, t))
    for t in gcx.TIERS:
        tiers[t].sort(key=lambda r: (-r["conviction"], -(r["vol_x"] or 0)))
        tiers[t] = tiers[t][:top]
    return tiers


def publish(cache, now=None):
    from . import sectorindex
    idx = sectorindex.load_index(cache)
    if not idx:
        return None
    uni = [r for recs in idx["sectors"].values() for r in recs]
    recs, scanned, dates = {}, 0, []
    for u in uni:
        r = cache.get(f"gcrec:{u['symbol']}")
        if r:
            scanned += 1
            if r.get("v", 0) >= 2 and r.get("vg"):
                recs[u["symbol"]] = r["vg"]
                dates.append(r["vg"].get("date"))
    latest = max((d for d in dates if d), default=None)          # a stock that has not traded since is not a gainer today
    recs = {k: v for k, v in recs.items() if v.get("date") == latest}
    out = {"built": now or time.time(), "scanned": scanned, "session": latest, "tiers": build_tiers(recs, uni),
           "params": {"vol_min": VOL_MIN, "chg_min": CHG_MIN, "avg_days": AVG_DAYS, "top": TOP_N}}
    cache.set("vg:index", out, 5 * 86400)
    return out
