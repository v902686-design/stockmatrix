"""Sector index built from Upstox company data (no scraping).

    python -m stockmatrix.sectorindex                 build / resume the whole index (hours the first time; safe to stop and rerun)
    python -m stockmatrix.sectorindex --limit 300     only the first 300 symbols (large caps first), good for a quick test
    python -m stockmatrix.sectorindex --probe NTPC    print the raw fields Upstox returns for one company, to check the mapping

One record per company {symbol, name, sector, industry, pe, mcap}, kept in the cache for 30 days, so an interrupted build resumes
where it stopped.  The Sectors page only reads the aggregated index; it never calls Upstox itself.
"""
import sys
import time

from . import fundamentals as F
from .upstox_client import RateLimited, TokenExpired, UpstoxError

REC_TTL = 30 * 86400
REC_VER = 2             # records of an older version are fetched again (version 1 read the sector market cap by mistake)
RATE_WAIT = 65          # seconds to pause when Upstox says slow down, then carry on with the same company
INDEX_KEY = "sectors:index"
SEP = "||"
_IND_KEYS = ("industry", "sub_sector", "sub_industry", "basic_industry", "macro_industry")


def _num(x):
    return F._num(x) if x is not None else None


def _mcap_cr(prof, ratios):
    """The company's own market cap in Rs crore, if a field says so; None otherwise.
    Fields about the sector or industry are ignored (the profile carries 'sector_market_cap_inr', which is not this company's).
    A plain number above 1e8 cannot be crore (the largest company is about 2e6 crore), so it is taken as rupees."""
    def own(k):
        k = str(k).lower()
        return "market" in k and "cap" in k and not any(w in k for w in ("sector", "industry", "usd", "peer", "avg", "average"))
    cands = [v for k, v in prof.items() if own(k)] + [(v or {}).get("company") for k, v in ratios.items() if k and own(k)]
    for v in cands:
        if isinstance(v, dict):
            unit = str(v.get("unit", "")).lower()
            n = _num(v.get("value"))
            if n and n > 0 and unit in ("crore", "cr", ""):
                return round(n, 2)
            continue
        n = _num(v)
        if n and n > 0:
            return round(n / 1e7, 2) if n > 1e8 else round(n, 2)
    return None


def fetch_record(client, symbol, name=""):
    """-> record dict, or None when Upstox has no usable profile for the symbol."""
    isin = client.isin_for(symbol)
    if not isin:
        return None
    prof = (client.fundamentals(isin, "profile") or {}).get("data") or {}
    sector = (prof.get("sector") or "").strip()
    if not sector:
        return None
    ratios = {}
    try:
        for r in (client.fundamentals(isin, "key-ratios") or {}).get("data") or []:
            ratios[r.get("name")] = {"company": _num(r.get("company_value"))}
    except UpstoxError:
        pass
    pe = (ratios.get("P/E") or {}).get("company")
    mcap = _mcap_cr(prof, ratios)
    if mcap is None and pe and pe > 0:                       # same fallback the analysis uses: P/E x latest yearly profit
        try:
            st = F._statement(client.fundamentals(isin, "income-statement", time_period="yearly", fs=True))
            pat = next((x for x in reversed(st["lines"].get("Profit After Tax") or st["lines"].get("net_profit") or []) if x is not None), None)
            if pat and pat > 0:
                mcap = round(pe * pat, 2)
        except Exception:
            pass
    industry = next((str(prof[k]).strip() for k in _IND_KEYS if prof.get(k)), "")
    return {"v": REC_VER, "symbol": symbol.upper(), "name": name or prof.get("company_name") or symbol, "sector": sector, "industry": industry,
            "pe": pe if pe and pe > 0 else None, "mcap": mcap}


def aggregate(records):
    secs = {}
    for r in records:
        secs.setdefault(r["sector"], []).append(r)
    return {"built": time.time(), "n": len(records), "sectors": secs}


def load_index(cache):
    return cache.get(INDEX_KEY) or cache.get_stale(INDEX_KEY)[0]


