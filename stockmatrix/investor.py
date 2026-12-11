"""Long-term INVESTOR verdict for Stock Research (a holding period of 1 year or more).  Traders use the Trade Planner instead.

Two questions, answered separately and then combined into one call:
  1. Should I own this for a year or more?   The fundamental scorecard decides (business quality, then price).
  2. Is now a good time to start buying?      The technical scorecard decides (trend, then today's entry quality).
The price never turns a weak business into an investment; it only decides when and how to buy a good one.
Same result shape as core.conclude (plus `decision`), so the AI summary, analytics and the holding tab keep working.
"""
from .core import CFG

HORIZON = "Long-term investor (1 year+)"
W_FUND = 0.75                       # composite = 75% business, 25% trend


def _buy_zones(tech):
    return [e for e in ((tech.get("levels") or {}).get("entries") or []) if e.get("price")]


def _zone_text(tech):
    z = _buy_zones(tech)
    return (" Staged buy zones: " + ", ".join(f"Rs {e['price']:,.2f} ({e['pct']:+.1f}%)" for e in z) + ".") if z else ""


# ----------------------------------------------------------------------------------------------------------- the one decision
# Every part of Stock Research (the call pill, the Decision card, the price levels and "Your plan") is drawn from decide(), so they
# cannot disagree.  Six calls, each valid until the next quarterly result, each with one buy rule and one exit rule:
#   BUY NOW         good business, healthy trend, acceptable entry: start buying now in parts
#   BUY ON DIP      good business, but today's price is rich or a poor entry: buy only at or below one stated price
#   WAIT FOR TREND  good business, broken trend: buy only after a weekly close back above the exit line
#   WATCH           mixed business, or too expensive to reach a fair price without breaking the trend: no purchase, re-check at results
#   AVOID           the business fails for a 1-year holding, whatever the chart does
#   NO CALL         not enough recent financial data
#   WATCH · STARTER ONLY  mixed business, but a strong trend and a good entry: a small, rule-bound starter; the rest waits for the results
CALLS = ("BUY NOW", "BUY ON DIP", "WAIT FOR TREND", "WATCH · STARTER ONLY", "WATCH", "AVOID", "NO CALL")
FIRST_PART = {"Conservative": 15, "Moderate": 25, "Aggressive": 40}      # share of the intended amount in the first purchase
STARTER_PART = {"Conservative": 0, "Moderate": 10, "Aggressive": 15}     # WATCH · STARTER ONLY: the most to put in before the business passes
BUILD_SCORE = 70                                                         # business score at which a starter may become a full position


def _rs(x):
    return f"Rs {x:,.0f}"


def _sector_pe_target(fund):
    """The P/E at which the stock stops failing the valuation check: 1.2x the sector P/E, else the industry band's 'ok' limit."""
    import re
    sc = next((r for r in fund.get("sector_compare") or [] if r.get("metric") == "P/E"), None)
    if sc and sc.get("sector") and sc["sector"] > 0:
        return 1.2 * sc["sector"]
    for c in fund.get("checks") or []:
        if c.get("key") in ("pe", "pe_abs"):
            m = re.search(r"<= ([\d.]+) ok", c.get("rule") or "")
            if m:
                return float(m.group(1))
    return None


def _pe_now(fund):
    sc = next((r for r in fund.get("sector_compare") or [] if r.get("metric") == "P/E"), None)
    if sc and sc.get("company"):
        return sc["company"]
    for c in fund.get("checks") or []:
        if c.get("key") in ("pe", "pe_sector", "pe_abs"):
            try:
                return float(str(c.get("value")).split()[0])
            except ValueError:
                continue
    return None


