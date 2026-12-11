"""Fundamentals from the Upstox Fundamentals API (ISIN-keyed), no scraping.

    fetch(client, symbol, basis)  ->  record   (clean, source-faithful; never raises, failed endpoints are listed in record["errors"])
    to_screener_layout(record)    ->  D       (the table layout core.score_fundamental / the strategies already read)

Honest about gaps.  Upstox does NOT provide: a borrowings line, capex, interest cost, EBITDA (its "operating_profit" equals
profit before tax), P/E history, pledge, or holder-level detail.  Those stay None here, so the scorer marks the dependent
checks n/a and lowers coverage instead of guessing.  Numbers are Rs crore unless stated.  Periods arrive newest-first and
are returned oldest-first (the order every chart and CAGR in the app expects).
"""
import re
from concurrent.futures import ThreadPoolExecutor

from .upstox_client import UpstoxError

ENDPOINTS = (
    ("profile", "profile", {}),
    ("income_y", "income-statement", {"time_period": "yearly", "fs": True}),
    ("income_q", "income-statement", {"time_period": "quarterly"}),
    ("balance", "balance-sheet", {"fs": True}),
    ("cashflow", "cash-flow", {"fs": True}),
    ("holdings", "share-holdings", {}),
    ("ratios", "key-ratios", {}),
    ("actions", "corporate-actions", {}),
)
BASES = ("consolidated", "standalone")


# --------------------------------------------------------------------------- small parsers
def _num(x):
    """'105.16' / '5.69%' / 12.3 / '1,234' -> float, else None."""
    if isinstance(x, bool) or x is None:
        return None
    if isinstance(x, (int, float)):
        return float(x)
    m = re.search(r"-?\d[\d,]*\.?\d*", str(x))
    try:
        return float(m.group(0).replace(",", "")) if m else None
    except ValueError:
        return None


def _series(history):
    """[{value, period}, ...] newest-first -> ([periods], [values]) oldest-first."""
    pairs = [(h.get("period"), _num(h.get("value"))) for h in (history or []) if h.get("period")]
    pairs.reverse()
    return [p for p, _ in pairs], [v for _, v in pairs]


def _lines(data, list_key, name_key):
    """{line name: (periods, values)} from either the summary list or the full_statement list."""
    out = {}
    for it in (data or {}).get(list_key) or []:
        name = it.get(name_key)
        if name:
            out[name] = _series(it.get("history"))
    return out


def _statement(body):
    """income / cash-flow body -> {'periods': [...], 'lines': {name: [values]}}; summary categories merged with full statement."""
    d = (body or {}).get("data") or {}
    lines, periods = {}, []
    for key, nk in (("income_statement", "category"), ("cash_flow", "category"), ("full_statement", "particular")):
        for name, (p, v) in _lines(d, key, nk).items():
            lines.setdefault(name, dict(zip(p, v)))
            if len(p) > len(periods):
                periods = p
    return {"periods": periods, "lines": {k: [m.get(p) for p in periods] for k, m in lines.items()}}


# --------------------------------------------------------------------------- fetch
def fetch(client, symbol, basis="consolidated"):
    """Pull every endpoint for one symbol.  Falls back from consolidated to standalone when consolidated has no statements."""
    isin = client.isin_for(symbol)
    if not isin:
        return {"ok": False, "reason": f"{symbol}: no ISIN in the Upstox instrument file", "errors": {}}
    basis = basis if basis in BASES else "consolidated"
    errors, raw = {}, {}

    def one(spec):
        label, ep, extra = spec
        params = dict(extra)
        if ep in ("income-statement", "balance-sheet", "cash-flow"):
            params["type"] = basis
        try:
            return label, client.fundamentals(isin, ep, **params)
        except UpstoxError as e:
            return label, e
        except Exception as e:                       # network / parsing: never break the page
            return label, UpstoxError(f"{type(e).__name__}")

    with ThreadPoolExecutor(max_workers=4) as ex:
        for label, res in ex.map(one, ENDPOINTS):
            if isinstance(res, Exception):
                errors[label] = str(res)[:160]
            else:
                raw[label] = res

    used = basis
    if basis == "consolidated" and "income_y" not in raw:       # some companies only file standalone
        try:
            for label, ep in (("income_y", "income-statement"), ("income_q", "income-statement"),
                              ("balance", "balance-sheet"), ("cashflow", "cash-flow")):
                extra = dict(next(e for l, _, e in ENDPOINTS if l == label))
                raw[label] = client.fundamentals(isin, ep, type="standalone", **extra)
                errors.pop(label, None)
            used = "standalone"
        except UpstoxError:
            pass
    rec = normalize(raw)
    rec.update(symbol=symbol.upper(), isin=isin, basis=used, errors=errors)
    if not rec["income_y"]["periods"]:
        rec["ok"] = False
        rec["reason"] = f"Upstox returned no yearly income statement for {symbol}" + (f" ({errors.get('income_y')})" if errors.get("income_y") else "")
    return rec


