"""Quality at a reasonable price (GARP) screen with value-trap filters.

    python -m stockmatrix.garp                 fundamentals for every company in the sector index (resumable; weekly job does this)
    python -m stockmatrix.garp --limit 200     only the 200 largest
    python -m stockmatrix.garp --publish       rebuild the list from what is already stored

Reads the same fundamental checks the Stock Research page uses (nothing new is fetched beyond them), so it never disagrees with that page.
Order of work for each company:
  1. Mandatory quality gates (value-trap filters): capital efficiency, balance sheet, cash conversion, earnings stability, dilution, promoter
     holding, growth trajectory.  Fail any one and the company is listed under "rejected" when it looks cheap, never as a pick.
  2. Valuation: P/E against the sector band, PEG, P/B, and EV/EBITDA and free cash flow where available.
  3. Cyclical check: in a cyclical sector a low P/E at margins far above their 3-year average is flagged and the score is capped.
  4. Score 1 to 10 = 55% quality + 45% valuation.

Not covered because the data does not carry it: DCF or sum-of-the-parts value, the company's own historical P/E, pledged shares and
related-party transactions.  The screen says so; it does not guess them.

For education and research, not investment advice.
"""
import re
import sys
import time

from . import goldencross as gcx

REC_VER = 1
REC_TTL = 8 * 86400
FRESH_S = 3 * 86400           # the daily job re-fetches a company only when its stored checks are older than this; every run still republishes the list
INDEX_KEY = "garp:index"
TOP_N = 15
MIN_QUALITY = 0.70            # share of the quality-side weight that must be earned
MIN_VALUATION = 0.50          # share of the valuation-side weight that must be earned (partial credit on average)
CHEAP = 0.60                  # "optically cheap" for the rejected list
PEAK_PTS = 3.0                # cyclical: margin this many points above its 3-year average is treated as peak-like

# a failed check in one of these is a hard stop: (check key, why it matters)
GATES = {
    "roe": "return on equity is weak",
    "roce": "return on capital employed is weak",
    "cfo": "operating cash flow does not back reported profit",
    "de": "debt to equity is high",
    "icr": "interest cover is thin",
    "consist": "profits have been unstable",
    "dilution": "the share count keeps rising",
    "promo": "promoter holding is falling",
    "gnpa": "bad loans are high",
}
GROWTH_KEYS = ("pcagr", "ttm_p")
VALUATION_GROUP = "Valuation"


def _num(s):
    m = re.search(r"-?\d[\d,]*\.?\d*", str(s or ""))
    try:
        return float(m.group().replace(",", "")) if m else None
    except ValueError:
        return None


def _pts(s):
    m = re.search(r"\(([+-]?\d+\.?\d*) pts\)", str(s or ""))
    return float(m.group(1)) if m else None


def record_from(res):
    """Compact stored record from a scored fundamental result (service._fundamentals(sym)['res'])."""
    if not res or not res.get("available"):
        return None
    return {"v": REC_VER, "at": time.time(), "pct": res.get("pct"), "profile_key": res.get("profile_key"), "profile": res.get("profile"), "industry": res.get("industry"),
            "rich": bool(res.get("rich")), "loss_making": bool(res.get("loss_making")), "partial": bool(res.get("partial")),
            "evaluated": res.get("evaluated"), "applicable": res.get("applicable"), "latest_quarter": res.get("latest_quarter"),
            "data_age_days": res.get("data_age_days"), "info": res.get("info") or {},
            "checks": {c["key"]: {"g": c.get("group"), "n": c.get("name"), "r": c.get("rule"), "w": c.get("w"), "got": c.get("got"),
                                  "s": c.get("status"), "v": c.get("value")} for c in res.get("checks", [])}}


def _frac(checks, pick):
    num = den = 0.0
    for c in checks.values():
        if pick(c) and c.get("s") in ("PASS", "PART", "FAIL") and c.get("w"):
            num += (c.get("got") or 0) * c["w"]
            den += c["w"]
    return None if den == 0 else num / den


def _band(rule):
    """('<= 15 good, <= 24 ok') -> (15.0, 24.0)."""
    m = re.findall(r"<=\s*([\d.]+)", str(rule or ""))
    return (float(m[0]), float(m[1])) if len(m) >= 2 else None


