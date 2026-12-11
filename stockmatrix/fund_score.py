"""Fundamental scorecard built for what Upstox actually provides: 4 financial years, 4 quarters, 4 shareholding quarters,
company-vs-sector ratios.  Same result shape as core.score_fundamental, so the UI, composite rank and strategies are unchanged.

Rules of the road: nothing is estimated.  A check whose input is missing is N/A and drops out of the score; if too little
remains the verdict is INSUFFICIENT DATA.  Industry bands (ROE, ROCE, growth) come from core's sector profiles; valuation is
judged against the *sector's own* P/E, P/B and EV/EBITDA that Upstox supplies, plus the profile's absolute P/E band.
"""
import statistics
from datetime import datetime

from . import core, fairvalue, fundamentals
from .core import CFG, IST, band_hi, band_lo, status

MIN_EVAL = 8                       # at least this many checks must have data
MIN_WEIGHT_COV = 0.55


def _rel(company, sector, good, ok):
    """Lower is better relative to the sector: <= good x sector -> 1, <= ok x sector -> 0.5, else 0."""
    if company is None or not sector or sector <= 0:
        return None
    return band_lo(company / sector, good, ok)


SANE = {"P/E": (0, 300), "P/B": (0, 60), "EV/EBITDA": (0, 150), "ROE": (-60, 80), "ROCE": (-60, 90), "ROA": (-40, 40), "Quick Ratio": (0, 20)}


def _sane(name, v):
    """A sector average outside any plausible range (a sector ROE of -7568%, a sector P/B of 363) comes from a few broken records in a
    thin sector.  Comparing against it would pass or fail a stock for no reason, so such a value is treated as missing."""
    lo, hi = SANE.get(name, (None, None))
    if v is None or lo is None:
        return v
    return v if lo < v < hi else None


def _pb_per_roe(pb, roe, pb_s, roe_s):
    """(credit, text) for P/B per point of ROE against the sector's, or None when either side lacks a positive P/B and ROE."""
    if not pb or not pb_s or pb <= 0 or pb_s <= 0 or roe is None or not roe_s or roe_s <= 0:
        return None
    if roe <= 0:
        return 0.0, f"P/B {pb:.2f} on ROE {roe:.1f}%: no return on book"
    rel = (pb / roe) / (pb_s / roe_s)
    return band_lo(rel, 1.0, 1.25), f"{pb / roe:.2f} vs sector {pb_s / roe_s:.2f} ({rel:.2f}x; P/B {pb:.2f} on ROE {roe:.1f}%)"


FAIR_VALUE_MAX_AGE_DAYS = 400                                     # older results than this give no fair value


def _fair_value(D, sx=None):
    """The fair-value estimate for the stored result; never lets a valuation problem break the scorecard."""
    try:
        return fairvalue.estimate(D, sx)
    except Exception:
        return {"reason": "The fair-value estimate could not be worked out for this company."}


def _last(v):
    return next((x for x in reversed(v or []) if x is not None), None)


