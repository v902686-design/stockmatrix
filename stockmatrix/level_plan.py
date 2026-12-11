"""Plain-language plan that explains the price levels.

Pure rules over numbers already on screen (price, exit line, trims, buy zones, the call), so the text can never
contradict the verdict.  Returns {"title", "basis", "intro", "steps": [(title, body, tone)]} where tone is
"good" | "warn" | "bad" | "info".  Not personal advice; the card says so.
"""

# tranches: (count, first-tranche share of the intended amount)
PACE = {"Conservative": (5, 15), "Moderate": (4, 25), "Aggressive": (3, 40)}
SPAN = {
    "longterm": {"Conservative": "over 6 to 9 months", "Moderate": "over 3 to 6 months", "Aggressive": "over 1 to 3 months"},
    "quarterly": "around the next results",
    "positional": "over 1 to 2 months",
    "swing": "over a few weeks",
}
# Stock Research plan: how long you will hold (at least one year) changes the pace, the patience and the review rhythm
YEARS = (1, 3, 5)
YEAR_LABEL = {1: "1 year", 3: "3 years", 5: "5 years or more"}
SPAN_YEARS = {
    1: {"Conservative": "over 6 to 9 months", "Moderate": "over 3 to 6 months", "Aggressive": "over 1 to 3 months"},
    3: {"Conservative": "over 9 to 12 months", "Moderate": "over 6 to 9 months", "Aggressive": "over 3 to 6 months"},
    5: {"Conservative": "over 12 to 18 months", "Moderate": "over 9 to 12 months", "Aggressive": "over 6 to 9 months"},
}
REVIEW = {1: "Review after each quarterly result, and do a full review at 12 months.",
          3: "Review after each quarterly result, and do a full review once a year.",
          5: "Review once a year and after any result that changes the business story. Ignore day-to-day price moves."}
TRIM_SHARE = {"Conservative": 33, "Moderate": 25, "Aggressive": 15}      # share of the position to sell at the first rally level
EXTENDED_PCT = 25   # price this far above the long-term line counts as stretched


def stance(action):
    a = (action or "").upper()
    if a.startswith(("AVOID", "SELL", "EXIT", "NOT ENOUGH", "NO CALL", "INSUFFICIENT")):
        return "avoid"
    if "ON DIP" in a:                     # a conditional buy: nothing is bought at today's price
        return "wait"
    if a.startswith(("BUY", "ACCUMULATE", "START")):
        return "buy"
    return "wait"


def _rs(x):
    return f"Rs {x:,.2f}"


def _pace(horizon, risk):
    n, first = PACE.get(risk, PACE["Moderate"])
    span = SPAN.get(horizon)
    span = span[risk] if isinstance(span, dict) else (span or "over a few weeks")
    return n, first, span


def _risk_note(risk):
    return {"Conservative": "Conservative: smaller, later tranches.",
            "Aggressive": "Aggressive: larger, earlier tranches."}.get(risk, "")


def year_bucket(years):
    """The holding period in years -> 1, 3 or 5 (a plan is for at least one year)."""
    try:
        y = float(years)
    except (TypeError, ValueError):
        return 3
    return 1 if y < 3 else 3 if y < 5 else 5


