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
EXTENDED_PCT = 25   # price this far above the long-term line counts as stretched


def stance(action):
    a = (action or "").upper()
    if a.startswith(("AVOID", "SELL", "EXIT", "NOT ENOUGH", "NO CALL", "INSUFFICIENT")):
        return "avoid"
    if a.startswith(("BUY", "ACCUMULATE", "START")):
        return "buy"
    return "wait"


def _rs(x):
    return f"Rs {x:,.2f}"


def _pace(horizon, risk):
    n, first = PACE.get(risk, PACE["Moderate"])
    if horizon in ("scalping", "intraday"):
        return 2, 50, "in 1 or 2 parts within the session"
    span = SPAN.get(horizon)
    span = span[risk] if isinstance(span, dict) else (span or "over a few weeks")
    return n, first, span


def _risk_note(risk):
    return {"Conservative": "Conservative: smaller, later tranches.",
            "Aggressive": "Aggressive: larger, earlier tranches."}.get(risk, "")


def investor_plan(action, price, levels, horizon="longterm", risk="Moderate"):
    """Stock Research: long-term investor view.  levels = tech['levels'] (full_exit, trail, trim1, entries)."""
    lv = levels or {}
    ex, trim = lv.get("full_exit"), lv.get("trim1")
    if not ex:
        return None
    st = stance(action)
    n, first, span = _pace(horizon, risk)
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
        steps.append((f"If it closes a week below {_rs(ex)}", "The long-term trend has broken. Stop adding and consider selling the rest.", "bad"))
    if trim:
        steps.append((f"If it rallies to about {_rs(trim)}", "Consider trimming part of the position and keeping the rest.", "info"))
    if st == "buy":
        intro = f"Build in {n} tranches {span}. First tranche about {first}% of your intended amount."
    elif st == "wait":
        intro = "No purchase is suggested right now. These are the levels to watch."
    else:
        intro = "No purchase is suggested. If you already hold, these are the levels that matter."
    return {"title": "Your plan", "basis": "Multi-year investor view", "intro": intro, "steps": steps}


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
