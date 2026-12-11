"""One trade call for the Trade Planner, so the screen never shows two answers.

The planner used to show two separate verdicts side by side:
  * the chart plan (entryplan.py): today's price against support and resistance -> "Buy now", "Wait for the retest", "Do not buy at this price" ...
  * the set-up score (strategy_engine.decide): the horizon's rule checks -> "BUY / ENTER", "WATCH / WAIT", "AVOID" ...
They answer different questions (is the set-up worth trading at all? is today the moment?), so they disagreed often, and the reader was left to work
out which one wins.  resolve() decides that once, by a fixed table, and says why in one sentence:

                         chart: buy now        chart: wait (retest / better entry)    chart: do not buy
  score BUY              BUY NOW, full size    WAIT FOR TRIGGER, full size           WAIT FOR TRIGGER, full size (only the triggers below)
  score WATCH            BUY SMALL, half size  WAIT FOR TRIGGER, half size           NO TRADE
  score AVOID / no data  NO TRADE              NO TRADE                              NO TRADE
  (no score yet)         the chart's own call, full size

  "Do not buy now" (both charts lean down) is always NO TRADE.
  For a position you hold: AVOID or WATCH turns "Hold" into "Hold, do not add"; "Reduce or exit" always stands.

The same table lives in web/src/tradecall.ts; both are checked against web/src/tradecall_cases.json.
The investor call (investor.decide, 1 year+) is a different question again; investor_note() says how the two relate, without changing either.
"""

WATCH, BUY = "WATCH", "BUY"


def score_band(verdict):
    v = (verdict or "").upper()
    if not v:
        return None
    if "BUY" in v or "ACCUMULATE" in v:
        return BUY
    if "WATCH" in v or "WAIT" in v:
        return WATCH
    return "AVOID"                                   # AVOID, INSUFFICIENT DATA


def chart_kind(action):
    a = (action or "").lower()
    if a.startswith("buy"):
        return "buy"
    if a == "do not buy now":
        return "down"
    if a.startswith("do not buy"):
        return "price"
    return "wait"                                    # wait for the retest, wait for a better entry


def pct(x):
    """45 not 45.0, but 44.6 stays 44.6: a score just under a threshold must not print as the threshold itself."""
    if x is None:
        return "n/a"
    r = round(float(x), 1)
    return f"{r:g}%"


def resolve(chart_action, score_verdict=None, score_pct=None, levels=None, holding_action=None):
    """-> {'call','tone','headline','size_factor','take_triggers','chart','score'}.  levels = {'watch_pct','buy_pct','risk'} for the wording."""
    lv = levels or {}
    band, kind = score_band(score_verdict), chart_kind(chart_action)
    sc = f"the set-up scores {pct(score_pct)}" if score_pct is not None else "the set-up score is not available"
    need_w = f"{lv['watch_pct']}%" if lv.get("watch_pct") is not None else "the watch level"
    need_b = f"{lv['buy_pct']}%" if lv.get("buy_pct") is not None else "the buy level"
    prof = f" for a {lv['risk']} profile" if lv.get("risk") else ""
    out = {"chart": chart_action, "score": score_verdict, "score_pct": score_pct, "band": band}

    if holding_action:                                                          # you own it: the chart's position call, tightened by the score
        h = holding_action
        if h.lower().startswith("reduce"):
            return {**out, "call": h.upper(), "tone": "bad", "size_factor": 0, "take_triggers": False,
                    "headline": "The chart has lost its floor or both trends point down. The score does not override a broken chart."}
        if band in ("AVOID", WATCH) and h.lower() == "hold":
            return {**out, "call": "HOLD, DO NOT ADD", "tone": "warn", "size_factor": 0, "take_triggers": False,
                    "headline": f"The chart still holds, but {sc}, below the {need_b} needed to buy{prof}. Keep the stop; do not add."}
        return {**out, "call": h.upper(), "tone": "good" if h.lower() == "hold" else "warn", "size_factor": 1 if band == BUY else 0,
                "take_triggers": band == BUY, "headline": "The chart and the score agree." if band == BUY else "The chart is not asking for more money in at this price."}

    if kind == "down":
        return {**out, "call": "NO TRADE", "tone": "bad", "size_factor": 0, "take_triggers": False,
                "headline": "Both charts lean down. Wait for the trend to turn rather than buying a fall."}
    if band is None:                                                            # score not run yet: the chart plan alone
        call = {"buy": "BUY NOW", "wait": "WAIT FOR TRIGGER", "price": "WAIT FOR TRIGGER"}[kind]
        return {**out, "call": call, "tone": "good" if kind == "buy" else "warn", "size_factor": 1, "take_triggers": True,
                "headline": "From the chart alone; the set-up score has not been worked out for this stock yet."}
    if band == "AVOID":
        what = {"buy": "the chart offers an entry", "wait": "the chart has a trigger to wait for", "price": "the chart is not buyable here either"}[kind]
        return {**out, "call": "NO TRADE", "tone": "bad", "size_factor": 0, "take_triggers": False,
                "headline": f"{what[0].upper() + what[1:]}, but {sc}, below the {need_w} needed even to watch it{prof}. "
                            "The triggers below are for study; do not take them until the score recovers."}
    if band == WATCH:
        if kind == "price":
            return {**out, "call": "NO TRADE", "tone": "bad", "size_factor": 0, "take_triggers": False,
                    "headline": f"The price is a poor entry and {sc}, short of the {need_b} needed to buy{prof}."}
        if kind == "buy":
            return {**out, "call": "BUY SMALL", "tone": "warn", "size_factor": 0.5, "take_triggers": True,
                    "headline": f"The chart offers an entry, but {sc}, short of the {need_b} needed for a full position{prof}. Take half size."}
        return {**out, "call": "WAIT FOR TRIGGER", "tone": "warn", "size_factor": 0.5, "take_triggers": True,
                "headline": f"Wait for one of the two triggers below, and take half size when it comes: {sc}, short of the {need_b} needed for a full position{prof}."}
    # band == BUY
    if kind == "buy":
        return {**out, "call": "BUY NOW", "tone": "good", "size_factor": 1, "take_triggers": True,
                "headline": f"The chart offers an entry and {sc}, above the {need_b} needed{prof}."}
    return {**out, "call": "WAIT FOR TRIGGER", "tone": "warn", "size_factor": 1, "take_triggers": True,
            "headline": f"The set-up is good ({pct(score_pct)}), but today's price is not the entry. Wait for one of the two triggers below."}


