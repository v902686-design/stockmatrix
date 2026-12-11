"""Fetches every Upstox Fundamentals endpoint for one stock, saves the raw JSON, and reports what is (and is not) available.

    source .venv/bin/activate
    export UPSTOX_ANALYTICS_TOKEN="..."      # same terminal
    python check_fundamentals.py BEML         # saves to data/fundamentals_BEML/*.json  (no token inside the files)

Read-only.  Run it once, then paste the printed report (not the token) back so the app's fundamentals can be built on real data.
"""
import json
import os
import sys

from stockmatrix.upstox_client import RateLimited, TokenExpired, UpstoxClient, UpstoxError

CALLS = [   # (label, endpoint, params)
    ("profile", "profile", {}),
    ("income_yearly", "income-statement", {"type": "consolidated", "time_period": "yearly", "fs": True}),
    ("income_quarterly", "income-statement", {"type": "consolidated", "time_period": "quarterly"}),
    ("balance_sheet", "balance-sheet", {"type": "consolidated", "fs": True}),
    ("cash_flow", "cash-flow", {"type": "consolidated", "fs": True}),
    ("share_holdings", "share-holdings", {}),
    ("key_ratios", "key-ratios", {}),
    ("corporate_actions", "corporate-actions", {}),
    ("competitors", "competitors", {}),
]


def _hist(items, key="history"):
    return [h for it in items for h in (it.get(key) or [])]


def summarise(label, body):
    """One or two human-readable lines about a response; never raises."""
    d = body.get("data")
    if label == "profile":
        return [f"sector: {d.get('sector')}", f"description: {len(d.get('company_profile') or '')} characters"]
    if label.startswith("income"):
        cats = {c["category"]: c["history"] for c in d["income_statement"]}
        lines = [f"{d['time_period']}, {d['type']}, units {d['units_in']}; periods {len(cats['revenue'])}; latest {cats['revenue'][0]['period']}"]
        lines.append("latest revenue %s | operating_profit %s | net_profit %s" % tuple(cats[k][0]["value"] for k in ("revenue", "operating_profit", "net_profit")))
        fs = {x["particular"]: x["history"] for x in d.get("full_statement", [])}
        if fs:
            lines.append("full statement lines: " + ", ".join(fs))
            pbt = fs.get("Profit Before Tax")
            if pbt:
                same = {h["period"]: h["value"] for h in pbt}.get(cats["operating_profit"][0]["period"])
                if same is not None:
                    lines.append("NOTE operating_profit " + ("EQUALS Profit Before Tax: it is NOT EBITDA/operating margin" if same == cats["operating_profit"][0]["value"]
                                                            else "differs from Profit Before Tax (may be a true operating profit)"))
        return lines
    if label == "balance_sheet":
        fs = [x["particular"] for x in d.get("full_statement", [])]
        borrow = [x for x in fs if any(w in x.lower() for w in ("borrow", "debt", "loan"))]
        return [f"periods {len(d['history'])}; latest {d['history'][0]['period']}; full statement lines: {', '.join(fs)}",
                "borrowings/debt line: " + (", ".join(borrow) if borrow else "NOT PRESENT (debt-to-equity cannot be computed exactly)")]
    if label == "cash_flow":
        fs = [x["particular"] for x in d.get("full_statement", [])]
        capex = [x for x in fs if "capex" in x.lower() or "capital expend" in x.lower() or "purchase" in x.lower()]
        return [f"categories {[c['category'] for c in d['cash_flow']]}; latest {d['cash_flow'][0]['history'][0]['period']}",
                "capex line: " + (", ".join(capex) if capex else "NOT PRESENT (free cash flow is only an approximation)")]
    if label == "share_holdings":
        return [f"categories {[c['category'] for c in d]}; quarters {len(d[0]['history'])}; latest {d[0]['history'][0]['period']}"]
    if label == "key_ratios":
        return ["  ".join(f"{r['name']} {r['company_value']} (sector {r['sector_value']})" for r in d)]
    if label == "corporate_actions":
        items = d if isinstance(d, list) else list(d.values())[0] if isinstance(d, dict) else []
        return [f"{len(items)} items; first item keys: {sorted(items[0].keys()) if items and isinstance(items[0], dict) else 'n/a'}"]
    if label == "competitors":
        items = d if isinstance(d, list) else []
        return [f"{len(items)} competitors; item keys: {sorted(items[0].keys()) if items and isinstance(items[0], dict) else 'n/a'}"]
    return [f"keys: {sorted(d.keys()) if isinstance(d, dict) else type(d).__name__}"]


def main(symbol="BEML", client=None, outdir=None, out=print):
    symbol = symbol.upper()
    failures = 0
    if client is None:
        tok = os.environ.get("UPSTOX_ANALYTICS_TOKEN") or os.environ.get("UPSTOX_ACCESS_TOKEN")
        if not tok:
            out('UPSTOX_ANALYTICS_TOKEN is not set in this terminal.  Run: export UPSTOX_ANALYTICS_TOKEN="your-token"')
            return 1
        client = UpstoxClient(tok)
    try:
        isin = client.isin_for(symbol)
    except UpstoxError as e:
        out(f"Could not read the instrument list: {e}")
        return 1
    if not isin:
        out(f"{symbol} is not in the NSE equity list; use the exact NSE symbol.")
        return 1
    outdir = outdir or os.path.join("data", f"fundamentals_{symbol}")
    os.makedirs(outdir, exist_ok=True)
    out(f"Symbol {symbol}  ISIN {isin}   (raw responses are saved in {outdir}/)\n")
    for label, endpoint, params in CALLS:
        try:
            body = client.fundamentals(isin, endpoint, **params)
        except TokenExpired as e:
            out(f"[{label}] FAIL  {e}")
            return failures + 1
        except (UpstoxError, RateLimited) as e:
            out(f"[{label}] FAIL  {e}")
            failures += 1
            continue
        with open(os.path.join(outdir, f"{label}.json"), "w") as f:
            json.dump(body, f, indent=1)
        try:
            lines = summarise(label, body)
            out(f"[{label}] OK")
            for ln in lines:
                out(f"      {ln}")
        except Exception as e:                                 # unexpected shape: the raw file is still saved for inspection
            out(f"[{label}] OK but the format differs from the documentation ({type(e).__name__}); raw JSON saved")
            failures += 1
    out("\nRESULT: " + ("all endpoints answered." if not failures else f"{failures} endpoint(s) failed or differ from the docs; paste this report to the developer."))
    return failures


if __name__ == "__main__":
    sys.exit(1 if main(sys.argv[1] if len(sys.argv) > 1 else "BEML") else 0)