# --------------------------------------------------------------------------- normalize
def normalize(raw):
    prof = ((raw.get("profile") or {}).get("data")) or {}
    ratios = {}
    for r in ((raw.get("ratios") or {}).get("data")) or []:
        ratios[r.get("name")] = {"company": _num(r.get("company_value")), "sector": _num(r.get("sector_value"))}
    hold = {}
    for it in ((raw.get("holdings") or {}).get("data")) or []:
        p, v = _series(it.get("history"))
        hold[it.get("category")] = {"periods": p, "values": v}
    bal = _statement_balance(raw.get("balance"))
    from .sectorindex import _mcap_cr                           # local import: sectorindex imports this module
    return {
        "ok": True, "reason": None, "mcap_cr": _mcap_cr(prof, ratios),
        "sector": prof.get("sector"), "about": prof.get("company_profile"),
        "ratios": ratios,
        "income_y": _statement(raw.get("income_y")), "income_q": _statement(raw.get("income_q")),
        "balance": bal, "cashflow": _statement(raw.get("cashflow")),
        "holdings": hold,
        "actions": ((raw.get("actions") or {}).get("data")) or [],
    }


def _statement_balance(body):
    d = (body or {}).get("data") or {}
    st = _statement({"data": {"full_statement": d.get("full_statement")}})
    # the summary history carries total assets / liabilities, keep them as named lines
    for key, label in (("total_asset", "Total Assets (summary)"), ("total_liability", "Total Liabilities")):
        pairs = [(h.get("period"), _num(h.get(key))) for h in d.get("history") or [] if h.get("period")]
        pairs.reverse()
        if pairs and st["periods"]:
            m = dict(pairs)
            st["lines"][label] = [m.get(p) for p in st["periods"]]
        elif pairs:
            st["periods"] = [p for p, _ in pairs]
            st["lines"][label] = [v for _, v in pairs]
    return st


# --------------------------------------------------------------------------- derived, display-ready numbers
def _cagr(vals, yrs):
    v = [x for x in vals if x is not None]
    if len(v) > yrs and v[-yrs - 1] and v[-1] and v[-yrs - 1] > 0 and v[-1] > 0:
        return round(((v[-1] / v[-yrs - 1]) ** (1 / yrs) - 1) * 100, 1)
    return None


def derived(rec):
    """Honest ratios computed only from lines Upstox actually provides."""
    y, b, c = rec["income_y"]["lines"], rec["balance"]["lines"], rec["cashflow"]["lines"]
    rev = y.get("Total Revenue") or y.get("revenue") or []
    pat = y.get("Profit After Tax") or y.get("net_profit") or []
    pbt = y.get("Profit Before Tax") or []
    tax = y.get("Tax") or []
    cfo = c.get("Cash flow from Operations") or c.get("operating") or []
    cfi = c.get("Cash flow from Investing") or c.get("investing") or []
    eq = b.get("Equity Capital") or []                 # on Upstox this line is total shareholders' equity (assets = equity + liabilities)
    liab = b.get("Total Liabilities") or []
    last = lambda s: next((x for x in reversed(s) if x is not None), None)
    out = {
        "revenue_cagr_3y": _cagr(rev, 3), "profit_cagr_3y": _cagr(pat, 3),
        "eps_cagr_3y": _cagr(y.get("EPS - Basic") or [], 3),
        "net_margin_pct": round(last(pat) / last(rev) * 100, 1) if last(pat) is not None and last(rev) else None,
        "effective_tax_pct": round(last(tax) / last(pbt) * 100, 1) if last(tax) is not None and last(pbt) else None,
        "cfo_to_profit": round(last(cfo) / last(pat), 2) if last(cfo) is not None and last(pat) and last(pat) > 0 else None,
        "liabilities_to_equity": round(last(liab) / last(eq), 2) if last(liab) is not None and last(eq) else None,
        "investing_cash_flow": last(cfi),
        "debt_to_equity": None, "free_cash_flow": None,       # not computable from Upstox data; never guessed
    }
    return out