def score(D, today=None):
    today = today or datetime.now(IST).date()
    D = fundamentals.extend_history(D, D.get("sx"))               # longer annual history from the second source, for every history-based check
    sr = D.get("sector_ratios") or {}
    d = D.get("derived") or {}
    pl, q, bs, cf, sh = D["pl"], D["q"], D["bs"], D["cf"], D["sh"]
    is_fin = any(k.lower().startswith("financing profit") for k in pl)
    P = core.get_profile(core.pick_profile(D["cls_text"], is_fin))
    skip = P["skip"]
    checks, notes, info = [], [], {}
    pb = D.get("pe_bench")
    if pb:
        was = (sr.get("P/E") or {}).get("upstox_sector")
        notes.append(f"Sector P/E {pb['pe']:g} is the median of the {pb['n']} largest {pb['basis']} peers ({pb['group']}): "
                     + ", ".join(f"{x['symbol']} {x['pe']:g}" for x in pb["peers"][:4])
                     + (f". Upstox's broad sector average ({was:g}) mixes in unlike businesses, so it is not used." if was else "."))

    def add(key, group, name, rule, w, got, value):
        if key in skip:
            return
        checks.append({"key": key, "group": group, "name": name, "rule": rule, "w": w, "got": got,
                       "status": status(got), "passed": None if got is None else got >= 0.999, "value": value})

    co = lambda n: (sr.get(n) or {}).get("company")
    se = lambda n: _sane(n, (sr.get(n) or {}).get("sector"))
    fmt = lambda x, s="": "n/a" if x is None else f"{x:.2f}{s}"

    np_y = [x for x in pl.get("Net Profit", []) if x is not None]
    np_now = _last(np_y)
    pe, loss = co("P/E"), (np_now is not None and np_now <= 0)
    if pe is not None and pe <= 0:
        loss = True
    # A company that has just turned around: the last full year was a loss (or the reported P/E is not positive) but the last four quarters together are
    # profitable.  Judging it on the old year alone would call a recovering company loss-making for a year or more, so the last four quarters decide.
    nq4 = (q.get("Net Profit") or [])[-4:]
    ttm_np = sum(nq4) if len(nq4) == 4 and all(x is not None for x in nq4) else None
    turnaround = False
    if ttm_np is not None:
        if ttm_np > 0 and loss:
            turnaround, loss = True, False
            if pe is None or pe <= 0:
                pe = (D.get("mcap_cr") / ttm_np) if D.get("mcap_cr") else None
        elif ttm_np <= 0:
            loss = True
    eq_now = _last((bs.get("Equity Capital") or []))
    roe_ttm = ttm_np / eq_now * 100 if turnaround and eq_now and eq_now > 0 else None

    # Cyclical peak guard: a low P/E on peak margins is the classic value trap.  Judged against the company's own long-run net margin (10 years when held).
    peak = False
    if P["cyc"] and not loss:
        rv, pt = pl.get("Sales", []), pl.get("Net Profit", [])
        mgs = [p_ / r_ * 100 for r_, p_ in zip(rv, pt) if r_ and p_ is not None] if len(rv) == len(pt) else []
        if len(mgs) >= 7:
            med_m = statistics.median(mgs[-10:-1])
            peak = mgs[-1] > 1.5 * med_m and mgs[-1] - med_m > 3
            if peak:
                notes.append(f"Net margin ({mgs[-1]:.1f}%) is far above its {min(9, len(mgs) - 1)}-year median ({med_m:.1f}%): earnings may be near a cyclical peak, "
                             "so a low P/E earns only partial credit.")
    cap_pk = (lambda v: min(v, 0.5) if peak and v is not None else v)

    # ---------------- Valuation
    if loss:
        add("pe_sector", "Valuation", "P/E vs sector", "<= 0.8x sector good, <= 1.2x ok", 1.2, 0.0, "loss-making: fails")
    else:
        add("pe_sector", "Valuation", "P/E vs sector", "<= 0.8x sector good, <= 1.2x ok", 1.2, cap_pk(_rel(pe, se("P/E"), 0.8, 1.2)),
            "n/a" if pe is None or not se("P/E") else f"{pe:.1f} vs sector {se('P/E'):.1f} ({pe / se('P/E'):.2f}x)")
    g, b = P["pe"]
    if loss:
        add("pe_abs", "Valuation", "P/E vs industry band", f"<= {g} good, <= {b} ok", 0.8, 0.0, "loss-making: fails")
    else:
        add("pe_abs", "Valuation", "P/E vs industry band", f"<= {g} good, <= {b} ok", 0.8, cap_pk(band_lo(pe, g, b)), "n/a" if pe is None else f"{pe:.1f}")
    # P/B only means something next to the return earned on that book: a sector average lifted by a few 25%-ROE leaders makes a
    # 6%-ROE company look cheap on raw P/B.  So P/B per point of ROE is compared with the sector's too, and when that fails the
    # raw P/B check can earn at most partial credit.
    pbr = _pb_per_roe(co("P/B"), co("ROE"), se("P/B"), se("ROE"))
    raw_pb = _rel(co("P/B"), se("P/B"), 0.8, 1.2)
    capped_pb = raw_pb is not None and pbr is not None and pbr[0] == 0.0 and raw_pb > 0.5
    add("pb_sector", "Valuation", "P/B vs sector", "<= 0.8x sector good, <= 1.2x ok", 0.6, 0.5 if capped_pb else raw_pb,
        "n/a" if not co("P/B") or not se("P/B") else f"{co('P/B'):.2f} vs sector {se('P/B'):.2f}" + (" (capped: expensive for its ROE)" if capped_pb else ""))
    if pbr is not None:
        add("pb_roe_sector", "Valuation", "P/B per point of ROE vs sector", "<= 1.0x sector good, <= 1.25x ok", 0.6, pbr[0], pbr[1])
    add("ev_sector", "Valuation", "EV/EBITDA vs sector", "<= 0.8x sector good, <= 1.2x ok", 0.8,
        None if loss else _rel(co("EV/EBITDA"), se("EV/EBITDA"), 0.8, 1.2),
        "n/a" if not co("EV/EBITDA") or not se("EV/EBITDA") else f"{co('EV/EBITDA'):.1f} vs sector {se('EV/EBITDA'):.1f}")
    pg = d.get("profit_cagr_3y")
    if loss:
        add("peg", "Valuation", "PEG", "<= 1.0 good, <= 1.8 ok", 0.7, 0.0, "loss-making")
    elif pe is None or pg is None:
        add("peg", "Valuation", "PEG", "<= 1.0 good, <= 1.8 ok", 0.7, None, "n/a")
    elif pg <= 0:
        add("peg", "Valuation", "PEG", "<= 1.0 good, <= 1.8 ok", 0.7, 0.0, f"profit growth {pg:.0f}% (<= 0)")
    else:
        add("peg", "Valuation", "PEG", "<= 1.0 good, <= 1.8 ok", 0.7, band_lo(pe / pg, 1.0, 1.8), f"{pe / pg:.2f} (P/E {pe:.1f} / growth {pg:.0f}%)")
    hist = D.get("pe_hist")                                      # the stock's own P/E history, derived from candles and annual EPS (pehistory.py)
    sxh = (D.get("sx") or {}).get("pe_hist")                     # the second source's chart reaches back up to 10 years: use it when it is clearly longer
    if sxh and sxh.get("median") and (sxh.get("years") or 0) >= ((hist or {}).get("years") or 0) + 1.5:
        hist = sxh
    if hist and not loss and pe and pe > 0 and hist.get("median"):
        yrs = hist.get("years")
        rel = pe / hist["median"]
        add("pe_hist", "Valuation", f"P/E vs own {round(yrs) if yrs >= 4.5 else yrs:g}-yr median" if yrs else "P/E vs own median", "<= 1.1x good, <= 1.35x ok", 0.8, band_lo(rel, 1.1, 1.35),
            f"{pe:.1f} vs median {hist['median']:.1f} ({rel:.2f}x), cheaper than {100 - hist['pctile']}% of days" if hist.get("pctile") is not None else f"{pe:.1f} vs median {hist['median']:.1f} ({rel:.2f}x)")

    # ---------------- Quality
    roe, roce = co("ROE"), co("ROCE")
    if roe_ttm is not None and (roe is None or roe < roe_ttm):
        roe = roe_ttm
    g, b = P["roe"]
    add("roe", "Quality", "ROE vs industry band", f">= {g}% good, >= {b}% ok", 1.3, band_hi(roe, g, b),
        "n/a" if roe is None else f"{roe:.1f}%" + (" (last 4 quarters' profit / equity)" if roe_ttm is not None and roe == roe_ttm else ""))
    g, b = P["roce"]
    add("roce", "Quality", "ROCE vs industry band", f">= {g}% good, >= {b}% ok", 1.3, band_hi(roce, g, b), "n/a" if roce is None else f"{roce:.1f}%")
    for key, nm, w in (("ROE", "ROE vs sector", 0.8), ("ROCE", "ROCE vs sector", 0.8), ("ROA", "ROA vs sector", 0.5)):
        c_, s_ = co(key), se(key)
        if key == "ROE" and roe_ttm is not None and (c_ is None or c_ < roe_ttm):
            c_ = roe_ttm
        got = None if c_ is None or s_ is None or s_ <= 0 else band_hi(c_ / s_, 1.0, 0.7)
        add(key.lower() + "_sector", "Quality", nm, ">= sector good, >= 0.7x sector ok", w, got,
            "n/a" if got is None else f"{c_:.1f}% vs sector {s_:.1f}%")
    qr, sq = co("Quick Ratio"), se("Quick Ratio")
    add("quick", "Quality", "Quick ratio (liquidity)", ">= 1.0 good, >= 0.8 ok", 0.5, band_hi(qr, 1.0, 0.8),
        "n/a" if qr is None else f"{qr:.2f}" + (f" (sector {sq:.2f})" if sq else ""))
    lte = d.get("liabilities_to_equity")
    add("lte", "Quality", "Total liabilities / equity", "<= 1.0 good, <= 2.0 ok (borrowings are not reported)", 0.8, band_lo(lte, 1.0, 2.0),
        "n/a" if lte is None else f"{lte:.2f}x")
    rev, pat = pl.get("Sales", []), pl.get("Net Profit", [])
    mg = [p_ / r_ * 100 if p_ is not None and r_ else None for r_, p_ in zip(rev, pat)] if len(rev) == len(pat) else []
    avg = lambda v: sum(v) / len(v) if v and all(x is not None for x in v) else None
    if len(mg) >= 8 and avg(mg[-3:]) is not None and avg(mg[-8:-5]) is not None:      # smoothed: the last 3 years against the 3 years ending five years earlier
        m1, m0 = avg(mg[-3:]), avg(mg[-8:-5])
        add("margin", "Quality", "Net margin trend (5 yrs)", ">= 0 pts good, >= -2 pts ok", 0.8, band_hi(m1 - m0, 0.0, -2.0),
            f"{m1:.1f}% (last 3-yr avg) vs {m0:.1f}% five years earlier ({m1 - m0:+.1f} pts)")
    elif len(rev) >= 4 and len(pat) >= 4 and all(rev[i] for i in (-4, -1)) and pat[-4] is not None and pat[-1] is not None:
        m0, m1 = pat[-4] / rev[-4] * 100, pat[-1] / rev[-1] * 100
        add("margin", "Quality", "Net margin trend (3 yrs)", ">= 0 pts good, >= -2 pts ok", 0.8, band_hi(m1 - m0, 0.0, -2.0),
            f"{m1:.1f}% vs {m0:.1f}% three years ago ({m1 - m0:+.1f} pts)")
    else:
        add("margin", "Quality", "Net margin trend (3 yrs)", ">= 0 pts good, >= -2 pts ok", 0.8, None, "n/a")
    if len(np_y) >= 4:
        n = min(10, len(np_y))
        win = np_y[-n:]
        prof = sum(1 for x in win if x > 0)
        drops = sum(1 for a_, c_ in zip(win, win[1:]) if a_ > 0 and c_ < 0.8 * a_)
        allow = n // 5                                         # 4 yrs: none; 10 yrs: two (a cycle or a bad year is not a verdict)
        got = 1.0 if prof == n and drops <= allow else 0.5 if prof >= n - 1 and drops <= allow + 1 else 0.0
        add("consistency", "Quality", f"Profit consistency ({n} yrs)", f"{n}/{n} profitable, at most {allow} drop(s) of over 20% good" if allow else f"{n}/{n} profitable, no >20% drop good", 1.0, got,
            f"{prof}/{n} profitable years, {drops} drop(s) > 20%")
    else:
        add("consistency", "Quality", "Profit consistency (4 yrs)", "4/4 profitable, no >20% drop good", 1.0, None, "n/a")
    roes = fairvalue._roe_history(D)
    if len(roes) >= 6:                                         # a multi-year median: one boom or bust year does not decide it
        g, b = P["roe"]
        med = statistics.median(roes[-10:])
        add("roe_hist", "Quality", f"ROE, {min(10, len(roes))}-yr median", f">= {g}% good, >= {b}% ok", 0.8, band_hi(med, g, b),
            f"median {med:.1f}% (range {min(roes[-10:]):.1f}% to {max(roes[-10:]):.1f}%)")

    # ---------------- Growth
    g, b = P["scagr"]
    add("sales_cagr", "Growth", "Sales growth, 3-yr CAGR", f">= {g}% good, >= {b}% ok", 1.0, band_hi(d.get("revenue_cagr_3y"), g, b),
        fmt(d.get("revenue_cagr_3y"), "%"))
    g, b = P["pcagr"]
    add("profit_cagr", "Growth", "Profit growth, 3-yr CAGR", f">= {g}% good, >= {b}% ok", 1.3, band_hi(pg, g, b), fmt(pg, "%"))
    cg = lambda v, k: core.cagr(v[-1 - k], v[-1], k) if len(v) > k and v[-1 - k] is not None and v[-1] is not None else None
    for k, w_s, w_p in ((5, 0.5, 0.8), (10, 0.4, 0.6)):
        for key, lab, ser, band, w in ((f"sales_cagr{k}", f"Sales growth, {k}-yr CAGR", rev, P["scagr"], w_s), (f"profit_cagr{k}", f"Profit growth, {k}-yr CAGR", pat, P["pcagr"], w_p)):
            v = cg(ser, k)
            if v is not None:
                add(key, "Growth", lab, f">= {band[0]}% good, >= {band[1]}% ok", w, band_hi(v, *band), fmt(v, "%"))
    nq = [x for x in q.get("Net Profit", []) if x is not None]
    if len(nq) >= 4:
        s4, last_q = sum(nq[-4:]), nq[-1]
        got = 1.0 if s4 > 0 and last_q > 0 else 0.5 if s4 > 0 else 0.0
        add("qtr_profit", "Growth", "Last 4 quarters: profit positive", "4-qtr total > 0 and latest quarter > 0", 0.7, got,
            f"4-qtr profit Rs {s4:,.0f} Cr; latest quarter Rs {last_q:,.0f} Cr")
    else:
        add("qtr_profit", "Growth", "Last 4 quarters: profit positive", "4-qtr total > 0 and latest quarter > 0", 0.7, None, "n/a")

    # ---------------- Cash
    cfo_all = [x for x in cf.get("Cash from Operating Activity", []) if x is not None]
    if len(cfo_all) >= 3 and len(np_y) >= 3:
        k = 5 if len(cfo_all) >= 5 and len(np_y) >= 5 else 3                  # five years when the longer history is there: one lumpy year matters less
        cs, ns = sum(cfo_all[-k:]), sum(np_y[-k:])
        if ns <= 0:
            got, val = (0.5 if cs > 0 else 0.0), f"{k}-yr profit <= 0; CFO Rs {cs:,.0f} Cr"
        else:
            got, val = band_hi(cs / ns, 0.9, 0.6), f"{cs / ns:.2f}x ({k}-yr CFO {cs:,.0f} / profit {ns:,.0f} Cr)"
        add("cfo", "Cash", "Operating cash flow vs profit", ">= 0.9x good, >= 0.6x ok", 1.3, got, val)
        m = min(10, len(cfo_all)) if len(cfo_all) >= 8 else 4
        win = cfo_all[-m:]
        pos = sum(1 for x in win if x > 0)
        add("cfo_pos", "Cash", "Operating cash flow positive", f"positive in {m} of {m} yrs good, {m - 1} of {m} ok", 0.8,
            1.0 if pos >= len(win) and len(win) >= 4 else 0.5 if pos >= len(win) - 1 and pos >= 3 else 0.0, f"positive in {pos} of last {len(win)} years")
        c2, p2 = core.cash_recent(cfo_all, np_y)
        if c2 is not None and k > 2:                              # only adds information when the main check averages more years
            add("cfo_recent", "Cash", "Operating cash flow vs profit, last 2 yrs", ">= 0.9x good, >= 0.6x ok", 0.6, band_hi(c2 / p2, 0.9, 0.6),
                f"{c2 / p2:.2f}x (CFO {c2:,.0f} / profit {p2:,.0f} Cr)")
    else:
        add("cfo", "Cash", "Operating cash flow vs profit", ">= 0.9x good, >= 0.6x ok", 1.3, None, "n/a")
        add("cfo_pos", "Cash", "Operating cash flow positive", "positive in 4 of 4 yrs good, 3 of 4 ok", 0.8, None, "n/a")
    cfi = [x for x in cf.get("Cash from Investing Activity", []) if x is not None]
    if cfo_all and cfi:
        net = cfo_all[-1] + cfi[-1]
        add("cover", "Cash", "Operating cash covers investing (FCF proxy)", "CFO + investing >= 0 good, >= -25% of CFO ok", 0.5,
            1.0 if net >= 0 else 0.5 if cfo_all[-1] > 0 and net >= -0.25 * cfo_all[-1] else 0.0,
            f"CFO {cfo_all[-1]:,.0f} + investing {cfi[-1]:,.0f} = {net:,.0f} Cr (capex is not reported separately)")
    else:
        add("cover", "Cash", "Operating cash covers investing (FCF proxy)", "CFO + investing >= 0 good", 0.5, None, "n/a")

    # ---------------- Piotroski-style improvement score: nine yes/no signals are the standard; the ones this data can answer are used
    ta = [x for x in bs.get("Total Assets", [])]
    rv = pl.get("Sales", [])
    sig = []
    L = lambda v: v[-1] if v else None
    def _two(v):
        v = [x for x in v]
        return (v[-2], v[-1]) if len(v) >= 2 and v[-1] is not None and v[-2] is not None else None
    if len(np_y) >= 2:
        sig.append(("profit positive", np_y[-1] > 0))
    if len(cfo_all) >= 1:
        sig.append(("operating cash flow positive", cfo_all[-1] > 0))
        if np_y:
            sig.append(("cash flow above profit", cfo_all[-1] > np_y[-1]))
    if len(ta) >= 2 and len(pl.get("Net Profit", [])) == len(ta) and _two(ta) and _two(pl["Net Profit"]) and ta[-2] and ta[-1]:
        n0, n1 = pl["Net Profit"][-2], pl["Net Profit"][-1]
        sig.append(("return on assets rising", n1 / ta[-1] > n0 / ta[-2]))
    if len(rv) == len(pl.get("Net Profit", [])) and _two(rv) and _two(pl["Net Profit"]) and rv[-1] and rv[-2]:
        sig.append(("net margin rising", pl["Net Profit"][-1] / rv[-1] > pl["Net Profit"][-2] / rv[-2]))
        if len(ta) == len(rv) and ta[-1] and ta[-2]:
            sig.append(("asset turnover rising", rv[-1] / ta[-1] > rv[-2] / ta[-2]))
    ltd = [x for x in (bs.get("Borrowings") or [])]
    if _two(ltd):
        sig.append(("borrowings not higher", ltd[-1] <= ltd[-2]))
    if len(sig) >= 5:
        k_ = sum(1 for _, ok in sig if ok)
        add("fscore", "Quality", "Improvement signals (Piotroski-style)", ">= 80% of signals good, >= 60% ok", 0.8, band_hi(k_ / len(sig), 0.8, 0.6),
            f"{k_} of {len(sig)} met" + (" (not: " + ", ".join(n_.replace(" rising", "").replace(" not higher", "").replace(" positive", "") for n_, ok in sig if not ok) + ")" if k_ < len(sig) else ""))
    else:
        add("fscore", "Quality", "Improvement signals (Piotroski-style)", ">= 80% of signals good, >= 60% ok", 0.8, None, "n/a")

    # ---------------- Ownership
    pr = [x for x in sh.get("Promoters", []) if x is not None]
    if len(pr) >= 3:
        dlt = pr[-1] - pr[0]
        add("promo", "Ownership", "Promoter holding stable", ">= -0.5 pt good, >= -2 ok (over the period)", 0.7, band_hi(dlt, -0.5, -2.0),
            f"{pr[-1]:.1f}% ({dlt:+.1f} pts over {len(pr)} quarters)")
    else:
        add("promo", "Ownership", "Promoter holding stable", ">= -0.5 pt good, >= -2 ok", 0.7, None, "n/a")
    inst = [sum(v) for v in zip(*[sh[k] for k in ("FIIs", "DIIs", "Mutual Funds") if k in sh and len(sh[k]) == len(pr)])] if pr and any(k in sh for k in ("FIIs", "DIIs", "Mutual Funds")) else []
    if len(inst) >= 3:
        dlt = inst[-1] - inst[0]
        add("inst", "Ownership", "Institutional holding trend", ">= 0 pt good, >= -1.5 ok", 0.5, band_hi(dlt, 0.0, -1.5),
            f"FII+DII+MF {inst[-1]:.1f}% ({dlt:+.1f} pts over {len(inst)} quarters)")
    else:
        add("inst", "Ownership", "Institutional holding trend", ">= 0 pt good, >= -1.5 ok", 0.5, None, "n/a")

    # ---------------- longer-history, borrowing and cash-flow checks, when the second source supplied the full tables
    topped = 0
    sx = D.get("sx")
    if sx:
        try:
            extra = core.score_fundamental(dict(sx, cls_text=D["cls_text"]))["checks"]
        except Exception:
            extra = []
        have = {c["key"] for c in checks}
        for c in extra:
            if c["key"] in core.TOPUP_KEYS and c["key"] not in have and c["got"] is not None and c["key"] not in skip:
                checks.append(c)
                topped += 1

    # ---------------- info (not scored)
    last_div = next((a for a in D.get("actions") or [] if a.get("name") == "Dividend" and a.get("amount")), None)
    if last_div:
        info["Latest dividend"] = f"Rs {last_div['amount']:g} per share (ex-date {last_div.get('expiry_date')})"
    info["Data window"] = f"{len(D['ph'])} financial years, {len(D['qh'])} quarters"
    if not topped:
        info["Not available"] = "borrowings, capex, interest cost, EBITDA, pledge" + ("" if D.get("pe_hist") else ", P/E history")

    if turnaround:
        notes.append(f"Turnaround: the last full year shows no profit, but the last four quarters earned Rs {ttm_np:,.0f} Cr together, so the company is scored as profitable. "
                     "Ratios reported for the full year (ROE, ROCE, growth) still carry the weaker year and may lag; ROE uses the last four quarters.")
        info["Profit, last 4 quarters"] = f"Rs {ttm_np:,.0f} Cr"

    # ---------------- freshness and verdict
    qh = D.get("qh") or []
    qend = core.parse_quarter_end(qh[-1]) if qh else None
    age = (today - qend).days if qend else None
    if age is not None and age > CFG["stale_q_days"]:
        notes.append(f"Data may be stale: latest reported quarter ({qh[-1]}) ended {age} days ago; a newer result may be due.")
    if topped:
        yrs = len(D["ph"])
        notes.append(f"Scored on {yrs} years of annual results{' (growth, consistency, margins and returns are judged over 5 to 10 years)' if yrs >= 8 else ''}, 4 quarters and "
                     f"sector-relative valuation, plus {topped} longer-history, borrowing and cash-flow check(s) from supplementary public filings.")
    else:
        notes.append("Scored on the last 4 years of annual results, 4 quarters and sector-relative valuation. Checks that need longer history or "
                     "borrowings/capex are not scored.")

    ev = [c for c in checks if c["got"] is not None]
    wtot, wev = sum(c["w"] for c in checks), sum(c["w"] for c in ev)
    pct = sum(c["w"] * c["got"] for c in ev) / wev if wev else 0.0
    need = CFG["min_eval_fin"] if P["fin"] else MIN_EVAL
    coverage_ok = len(ev) >= need and wtot > 0 and wev / wtot >= MIN_WEIGHT_COV \
        and all(any(c["group"] == g and c["got"] is not None for c in checks) for g in ("Quality", "Growth", "Valuation"))
    nonval = [c for c in ev if c["group"] != "Valuation"]
    qpct = sum(c["w"] * c["got"] for c in nonval) / sum(c["w"] for c in nonval) if nonval else 0.0
    val = [c for c in ev if c["group"] == "Valuation"]
    val_pct = sum(c["w"] * c["got"] for c in val) / sum(c["w"] for c in val) if val else None
    rich = len(val) >= 2 and val_pct is not None and val_pct <= 0.34
    level = "strong" if pct >= 0.70 else "mixed" if pct >= 0.45 else "weak"
    capped = False
    if loss and level == "strong":
        level, capped = "mixed", True
        notes.append("Loss-making: verdict capped at MIXED.")
    if rich and level == "strong":
        level, capped = "quality_exp", True
        notes.append("Quality and growth score well but valuation is rich: reclassified from STRONG to QUALITY, EXPENSIVE.")
    elif rich and level == "mixed" and qpct >= 0.70:
        level = "quality_exp"
    if coverage_ok and age is not None and age > CFG["max_q_age_days"]:
        level = "insufficient"
        notes.append(f"The latest results on file are for {qh[-1]} ({age} days old): too old to judge the business, so no verdict. Score shown for reference only.")
    elif not coverage_ok:
        level = "insufficient"
        notes.append(f"Only {len(ev)} of {len(checks)} checks have data (need {need}+ covering at least {int(MIN_WEIGHT_COV * 100)}% of the weight): "
                     f"no verdict. Score shown for reference only.")
    label = {"strong": "STRONG", "quality_exp": "QUALITY, EXPENSIVE", "mixed": "MIXED", "weak": "WEAK", "insufficient": "INSUFFICIENT DATA"}[level]
    if level in ("mixed", "weak") and qpct < 0.45:
        label = "WEAK QUALITY"
    if P["note"]:
        notes.append(P["note"])
    if P["fin"]:
        have_bank = [k for k in ("gnpa", "nnpa", "dep") if any(c["key"] == k for c in checks)]
        miss = [n for k, n in (("gnpa", "gross NPA"), ("nnpa", "net NPA"), ("dep", "deposit growth")) if k not in have_bank]
        notes.append("Financial company: ROCE, liquidity and cash-flow checks are skipped as not meaningful"
                     + (f"; {', '.join(miss)} not available" if miss else "") + ". Treat as partial coverage.")
    skipped = len(checks) - len(ev)
    if skipped and level != "insufficient":
        notes.append(f"{skipped} check(s) had no data and are excluded from the score.")
    sector_compare = [{"metric": m, "company": co(m), "sector": se(m), "lower_is_better": m in ("P/E", "P/B", "EV/EBITDA")}
                      for m in ("P/E", "P/B", "EV/EBITDA", "ROE", "ROCE", "ROA", "Quick Ratio") if co(m) is not None]
    lines = lambda key: [x for x in pl.get(key, [])]
    financials = {"years": D["ph"], "revenue": lines("Sales"), "profit": lines("Net Profit"), "eps": lines("EPS in Rs"),
                  "quarters": D["qh"], "q_revenue": q.get("Sales", []), "q_profit": q.get("Net Profit", [])}
    holders = {"periods": D.get("shh") or [], "rows": {k: v for k, v in sh.items()}}
    return {"sector_compare": sector_compare, "financials": financials, "holders": holders, "sector": D.get("cls_text"),
            "available": True, "basis": D["basis"], "profile": P["label"], "profile_key": P["key"], "industry": D["cls_text"],
            "pct": round(pct * 100), "quality_pct": round(qpct * 100), "evaluated": len(ev), "applicable": len(checks),
            "level": level, "label": label, "rich": rich, "capped": capped, "loss_making": loss, "partial": P["fin"],
            "checks": checks, "info": info, "failing": [c["name"] for c in checks if c["got"] == 0.0], "notes": notes,
            "data_age_days": age, "latest_quarter": qh[-1] if qh else None, "about": D.get("about"), "mcap_cr": D.get("mcap_cr"), "source": "upstox",
            "fair_value": None if not fairvalue.enabled() else _fair_value(D) if age is None or age <= FAIR_VALUE_MAX_AGE_DAYS else {"reason": f"The latest results on file are for {qh[-1]}, too old to work out a fair value."}}