def build(client, cache, limit=None, log=print, force=False, wait=None):
    from .prewarm import DEFAULT_SYMBOLS
    wait = RATE_WAIT if wait is None else wait
    listing = dict(client.listing())
    order = [s for s in DEFAULT_SYMBOLS if s in listing] + sorted(s for s in listing if s not in DEFAULT_SYMBOLS)
    if limit:
        order = order[:limit]
    done = failed = skipped = 0
    try:
        return _run(client, cache, order, listing, log, force, wait)
    except KeyboardInterrupt:                                  # Ctrl+C: keep what was fetched and show it right away
        n = _publish(cache, order)
        raise SystemExit(f"\nStopped. {n} companies are saved and now visible on the Sectors page. Run the same command to continue.")


def _run(client, cache, order, listing, log, force, wait):
    done = failed = skipped = 0
    for i, sym in enumerate(order, 1):
        key = f"secrec:{sym}"
        old = cache.get(key)
        if not force and old is not None and old.get("v") == REC_VER:
            skipped += 1
            continue
        rec, tries = None, 0
        while True:
            try:
                rec = fetch_record(client, sym, listing.get(sym, ""))
                break
            except RateLimited:
                tries += 1
                if tries > 30:
                    log(f"FAILED {sym}: still rate limited after {tries} pauses")
                    rec = False
                    break
                log(f"rate limit reached; pausing {wait}s ({i}/{len(order)} so far), then continuing with {sym}")
                time.sleep(wait)
            except TokenExpired:
                _publish(cache, order)
                raise SystemExit("The Upstox token is invalid or expired. Generate a new one, set it, and rerun; progress is saved.")
            except UpstoxError as e:
                log(f"FAILED {sym}: {str(e)[:100]}")
                rec = False
                break
            except Exception as e:
                log(f"FAILED {sym}: {type(e).__name__}")
                rec = False
                break
        if rec is False:
            failed += 1
            continue
        cache.set(key, rec or {"none": True, "v": REC_VER}, REC_TTL)      # remember "no sector" too, so reruns skip it
        done += 1
        if rec:
            log(f"ok     {sym:<12} {rec['sector']:<22} P/E {rec['pe'] or '-'}  mcap {rec['mcap'] or '-'}")
        if done % 50 == 0:
            _publish(cache, order)
            log(f"... {i}/{len(order)} processed")
    n = _publish(cache, order)
    log(f"done: {done} fetched, {skipped} already had, {failed} failed; index holds {n} companies")
    return n


def _publish(cache, symbols):
    recs = []
    for s in symbols:
        r = cache.get(f"secrec:{s}")
        if r and not r.get("none") and r.get("v") == REC_VER:
            recs.append(r)
    cache.set(INDEX_KEY, aggregate(recs), REC_TTL)
    return len(recs)


def probe(client, symbol):
    isin = client.isin_for(symbol)
    print("isin:", isin)
    prof = (client.fundamentals(isin, "profile") or {}).get("data") or {}
    print("profile keys:", {k: (v if not isinstance(v, str) or len(v) < 60 else v[:60] + "…") for k, v in prof.items()})
    rt = (client.fundamentals(isin, "key-ratios") or {}).get("data") or []
    print("ratio names:", [(r.get("name"), r.get("company_value")) for r in rt])
    print("record:", fetch_record(client, symbol))


if __name__ == "__main__":
    from . import service
    info = service.init()
    if not info["upstox"]:
        sys.exit("Set UPSTOX_ANALYTICS_TOKEN first.")
    cl = service.provider.client()
    a = sys.argv[1:]
    if "--publish" in a:                                       # no fetching: just rebuild the Sectors page data from what is saved
        from .prewarm import DEFAULT_SYMBOLS
        lst = [x for x, _ in cl.listing()]
        print("published", _publish(service.cache(), lst), "companies")
    elif "--probe" in a:
        probe(cl, a[a.index("--probe") + 1])
    else:
        build(cl, service.cache(), limit=int(a[a.index("--limit") + 1]) if "--limit" in a else None, force="--force" in a)
