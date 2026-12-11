"""A stock's own P/E history, rebuilt from data we already hold: daily closes divided by the annual EPS that was public on each day.

Upstox gives only today's P/E, so the history is derived:  P/E(day) = close(day) / EPS of the latest financial year whose results were out by then.
Results are assumed public LAG_DAYS (60) after the year ends, so nobody is credited with numbers they could not have had.

What it cannot do, and how that is handled:
  * only annual EPS is available (about 4 years), so the history is 3-4 years, not 5.  `years` says how long it really is.
  * EPS in a loss year (zero or negative) gives no meaningful P/E: those days are skipped; fewer than 3 profitable years -> no history.
  * splits and bonuses, or a different accounting basis, would make price and EPS disagree.  The newest derived P/E must land within a
    factor of 0.6-1.7 of the P/E Upstox reports today (that one uses trailing-12-month EPS, so some gap is normal); otherwise there is no history.
  * a P/E above 300 is dropped as noise.

derive(prices, eps_by_year, current_pe)   pure: [(date, close)], [(fy_end_date, eps)], float -> dict or None
attach(layout, client, symbol)            fills layout["pe_hist"] from Upstox candles; never raises

The result has the keys the scorer already reads ("median", "n") plus the rest of the distribution.

Technical research for education, not personal advice.
"""
import statistics
from datetime import date, timedelta

LAG_DAYS = 60
MIN_YEARS_EPS = 3
MIN_POINTS = 250
MAX_PE = 300.0
RECONCILE = (0.6, 1.7)


def _pct(sorted_vals, q):
    k = (len(sorted_vals) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(sorted_vals) - 1)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (k - lo)


CLEAN_BAND = (0.6, 1.5)             # a day counts as "normal" when the EPS it was divided by is 60%-150% of the average profitable year
MIN_CLEAN = 120


def _clean(pts, pts_eps, eps_pos):
    """The same P/E distribution without the distortion years.  In a year when profit collapsed the P/E spikes (price / tiny EPS) and in a peak year it
    collapses; both mislead for a cyclical company.  Keep only days whose EPS was within CLEAN_BAND of the average profitable year; None when too few remain."""
    if len(eps_pos) < MIN_YEARS_EPS:
        return {}
    ref = statistics.mean(eps_pos)
    keep = sorted(pe for (_, pe), e in zip(pts, pts_eps) if CLEAN_BAND[0] * ref <= e <= CLEAN_BAND[1] * ref)
    if len(keep) < MIN_CLEAN:
        return {}
    return {"median_clean": round(statistics.median(keep), 2), "p25_clean": round(_pct(keep, .25), 2), "p75_clean": round(_pct(keep, .75), 2),
            "n_clean": len(keep), "excluded_pct": round(100 * (1 - len(keep) / len(pts)))}


def derive(prices, eps_by_year, current_pe, lag_days=LAG_DAYS):
    """-> {'median','p25','p75','low','high','current','pctile','n','years','series','basis'} or None when it cannot be trusted."""
    known = sorted((fy + timedelta(days=lag_days), e) for fy, e in eps_by_year if fy is not None and e is not None)
    if sum(1 for _, e in known if e > 0) < MIN_YEARS_EPS or not prices or not current_pe or current_pe <= 0:
        return None
    pts, pts_eps, j, eps = [], [], -1, None
    for d, close in sorted(prices):
        while j + 1 < len(known) and known[j + 1][0] <= d:
            j += 1
            eps = known[j][1]
        if eps is None or eps <= 0 or not close or close <= 0:
            continue
        pe = close / eps
        if pe <= MAX_PE:
            pts.append((d, pe))
            pts_eps.append(eps)
    if len(pts) < MIN_POINTS:
        return None
    ratio = pts[-1][1] / current_pe
    if not RECONCILE[0] <= ratio <= RECONCILE[1]:
        return None                                             # price and EPS disagree (split, bonus, basis): better no history than a wrong one
    vals = sorted(p for _, p in pts)
    years = (pts[-1][0] - pts[0][0]).days / 365.25
    below = sum(1 for v in vals if v <= current_pe)
    month, series = None, []
    for d, pe in pts:                                           # one point per month for a small chart series
        if (d.year, d.month) != month:
            month = (d.year, d.month)
            series.append([d.isoformat(), round(pe, 1)])
    clean = _clean(pts, pts_eps, [e for _, e in known if e > 0])
    return {**clean, "median": round(statistics.median(vals), 2), "p25": round(_pct(vals, .25), 2), "p75": round(_pct(vals, .75), 2),
            "low": round(vals[0], 1), "high": round(vals[-1], 1), "current": round(current_pe, 2), "pctile": round(100 * below / len(vals)),
            "n": len(vals), "years": round(years, 1), "series": series,
            "basis": f"close / annual EPS, results counted as public {lag_days} days after the year end"}


def attach(layout, client, symbol, today=None):
    """Fill layout['pe_hist'] (left None when it cannot be built).  One daily-candle request; any failure just leaves it None."""
    try:
        if layout.get("pe_hist") or client is None:
            return layout
        from . import core
        eps = (layout.get("pl") or {}).get("EPS in Rs")
        heads = layout.get("ph") or []
        cur = ((layout.get("top") or {}).get("Stock P/E") or [None])[0]
        if not eps or len(eps) != len(heads) or not cur:
            return layout
        from . import fundamentals
        np_ = (layout.get("pl") or {}).get("Net Profit") or []
        eps = fundamentals.split_adjusted_eps(np_, eps)                       # a bonus or split must not halve the old P/Es
        pairs = [(core.parse_quarter_end(h), e) for h, e in zip(heads, eps)]
        found = client.lookup(symbol, "NSE")
        if not found:
            return layout
        today = today or date.today()
        df = client.candles_df(found[0], "days", 1, today - timedelta(days=365 * 5 + 30), today)
        prices = [(i.date() if hasattr(i, "date") else i, float(c)) for i, c in zip(df.index, df["close"])]
        layout["pe_hist"] = derive(prices, pairs, float(cur))
    except Exception:
        layout["pe_hist"] = None
    return layout