def assess(rec):
    """Everything derived from one stored record: gates, fractions, flags and the three research-note lists."""
    ck = rec["checks"]
    quality = _frac(ck, lambda c: c.get("g") != VALUATION_GROUP)
    valuation = _frac(ck, lambda c: c.get("g") == VALUATION_GROUP)
    gates = [f"{GATES[k]} ({ck[k]['v']})" for k in GATES if k in ck and ck[k].get("s") == "FAIL"]
    grow = [ck[k] for k in GROWTH_KEYS if k in ck and ck[k].get("s") in ("PASS", "PART", "FAIL")]
    if len(grow) == len(GROWTH_KEYS) and all(g["s"] == "FAIL" for g in grow):
        gates.append("earnings growth has stalled on both the 3-year and the recent measure")
    if rec.get("loss_making"):
        gates.append("the company is loss-making")
    cyclical = rec.get("profile_key") == "cyclical"
    opm = _pts((ck.get("opm") or {}).get("v"))
    peak = bool(cyclical and opm is not None and opm >= PEAK_PTS)
    return {"quality": quality, "valuation": valuation, "gates": gates, "cyclical": cyclical, "peak": peak}


def score_of(a, rec):
    if a["quality"] is None or a["valuation"] is None:
        return None
    s = max(1, round(10 * (0.55 * a["quality"] + 0.45 * a["valuation"])))
    if a["peak"]:
        s = min(s, 6)
    if rec.get("partial") or (rec.get("applicable") and (rec.get("evaluated") or 0) < 0.7 * rec["applicable"]):
        s = min(s, 7)
    return s


def _v(rec, key):
    c = rec["checks"].get(key)
    return c.get("v") if c else None


def _sound(rec):
    out = []
    ck = rec["checks"]
    for keys, label in ((("roe", "roce"), "Returns"), (("de", "icr"), "Balance sheet"), (("cfo",), "Cash conversion"), (("consist",), "Earnings record"),
                        (("ttm_p", "pcagr"), "Growth")):
        parts = [f"{ck[k]['n']} {ck[k]['v']}" for k in keys if k in ck and ck[k].get("s") == "PASS"]
        if parts:
            out.append(f"{label}: " + "; ".join(parts))
    fcf = rec["info"].get("Free cash flow, last 3 FY (Rs Cr)")
    if fcf:
        out.append(f"Free cash flow, last 3 years (Rs Cr): {fcf}")
    return out or ["No quality check passed outright; see the Fundamental tab."]


def _cheap(rec, a):
    ck, out = rec["checks"], []
    for k in ("pe", "peg", "pb", "pb_roe"):
        c = ck.get(k)
        if c and c.get("s") in ("PASS", "PART"):
            out.append(f"{c['n']} {c['v']}: {'inside the good band' if c['s'] == 'PASS' else 'inside the acceptable band'} ({c['r']})")
    pe, band = _num(_v(rec, "pe")), _band((ck.get("pe") or {}).get("r"))
    if pe and band and pe < band[1]:
        out.append(f"P/E leaves {100 * (band[1] - pe) / band[1]:.0f}% headroom to the top of its sector band ({rec.get('profile')})")
    ev = rec["info"].get("EV/EBITDA (approx, gross debt)")
    if ev:
        out.append(f"EV/EBITDA about {ev} (approximate, uses gross debt)")
    dy = rec["info"].get("Dividend yield")
    if dy:
        out.append(f"Dividend yield {dy}")
    return out or ["Valuation sits inside the sector band on the checks that could be evaluated."]


