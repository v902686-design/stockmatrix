"""Display-ready numbers derived from an analysis result.  Pure functions, no UI library: the legacy Streamlit app and the API both use them,
so the web (React) and mobile (Flutter) clients never have to re-implement the rules."""
import re

from . import core

FACT_KEYS = ("P/E", "ROE", "ROCE")


def range_position(low, high, price):
    """0..1 position of price inside [low, high]; None if it cannot be drawn."""
    if None in (low, high, price) or high <= low:
        return None
    return min(1.0, max(0.0, (price - low) / (high - low)))


def year_stats(data):
    """(low, high, day change %) from daily closes: 52 weeks = the last 252 sessions (closing prices)."""
    if not data:
        return None, None, None
    closes = [c for _, c in data[-252:]]
    chg = (data[-1][1] / data[-2][1] - 1) * 100 if len(data) >= 2 and data[-2][1] else None
    return min(closes), max(closes), chg


def kpi_items(fund, tech):
    sc = {r["metric"]: r for r in fund.get("sector_compare") or []}
    items = []
    for m, sfx in (("P/E", ""), ("P/B", ""), ("ROE", "%"), ("ROCE", "%"), ("EV/EBITDA", "")):
        if m in sc:
            r = sc[m]
            sub = None
            if r.get("sector"):
                better = r["company"] <= r["sector"] if r.get("lower_is_better") else r["company"] >= r["sector"]
                sub = f"Sector {r['sector']:g}{sfx} · " + (("cheaper" if better else "richer") if r.get("lower_is_better") else ("higher" if better else "lower"))
            items.append((m, f"{r['company']:g}{sfx}", sub))
    prom = ((fund.get("holders") or {}).get("rows") or {}).get("Promoters") or []
    prom = [x for x in prom if x is not None]
    if prom:
        items.append(("Promoters", f"{prom[-1]:.2f}%", "Unchanged for 4 quarters" if len(set(prom)) == 1 else f"{prom[-1] - prom[0]:+.2f} pts over {len(prom)} quarters"))
    r12 = (tech.get("returns") or {}).get("r12")
    if len(items) < 6 and r12 is not None:
        items.append(("12-month return", f"{r12:+.1f}%", None))
    return items[:6]


def facts_items(fund, tech, lo, hi, price):
    """The few numbers people check first, shown inside the verdict card: (label, value, sub)."""
    by = {k: (v, sub) for k, v, sub in kpi_items(fund, tech)}
    out = []
    mc = fund.get("mcap_cr") if fund.get("available") else None
    if mc:
        big, mid = core.CFG["large_cap_cr"], core.CFG["mid_cap_cr"]
        size, rule = (("Large cap", f"Above Rs {big:,.0f} Cr") if mc >= big else ("Mid cap", f"Rs {mid:,.0f} to {big:,.0f} Cr") if mc >= mid else ("Small cap", f"Below Rs {mid:,.0f} Cr"))
        out += [("Market cap", f"Rs {mc:,.0f} Cr", None), ("Size group", size, rule)]
    out += [(k, *by[k]) for k in FACT_KEYS if k in by]
    de = next((c for c in fund.get("checks") or [] if c.get("key") == "de"), None)
    if de and de.get("value") not in (None, "n/a"):
        out.append(("Debt / equity", str(de["value"]), "Lower is safer"))
    pos = range_position(lo, hi, price)
    if pos is not None:
        out.append(("52-week range", f"{lo:,.0f} – {hi:,.0f}", f"{pos * 100:.0f}% of the range"))
    r12 = (tech.get("returns") or {}).get("r12")
    if r12 is not None:
        out.append(("12-month return", f"{r12:+.1f}%", None))
    return out


def rolling_mean(vals, n):
    """Simple moving average aligned with `vals` (None until n values exist)."""
    out, run = [], 0.0
    for i, v in enumerate(vals):
        run += v
        if i >= n:
            run -= vals[i - n]
        out.append(round(run / n, 2) if i >= n - 1 else None)
    return out


def chart_payload(data, show=260):
    """Close, 50- and 200-day averages for the last `show` sessions.  Averages are computed on ALL points first, so the 200-day line covers the whole view."""
    data = data or []
    closes = [c for _, c in data]
    s50, s200 = rolling_mean(closes, 50), rolling_mean(closes, 200)
    cut = max(0, len(data) - show)
    lo, hi, chg = year_stats(data)
    return {"dates": [d for d, _ in data[cut:]], "close": closes[cut:], "sma50": s50[cut:], "sma200": s200[cut:],
            "low52": lo, "high52": hi, "day_change_pct": chg}


_HIST = re.compile(r"short history \((\d+) candles\)")


def is_history_flag(flag):
    return bool(_HIST.search(str(flag)))


def history_notice(flags):
    """Plain-language notice for a stock with little price history (replaces the raw 'short history (34 candles): ...' flags).
    Returns {level, icon, title, body, candles} or None.  The most serious flag wins."""
    hits = [(str(f), int(m.group(1))) for f in flags or [] if (m := _HIST.search(str(f)))]
    if not hits:
        return None
    text, n = max(hits, key=lambda h: ("very short" in h[0], "unavailable" in h[0]))
    months = max(1, round(n / 21))
    span = f"{n} trading days (about {months} month{'s' if months != 1 else ''})"
    if "very short" in text:
        return {"level": "warn", "icon": "hourglass", "title": "Very little price history", "candles": n,
                "body": f"This stock has only {span} of prices, so most technical checks could not be scored and the technical score is incomplete. The fundamental score is not affected."}
    if "unavailable" in text:
        return {"level": "warn", "icon": "hourglass", "title": "Limited price history", "candles": n,
                "body": f"This stock has only {span} of prices. The trend checks need at least 100 days, so Trend is not scored yet and the technical score is partial. The fundamental score is not affected."}
    return {"level": "info", "icon": "hourglass", "title": "Shorter price history", "candles": n,
            "body": f"This stock has {span} of prices, so the trend is judged on the 100-day average instead of the 200-day average. It becomes more reliable once about 200 days exist."}
