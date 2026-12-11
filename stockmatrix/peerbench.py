"""Sector P/E benchmark from the stock's own industry peers.

Upstox's 'sector' P/E is an average over a broad sector.  For FMCG it mixes household-products companies (45-70x) with tobacco and commodity
names (20-30x), so HINDUNILVR at 51x showed against a 'sector' of 28x: a false 1.8x premium on every valuation check, in the investor call's
buy level, and in the AI research brief.

The sector index (sectorindex.py, refreshed by the scheduled 'sector_index' job) already holds each company's industry, P/E and market cap.
The benchmark here is the MEDIAN P/E of the largest peers in the same industry (the same sector if the industry is too thin), the stock itself
excluded.  The median, not the average, so one company on 300x or 3x cannot move it.  When no usable peer group exists, Upstox's figure stays.
"""
import statistics

MIN_PEERS = 4          # fewer peers than this in the industry: use the sector instead
TOP = 10               # the largest peers by market cap: the companies an investor would actually compare with
PE_RANGE = (0, 300)

_index = lambda: None


def install(get_index):
    """get_index() -> the sector index {'sectors': {sector: [records]}} or None."""
    global _index
    _index = get_index


def _find(idx, symbol):
    for sec, rows in (idx.get("sectors") or {}).items():
        for r in rows:
            if r.get("symbol") == symbol:
                return sec, r
    return None, None


def benchmark(idx, symbol, sector=None, industry=None):
    """-> {'pe','n','basis','group','peers'} or None."""
    if not idx:
        return None
    symbol = (symbol or "").upper()
    sec, me = _find(idx, symbol)
    sector = sec or sector
    industry = (me or {}).get("industry") or industry
    rows = [r for r in (idx.get("sectors") or {}).get(sector, []) if r.get("symbol") != symbol
            and r.get("pe") and PE_RANGE[0] < r["pe"] < PE_RANGE[1]]
    for basis, group, pool in (("industry", industry, [r for r in rows if industry and r.get("industry") == industry]), ("sector", sector, rows)):
        if len(pool) >= MIN_PEERS:
            top = sorted(pool, key=lambda r: r.get("mcap") or 0, reverse=True)[:TOP]
            return {"pe": round(statistics.median(r["pe"] for r in top), 1), "n": len(top), "basis": basis, "group": group,
                    "peers": [{"symbol": r["symbol"], "pe": round(r["pe"], 1)} for r in top[:6]]}
    return None


def apply(D, symbol):
    """Put the peer benchmark in place of the broad sector P/E in a scorer layout D (fundamentals.load).  Keeps the original as 'upstox_sector'."""
    try:
        b = benchmark(_index(), symbol, D.get("sector") or D.get("cls_text"))
    except Exception:
        b = None
    if not b:
        return D
    sr = dict(D.get("sector_ratios") or {})
    pe = dict(sr.get("P/E") or {})
    pe["upstox_sector"], pe["sector"] = pe.get("sector"), b["pe"]
    sr["P/E"] = pe
    return {**D, "sector_ratios": sr, "pe_bench": b}
