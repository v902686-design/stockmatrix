from stockmatrix import investor, ui, wording
from tests.helpers import synthetic


def mk(tl, fl, rich=False, pct=60, avail=True, entry="fair"):
    s = synthetic("X")
    tech = {**s["technical"], "level": tl, "pct": 40, "extended": False,
            "entry": None if entry is None else {"level": entry, "pct": {"good": 80, "fair": 60, "poor": 30}[entry], "advice": "x", "plan": {}}}
    if tech.get("levels"):
        tech["levels"] = {**tech["levels"], "full_exit": tech["price"] * 0.9}
    fund = {**s["fundamental"], "available": avail, "level": fl, "pct": pct, "rich": rich, "failing": []}
    return tech, fund


def test_one_year_horizon_waits_for_a_broken_trend_to_turn():
    assert investor.HORIZON == "Long-term investor (1 year+)"
    t, f = mk("weak", "strong")
    t["levels"] = {**t["levels"], "full_exit": t["price"] * 1.05}         # below the exit line
    d = investor.conclude(t, f)["decision"]
    assert d["call"] == "WAIT FOR TREND" and d["trend_state"] == "below" and "exit line has broken" in d["you"]["own"]


def _recovering(weeks, fl="strong"):
    t, f = mk("weak", fl, entry="good")
    t["levels"] = {**t["levels"], "full_exit": t["price"] / 1.036, "sma50": t["price"] * 0.93, "weeks_above": weeks}
    return investor.decide(t, f)


def test_back_above_the_exit_line_is_not_called_a_broken_trend():
    d = _recovering(3)                                                      # weak score, but 3 weekly closes above the 200-DMA
    text = " ".join([d["summary"], d["headline"], d["why"]["text"], d["you"]["new"], d["you"]["own"], *d["timing"]["why"],
                     *[r["then"] for r in d["rules"] if r["when"] == "Now"]])
    assert d["call"] == "BUY NOW" and d["trend_state"] == "recovering"
    assert "below its 200-DMA" not in text and "has broken" not in text and "Do not buy until a week closes above" not in text
    assert "first part" in d["headline"] and any("50-DMA crosses above" in r["when"] for r in d["rules"])
    assert "3 weekly closes" in d["summary"] and d["timing"]["answer"] == "YES, THE FIRST PART"


def test_above_the_line_only_this_week_waits_for_the_weekly_close():
    d = _recovering(1)
    assert d["call"] == "WAIT FOR TREND" and "this week" in d["summary"] and d["you"]["own"].startswith("Hold.")
    assert "WEEKLY CLOSE" in d["timing"]["answer"]


def test_recovering_but_rich_business_is_judged_on_price_not_trend():
    t, f = mk("weak", "quality_exp", entry="good")
    t["levels"] = {**t["levels"], "full_exit": t["price"] / 1.036, "weeks_above": 3}
    d = investor.decide(t, f)
    assert d["call"] in ("WATCH", "BUY ON DIP") and "broken" not in d["headline"]


def test_strong_business_timing_follows_trend_and_entry():
    assert investor.conclude(*mk("strong", "strong", entry="good"))["action"] == "BUY NOW"
    assert investor.conclude(*mk("strong", "strong", entry="fair"))["action"] == "BUY NOW"
    assert investor.conclude(*mk("mixed", "strong"))["action"] == "BUY NOW"
    t, f = mk("strong", "strong", entry="poor")
    t["entry"]["plan"] = {"pullback_zone": [t["price"] * 0.93, t["price"] * 0.96]}
    c = investor.conclude(t, f)
    assert c["action"] == "BUY ON DIP" and c["decision"]["levels"]["buy_at"] == t["entry"]["plan"]["pullback_zone"][1]
    t, f = mk("strong", "strong", entry="good")
    t["levels"] = {**t["levels"], "full_exit": t["price"] * 1.1}           # price below the exit line: the trend is broken whatever else says
    assert investor.conclude(t, f)["action"] == "WAIT FOR TREND"


