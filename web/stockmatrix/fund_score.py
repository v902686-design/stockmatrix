"""Fundamental scorecard built for what Upstox actually provides: 4 financial years, 4 quarters, 4 shareholding quarters,
company-vs-sector ratios.  Same result shape as core.score_fundamental, so the UI, composite rank and strategies are unchanged.

Rules of the road: nothing is estimated.  A check whose input is missing is N/A and drops out of the score; if too little
remains the verdict is INSUFFICIENT DATA.  Industry bands (ROE, ROCE, growth) come from core's sector profiles; valuation is
judged against the *sector's own* P/E, P/B and EV/EBITDA that Upstox supplies, plus the profile's absolute P/E band.
"""
from datetime import datetime

from . import core
from .core import CFG, IST, band_hi, band_lo, status

MIN_EVAL = 8                       # at least this many checks must have data
MIN_WEIGHT_COV = 0.55


def _rel(company, sector, good, ok):
    """Lower is better relative to the sector: <= good x sector -> 1, <= ok x sector -> 0.5, else 0."""
    if company is None or not sector or sector <= 0:
        return None
    return band_lo(company / sector, good, ok)


def _last(v):
    return next((x for x in reversed(v or []) if x is not None), None)


def score(D, today=None):
    today = today or datetime.now(IST).date()
    sr = D.get("sector_ratios") or {}
    d = D.get("derived") or {}
    pl, q, bs, cf, sh = D["pl"], D["q"], D["bs"], D["cf"], D["sh"]
    is_fin = any(k.lower().startswith("financing profit") for k in pl)
    P = core.get_profile(core.pick_profile(D["cls_text"], is_fin))
    skip = P["skip"]
    checks, notes, info = [], [], {}

    def add(key, group, name, rule, w, got, value):
        if key in skip:
            return
        checks.append({"key": key, "group": group, "name": name, "rule": rule, "w": w, "got": got,
                       "status": status(got), "passed": None if got is None else got >= 0.999, "value": value})

    co = lambda n: (sr.get(n) or {}).get("company")
    se = lambda n: (sr.get(n) or {}).get("sector")
    fmt = lambda x, s="": "n/a" if x is None else f"{x:.2f}{s}"

    np_y = [x for x in pl.get("Net Profit", []) if x is not None]
    np_now = _last(np_y)
    pe, loss = co("P/E"), (np_now is not None and np_now <= 0)
    if pe is not None and pe <= 0:
        loss = True

    # ---------------- Valuation
    if loss:
        add("pe_sector", "Valuation", "P/E vs sector", "<= 0.8x sector good, <= 1.2x ok", 1.2, 0.0, "loss-making: fails")
    else:
        add("pe_sector", "Valuation", "P/E vs sector", "<= 0.8x sector good, <= 1.2x ok", 1.2, _rel(pe, se("P/E"), 0.8, 1.2),
            "n/a" if pe is None or not se("P/E") else f"{pe:.1f} vs sector {se('P/E'):.1f} ({pe / se('P/E'):.2f}x)")
    g, b = P["pe"]
    if loss:
        add("pe_abs", "Valuation", "P/E vs industry band", f"<= {g} good, <= {b} ok", 0.8, 0.0, "loss-making: fails")
    else:
        add("pe_abs", "Valuation", "P/E vs industry band", f"<= {g} good, <= {b} ok", 0.8, band_lo(pe, g, b), "n/a" if pe is None else f"{pe:.1f}")
    add("pb_sector", "Valuation", "P/B vs sector", "<= 0.8x sector good, <= 1.2x ok", 0.6, _rel(co("P/B"), se("P/B"), 0.8, 1.2),
        "n/a" if not co("P/B") or not se("P/B") else f"{co('P/B'):.2f} vs sector {se('P/B'):.2f}")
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

    # ---------------- Quality
    roe, roce = co("ROE"), co("ROCE")
    g, b = P["roe"]
    add("roe", "Quality", "ROE vs industry band", f">= {g}% good, >= {b}% ok", 1.3, band_hi(roe, g, b), "n/a" if roe is None else f"{roe:.1f}%")
    g, b = P["roce"]
    add("roce", "Quality", "ROCE vs industry band", f">= {g}% good, >= {b}% ok", 1.3, band_hi(roce, g, b), "n/a" if roce is None else f"{roce:.1f}%")
    for key, nm, w in (("ROE", "ROE vs sector", 0.8), ("ROCE", "ROCE vs sector", 0.8), ("ROA", "ROA vs sector", 0.5)):
        c_, s_ = co(key), se(key)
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
    if len(rev) >= 4 and len(pat) >= 4 and all(rev[i] for i in (-4, -1)) and pat[-4] is not None and pat[-1] is not None:
        m0, m1 = pat[-4] / rev[-4] * 100, pat[-1] / rev[-1] * 100
        add("margin", "Quality", "Net margin trend (3 yrs)", ">= 0 pts good, >= -2 pts ok", 0.8, band_hi(m1 - m0, 0.0, -2.0),
            f"{m1:.1f}% vs {m0:.1f}% three years ago ({m1 - m0:+.1f} pts)")
    else:
        add("margin", "Quality", "Net margin trend (3 yrs)", ">= 0 pts good, >= -2 pts ok", 0.8, None, "n/a")
    if len(np_y) >= 4:
        prof = sum(1 for x in np_y[-4:] if x > 0)
        drops = sum(1 for a, c in zip(np_y[-4:], np_y[-3:]) if a > 0 and c < 0.8 * a)
        got = 1.0 if prof == 4 and drops == 0 else 0.5 if prof >= 3 and drops <= 1 else 0.0
        add("consistency", "Quality", "Profit consistency (4 yrs)", "4/4 profitable, no >20% drop good", 1.0, got,
            f"{prof}/4 profitable years, {drops} drop(s) > 20%")
    else:
        add("consistency", "Quality", "Profit consistency (4 yrs)", "4/4 profitable, no >20% drop good", 1.0, None, "n/a")

    # ---------------- Growth
    g, b = P["scagr"]
    add("sales_cagr", "Growth", "Sales growth, 3-yr CAGR", f">= {g}% good, >= {b}% ok", 1.0, band_hi(d.get("revenue_cagr_3y"), g, b),
        fmt(d.get("revenue_cagr_3y"), "%"))
    g, b = P["pcagr"]
    add("profit_cagr", "Growth", "Profit growth, 3-yr CAGR", f">= {g}% good, >= {b}% ok", 1.3, band_hi(pg, g, b), fmt(pg, "%"))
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
        cs, ns = sum(cfo_all[-3:]), sum(np_y[-3:])
        if ns <= 0:
            got, val = (0.5 if cs > 0 else 0.0), f"3-yr profit <= 0; CFO Rs {cs:,.0f} Cr"
        else:
            got, val = band_hi(cs / ns, 0.9, 0.6), f"{cs / ns:.2f}x (3-yr CFO {cs:,.0f} / profit {ns:,.0f} Cr)"
        add("cfo", "Cash", "Operating cash flow vs profit", ">= 0.9x good, >= 0.6x ok", 1.3, got, val)
        pos = sum(1 for x in cfo_all[-4:] if x > 0)
        add("cfo_pos", "Cash", "Operating cash flow positive", "positive in 4 of 4 yrs good, 3 of 4 ok", 0.8,
            1.0 if pos >= len(cfo_all[-4:]) and len(cfo_all[-4:]) >= 4 else 0.5 if pos >= 3 else 0.0, f"positive in {pos} of last {len(cfo_all[-4:])} years")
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
        info["Not available"] = "borrowings, capex, interest cost, EBITDA, P/E history, pledge"

    # ---------------- freshness and verdict
    qh = D.get("qh") or []
    qend = core.parse_quarter_end(qh[-1]) if qh else None
    age = (today - qend).days if qend else None
    if age is not None and age > CFG["stale_q_days"]:
        notes.append(f"Data may be stale: latest reported quarter ({qh[-1]}) ended {age} days ago; a newer result may be due.")
    if topped:
        notes.append(f"Scored on the last 4 years of annual results, 4 quarters and sector-relative valuation, plus {topped} longer-history, "
                     f"borrowing and cash-flow check(s) from supplementary public filings.")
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
    if not coverage_ok:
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
            "data_age_days": age, "latest_quarter": qh[-1] if qh else None, "about": D.get("about"), "mcap_cr": D.get("mcap_cr"), "source": "upstox"}
