"""Fair value: ONE cycle-adjusted per-share value, from three weighted methods, with a stated confidence.  An estimate with stated assumptions, not a price
target.  The earlier version averaged four methods that read today's earnings, so a cyclical company at peak profit (a refiner, a metals or cement
company) was valued as if the peak would last.  Every method here reads NORMALISED numbers: the average of up to five years, not the latest year.

Per-share anchors come from the statements, not the live price, so the estimate does not chase the market:
    shares (crore) = latest annual profit / latest annual EPS          book value per share = latest total equity / shares
    ROE of a year  = that year's profit / the average of its opening and closing equity

Methods and weights (a method is left out when its inputs are missing; the weights of the rest are scaled to add up to 1):
  1. Justified P/B   50%   BVPS x (normalised ROE - g) / (Ke - g)                    Ke 12.5%, g 5%, normalised ROE = average of up to 5 years
  2. Normalised P/E  35%   normalised EPS x the stock's own median P/E                normalised EPS = average of up to 5 years (see below);
                                                                                      the median leaves out distortion years (EPS below 60% or above 150% of the average)
  3. EV/EBITDA       15%   (mid-cycle EBITDA x multiple - net debt) / shares           needs EBITDA and borrowings, which not every data source has;
                                                                                      multiple 5.75x for cyclicals (the middle of a conservative 5x-6.5x PSU-refining band)
  Banks and finance companies: P/B 65% and P/E 35% (EBITDA and net debt do not apply).
  Normalised EPS: for a CYCLICAL sector (profile "cyclical": energy, metals, cement, chemicals ...) it is the plain average.  For any other sector the
  average is brought forward at the company's own trend growth (capped at 20% a year) and never above what it earns now, so a steady compounder is not
  valued on years that are long gone.

The single value is the weighted mean.  Two cases show the spread: CAUTIOUS (ROE and EPS without the best year, Ke +0.5 point, the 25th percentile P/E, the
EV/EBITDA multiple -0.75) and OPTIMISTIC (Ke -0.5 point, the 75th percentile P/E, multiple +0.75).  Confidence: High = the method values agree within 1.25x
and there are 4+ years of history; Medium within 1.6x; otherwise Low.  Fewer than 4 years of history, or a profit margin well above the company's own
history, each lowers it one step.  Loss-making companies, and fewer than two usable methods, give no estimate.

estimate(D)                               from a scored fundamentals layout -> {'inputs', 'base'} or {'reason'}
value(inputs, rate, terminal, roe)        pure recompute used by estimate and the what-if panel (rate, terminal and roe in the units below)
view(fv, price)                           adds where the price sits against the value
facts(fv)                                 what a Standard account may see: the multiples, with no value

Technical research for education, not personal advice.
"""
import os
import statistics

def enabled():
    """The fair value is switched off until its logic is finalised: nothing is calculated, stored or shown.  Set STOCKMATRIX_FAIR_VALUE=1 to turn it back on."""
    return os.environ.get("STOCKMATRIX_FAIR_VALUE", "0").strip() == "1"


VERSION = 12
KE, G = 0.125, 0.05
WEIGHTS_BY = {"cyclical": {"book": 0.50, "pe": 0.35, "ev": 0.15},          # normalise over the cycle: balance sheet first
              "stable": {"book": 0.40, "pe": 0.45, "ev": 0.15},             # a steady earner: earnings first
              "asset_heavy": {"book": 0.40, "pe": 0.30, "ev": 0.30},        # utilities, infrastructure: the assets and debt matter most
              "financial": {"book": 0.65, "pe": 0.35},                      # banks and finance: EBITDA and net debt do not apply
              "growth": {"grow": 0.85, "book": 0.15}}                       # a compounder: where earnings will be, discounted back
KIND_LABEL = {"cyclical": "Cyclical company: valued on averages over the cycle", "stable": "Steady company: valued on normalised earnings and book value",
              "asset_heavy": "Asset-heavy company (utility / infrastructure): book value and debt carry more weight",
              "financial": "Bank / finance company: valued on book value and earnings", "growth": "Growth company: valued on earnings three years out, discounted"}