# --------------------------------------------------------------------------- adapter for the existing scorer / strategies
_FIN = ("bank", "nbfc", "non banking", "non-banking", "finance", "insurance", "housing finance", "microfinance")


def _tbl(st, mapping):
    """Build {screener row name: values} from a normalized statement."""
    return {new: st["lines"][old] for new, old in mapping if old in st["lines"] and any(v is not None for v in st["lines"][old])}


def to_screener_layout(rec):
    ratios, sector = rec["ratios"], rec.get("sector") or ""
    cur = lambda n: (ratios.get(n) or {}).get("company")
    iy, iq, bs, cf = rec["income_y"], rec["income_q"], rec["balance"], rec["cashflow"]
    pl = _tbl(iy, [("Sales", "Total Revenue"), ("Other Income", "Other Income"), ("Profit before tax", "Profit Before Tax"),
                   ("Tax", "Tax"), ("Net Profit", "Profit After Tax"), ("EPS in Rs", "EPS - Basic")])
    if "Net Profit" not in pl:
        pl.update(_tbl(iy, [("Net Profit", "net_profit"), ("Sales", "revenue")]))
    q = _tbl(iq, [("Sales", "revenue"), ("Net Profit", "net_profit")])
    if "Operating Profit" in iq["lines"]:
        pass
    is_fin = any(k in sector.lower() for k in _FIN)
    if is_fin and "Profit before tax" in pl:
        pl["Financing Profit"] = pl["Profit before tax"]            # marks the company as financial for the scorer
    bs_t = _tbl(bs, [("Total Assets", "Total Assets"), ("Total Liabilities", "Total Liabilities"), ("Equity Capital", "Equity Capital")])
    cf_t = _tbl(cf, [("Cash from Operating Activity", "Cash flow from Operations"), ("Cash from Investing Activity", "Cash flow from Investing"),
                     ("Cash from Financing Activity", "Cash flow from Financing")])
    if "Cash from Operating Activity" not in cf_t:
        cf_t.update(_tbl(cf, [("Cash from Operating Activity", "operating")]))
    d = derived(rec)
    rng = {"Compounded Profit Growth": {"3 Years": d["profit_cagr_3y"]}, "Compounded Sales Growth": {"3 Years": d["revenue_cagr_3y"]}}
    sh_map = {"promoters": "Promoters", "fii": "FIIs", "other_dii": "DIIs", "mutual_funds": "Mutual Funds", "retail_and_other": "Public"}
    sh = {sh_map[k]: v["values"] for k, v in rec["holdings"].items() if k in sh_map}
    sh_heads = next((v["periods"] for v in rec["holdings"].values() if v["periods"]), [])
    top = {"Stock P/E": [cur("P/E")], "ROE": [cur("ROE")], "ROCE": [cur("ROCE")]}
    pb = cur("P/B")
    if pb:
        top["P/B"] = [pb]
    return {
        "basis": rec.get("basis", "consolidated"), "source": "upstox",
        "top": top, "rng": rng,
        "qh": iq["periods"], "q": q, "ph": iy["periods"], "pl": pl,
        "bh": bs["periods"], "bs": bs_t, "ch": cf["periods"], "cf": cf_t,
        "ratios": {}, "rh": [], "sh": sh, "shh": sh_heads,
        "cls": {"Sector": sector}, "cls_text": sector,
        "analysis": [], "pe_hist": None,
        "sector_ratios": ratios, "derived": d, "actions": rec["actions"], "about": rec.get("about"), "mcap_cr": rec.get("mcap_cr"),
    }


def load(client, symbol, basis="consolidated"):
    """-> D in the scorer's layout, or None when Upstox has nothing usable (caller falls back)."""
    rec = fetch(client, symbol, basis)
    if not rec.get("ok"):
        return None
    D = to_screener_layout(rec)
    D["errors"] = rec["errors"]
    D["isin"] = rec["isin"]
    return D