def _next_results(fund, today=None):
    """'the next quarterly result (expected by about 14 Feb 2027)' from the latest quarter on file; plain text when the date is unknown."""
    import calendar
    from datetime import date, timedelta
    from .core import parse_quarter_end
    q = parse_quarter_end(fund.get("latest_quarter") or "") if fund.get("latest_quarter") else None
    if not q:
        return "the next quarterly result"
    m = q.month + 3
    y = q.year + (m - 1) // 12
    m = (m - 1) % 12 + 1
    nxt = date(y, m, calendar.monthrange(y, m)[1])
    due = nxt + timedelta(days=60 if m == 3 else 45)                      # SEBI deadline: 45 days, 60 for the year-end quarter
    today = today or date.today()
    if due < today:
        return "the next quarterly result (due now)"
    return f"the next quarterly result (expected by about {due:%d %b %Y})"


BUY_CALLS = ("BUY NOW", "BUY ON DIP", "WATCH · STARTER ONLY")


def _entry_tile(call, repairing, below, pct, word, first, exit_txt, note):
    """The Entry tile answers 'how much to buy today'.  When the call is not a buy today that question does not arise, so the tile says when it will
    instead of showing a GOOD entry next to a WAIT call."""
    if call in BUY_CALLS:
        return {"head": "Entry today · decides how much", "active": True, "note": note}
    w = f"{word.lower()} ({pct})" if word and pct is not None else "not measured"
    if call == "WAIT FOR TREND" and repairing:
        txt = f"Not used today: the call is to wait for the weekly close. If this week closes above {exit_txt}, today's entry would count as {w}, so the first part (about {first}%) can go in."
    elif call == "WAIT FOR TREND":
        txt = f"Not used while the price is below the exit line ({exit_txt}). It is measured again once a week closes above it."
    elif call == "NO CALL":
        txt = "Not used: there is no call without recent financial data."
    else:
        txt = "Not used: the call is not a buy, so there is no position to size today."
    return {"head": "Entry · used once the call is a buy", "active": False, "note": txt}