NAMES = {"book": "Justified price-to-book", "pe": "Normalised P/E", "ev": "EV/EBITDA cross-check", "grow": "Earnings in 3 years, discounted"}
EV_MULT, EV_BAND = {"commodity": 5.75, "cyclical": 10.0, "asset_heavy": 8.0}, 0.75
COMMODITY = ("oil", "petro", "refiner", "coal", "steel", "metal", "mining", "aluminium", "fertili", "sugar")        # price-takers: the strict multiples apply; other cyclicals (cement, chemicals ...) get the looser ones
GROWTH_MIN_CAGR, GROWTH_MIN_ROE, GROWTH_CAP, GROWTH_FLOOR, HORIZON, EXIT_FACTOR = 0.12, 15.0, 0.18, 0.08, 3, 0.85
PEG_CAP = 2.0                                                  # the exit P/E is never above 2 x the growth rate in % (18% growth -> 36x), whatever the stock has been paid before
EV_DEFAULT = 9.0
CYCLICAL_PE_CAP, CYCLICAL_PE_CAP_OTHER = 10.0, 20.0                                         # a commodity cyclical is not paid more than this on average earnings (the cycle-adjusted analysis uses 8.5x-9.5x)
MAX_YEARS, MIN_YEARS = 10, 3
IMPLAUSIBLE, WIDE_GAP = 5.0, 2.0                                             # price / value beyond this either way: the inputs are not trustworthy
NEAR = 0.10                                                   # the price is "near" the value within +/-10%


def _last(v):
    return next((x for x in reversed(v or []) if x is not None), None)


def _cl(x, lo, hi):
    return max(lo, min(hi, x))


def _r(x, d=2):
    return None if x is None else round(float(x), d)


def _mean(v):
    return sum(v) / len(v) if v else None


def _without_best(v):
    """The average without the best year (all years when fewer than four, since dropping one would leave too little)."""
    return _mean(sorted(v)[:-1]) if len(v) >= 4 else _mean(v)


# ------------------------------------------------------------------------------------------------ inputs from a scored layout
def _roe_history(D):
    """Annual ROE in %, oldest first: profit / the average of opening and closing total equity.  Years are matched by period label, else by position."""
    pl, bs = D.get("pl") or {}, D.get("bs") or {}
    pat, eq = pl.get("Net Profit") or [], bs.get("Equity Capital") or []
    ph, bh = D.get("ph") or [], D.get("bh") or []
    if ph and bh and len(ph) == len(pat) and len(bh) == len(eq):
        eqd = dict(zip(bh, eq))
        pairs = [(p, eqd.get(h)) for p, h in zip(pat, ph)]
    elif len(pat) == len(eq):
        pairs = list(zip(pat, eq))
    else:
        n = min(len(pat), len(eq))
        pairs = list(zip(pat[-n:], eq[-n:])) if n else []
    out, prev = [], None
    for p, e in pairs:
        if p is not None and e and e > 0:
            base = (e + prev) / 2 if prev and prev > 0 else e
            out.append(p / base * 100)
        prev = e if e else prev
    return out[-MAX_YEARS:]