def investor_plan(action, price, levels, horizon="longterm", risk="Moderate", years=3, avg_price=None):
    """Stock Research: long-term investor view built from the risk profile, the holding period in years (1, 3 or 5+) and, when given, the average buy price.
    levels = tech['levels'] (full_exit, trail, trim1, entries)."""
    lv = levels or {}
    ex, trim = lv.get("full_exit"), lv.get("trim1")
    if not ex:
        return None
    st = stance(action)
    yb = year_bucket(years)
    n, first, _ = _pace(horizon, risk)
    span = SPAN_YEARS[yb].get(risk, SPAN_YEARS[yb]["Moderate"])
    closes = 2 if (risk == "Aggressive" or yb >= 5) else 1                              # how many weekly closes under the line before the trend counts as broken
    close_txt = "a week" if closes == 1 else "two weeks in a row"
    away = (price / ex - 1) * 100            # + above the line, - below it
    below = price < ex
    entries = [e["price"] for e in (lv.get("entries") or [])]
    steps = []
    if below:
        steps.append((f"Now: price {_rs(price)}, {abs(away):.1f}% below the trend line ({_rs(ex)})",
                      (f"Buy a small first tranche (about {first}% of your intended amount). Do not commit everything while the trend is weak."
                       if st == "buy" else
                       "The call is to wait, so there is no purchase suggested at this price." if st == "wait" else
                       "The call is to avoid, so there is no purchase suggested at this price."),
                      "warn" if st == "buy" else "bad" if st == "avoid" else "info"))
        steps.append(("If it falls further",
                      ("Add the next tranche only if the business is unchanged. " + _risk_note(risk)).strip() if st == "buy" else
                      "Do not average down into a weak trend. Recheck the business, not just the price.", "bad"))
        steps.append((f"If it recovers: a weekly close above {_rs(ex)}",
                      ("The trend is back. Add the remaining tranches; the line then becomes your safety level below you." if st == "buy" else
                       "That is the first sign of recovery. Recheck the call; it may improve."), "good"))
    else:
        stretched = away > EXTENDED_PCT
        steps.append((f"Now: price {_rs(price)}, {away:.1f}% above the trend line ({_rs(ex)})",
                      ((f"The price is well above the line, so start small (about {first // 2 or first}% of your intended amount) and add on pullbacks."
                        if stretched else f"Buy the first tranche (about {first}% of your intended amount).") if st == "buy" else
                       "The call is to wait, so there is no purchase suggested at this price." if st == "wait" else
                       "The call is to avoid, so there is no purchase suggested at this price."),
                      "good" if st == "buy" else "bad" if st == "avoid" else "info"))
        if entries and st == "buy":
            zones = ", ".join(_rs(e) for e in entries[1:3]) if len(entries) > 1 else _rs(entries[0])
            steps.append(("If it pulls back", f"Add the next tranches near {zones}. " + _risk_note(risk), "warn"))
        else:
            steps.append(("If it pulls back", "A pullback toward the trend line is the better place to start buying.", "warn"))
        steps.append((f"If it closes {close_txt} below {_rs(ex)}", "The long-term trend has broken. Stop adding and consider selling the rest." if closes == 1 else "The long-term trend has broken. Stop adding, recheck the business, and consider selling the rest if the numbers have weakened too.", "bad"))
    if trim:
        steps.append((f"If it rallies to about {_rs(trim)}", f"Consider trimming about {TRIM_SHARE.get(risk, 25)}% of the position and keeping the rest.", "info"))
    held = _holding_steps(price, ex, entries, st, avg_price, risk, yb, closes) if avg_price else []
    steps = held + steps
    steps.append(("How often to review", REVIEW[yb], "info"))
    if st == "buy":
        intro = f"Build in {n} tranches {span}. First tranche about {first}% of your intended amount."
    elif st == "wait":
        intro = "No purchase is suggested right now. These are the levels to watch."
    else:
        intro = "No purchase is suggested. If you already hold, these are the levels that matter."
    intro += f" Plan to hold for {YEAR_LABEL[yb].replace(' or more', ' or longer')}: a price dip inside that period is not a reason to sell unless the trend line breaks and the business numbers weaken."
    basis = f"{YEAR_LABEL[yb]} · {risk} risk" + (f" · your average {_rs(avg_price)}" if avg_price else "")
    return {"title": "Your plan", "basis": basis, "intro": intro, "steps": steps}


def decision_plan(dec, years=1, avg_price=None):
    """Stock Research 'Your plan', drawn only from investor.decide(): the same call, buy level and exit line as every other card,
    written as if/then steps that hold until the next quarterly result."""
    if not dec:
        return None
    yb, lv, call = year_bucket(years), dec.get("levels") or {}, dec["call"]
    px, ex, first = lv.get("price"), lv.get("exit_line"), dec.get("first_part_pct", 25)
    steps = []
    if avg_price and px:
        pnl = (px / avg_price - 1) * 100
        head = f"Your holding: {pnl:+.1f}% on an average of {_rs(avg_price)}"
        if call == "AVOID":
            body = "The business fails for a 1-year holding: plan to sell" + (f", at the latest on a weekly close below {_rs(ex)}." if ex else ".")
        elif call == "NO CALL":
            body = "No call while the financial data is missing. Do not add until it is available."
        else:
            body = ("The trend is broken: " if call == "WAIT FOR TREND" and ex and px < ex else "Hold. ") + \
                   (f"Sell on a weekly close below {_rs(ex)}." if ex and px >= ex else "Do not add until a weekly close back above the exit line." if ex else "")
        steps.append((head, body.strip(), "good" if pnl >= 0 else "warn"))
    steps += [(r["when"], r["then"], r["tone"]) for r in dec.get("rules") or []]
    if yb >= 3:
        steps.append(("Once a year", "Do a full review of the business, not just the latest quarter.", "info"))
    intro = {"BUY NOW": f"Buy in parts. The first part, about {first}% of the amount you plan to invest, can go in now.",
             "BUY ON DIP": f"No purchase at today's price. Buy only at {_rs(lv['buy_at'])} or lower." if lv.get("buy_at") else "No purchase at today's price.",
             "WAIT FOR TREND": (f"No purchase until this week closes above {_rs(lv['trigger'])}." if dec.get("trend_state") == "recovering" else
                                f"No purchase until a week closes above {_rs(lv['trigger'])}.") if lv.get("trigger") else "No purchase until the trend recovers.",
             "WATCH · STARTER ONLY": "At most a small starter now; the full position waits for the next result.",
             "WATCH": "No purchase now.", "AVOID": "No purchase for a 1-year holding.", "NO CALL": "No call: the financial data is not sufficient."}[call]
    intro += f" This plan holds until {dec.get('valid_until') or 'the next quarterly result'}; price moves in between do not change it unless a rule below says so."
    basis = f"{YEAR_LABEL[yb]} · {dec.get('risk', 'Moderate')} risk" + (f" · your average {_rs(avg_price)}" if avg_price else "")
    return {"title": "Your plan", "basis": basis, "intro": intro, "steps": steps}