def decide(tech, fund, risk="Moderate"):
    """-> the single decision dict.  Pure function of the two scorecards."""
    own, own_why, change = _own(fund)
    tl, e, lv = tech.get("level"), tech.get("entry") or {}, tech.get("levels") or {}
    px, ex, L = tech.get("price"), lv.get("full_exit"), lv.get("dma_label", 200)
    trend = {"strong": "the price trend is healthy", "mixed": "the price trend is mixed", "weak": "the price trend is weak",
             "insufficient": "there is little price history"}.get(tl, "the trend is unclear")
    below = bool(ex and px and px < ex)                       # under the exit line today: the trend really is broken
    wa, s50 = lv.get("weeks_above"), lv.get("sma50")
    # back above the exit line after a break, but the trend score is still weak (usually the 50-DMA is still under the 200-DMA): the
    # buy trigger has fired; only the confirmation is missing.  2+ weekly closes = at least one finished week above the line.
    repairing = tl == "weak" and bool(ex) and not below
    confirmed = repairing and (wa is None or wa >= 2)
    broken = below or (tl == "weak" and not ex) or (repairing and not confirmed)
    if repairing:
        weeks = f" for {wa} weekly closes" if wa and wa >= 2 else ""
        trend = (f"the price is back above its {L}-DMA{weeks}, but the trend has not confirmed yet"
                 + (f" (the 50-DMA, {_rs(s50)}, is still below the {L}-DMA)" if s50 and ex and s50 < ex else ""))
    zone = (e.get("plan") or {}).get("pullback_zone")
    if zone and not (ex and zone[0] > ex and zone[1] < px):
        zone = None
    first = FIRST_PART.get(risk, 25)
    review = _next_results(fund)
    buy_at = buy_zone = trigger = None

    if own == "NOT ENOUGH DATA":
        call, summary = "NO CALL", ("There is not enough reported financial data to judge the business, so no investment call is made. "
                                    "Check again after the next results.")
    elif own == "NO":
        call = "AVOID"
        summary = ("The price is rising but the business numbers are weak. That is not an investment case. If you trade it, use the Trade Planner "
                   "with a strict exit line." if tl == "strong" else
                   "The business numbers are weak and the price trend does not offer a reason to override that. Revisit after the next results.")
    elif own == "WATCHLIST" and tl == "strong" and not broken and e.get("level") == "good" and not tech.get("extended"):
        call = "WATCH · STARTER ONLY"
        summary = ("Strong chart, unproven business: start small, or wait for the results. Business quality is mixed, so the full position "
                   f"waits for a business score of {BUILD_SCORE}+ at the next results.")
    elif own == "WATCHLIST":
        call, summary = "WATCH", f"Business quality is mixed and {trend}. Not compelling for a long-term portfolio yet; watch the next results."
    elif broken:
        call, trigger = "WAIT FOR TREND", ex
        summary = (f"Good business, and the price is back above its {L}-DMA ({_rs(ex)}) this week. Buy once a week closes above it." if repairing else
                   f"Good business, but the price trend is broken. Buy only after a weekly close above the {L}-DMA ({_rs(ex)})." if ex else
                   "Good business, but the price trend is broken. Buy only after the price recovers above its long-term average.")
    elif own.startswith("YES,"):                                          # good business, rich price: the buy price is where valuation turns acceptable
        tgt, pe = _sector_pe_target(fund), _pe_now(fund)
        vp = px * tgt / pe if tgt and pe and pe > tgt and px else None
        if vp and ex and vp > ex:
            call, buy_at = "BUY ON DIP", round(vp, 2)
            summary = f"A good business at a rich price. Buy only at or below {_rs(vp)}, where the valuation becomes acceptable."
        else:
            call = "WATCH"
            summary = f"A good business, but the price is rich and {trend}. Waiting for a lower entry improves the long-term return."
            if vp and ex:
                change = [f"Price: a fair valuation needs about {_rs(vp)}, below the exit line ({_rs(ex)}); faster earnings growth at the next results "
                          "would bring it closer."] + change
    elif tech.get("extended") or e.get("level") == "poor":
        if zone:
            call, buy_zone, buy_at = "BUY ON DIP", zone, zone[1]
            summary = f"Strong business, but today is a poor entry point. Buy only on a dip to {_rs(zone[0])}-{_rs(zone[1])[3:]}."
        else:
            call, summary = "BUY NOW", f"Strong business and {trend}. Build the position in 2-3 tranches."
    else:
        call, summary = "BUY NOW", f"Strong business and {trend}. Build the position in 2-3 tranches."
        if zone:
            buy_zone = zone
    if call == "BUY NOW" and repairing:
        summary = f"Good business, and {trend}. Buy the first part now; add the rest once the trend confirms."

    # ---- the if/then rules, valid until the next quarterly result (one buy rule, one exit rule; no trims or swing stops here)
    R = []
    if call == "BUY NOW":
        R.append(("Now", f"Buy the first part, about {first}% of the amount you plan to invest.", "good"))
        if repairing:
            R.append((f"When the 50-DMA crosses above the {L}-DMA", "The trend has confirmed: buy the next part.", "good"))
        if buy_zone:
            R.append((f"If it dips to {_rs(buy_zone[0])}-{_rs(buy_zone[1])[3:]}", "Buy the next part.", "good"))
        R.append(("If it keeps rising", f"Do not chase. Buy the rest after {review} confirms the business.", "info"))
    elif call == "BUY ON DIP":
        R.append(("Now", "Do not buy at today's price.", "info"))
        R.append((f"If it falls to {_rs(buy_at)} or lower", f"Buy the first part, about {first}% of the amount you plan to invest.", "good"))
        R.append(("If it rises without dipping", f"Do not chase. Re-check after {review}.", "info"))
    elif call == "WAIT FOR TREND":
        R.append(("Now", "Do not buy until this week closes; it is above the line today, but one day is not a weekly close." if repairing else
                  "Do not buy while the price is below its long-term average.", "info"))
        if trigger:
            R.append((f"If a week closes above {_rs(trigger)}", f"The trend is back: buy the first part, about {first}% of the amount you plan to invest.", "good"))
        R.append(("If it keeps falling", f"Do not average down. Re-check the business after {review}.", "bad"))
    elif call == "WATCH · STARTER ONLY":
        sp = STARTER_PART.get(risk, 10)
        R.append(("Now", f"A starter of up to {sp}% of the amount you plan to invest, or nothing if you prefer to wait for the result." if sp else
                  f"No purchase: the {risk} profile takes no starter before the business passes.", "warn" if sp else "info"))
        R.append(("If it keeps rising", "Do not add. Rallies do not change a 1-year call.", "info"))
        if ex:
            R.append((f"If a week closes below {_rs(ex)}", "Sell the starter. The call becomes WAIT FOR TREND.", "bad"))
    elif call == "WATCH":
        R.append(("Now", "No purchase.", "info"))
    elif call == "AVOID":
        R.append(("Now", "Do not buy for a 1-year holding.", "bad"))
    if call in ("BUY NOW", "BUY ON DIP") and ex:
        R.append((f"If a week closes below {_rs(ex)}", "The trend has broken: stop buying, and sell what you bought. The call becomes WAIT FOR TREND.", "bad"))
    R.append((f"At {review}", "Re-run the analysis. Buy more only if the business still answers YES." if call in ("BUY NOW", "BUY ON DIP") else
              f"Business {BUILD_SCORE}+: build the rest in parts. Still below {BUILD_SCORE}: stay at the starter." if call == "WATCH · STARTER ONLY" else
              "Re-run the analysis: the call can change only when the business or the trend changes.", "info"))

    # ---- the two answers, worded from the call so they always agree with it
    if call in ("AVOID", "NO CALL"):
        t_ans, t_why = "NOT RELEVANT YET", (["Not relevant until the business case passes. The price trend is strong, so this is a trade, not an investment."]
                                             if call == "AVOID" and tl == "strong" else ["Not relevant until the business case passes."])
    elif call == "WATCH · STARTER ONLY":
        t_ans, t_why = "STARTER ONLY", [f"Trend score {tech.get('pct')}/100, entry score {e.get('pct')}/100: the chart allows a small start."]
    elif call == "WATCH":
        t_ans, t_why = "NOT AT THIS PRICE" if own.startswith("YES,") else "NOT YET", [f"Trend score {tech.get('pct')}/100: {trend}." if tl == "weak" else f"Re-check after {review}."]
    elif call == "WAIT FOR TREND":
        t_ans, t_why = ("NOT YET: WAIT FOR THE WEEKLY CLOSE", [f"Trend score {tech.get('pct')}/100: {trend}."]) if repairing else \
                       ("NOT YET: WAIT FOR THE TREND", [f"Trend score {tech.get('pct')}/100: the price is below its {L}-DMA" + (f" ({_rs(ex)})." if ex else ".")])
    elif call == "BUY ON DIP":
        t_ans, t_why = f"NOT YET: BUY AT {_rs(buy_at)} OR LOWER", ([f"Valuation becomes acceptable near {_rs(buy_at)}."] if own.startswith("YES,") else
                                                                  [f"Entry score {e.get('pct')}/100: today is a poor entry point."])
    elif repairing:
        t_ans, t_why = "YES, THE FIRST PART", [f"Trend score {tech.get('pct')}/100: {trend}."]
    else:
        t_ans = "YES, START NOW"
        t_why = [f"Trend score {tech.get('pct')}/100" + (f", entry score {e['pct']}/100" if e.get("pct") is not None else "") + "."]
    tone = {"BUY NOW": "good", "BUY ON DIP": "warn", "WAIT FOR TREND": "warn", "WATCH · STARTER ONLY": "warn", "WATCH": "warn", "AVOID": "bad",
            "NO CALL": "muted"}[call]
    bp = fund.get("pct")
    E_ = _rs(ex) if ex else "the exit line"
    headline = {
        "BUY NOW": "Good business, trend recovering: buy the first part" if repairing else
                   "Good business, healthy trend: start buying in parts" if tl == "strong" else
                   "Good business, steady trend, good entry: start buying in parts",
        "BUY ON DIP": f"Good business, but not at today's price: buy at {_rs(buy_at)} or lower" if buy_at else "Good business: buy on a dip",
        "WAIT FOR TREND": "Good business, back above the exit line today: wait for the weekly close" if repairing else
                          "Good business, broken trend: wait for the price to recover",
        "WATCH · STARTER ONLY": "Strong chart, unproven business: start small, or wait for the results",
        "WATCH": "Good business, too expensive for now" if own.startswith("YES,") else "Business not proven yet: watch the next results",
        "AVOID": "The business fails for a 1-year holding" + (": the rising price is a trade, not an investment" if tl == "strong" else ""),
        "NO CALL": "Not enough recent financial data for a call"}[call]
    why_title = {"BUY NOW": "Why only the first part?" if repairing else "Why buy now, and in parts?", "BUY ON DIP": "Why not buy at today's price?", "WAIT FOR TREND": "Why wait, when the business is good?",
                 "WATCH · STARTER ONLY": "Why not a full buy, when the chart is this strong?", "WATCH": "Why not buy now?",
                 "AVOID": "Why avoid, even if the price is rising?", "NO CALL": "Why no call?"}[call]
    why_text = {
        "BUY NOW": (f"The business passes and the price has closed back above its {L}-DMA, which is the buy signal after a break. The trend score is "
                    f"still weak because the 50-DMA has not crossed back above the {L}-DMA yet, so only the first part goes in now; a weekly close back "
                    "below the line caps the loss.") if repairing else
                   ("The business passes, the trend is healthy and today's entry is acceptable. Buying in parts limits the damage if the trend turns, "
                    "and the exit line caps the loss.") if tl == "strong" else
                   (f"The business passes and the price is above its {L}-DMA. The trend score is only mixed ({tech.get('pct')}): the long-term trend holds, "
                    "but it is not strong. That is why the plan buys in parts: the first part now while the entry is close to the exit line, the rest on "
                    "dips or after the next result, and a weekly close below the line stops the plan."),
        "BUY ON DIP": ("The business passes, but at today's P/E the price already pays for years of growth. At the buy level the valuation is back "
                       "within the sector's acceptable range." if own.startswith("YES,") else
                       "The business passes, but today's price is a poor entry point. The buy level is near support, so the distance to the exit line is smaller."),
        "WAIT FOR TREND": (f"The price is above its {L}-DMA today, but a single day can reverse. A weekly close above the line is the signal that the "
                           "selling has stopped; it costs a few days and avoids buying a false recovery.") if repairing else
                          (f"A good business can still fall for months. Below its {L}-DMA the market is selling it; a weekly close back above that line "
                           "is the sign the selling has stopped."),
        "WATCH · STARTER ONLY": f"Over 1 year, the return comes from the business: earnings growth and the P/E the market pays for it. A trend can turn in weeks; "
                                f"a business score of {bp} means the numbers do not yet show a business worth holding through that. So the chart allows a small, "
                                f"rule-bound start, and the next result decides whether to build the full position.",
        "WATCH": ("The business passes, but even a fall to the exit line would not bring the valuation to a fair level. Faster earnings growth at the next "
                  "results can change that." if own.startswith("YES,") else
                  f"Over 1 year, the return comes from the business. A score of {bp} means the numbers do not yet support a holding, and the chart does not "
                  "offer a good enough entry for even a starter."),
        "AVOID": "Over 1 year, the business decides the return, and it fails the checks that matter for its industry. A rising price can carry on for a "
                 "while, but that is a trade with a stop, not an investment.",
        "NO CALL": "The financial results on file are missing or too old to judge the business."}[call]
    sp_ = STARTER_PART.get(risk, 10)
    you_new = {"BUY NOW": f"Buy the first part, about {first}% of the amount you plan to invest; the rest on dips or after the next result.",
               "BUY ON DIP": f"Do not buy today. Buy only at {_rs(buy_at)} or lower." if buy_at else "Do not buy today.",
               "WAIT FOR TREND": f"Do not buy yet: buy the first part if this week closes above {E_}." if repairing else f"Do not buy until a week closes above {E_}.",
               "WATCH · STARTER ONLY": (f"Starter only: up to {sp_}% of the amount you plan to invest ({risk}). Add the rest only if the next result lifts "
                                        f"the business score to {BUILD_SCORE}+.") if sp_ else f"No starter on the {risk} profile; wait for the next result.",
               "WATCH": "No purchase. Re-check after the next result.", "AVOID": "Do not buy for a 1-year holding.", "NO CALL": "No call yet."}[call]
    you_own = {"BUY NOW": f"Hold, and add as the plan says. Sell on a weekly close below {E_}.",
               "BUY ON DIP": f"Hold. Add only at {_rs(buy_at)} or lower. Sell on a weekly close below {E_}." if buy_at else f"Hold. Sell on a weekly close below {E_}.",
               "WAIT FOR TREND": (f"Hold. The price is back above {E_}; sell only on a weekly close below it." if repairing else
                                  f"The exit line has broken: the rule is to sell. Buy back after a weekly close above {E_}."),
               "WATCH · STARTER ONLY": f"Hold, don't add. Sell on a weekly close below {E_}.",
               "WATCH": f"Hold, don't add. Sell on a weekly close below {E_}.",
               "AVOID": f"Plan to sell, at the latest on a weekly close below {E_}.", "NO CALL": "Do not add until the financial data is available."}[call]
    you_trade = ("A strong trend is a trading set-up, not an investment case. Plan entry, stop and size in the Trade Planner." if tl == "strong" else
                 "For horizons of days to months, the Trade Planner sets entry, stop and size for your risk profile.")
    o_tone = "good" if own == "YES" else "bad" if own == "NO" else "muted" if own == "NOT ENOUGH DATA" else "warn"
    t_tone = "good" if call == "BUY NOW" else "muted" if t_ans == "NOT RELEVANT YET" else "warn"
    return {"horizon": "1 year or more", "valid_until": review, "call": call, "tone": tone, "summary": summary, "headline": headline,
            "why": {"title": why_title, "text": why_text}, "you": {"new": you_new, "own": you_own, "trade": you_trade},
            "scores": {"business": bp, "business_word": own, "trend": tech.get("pct"), "trend_word": (tech.get("verdict") or "").upper(),
                       "entry": e.get("pct"), "entry_word": (e.get("level") or "").upper() or None},
            "own": {"question": "Should I own this for 1+ year?", "answer": own, "tone": o_tone, "why": own_why},
            "timing": {"question": "Is now a good time to buy?", "answer": t_ans, "tone": t_tone, "why": t_why},
            "levels": {"price": px, "buy_at": buy_at, "buy_zone": buy_zone, "trigger": trigger, "exit_line": ex, "dma_label": L},
            "rules": [{"when": w, "then": t, "tone": k} for w, t, k in R], "change": change, "first_part_pct": first, "risk": risk,
            "trend_state": "below" if below else "recovering" if repairing else tl,
            "entry_tile": _entry_tile(call, repairing, below, e.get("pct"), (e.get("level") or "").upper() or None, first, E_,
                                      (((e.get("checks") or [{}])[0]) or {}).get("value", ""))}


