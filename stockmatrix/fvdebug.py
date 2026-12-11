"""Print what the fair value is built from, for one stock:  python -m stockmatrix.fvdebug HDFCBANK [consolidated|standalone]

Shows the annual profit and EPS exactly as the app holds them, the share count each year implies (profit / EPS), the EPS after the bonus/split
adjustment, the P/E history used, and the inputs and result.  Use it when a fair value looks wrong: a share count that jumps (2x) without the EPS being
restated, or a P/E median far from where the stock really trades, points at the data rather than the model.
"""
import json
import os
import sys

from . import fundamentals, service


def main(argv=None):
    a = argv if argv is not None else sys.argv[1:]
    if not a:
        print(__doc__)
        return 1
    sym, basis = a[0].upper(), (a[1] if len(a) > 1 else "consolidated")
    os.environ["STOCKMATRIX_FAIR_VALUE"] = "1"                     # the app has it off by default; this tool always calculates it
    service.init()
    res = service.analyze(sym, "NSE", None, with_ai=False, user=None, refresh=True, basis=basis)
    f = res["fundamental"]
    fin = f.get("financials") or {}
    years, np_, eps = fin.get("years") or [], (fin.get("profit") or {}), (fin.get("eps") or {})
    np_v = np_.get("values") if isinstance(np_, dict) else np_
    eps_v = eps.get("values") if isinstance(eps, dict) else eps
    print(f"{sym} {basis}: price {res['technical'].get('price')}, P/E now {((res.get('fundamental') or {}).get('sector_compare') or [{}])[0]}")
    if np_v and eps_v and len(np_v) == len(eps_v):
        adj = fundamentals.split_adjusted_eps(np_v, eps_v)
        print(f"{'year':<10}{'profit':>12}{'EPS':>10}{'shares':>12}{'EPS adj.':>10}")
        for y, n, e, ea in zip(years, np_v, eps_v, adj):
            sh = (n / e) if n and e else None
            print(f"{str(y):<10}{n if n is not None else '':>12}{e if e is not None else '':>10}{'' if sh is None else round(sh, 1):>12}{'' if ea is None else round(ea, 2):>10}")
    fv = f.get("fair_value") or {}
    print("\nfair value inputs:")
    print(json.dumps(fv.get("inputs") or fv, indent=1, default=str)[:3000])
    if fv.get("base"):
        print("\nresult:", json.dumps({k: fv["base"][k] for k in ("kind", "value", "cautious", "optimistic", "confidence")}, default=str))
        for m in fv["base"]["methods"]:
            print("  ", m["name"], m["value"], f"{m['weight'] * 100:.0f}%", "-", m["note"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