def inputs_from(D):
    """The normalised per-share anchors the methods need, or {'reason': text} when the company cannot be valued this way."""
    pl, q, bs = D.get("pl") or {}, D.get("q") or {}, D.get("bs") or {}
    sr, top = D.get("sector_ratios") or {}, D.get("top") or {}
    from . import fundamentals
    np_y, eps_y = pl.get("Net Profit") or [], pl.get("EPS in Rs") or []
    eps_y = fundamentals.split_adjusted_eps(np_y, eps_y)                         # EPS of older years restated after a bonus or split
    shares = next((n / e for n, e in zip(reversed(np_y), reversed(eps_y)) if n and e and n > 0 and e > 0), None)       # crore shares
    if not shares:
        return {"reason": "Not enough annual profit and EPS data to work out per-share values."}
    qn = (q.get("Net Profit") or [])[-4:]
    ttm = (sum(qn) / shares) if len(qn) == 4 and all(x is not None for x in qn) else _last(eps_y)
    if ttm is None or ttm <= 0:
        return {"reason": "Loss-making over the latest period: earnings-based values do not apply."}
    is_fin = any(k.lower().startswith("financing profit") for k in pl)
    from . import core                                                       # local import: core is heavy and only needed here
    pkey = core.pick_profile(D.get("cls_text"), is_fin)
    cyclical = pkey == "cyclical"
    eps_h = [e for e in eps_y if e is not None][-MAX_YEARS:]
    roe_h = _roe_history(D)
    eps_n = None
    if len(eps_h) >= MIN_YEARS:
        mean = _mean(eps_h)
        trend = _cl((eps_h[-1] / eps_h[0]) ** (1 / (len(eps_h) - 1)) - 1, 0.0, 0.20) if eps_h[0] > 0 and eps_h[-1] > 0 else 0.0
        eps_n = mean if cyclical else min(mean * (1 + trend) ** ((len(eps_h) - 1) / 2), ttm)
        eps_low = _without_best(eps_h) if cyclical else eps_n * 0.85
    reported_roe = (top.get("ROE") or [None])[0]
    if len(roe_h) >= MIN_YEARS:
        if cyclical:                                                         # the median ignores the boom years that lift an average
            roe_n, roe_src = statistics.median(roe_h), f"median of the last {len(roe_h)} years"
        else:
            roe_n, roe_src = _mean(roe_h), f"average of the last {len(roe_h)} years"
        roe_low = min(_without_best(roe_h), roe_n)
    elif reported_roe is not None:
        roe_n, roe_low, roe_src = reported_roe, reported_roe * 0.85, "reported ROE (too few years of history to average)"
    else:
        roe_n = roe_low = None
        roe_src = None
    if eps_n is None:                                                        # too little EPS history: fall back to what it earns now, flagged
        eps_n, eps_low = ttm, ttm * 0.85
    equity = _last(bs.get("Equity Capital"))
    hist = D.get("pe_hist") or {}
    sector_pe = (sr.get("P/E") or {}).get("sector")
    clean = bool(cyclical and hist.get("median_clean"))
    sfx = "_clean" if clean else ""
    if hist.get("median"):
        pe = {"median": hist.get(f"median{sfx}"), "p25": hist.get(f"p25{sfx}"), "p75": hist.get(f"p75{sfx}"), "years": hist.get("years"),
              "basis": "own median P/E without distortion years" if clean else "own median P/E"}
    elif sector_pe and sector_pe > 0:
        pe = {"median": sector_pe, "p25": sector_pe * 0.8, "p75": sector_pe * 1.2, "years": None, "basis": "sector P/E (no history of its own)"}
    else:
        pe = None
    commodity = bool(cyclical and any(w in (D.get("cls_text") or "").lower() for w in COMMODITY))
    kind_for_ev = ("commodity" if commodity else "cyclical") if cyclical else "asset_heavy" if pkey in ("utility", "infra") else ""
    pl_op, bs_b = pl.get("Operating Profit") or [], bs.get("Borrowings") or []
    ebitda = _mean([x for x in pl_op if x is not None][-MAX_YEARS:]) if not is_fin and len([x for x in pl_op if x is not None]) >= MIN_YEARS else None
    debt = _last(bs_b)
    ev = {"ebitda": _r(ebitda, 1), "net_debt": _r(debt - (_last(bs.get("Cash Equivalents")) or 0), 1) if debt is not None else None,
          "multiple": EV_MULT.get(kind_for_ev, EV_DEFAULT)} if ebitda and debt is not None else None
    sales = pl.get("Sales") or []
    margins = [n / s for n, s in zip(np_y, sales) if n is not None and s]
    peak = len(margins) >= 3 and margins[-1] > 1.4 * statistics.median(margins[:-1]) > 0
    cagr = None
    if len(eps_h) >= 4 and eps_h[0] > 0 and eps_h[-1] > 0:
        k = min(5, len(eps_h) - 1)
        cagr = (eps_h[-1] / eps_h[-1 - k]) ** (1 / k) - 1 if eps_h[-1 - k] > 0 else None
    kind = "financial" if is_fin else "cyclical" if cyclical else "asset_heavy" if pkey in ("utility", "infra") else \
        "growth" if (cagr is not None and cagr >= GROWTH_MIN_CAGR and (roe_n or 0) >= GROWTH_MIN_ROE and ttm >= eps_h[-1] * 0.9) else "stable"
    growth = _cl(cagr, GROWTH_FLOOR, GROWTH_CAP) if cagr is not None else GROWTH_FLOOR
    return {"kind": kind, "growth": _r(growth, 4), "eps_cagr": _r(cagr, 4), "shares": _r(shares, 3), "eps_now": _r(ttm, 2), "eps_basis": "last four quarters" if len(qn) == 4 and all(x is not None for x in qn) else "latest financial year",
            "eps_norm": _r(eps_n, 2), "eps_low": _r(eps_low, 2), "eps_years": len(eps_h),
            "bvps": _r(equity / shares, 2) if equity else None, "roe_norm": _r(roe_n, 2), "roe_low": _r(roe_low, 2), "roe_years": len(roe_h), "roe_source": roe_src,
            "pe": pe, "pe_now": (top.get("Stock P/E") or [None])[0], "sector_pe": sector_pe, "ev": ev, "cyclical": cyclical, "commodity": commodity, "is_fin": is_fin, "peak_risk": bool(peak)}