def _action(tl, fl, rich, tech):
    """-> (call, summary) for the given levels; kept for callers that only have the two levels."""
    fund = {"available": fl is not None, "level": fl, "rich": rich, "checks": [], "pct": None}
    d = decide(dict(tech, level=tl), fund)
    return d["call"], d["summary"]


OWN = {"strong": "YES", "quality_exp": "YES, BUT NOT AT THIS PRICE", "mixed": "WATCHLIST", "weak": "NO"}


def _txt(c):
    return f"{c['name']}: {c['value']}"


def _own(fund):
    """Question 1, from the fundamental scorecard: (answer, reasons, what would change it)."""
    if not fund.get("available") or fund.get("level") in (None, "insufficient"):
        return "NOT ENOUGH DATA", [fund.get("reason") or "Too few recent financial checks have data to judge the business."], []
    fl, checks = fund["level"], [c for c in fund.get("checks") or [] if c.get("got") is not None]
    ans = OWN.get(fl, "WATCHLIST")
    if fl == "strong" and fund.get("rich"):
        ans = OWN["quality_exp"]
    if fl == "mixed" and fund.get("label") == "WEAK QUALITY":
        ans = "NO"
    biz = sorted((c for c in checks if c.get("group") != "Valuation"), key=lambda c: -c["w"])
    val = sorted((c for c in checks if c.get("group") == "Valuation"), key=lambda c: -c["w"])
    head = f"Business score {fund.get('pct')}/100 against {fund.get('profile') or 'its industry'} benchmarks"
    if ans == "YES":
        return ans, [head] + [_txt(c) for c in biz if c["got"] >= 0.999][:2], []
    if ans.startswith("YES"):
        return ans, [head + ", but the price is rich"] + [_txt(c) for c in val if c["got"] <= 0.5][:2], \
            [f"{c['name']}: now {c['value']}; needs {c['rule']}" for c in val if c["got"] == 0.0][:3]
    miss = [c for c in biz if c["got"] == 0.0]
    return ans, [head] + [_txt(c) for c in miss][:3], [f"{c['name']}: now {c['value']}; needs {c['rule']}" for c in miss][:4]


