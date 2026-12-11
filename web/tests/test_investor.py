from stockmatrix import investor, ui, wording
from tests.helpers import synthetic


def mk(tl, fl, rich=False, pct=60, avail=True):
    s = synthetic("X")
    tech = {**s["technical"], "level": tl, "pct": 40}
    fund = {**s["fundamental"], "available": avail, "level": fl, "pct": pct, "rich": rich, "failing": []}
    return tech, fund


def test_strong_business_is_accumulated_even_when_trend_is_weak():
    a = investor.conclude(*mk("weak", "strong"))["action"]
    assert a == "ACCUMULATE GRADUALLY"
    assert investor.conclude(*mk("strong", "strong"))["action"] in ("BUY / ACCUMULATE", "BUY ON PULLBACK")
    assert investor.conclude(*mk("mixed", "strong"))["action"] == "ACCUMULATE IN TRANCHES"


def test_weak_business_is_avoided_whatever_the_trend():
    assert investor.conclude(*mk("weak", "weak"))["action"] == "AVOID"
    c = investor.conclude(*mk("strong", "weak"))
    assert c["action"] == "AVOID (TRADING ONLY)" and "Trade Planner" in c["detail"]


def test_expensive_and_mixed_cases():
    assert investor.conclude(*mk("strong", "quality_exp"))["action"] == "ADD ON DIPS"
    assert investor.conclude(*mk("weak", "quality_exp"))["action"] == "WAIT FOR A BETTER PRICE"
    assert investor.conclude(*mk("strong", "mixed"))["action"] == "SMALL POSITION ONLY"
    assert investor.conclude(*mk("weak", "mixed"))["action"] == "HOLD / WATCH"


def test_missing_fundamentals_means_no_call_not_a_technical_verdict():
    c = investor.conclude(*mk("strong", None, avail=False))
    assert c["action"] == "NOT ENOUGH DATA" and c["composite"] is None
    assert investor.conclude(*mk("strong", "insufficient"))["action"] == "NOT ENOUGH DATA"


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