def test_weak_business_is_avoided_whatever_the_trend():
    assert investor.conclude(*mk("weak", "weak"))["action"] == "AVOID"
    c = investor.conclude(*mk("strong", "weak"))
    assert c["action"] == "AVOID" and "Trade Planner" in c["detail"]


def test_expensive_and_mixed_cases():
    t, f = mk("strong", "quality_exp")
    f = {**f, "sector_compare": [{"metric": "P/E", "company": 45.0, "sector": 31.5}]}
    t["levels"] = {**t["levels"], "full_exit": t["price"] * 0.80}
    c = investor.conclude(t, f)                                            # fair price = price x 37.8 / 45 = 0.84 x price, above the exit line
    assert c["action"] == "BUY ON DIP" and abs(c["decision"]["levels"]["buy_at"] - t["price"] * 37.8 / 45) < 0.01
    t["levels"] = {**t["levels"], "full_exit": t["price"] * 0.90}          # a fair price would need the trend to break first: no buy level
    c = investor.conclude(t, f)
    assert c["action"] == "WATCH" and c["decision"]["timing"]["answer"] == "NOT AT THIS PRICE"
    assert c["decision"]["change"][0].startswith("Price: a fair valuation needs about")
    assert investor.conclude(*mk("weak", "quality_exp"))["action"] == "WAIT FOR TREND"
    assert investor.conclude(*mk("strong", "mixed"))["action"] == "WATCH"
    assert investor.conclude(*mk("weak", "mixed"))["action"] == "WATCH"


def test_missing_fundamentals_means_no_call_not_a_technical_verdict():
    c = investor.conclude(*mk("strong", None, avail=False))
    assert c["action"] == "NO CALL" and c["composite"] is None
    assert investor.conclude(*mk("strong", "insufficient"))["action"] == "NO CALL"


def test_composite_is_business_weighted():
    t, f = mk("strong", "strong", pct=80)
    t["pct"] = 20
    assert investor.conclude(t, f)["composite"] == round(0.75 * 80 + 0.25 * 20)


def test_standard_users_holding_summary_is_descriptive():
    advice_words = ("average down", "do not add", "consider selling", "consider exiting", "sell", "buy more", "stop")
    for tl, fl, avg in (("weak", "weak", 1.2), ("weak", "strong", 0.8), ("strong", "quality_exp", 0.8), ("strong", "mixed", 1.1)):
        t, f = mk(tl, fl)
        h = wording.neutral(investor.conclude(t, f, avg_price=t["price"] * avg)["holding"])
        assert h["advice"].startswith("POSITION SUMMARY") and not any(w in h["advice"].lower() for w in advice_words), h["advice"]
    assert investor.conclude(*mk("weak", "weak"))["holding"] is None


def test_tone_colours_for_investor_actions():
    assert ui.tone("AVOID (TRADING ONLY)") == ui.BAD and ui.tone("ACCUMULATE GRADUALLY") == ui.GOOD
    assert ui.tone("WAIT FOR A BETTER PRICE") == ui.WARN and ui.tone("NOT ENOUGH DATA") == ui.MUTED


def test_standard_users_call_explanations_contain_no_advice_phrases():
    from stockmatrix import core
    bad = ("wait for", "don't chase", "do not", "keep the position", "build the position", "tranche", "avoid adding", "revisit", "you ", "your ")
    texts = [wording.neutral_text(d) for _, d in core.MATRIX.values()]
    for tl in ("strong", "mixed", "weak", "insufficient"):
        for fl in (None, "insufficient", "weak", "mixed", "quality_exp", "strong"):
            for rich in (False, True):
                t, _ = mk(tl, "strong")
                texts.append(wording.neutral_text(investor._action(tl, fl, rich, t)[1]))
    for t in texts:
        assert not any(b in t.lower() for b in bad), t