# ------------------------------------------------------------------------------------------------ the methods
def _exit_pe(median, g1):
    """The P/E a growth company is valued at in three years: 85% of its own median, but not above PEG_CAP x its growth rate."""
    return min(median * EXIT_FACTOR, PEG_CAP * g1 * 100)


def _methods(i, ke, g, roe, eps, pe_mult, ev_shift, g1=None):
    """{'book','pe','ev'} (or 'grow' for a growth company): the per-share value of each method that has its inputs, for one set of assumptions."""
    out = {}
    growth = i.get("kind") == "growth"
    if i.get("bvps") and roe is not None and ke > g:
        out["book"] = i["bvps"] * max(0.3, (_cl(roe, 3.0, 40.0) / 100 - g) / (ke - g))
    if growth:
        if i.get("eps_now") and pe_mult and g1 is not None:
            out["grow"] = i["eps_now"] * (1 + g1) ** HORIZON * _exit_pe(pe_mult, g1) / (1 + ke) ** HORIZON
        return out
    if eps and eps > 0 and pe_mult:
        out["pe"] = eps * pe_mult
    ev = i.get("ev")
    if ev and not i.get("is_fin") and i.get("shares"):
        v = (ev["ebitda"] * (ev["multiple"] + ev_shift) - (ev["net_debt"] or 0)) / i["shares"]
        if v > 0:
            out["ev"] = v
    return out


def _combine(vals, kind):
    w = WEIGHTS_BY.get(kind) or WEIGHTS_BY["stable"]
    use = {k: w[k] for k in vals if k in w}
    tot = sum(use.values())
    return sum(vals[k] * use[k] / tot for k in use) if tot else None, {k: v / tot for k, v in use.items()} if tot else {}


