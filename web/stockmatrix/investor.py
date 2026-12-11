"""Long-term INVESTOR verdict for the Analyze page (3+ years, buy-and-hold).  Traders use the Strategy Lab instead.

Business quality and valuation lead; the price trend only affects HOW to build a position (all at once, in tranches, or on
weakness), never whether a good business is worth owning.  Same result shape as core.conclude so the rest of the app
(AI summary, analytics, holding tab) keeps working.
"""
from .core import CFG

HORIZON = "Long-term investor (3+ years)"
W_FUND = 0.75                       # composite = 75% business, 25% trend


def _buy_zones(tech):
    return [e for e in ((tech.get("levels") or {}).get("entries") or []) if e.get("price")]


def _zone_text(tech):
    z = _buy_zones(tech)
    return (" Staged buy zones: " + ", ".join(f"Rs {e['price']:,.2f} ({e['pct']:+.1f}%)" for e in z) + ".") if z else ""


def _action(tl, fl, rich, tech):
    """-> (action, detail).  tl/fl are the technical and fundamental levels."""
    trend = {"strong": "the price trend is healthy", "mixed": "the price trend is mixed", "weak": "the price trend is weak",
             "insufficient": "there is little price history"}.get(tl, "the trend is unclear")
    if fl is None or fl == "insufficient":
        return "NOT ENOUGH DATA", "There is not enough reported financial data to judge the business, so no investment call is made. Check again after the next results."
    if fl == "weak":
        if tl == "strong":
            return "AVOID (TRADING ONLY)", ("The price is rising but the business numbers are weak. That is not an investment case. "
                                           "If you trade it, use the Trade Planner with a strict exit line.")
        return "AVOID", "The business numbers are weak and the price trend does not offer a reason to override that. Revisit after the next results."
    if fl == "mixed":
        if tl == "strong":
            return "SMALL POSITION ONLY", f"Business quality is mixed but {trend}. If you buy, keep the position small and review after each result."
        return "HOLD / WATCH", f"Business quality is mixed and {trend}. Not compelling for a long-term portfolio yet; watch the next results."
    if fl == "quality_exp":
        if tl == "strong":
            return "ADD ON DIPS", "A good business at a rich price. Keep the position modest and add on pullbacks rather than paying up now."
        return "WAIT FOR A BETTER PRICE", f"A good business, but the price is rich and {trend}. Waiting for a lower entry improves the long-term return."
    # strong business
    tail = _zone_text(tech)
    if tl == "strong":
        action, d = "BUY / ACCUMULATE", f"Strong business and {trend}. Build the position in 2-3 tranches over a few months."
    elif tl == "weak":
        action, d = "ACCUMULATE GRADUALLY", ("Strong business; the weak trend only affects timing. Build the position slowly in small tranches "
                                             "and expect short-term volatility.")
    else:
        action, d = "ACCUMULATE IN TRANCHES", f"Strong business and {trend}. Build the position in 2-3 tranches."
    if rich:
        d += " Valuation is on the high side, so keep tranches small."
    if tech.get("extended") and tl == "strong":
        action, d = "BUY ON PULLBACK", "Strong business, but the price has run ahead of its averages. Wait for a dip, then build in tranches."
    return action, d + tail


def _holding(avg, tech, fl, action):
    px = tech["price"]
    pnl = (px / avg - 1) * 100
    head = f"({pnl:+.1f}% vs your average Rs {avg:,.2f})"
    z = _buy_zones(tech)
    add = f" Add only near Rs {z[0]['price']:,.2f} or lower." if z else ""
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
    action, detail = _action(tl, fl, bool(fund.get("rich")) if avail else False, tech)
    comp = None
    if avail and fl not in (None, "insufficient"):
        comp = round(W_FUND * fund["pct"] + (1 - W_FUND) * tech["pct"])
    holding = _holding(avg_price, tech, fl, action) if avg_price is not None and avg_price > 0 else None
    return {"horizon": HORIZON, "technical": tl, "fundamental": fl, "action": action, "detail": detail, "composite": comp,
            "warnings": warn, "holding": holding,
            "watch_technical": [c["name"] for c in tech["checks"] if c["got"] == 0.0],
            "watch_fundamental": fund.get("failing", []) if avail else []}