def test_premium_and_admin_keep_the_advisory_wording():
    t, f = mk("weak", "weak")
    h = investor.conclude(t, f, avg_price=t["price"] * 1.2)["holding"]
    assert not h["advice"].startswith("POSITION SUMMARY")
    assert wording.advisory("admin") and wording.advisory("premium") and not wording.advisory("standard")


def checks(*rows):
    return [{"key": k, "group": g, "name": n, "rule": "needs x", "w": w, "got": got, "value": v} for k, g, n, w, got, v in rows]


def test_decision_answers_the_two_questions():
    t, f = mk("strong", "weak", entry="good")
    f = {**f, "label": "WEAK", "pct": 35, "profile": "Capital goods & defence",
         "checks": checks(("cfo_recent", "Cash", "Cash flow vs profit, last 2 yrs", 0.6, 0.0, "0.50x"),
                          ("roe", "Quality", "ROE vs industry band", 1.3, 0.0, "5.7%"), ("pe", "Valuation", "P/E", 1.2, 0.0, "102"))}
    d = investor.conclude(t, f)["decision"]
    assert d["own"]["answer"] == "NO" and d["timing"]["answer"] == "NOT RELEVANT YET"
    assert "a trade, not an investment" in d["timing"]["why"][0]
    assert d["change"][0].startswith("ROE vs industry band: now 5.7%")          # heaviest business check first; valuation is not listed
    assert d["call"] == "AVOID" and d["rules"][0]["then"] == "Do not buy for a 1-year holding."


def test_every_card_follows_the_one_call():
    from stockmatrix import level_plan
    for tl, fl, ent in (("strong", "strong", "good"), ("strong", "strong", "poor"), ("weak", "strong", "good"), ("strong", "mixed", "good"),
                        ("strong", "weak", "good"), ("strong", "quality_exp", "good"), ("strong", None, "good")):
        t, f = mk(tl, fl, avail=fl is not None, entry=ent)
        t["entry"]["plan"] = {"pullback_zone": [t["price"] * 0.93, t["price"] * 0.96]}
        con = investor.conclude(t, f)
        d = con["decision"]
        assert con["action"] == d["call"] and con["detail"] == d["summary"] and d["call"] in investor.CALLS
        plan = level_plan.decision_plan(d, years=1)
        buys_now = any(r["when"] == "Now" and r["then"].startswith("Buy") for r in d["rules"])
        assert buys_now == (d["call"] == "BUY NOW")                           # only BUY NOW ever buys at today's price
        assert all("trim" not in s_[1].lower() and "trailing" not in s_[1].lower() for s_ in plan["steps"])
        if d["call"] == "BUY ON DIP":
            assert d["levels"]["buy_at"] < t["price"] and "Do not buy at today's price." in [r["then"] for r in d["rules"]]
        if d["call"] in ("BUY NOW", "BUY ON DIP"):                            # one exit rule, the same line everywhere
            assert any("weekly close" not in r["when"] or str(round(d["levels"]["exit_line"])) in r["when"].replace(",", "") for r in d["rules"])
        rows = ui.decision_rows(d)
        assert [r[1] for r in rows] == sorted((r[1] for r in rows), reverse=True)
        assert level_plan.stance(d["call"]) == ("buy" if d["call"] == "BUY NOW" else "avoid" if d["call"] in ("AVOID", "NO CALL") else "wait")


def test_decision_plan_for_a_holder():
    from stockmatrix import level_plan
    t, f = mk("strong", "weak")
    d = investor.conclude(t, f)["decision"]
    p = level_plan.decision_plan(d, years=1, avg_price=t["price"] * 0.8)
    assert p["steps"][0][0].startswith("Your holding") and "plan to sell" in p["steps"][0][1]
    assert "holds until the next quarterly result" in p["intro"]


def test_next_results_date():
    from datetime import date
    assert "14 Feb 2027" in investor._next_results({"latest_quarter": "Sep 2026"}, today=date(2026, 11, 25))
    assert "30 May 2027" in investor._next_results({"latest_quarter": "Dec 2026"}, today=date(2027, 2, 20))
    assert investor._next_results({"latest_quarter": "Mar 2004"}, today=date(2026, 11, 25)).endswith("(due now)")