def value(inp, rate=KE, terminal=G, roe=None):
    """-> {'value','cautious','optimistic','methods':[...],'confidence','notes':[...],...} for these inputs.  rate and terminal are fractions; roe is in percent
    (None = the normalised ROE).  A method whose inputs are missing is left out and the others carry its weight."""
    kind = inp.get("kind") or ("financial" if inp.get("is_fin") else "stable")
    roe_used = inp.get("roe_norm") if roe is None else roe
    gap = max(0.0, (inp.get("roe_norm") or 0) - (inp.get("roe_low") or 0))
    pe = inp.get("pe") or {}
    limit = CYCLICAL_PE_CAP if inp.get("commodity", True) else CYCLICAL_PE_CAP_OTHER
    cap = (lambda m: min(m, limit) if m and kind == "cyclical" else m)
    capped = bool(kind == "cyclical" and (pe.get("median") or 0) > limit)
    g1 = inp.get("growth") or GROWTH_FLOOR
    base = _methods(inp, rate, terminal, roe_used, inp["eps_norm"], cap(pe.get("median")), 0.0, g1)
    low = _methods(inp, rate + 0.005, terminal, None if roe_used is None else roe_used - gap / 2, inp["eps_low"], cap(pe.get("p25")), -EV_BAND, max(0.04, g1 - 0.04))
    high = _methods(inp, max(rate - 0.005, terminal + 0.01), terminal, roe_used, inp["eps_norm"], cap(pe.get("p75")), EV_BAND, min(0.22, g1 + 0.03))
    mid, w = _combine(base, kind)
    if len(base) < (1 if kind == "growth" else 2) or mid is None:
        return {"reason": "Too little data for at least two valuation methods."}
    notes = []
    mv = list(base.values())
    if kind == "growth":                                    # the two methods differ by design (book is a floor), so judge the spread between the cases
        c_, o_ = _combine(low, kind)[0], _combine(high, kind)[0]
        spread = (o_ / c_) if c_ and o_ and c_ > 0 else 99
        t1, t2 = 1.6, 2.2
    else:
        spread = max(mv) / min(mv) if min(mv) > 0 else 99
        t1, t2 = 1.25, 1.6
    conf = "High" if spread <= t1 and min(inp.get("roe_years") or 0, inp.get("eps_years") or 0) >= 4 else "Medium" if spread <= t2 else "Low"
    if kind == "growth" and conf == "High":                  # a value that rests on a growth forecast is never "High"
        conf = "Medium"
    if min(inp.get("roe_years") or 0, inp.get("eps_years") or 0) < 4:
        notes.append(f"Only {min(inp.get('roe_years') or 0, inp.get('eps_years') or 0)} years of history were available (up to ten are used), so the averages are less reliable.")
        conf = {"High": "Medium", "Medium": "Low"}.get(conf, "Low")
    if inp.get("history_source") == "upstox" and min(inp.get("roe_years") or 0, inp.get("eps_years") or 0) < 8:
        notes.append(f"Based on {min(inp.get('roe_years') or 0, inp.get('eps_years') or 0)} years of history. The longer (up to 10-year) history was not available this time; refresh to retry.")
    if inp.get("peak_risk"):
        notes.append("The profit margin is well above this company's own history: today's earnings may be near a peak. This value uses the multi-year average, not today's profit.")
        conf = {"High": "Medium", "Medium": "Low"}.get(conf, "Low")
    if spread > t2:
        notes.append("The methods disagree widely, so treat the value as loose." if kind != "growth" else "The cautious and optimistic cases are far apart, so treat the value as loose.")
    if kind == "growth":
        notes.append(f"Growth company: earnings are assumed to grow {g1 * 100:.0f}% a year for {HORIZON} years (its own recent growth, capped at {GROWTH_CAP * 100:.0f}%), then valued at 85% of its own median P/E, never above {PEG_CAP:g}x its growth rate. This rests on a forecast, so confidence is capped at Medium.")
    if kind in ("cyclical", "stable", "asset_heavy") and "ev" not in base:
        notes.append("The EV/EBITDA cross-check was not run: this data source has no borrowings or EBITDA, so the other methods carry its weight.")
    if (inp.get("roe_source") or "").startswith("reported"):
        notes.append("Return on equity is the reported figure because fewer than three years of history were available.")
    methods = [{"id": k, "name": NAMES[k], "value": _r(base[k]), "weight": _r(w[k], 3), "note": _note(inp, k, rate, terminal, roe_used, capped)} for k in ("grow", "book", "pe", "ev") if k in base]
    cautious, _ = _combine(low, kind)
    optimistic, _ = _combine(high, kind)
    return {"kind": kind, "kind_label": KIND_LABEL.get(kind), "value": _r(mid), "cautious": _r(min(cautious or mid, mid)), "optimistic": _r(max(optimistic or mid, mid)), "methods": methods, "confidence": conf, "spread": _r(spread),
            "notes": notes, "rate": rate, "terminal": terminal, "roe_used": _r(roe_used, 2)}