def investor_note(trade_call, investor_call, months):
    """One line that relates the 1-year investor call (Research) to this trade call, so a different answer does not read as a contradiction."""
    if not investor_call:
        return None
    t, i = (trade_call or "").upper(), investor_call.upper()
    inv_yes = i.startswith("BUY")
    trade_yes = t.startswith("BUY") or t.startswith("WAIT")
    base = f"Investor view (1 year+, on Research): {investor_call}. "
    if inv_yes and t == "NO TRADE":
        return base + (f"That is about owning the business for a year; this page judges a {months}-month trade. A good business can be a poor trade "
                       "this month: an investor follows the Research plan, a trader skips this set-up.")
    if not inv_yes and trade_yes:
        return base + (f"This is a {months}-month trade on the chart, not an investment in the business: keep it small, keep the stop, and do not hold "
                       "it past the time stop hoping it turns into one.")
    return base + "Both views point the same way."


SHORT = ("swing", "positional", "quarterly")


def synthesis(investor_call, horizons):
    """One line over every view of a stock.  horizons = [{'id','label','verdict','score_pct','thresholds'}] (trading horizons and long-term).
    The investor call (Research, 1 year+) answers "should I own it?"; the short horizons answer "is there a trade now?".  They are not averaged:
    a strong chart cannot buy a weak business, and a weak month cannot sell a good one.  This line just says how they fit together."""
    inv = (investor_call or "").upper()
    inv_yes = inv.startswith("BUY")
    short = [h for h in horizons if h["id"] in SHORT and h.get("verdict")]
    yes = [h for h in short if score_band(h["verdict"]) == BUY]
    near = sorted(((h["thresholds"]["watch_pct"] - (h.get("score_pct") or 0), h) for h in short
                   if score_band(h["verdict"]) == "AVOID" and h.get("thresholds") and h.get("score_pct") is not None), key=lambda x: x[0])
    watch = [h for h in short if score_band(h["verdict"]) == WATCH]
    if not inv:
        own = "Long-term: open Stock Research for the 1-year call."
    elif inv_yes:
        own = f"Long-term: {investor_call.lower()} (own the business, buy in parts, exit on a weekly close below the 200-DMA)."
    elif inv.startswith("AVOID"):
        own = "Long-term: avoid owning it; the business fails for a 1-year holding."
    else:
        own = f"Long-term: {investor_call.lower()}."
    if yes:
        trade = "Short-term: a trade set-up on " + ", ".join(h["label"] for h in yes) + "."
    elif watch:
        trade = "Short-term: no trade yet; " + ", ".join(h["label"] for h in watch) + " is on watch (wait for its trigger, half size)."
    elif near:
        g, h = near[0]
        trade = f"Short-term: no trade; the closest is {h['label']} at {pct(h['score_pct'])}, {g:.1f} points below its watch level."
    else:
        trade = "Short-term: no trade set-up on any horizon."
    if inv_yes and not yes:
        why = " Both are true at once: a good business with a stretched short-term chart is why the long-term plan buys in parts instead of all at once."
    elif not inv_yes and yes and inv:
        why = " A trade is not an investment: keep it small, keep the stop, and do not hold it past its time stop."
    else:
        why = ""
    return own + " " + trade + why