def test_standard_accounts_do_not_receive_the_decision():
    t, f = mk("strong", "strong", entry="poor")
    con = investor.conclude(t, f)
    assert "decision" in con and "decision" not in wording.neutral({"conclusion": con})["conclusion"]
    for tl, fl, ent in (("weak", "strong", "good"), ("strong", "strong", "poor"), ("strong", "quality_exp", "good")):
        t, f = mk(tl, fl, entry=ent)
        t["entry"]["plan"] = {"pullback_zone": [t["price"] * 0.93, t["price"] * 0.96]}
        f = {**f, "sector_compare": [{"metric": "P/E", "company": 45.0, "sector": 31.5}]}
        t["levels"] = {**t["levels"], "full_exit": t["price"] * 0.8}
        txt = wording.neutral_text(investor.conclude(t, f)["detail"]).lower()
        assert "buy only" not in txt and "wait for" not in txt, txt


def test_decision_card_renders_both_answers():
    t, f = mk("strong", "strong", entry="poor")
    html = ui.verdict_panel(investor.conclude(t, f)["decision"], t)
    for part in ("Verdict &amp; plan", "Business · decides if", "Trend · decides when", "Entry today · decides how much",
                 "What you can do now", "Already own it", "Trader (days to months)", "valid until"):
        assert part in html, part
    assert ui.verdict_panel(None, t) == ""
    assert ui.tone("BUY ON DIP") == ui.WARN and ui.tone("BUY NOW") == ui.GOOD


def test_strong_chart_and_mixed_business_allows_only_a_starter():
    t, f = mk("strong", "mixed", entry="good")
    f = {**f, "pct": 56}
    d = investor.decide(t, f)
    assert d["call"] == "WATCH · STARTER ONLY" and d["timing"]["answer"] == "STARTER ONLY"
    assert d["rules"][0]["then"].startswith("A starter of up to 10%")
    assert "business score of 56" in d["why"]["text"] and d["why"]["title"].startswith("Why not a full buy")
    assert "Trade Planner" in d["you"]["trade"] and d["you"]["own"].startswith("Hold, don't add")
    assert investor.decide(t, f, risk="Conservative")["rules"][0]["then"].startswith("No purchase")
    assert investor.decide(t, f, risk="Aggressive")["rules"][0]["then"].startswith("A starter of up to 15%")
    assert investor.decide(*mk("strong", "mixed", entry="fair"))["call"] == "WATCH"           # only a good entry earns a starter
    from stockmatrix import level_plan
    assert level_plan.stance("WATCH · STARTER ONLY") == "wait"


def test_every_call_has_a_headline_an_explanation_and_three_audiences():
    for tl, fl, ent in (("strong", "strong", "good"), ("strong", "strong", "poor"), ("weak", "strong", "good"), ("strong", "mixed", "good"),
                        ("strong", "mixed", "fair"), ("strong", "weak", "good"), ("strong", None, "good")):
        t, f = mk(tl, fl, avail=fl is not None, entry=ent)
        t["entry"]["plan"] = {"pullback_zone": [t["price"] * 0.93, t["price"] * 0.96]}
        d = investor.decide(t, f)
        assert d["headline"] and d["why"]["title"] and d["why"]["text"] and set(d["you"]) == {"new", "own", "trade"}


def test_entry_tile_is_only_live_when_the_call_is_a_buy():
    d = _recovering(1)                                                      # WAIT FOR TREND: above the line only this week
    assert d["call"] == "WAIT FOR TREND" and not d["entry_tile"]["active"]
    assert d["entry_tile"]["head"].startswith("Entry · used once") and "this week closes above" in d["entry_tile"]["note"]
    b = _recovering(3)                                                      # BUY NOW: the tile sizes today's buy
    assert b["call"] == "BUY NOW" and b["entry_tile"]["active"] and b["entry_tile"]["head"] == "Entry today · decides how much"