def _holding_steps(price, ex, entries, st, avg, risk, yb, closes):
    """The steps that depend on what you paid: where you stand, what the exit line would cost you, and what adding would do to your average."""
    pnl = (price / avg - 1) * 100
    out = [(f"Your holding: {pnl:+.1f}% on an average of {_rs(avg)}",
            "You are in profit, so protecting that gain matters more than adding." if pnl >= 0 else "You are below your cost. Judge the business, not your purchase price.", "good" if pnl >= 0 else "warn")]
    at_line = (ex / avg - 1) * 100
    out.append((f"What the exit line means for you ({_rs(ex)})",
                (f"A stop-out there would still book about {at_line:+.1f}% against your average." if ex >= avg else
                 f"A stop-out there would book about {at_line:.1f}% against your average. That is the loss to accept if the trend breaks.")
                + ("" if closes == 1 else " It applies after two weekly closes below it."), "info"))
    below = [e for e in entries if e < price]
    if st == "buy" and below:
        z = below[0]
        new_avg = (avg + z) / 2
        out.append((f"If you add near {_rs(z)}", f"Buying the same number of shares there would bring your average to about {_rs(new_avg)}."
                    + (" You are adding below your cost, so only do it if the business is unchanged." + (" Conservative: keep it small." if risk == "Conservative" else "") if z < avg else ""), "warn"))
    elif st == "avoid" and pnl < 0:
        out.append(("Do not average down", "The call is to avoid, and adding to a loser makes a weak position bigger. Consider exiting in stages on a bounce toward your average.", "bad"))
    elif st == "avoid":
        out.append(("Consider selling in stages", "The call is to avoid and you are in profit: moving into stronger businesses is the usual choice.", "bad"))
    return out


def planner_plan(res):
    """Trade Planner: uses the staged buy zones, trims and exit line of the selected horizon and risk profile."""
    z = res["zones"]
    st = stance(res["verdict"])
    horizon, risk, price = res["horizon"], res["risk_profile"], res["price"]
    entries, trims, ex = z["entries"], z["trims"], z["exit"]
    n, first, span = _pace(horizon, risk)
    steps = []
    if st == "buy":
        e1 = entries[0]
        steps.append((f"Now: price {_rs(price)}",
                      f"Put about {e1['allocation_pct']}% of your planned position in {e1['label']} ({_rs(e1['price'])}, {e1['pct_vs_price']:+.1f}%) as price reaches it.", "good"))
        for e in entries[1:]:
            steps.append((f"If it falls to {e['label']} ({_rs(e['price'])})",
                          f"Add about {e['allocation_pct']}% of the position, if the business story is unchanged.", "warn"))
        steps.append((f"If it falls to the exit line ({_rs(ex['price'])}, {ex['pct_vs_price']:+.1f}%)",
                      f"Treat it as final: sell the whole position. Expected loss is about {z['max_loss_pct_of_position']:.1f}% of the position." if z.get("max_loss_pct_of_position") else
                      "Treat it as final: sell the whole position.", "bad"))
    else:
        steps.append((f"Now: price {_rs(price)}",
                      "The call is to wait, so there is no purchase suggested at this price." if st == "wait" else
                      "The call is to avoid, so there is no purchase suggested at this price.", "bad" if st == "avoid" else "info"))
        steps.append(("If the call improves", "Rerun this planner after the next results or a clear trend change. The levels below are only for reference.", "warn"))
        steps.append((f"Reference exit line: {_rs(ex['price'])}", "If you trade it anyway, this is the level that tells you the idea has failed.", "bad"))
    if trims:
        t1 = trims[0]
        steps.append((f"If it rallies to {t1['label']} ({_rs(t1['price'])}, {t1['pct_vs_price']:+.1f}%)", "Consider selling part of the position and keeping the rest, with the exit line still in force.", "info"))
    intro = (f"Build in up to {len(entries)} staged buys {span}. Only put in the next part when price reaches its zone." if st == "buy" else
             "No purchase is suggested for this horizon right now.")
    return {"title": f"Your plan for {res['symbol']}", "basis": f"{res['horizon_label']} · {risk} risk", "intro": intro, "steps": steps}