def _catalyst(rec):
    ck = rec["checks"]
    ttm, l2q = _num(_v(rec, "ttm_p")), _num(_v(rec, "l2q"))
    out = []
    if ttm is not None and l2q is not None and l2q - ttm >= 3:
        out.append(f"profit growth is picking up (last 2 quarters {l2q:+.0f}% against {ttm:+.0f}% over the last 4)")
    opm = _pts(_v(rec, "opm"))
    if opm is not None and opm > 0:
        out.append(f"operating margin {opm:+.1f} pts against its 3-year average")
    rt = _pts(_v(rec, "roce_trend"))
    if rt is not None and rt > 0:
        out.append(f"ROCE improving ({rt:+.0f} pts over 3 years)")
    pr = _pts(_v(rec, "promo"))
    if pr is not None and pr > 0:
        out.append(f"promoter holding rising ({pr:+.1f} pts in a year)")
    dil = ck.get("dilution")
    if dil and dil.get("s") == "PASS" and not out:
        out.append("no dilution and steady earnings: the gap can close as results keep coming")
    return out[0] if out else "No clear trigger in the numbers; the discount may persist until growth or margins improve."


def _breakers(rec, a):
    out = []
    for k, c in rec["checks"].items():
        if c.get("s") in ("PART", "FAIL") and c.get("g") != VALUATION_GROUP:
            out.append(f"{c['n']}: {c['v']} ({'misses' if c['s'] == 'FAIL' else 'only partly meets'} {c['r']})")
    if a["cyclical"]:
        out.insert(0, "Cyclical sector: a low P/E can sit at peak earnings" + (f"; margin is {_pts(_v(rec, 'opm')):+.1f} pts above its 3-year average" if a["peak"] else ""))
    age = rec.get("data_age_days")
    if age is not None and age > 120:
        out.append(f"Latest reported results are {age} days old ({rec.get('latest_quarter')})")
    return out or ["No check is currently below its benchmark. Watch the next quarterly results."]


def row_for(meta, rec, tier):
    a = assess(rec)
    ck = rec["checks"]
    sc = score_of(a, rec)
    return {"symbol": meta["symbol"], "name": meta.get("name") or meta["symbol"], "sector": meta.get("sector", ""), "industry": rec.get("industry"),
            "profile": rec.get("profile"), "mcap": meta.get("mcap"), "tier": tier, "score": sc,
            "quality": None if a["quality"] is None else round(100 * a["quality"]), "valuation": None if a["valuation"] is None else round(100 * a["valuation"]),
            "pe": _num(_v(rec, "pe")), "peg": _num(_v(rec, "peg")), "pb": _num(_v(rec, "pb")), "roe": _num(_v(rec, "roe")), "roce": _num(_v(rec, "roce")),
            "de": _num(_v(rec, "de")), "icr": _num(_v(rec, "icr")), "cfo": _num(_v(rec, "cfo")),
            "pe_rule": (ck.get("pe") or {}).get("r"), "cyclical": a["cyclical"], "peak": a["peak"], "gates": a["gates"], "fund_pct": rec.get("pct"),
            "catalyst": _catalyst(rec), "risk": (_breakers(rec, a) or [""])[0], "sound": _sound(rec), "cheap": _cheap(rec, a), "breakers": _breakers(rec, a)}


def qualifies(r):
    return (not r["gates"] and r["score"] is not None and r["quality"] is not None and r["quality"] >= 100 * MIN_QUALITY
            and r["valuation"] is not None and r["valuation"] >= 100 * MIN_VALUATION)


def optically_cheap(r):
    return r["valuation"] is not None and r["valuation"] >= 100 * CHEAP and not qualifies(r)


def build(records, universe):
    """-> (picks, rejected): every qualifying company ranked by score, and cheap-looking companies that failed a filter."""
    ranked = sorted((u for u in universe if u.get("mcap")), key=lambda u: -u["mcap"])
    picks, rejected = [], []
    for rank, u in enumerate(ranked, 1):
        rec = records.get(u["symbol"])
        if not rec:
            continue
        r = row_for(u, rec, gcx.tier_of(rank))
        if qualifies(r):
            picks.append(r)
        elif optically_cheap(r):
            why = list(r["gates"])
            if not why and r["quality"] is not None and r["quality"] < 100 * MIN_QUALITY:
                why.append(f"quality checks earn only {r['quality']}% of the weight (needs {int(100 * MIN_QUALITY)}%)")
            r["reasons"] = why or ["valuation looks cheap but the quality evidence is incomplete"]
            rejected.append(r)
    picks.sort(key=lambda r: (-r["score"], -r["quality"], -(r["mcap"] or 0)))
    rejected.sort(key=lambda r: (-r["valuation"], -(r["mcap"] or 0)))
    return picks, rejected