def decision(tech, fund):
    return decide(tech, fund)


def _holding(avg, tech, fl, action, dec=None):
    px = tech["price"]
    pnl = (px / avg - 1) * 100
    head = f"({pnl:+.1f}% vs your average Rs {avg:,.2f})"
    lvl = ((dec or {}).get("levels") or {}).get("buy_at")
    add = f" Add only near Rs {lvl:,.2f} or lower." if lvl else ""
    if fl is None or fl == "insufficient":
        adv = f"NO CALL ON YOUR HOLDING {head}: financial data is not sufficient. Do not add fresh money until it is."
    elif fl == "strong":
        adv = f"HOLD, AND ADD GRADUALLY {head}: the business is strong. Review at each quarterly result; a drop in profit or cash flow is the signal to reassess, not a price dip.{add}"
    elif fl == "quality_exp":
        adv = f"HOLD {head}: good business at a rich price. Do not add at today's price.{add} Consider booking part of a large gain if the valuation keeps stretching."
    elif fl == "mixed":
        adv = f"HOLD AND REVIEW {head}: quality is mixed. Do not add fresh money; decide after the next results."
    elif pnl >= 0:
        adv = f"REDUCE GRADUALLY {head}: business numbers are weak and you are in profit. Consider selling in stages and moving to stronger businesses."
    else:
        adv = (f"REVIEW YOUR HOLDING {head}: business numbers are weak. Do not average down. "
               f"Consider exiting in stages, for example on a bounce toward your average price.")
    return {"avg_price": round(avg, 2), "pnl_pct": round(pnl, 2), "advice": adv}


def conclude(tech, fund, avg_price=None):
    tl = tech["level"]
    avail = bool(fund.get("available"))
    fl = fund.get("level") if avail else None
    warn = list(tech.get("flags", []))
    if avail:
        if fund.get("data_age_days") is not None and fund["data_age_days"] > CFG["stale_q_days"]:
            warn.append("fundamentals may be stale")
        if fund.get("partial"):
            warn.append("partial fundamental coverage (financial company)")
    dec = decide(tech, fund)
    action, detail = dec["call"], dec["summary"]
    comp = None
    if avail and fl not in (None, "insufficient"):
        comp = round(W_FUND * fund["pct"] + (1 - W_FUND) * tech["pct"])
    holding = _holding(avg_price, tech, fl, action, dec) if avg_price is not None and avg_price > 0 else None
    return {"horizon": HORIZON, "technical": tl, "fundamental": fl, "action": action, "detail": detail, "composite": comp,
            "decision": dec,
            "warnings": warn, "holding": holding,
            "watch_technical": [c["name"] for c in tech["checks"] if c["got"] == 0.0],
            "watch_fundamental": fund.get("failing", []) if avail else []}