def _note(i, k, rate, g, roe, capped=False):
    if k == "grow":
        p = i["pe"] or {}
        return f"EPS Rs {i['eps_now']:g} growing {(i.get('growth') or 0) * 100:.0f}% a year for {HORIZON} years x P/E {_exit_pe(p.get('median') or 0, i.get('growth') or GROWTH_FLOOR):.1f} ({EXIT_FACTOR * 100:.0f}% of {p.get('basis', 'median P/E')} {p.get('median') or 0:.1f}, held to {PEG_CAP:g}x the growth rate), discounted at {rate * 100:.1f}%"
    if k == "book":
        return f"book value Rs {i['bvps']:g} x (ROE {roe:.1f}% - {g * 100:.0f}%) / ({rate * 100:.1f}% - {g * 100:.0f}%); ROE is the {i['roe_source'] or 'reported figure'}"
    if k == "pe":
        p = i["pe"]
        mult = f"{(CYCLICAL_PE_CAP if i.get('commodity', True) else CYCLICAL_PE_CAP_OTHER):g} (capped; own median {p['median']:.1f})" if capped else f"{p['basis']} {p['median']:.1f}"
        return f"normalised EPS Rs {i['eps_norm']:g} x {mult}" + (f" ({i['eps_years']}-year average EPS)" if i.get("eps_years", 0) >= MIN_YEARS else " (latest EPS: too little history to average)")
    e = i["ev"]
    return f"mid-cycle EBITDA Rs {e['ebitda']:,.0f} cr x {e['multiple']:g}, less {'borrowings' if i.get('history_source') == 'extended' else 'net debt'} Rs {e['net_debt'] or 0:,.0f} cr"


def estimate(D, sx=None):
    """-> {'inputs': {...}, 'base': {...}} or {'reason': text}.  Stored with the fundamental result so the what-if panel can recompute from it."""
    from . import fundamentals
    D = D if D.get("history_source") else fundamentals.extend_history(D, sx)
    inp = inputs_from(D)
    if "reason" in inp:
        return {"reason": inp["reason"]}
    inp["history_source"] = D.get("history_source") or "upstox"
    base = value(inp)
    if "reason" in base:
        return {"reason": base["reason"], "inputs": inp}
    return {"inputs": inp, "base": base}


def view(fv, price):
    """Add where the price sits against the value.  Pure: returns a new dict."""
    if not fv or "base" not in fv:
        return fv
    if "value" not in fv["base"]:                       # a result cached before the single-value model: show no estimate until it is recomputed
        return None
    if not price:
        return fv
    v = fv["base"]["value"]
    if not 1 / IMPLAUSIBLE <= price / v <= IMPLAUSIBLE:               # a gap this big means the financial data is out of date or on another share basis, not a mispriced stock
        return {"inputs": fv.get("inputs"), "reason": "The model value is far from the market price (more than 5x either way), which usually means the financial data on file is out of date or on a different share basis. No fair value is shown."}
    gap_note = None
    if not 1 / WIDE_GAP <= price / v <= WIDE_GAP:                       # a big but possible gap: show it, say so, and never call it confident
        gap_note = ("The price is more than 2x away from this value. Either the market is paying for something this model does not credit (a premium brand, expected "
                    "growth, a takeover) or the data is off. Read it as a flag, not a verdict.")
    pos = "below" if price < v * (1 - NEAR) else "above" if price > v * (1 + NEAR) else "near"
    if gap_note:
        fv = {**fv, "base": {**fv["base"], "confidence": "Low", "notes": [*fv["base"].get("notes", []), gap_note]}}
    return {**fv, "price": _r(price), "position": pos, "to_value_pct": _r((v / price - 1) * 100, 1), "price_vs_value_pct": _r((price / v - 1) * 100, 1)}


def facts(fv):
    """What a Standard account may see: the multiples as reported, with no value, range, margin or verdict."""
    i = (fv or {}).get("inputs") or {}
    o = i.get("pe") or {}
    out = {k: v for k, v in (("pe", i.get("pe_now")), ("sector_pe", i.get("sector_pe")), ("own_median_pe", o.get("median") if "own" in (o.get("basis") or "") else None),
                              ("own_years", o.get("years"))) if v is not None}
    return {"facts": out} if out else None