def fund_summary(rec, sector=""):
    """What the market scan needs from a stored record, so it does not fetch the same fundamentals again: {'pct', 'catalyst'} or None."""
    if not rec or rec.get("v") != REC_VER or rec.get("pct") is None:
        return None
    ok = [c["n"] for c in rec["checks"].values() if c.get("s") == "PASS" and c.get("g") in ("Growth", "Quality")]
    return {"pct": rec["pct"], "catalyst": ("Passes: " + ", ".join(ok[:3]) + (f" ({sector})" if sector else "")) if ok else ""}


def confirmation(cache, symbol):
    """Technical confirmation from the nightly scan record: which of golden crossover, momentum breakout and 200-day reclaim the stock is on now.
    [] when none (or when the scan has not run for it)."""
    r = cache.get(f"gcrec:{symbol}")
    if not r or r.get("v", 0) < 2:
        return []
    out = []
    if r.get("gc"):
        out.append("Golden crossover")
    mo = r.get("mo")
    if mo:
        out.append(f"Breakout: {mo.get('pattern', 'set-up')}" + (f" ({mo['status']})" if mo.get("status") else ""))
    rc = r.get("rc")
    if rc:
        out.append(f"200-day reclaim ({rc['stage']})" if rc.get("stage") else "200-day reclaim")
    return out


def publish(cache, now=None):
    from . import sectorindex
    idx = sectorindex.load_index(cache)
    if not idx:
        return None
    uni = [r for recs in idx["sectors"].values() for r in recs]
    recs = {}
    for u in uni:
        r = cache.get(f"garp:rec:{u['symbol']}")
        if r and r.get("v") == REC_VER:
            recs[u["symbol"]] = r
    picks, rejected = build(recs, uni)
    sectors = {}
    for r in picks:
        sectors[r["sector"]] = sectors.get(r["sector"], 0) + 1
    out = {"built": now or time.time(), "scanned": len(recs), "universe": len(uni), "picks": picks, "rejected": rejected[:60], "sectors": sectors}
    cache.set(INDEX_KEY, out, 14 * 86400)
    return out


def scan(cache, limit=None, log=print, force=False, pause=1.0):
    """Fetch the fundamental checks for every company in the sector index (largest first); resumable, one failure never stops the rest."""
    from . import sectorindex, service
    idx = sectorindex.load_index(cache)
    if not idx:
        raise SystemExit("Build the sector index first:  python -m stockmatrix.sectorindex")
    uni = sorted((r for recs in idx["sectors"].values() for r in recs if r.get("mcap")), key=lambda r: -r["mcap"])
    if limit:
        uni = uni[:limit]
    done = skipped = failed = 0
    try:
        for i, u in enumerate(uni, 1):
            key = f"garp:rec:{u['symbol']}"
            old = cache.get(key)
            if not force and old is not None and old.get("v") == REC_VER and time.time() - old.get("at", 0) < FRESH_S:
                skipped += 1
                continue
            val = service._fundamentals(u["symbol"])
            rec = record_from((val or {}).get("res"))
            if rec is None:
                failed += 1
                continue
            cache.set(key, rec, REC_TTL)
            done += 1
            if done % 25 == 0:
                publish(cache)
                log(f"... {i}/{len(uni)} processed ({done} new, {skipped} already fresh, {failed} without data)")
            time.sleep(pause)
    except KeyboardInterrupt:
        publish(cache)
        raise SystemExit("\nStopped. Progress is saved; run the same command to continue.")
    log(f"done: {done} fetched, {skipped} already fresh, {failed} without usable data")
    return publish(cache)


if __name__ == "__main__":
    from . import service
    service.init()
    a = sys.argv[1:]
    if "--publish" in a:
        out = publish(service.cache())
        print({"picks": len((out or {}).get("picks", [])), "rejected": len((out or {}).get("rejected", []))})
    else:
        scan(service.cache(), limit=int(a[a.index("--limit") + 1]) if "--limit" in a else None, force="--force" in a)
