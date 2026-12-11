import os

from stockmatrix import core, fund_score, fundamentals as F, service, ui
from tests.test_app import GUEST, app, setup
from tests.test_fundamentals import raw
from tests.helpers import synthetic


def test_verdict_card_escapes_and_colours():
    h = ui.verdict_card("<script>x</script>", "ABC", "NSE", 100.0, -1.5, "AVOID", "bad <b>", ["chip & co"])
    assert "<script>" not in h and "&lt;script&gt;" in h and "chip &amp; co" in h
    assert ui.BAD in h and "-1.50%" in h
    assert ui.tone("BUY / ACCUMULATE") == ui.GOOD and ui.tone("WAIT") == ui.WARN and ui.tone("AVOID") == ui.BAD


def test_range_bar_position_and_degenerate_cases():
    assert ui.range_position(100, 200, 150) == 0.5
    assert ui.range_position(100, 200, 250) == 1.0 and ui.range_position(100, 200, 50) == 0.0
    assert ui.range_position(100, 100, 100) is None and ui.range_position(None, 5, 3) is None
    assert ui.range_bar(100, 100, 100) == ""
    assert "50% of the range" in ui.range_bar(100, 200, 150)


def test_compare_rows_direction_depends_on_metric():
    h = ui.compare_rows([{"metric": "P/E", "company": 20, "sector": 30, "lower_is_better": True},
                         {"metric": "ROE", "company": 5, "sector": 11, "lower_is_better": False}])
    assert h.count(ui.GOOD) == 1 and h.count(ui.BAD) == 1


def test_check_cards_group_and_status_pills():
    res = fund_score.score(F.to_screener_layout(F.normalize(raw())))
    h = ui.check_cards(res["checks"])
    for g in ("Valuation", "Quality", "Growth", "Cash", "Ownership"):
        assert g in h
    assert "Misses the benchmark" in h and "Meets the benchmark" in h


def test_scorecard_exposes_display_data():
    res = fund_score.score(F.to_screener_layout(F.normalize(raw())))
    assert {r["metric"] for r in res["sector_compare"]} >= {"P/E", "ROE", "P/B"}
    assert res["financials"]["years"][-1] == "Mar 2026" and res["financials"]["profit"][-1] == 141.36
    assert res["holders"]["rows"]["Promoters"] == [54.03] * 4


def test_page_renders_upstox_style_result_and_passes_basis(monkeypatch):
    setup(monkeypatch)
    D = F.to_screener_layout(F.normalize(raw()))
    seen = []

    def ev(sym, exch="NSE"):
        s = synthetic(sym)
        seen.append(getattr(core._basis_tl, "v", None))
        return {**s, "fundamental": fund_score.score(D), "conclusion": None}
    monkeypatch.setattr(core, "evaluate", ev)
    at = app()
    at.text_input[0].set_value('NTPC')
    [b for b in at.button if b.label == 'Analyze'][0].click().run()
    assert not at.exception, at.exception
    html = " ".join(m.value for m in at.markdown)
    assert "sm-card" in html and "52-week range" in html
    assert seen == ["consolidated"]
    radio = [r for r in at.radio if r.label == "Financials"][0]
    radio.set_value("Standalone")
    [b for b in at.button if b.label == 'Analyze'][0].click().run()
    assert not at.exception and seen == ["consolidated", "standalone"]     # separate cache entry per basis


def test_basis_context_restores_previous_value():
    with core.fundamentals_basis("standalone"):
        assert core._basis_tl.v == "standalone"
        with core.fundamentals_basis("bogus"):
            assert core._basis_tl.v == "consolidated"
        assert core._basis_tl.v == "standalone"


def test_ring_bands_and_badges():
    from stockmatrix import ui
    assert ui.band(66)[1] == "STRONG" and ui.band(65.9)[1] == "MIXED" and ui.band(40)[1] == "MIXED"
    assert ui.band(39)[1] == "WEAK" and ui.band(None)[1] == "N/A"
    g = ui.ring_gauge(72)
    assert 'role="meter"' in g and "STRONG" in g and "72" in g and "stroke-dasharray" in g
    na = ui.ring_gauge(None)
    assert "N/A" in na and "stroke-dasharray" not in na
    html = ui.verdict_card("X", "X", "NSE", 10.0, 1.0, "BUY", "d", ["Sector: Energy"],
                           [ui.score_badge("Technical · price trend", 30), ui.score_badge("Fundamental · business & value", None)])
    assert "WEAK" in html and "N/A" in html and "Sector: Energy" in html
    assert "Strong 66" in ui.score_legend()


def test_verdict_card_facts_strip():
    from stockmatrix import ui
    html = ui.verdict_card("X", "X", "NSE", 10.0, 1.0, "BUY", "d", [], [], [("P/E", "14.2", "Sector 18 · cheaper"), ("12-month return", "-9.8%", None)])
    assert "sm-facts" in html and "14.2" in html and "Sector 18" in html and "-9.8%" in html
    assert "sm-facts" not in ui.verdict_card("X", "X", "NSE", 10.0, 1.0, "BUY", "d")


def test_levels_card_lists_trailing_stop_only_when_tighter_than_exit():
    from stockmatrix import ui
    html = ui.levels_card({"levels": {"full_exit": 757.0, "trail": None, "entries": [{"price": 777.6}]}}, 777.6)
    assert "Full exit line" in html and "Trailing stop" not in html


def test_level_plan_investor_below_and_above_trend():
    from stockmatrix import level_plan as lp, ui
    below = lp.investor_plan("ACCUMULATE GRADUALLY", 320.4, {"full_exit": 354.38, "trim1": 460.7})
    assert below["steps"][0][0].startswith("Now: price Rs 320.40, 9.6% below") and "small first tranche" in below["steps"][0][1]
    assert "4 tranches" in below["intro"] and any("weekly close above Rs 354.38" in t for t, _, _ in below["steps"])
    assert any("Rs 460.70" in t for t, _, _ in below["steps"])
    above = lp.investor_plan("BUY / ACCUMULATE", 120.0, {"full_exit": 100.0, "entries": [{"price": 120.0}, {"price": 112.0}, {"price": 105.0}]}, risk="Conservative")
    assert "5 tranches" in above["intro"] and "Conservative" in above["steps"][1][1] and any("below Rs 100.00" in t for t, _, _ in above["steps"])
    wait = lp.investor_plan("WAIT", 320.4, {"full_exit": 354.38})
    assert "No purchase" in wait["intro"] and "wait" in wait["steps"][0][1]
    assert lp.investor_plan("BUY", 10, {}) is None
    html = ui.plan_card(below)
    assert "sm-plan" in html and "not personal advice" in html and "<script" not in html


def test_level_plan_planner_uses_zones_and_changes_with_verdict():
    from stockmatrix import level_plan as lp
    res = {"symbol": "X", "horizon": "swing", "horizon_label": "Swing / Weekly", "risk_profile": "Aggressive", "price": 100.0, "verdict": "BUY / ENTER",
           "zones": {"entries": [{"label": "Buy zone 1", "price": 98.0, "pct_vs_price": -2.0, "allocation_pct": 50},
                                 {"label": "Buy zone 2", "price": 95.0, "pct_vs_price": -5.0, "allocation_pct": 30}],
                     "trims": [{"label": "Trim 1", "price": 110.0, "pct_vs_price": 10.0}], "exit": {"price": 90.0, "pct_vs_price": -10.0}, "max_loss_pct_of_position": 6.5}}
    p = lp.planner_plan(res)
    assert p["basis"] == "Swing / Weekly · Aggressive risk" and "50%" in p["steps"][0][1] and "6.5%" in p["steps"][-2][1]
    res["verdict"] = "WAIT"
    assert "no purchase" in lp.planner_plan(res)["intro"].lower()


def test_check_cards_use_icons_not_pass_fail_words():
    from stockmatrix import ui
    html = ui.check_card("Valuation", [{"name": "P/E vs sector", "value": "12.5", "status": "FAIL"}, {"name": "P/B", "value": "2", "status": "PASS"},
                                       {"name": "X", "value": "1", "status": "PART"}, {"name": "Y", "value": "n/a", "status": "N/A"}])
    assert "sm-pill" not in html and ">PASS<" not in html and ">FAIL<" not in html
    assert "✓" in html and "✕" in html and "!" in html and "1 of 3 pass" in html
    assert 'aria-label="Misses the benchmark"' in html and "Strong" not in ui.status_legend()


def test_overview_scorecard_parts():
    from stockmatrix import ui
    parts = ui.fund_parts([{"group": "Valuation", "status": "FAIL"}, {"group": "Valuation", "status": "PASS"}, {"group": "Quality", "status": "PASS"}, {"group": "Cash", "status": "N/A"}])
    assert parts == [("Valuation", 1, 2), ("Quality", 1, 1)]
    html = ui.score_panel("Fundamental · business & value", 88, [("Valuation", 1, 4)], "note")
    assert "STRONG" in html and "1 of 4" in html and "role=\"img\"" not in html
    assert "WEAK" in ui.score_panel("Technical · price trend", 20, [], "n") and "N/A" in ui.score_panel("x", None, [], "n")
    assert "Misses the benchmark" in ui.missed_chips(["P/E vs sector"]) and "<script" not in ui.missed_chips(["<script>"])


def test_technical_pillar_cards():
    from stockmatrix import ui
    pillars = [{"name": "Trend", "points": 3.0, "max": 3.0}, {"name": "Momentum", "points": 0.5, "max": 2.0}]
    checks = [{"pillar": "Trend", "name": "Price above 200-DMA", "value": "+18% vs DMA", "status": "PASS"},
              {"pillar": "Momentum", "name": "RSI weekly", "value": "30", "status": "FAIL"}]
    html = ui.pillar_cards(pillars, checks)
    assert "Trend" in html and "3 of 3 points" in html and "0.5 of 2 points" in html and "Price above 200-DMA" in html
    assert "Meets the benchmark" in html and "Misses the benchmark" in html
    head = ui.tech_head(74, "Trend supports your buy.", "Nifty 50")
    assert "STRONG" in head and "Nifty 50" in head
    r = ui.return_cards({"r3": 1.3, "r6": -4.0, "r12": None})
    assert "+1.3%" in r and "-4.0%" in r and "n/a" in r


def test_results_table_window_and_formatting():
    from stockmatrix import ui
    periods = ["Sep 2026", "Jun 2026", "Mar 2026", "Dec 2025"]
    rows = [("Sales", [1192.0, 820.0, 1794.0, 1083.0]), ("OPM %", [7.0, 0.0, 15.0, None]), ("Net Profit", [-49.28, 6.49, 9.97, 3.86])]
    h = ui.results_table(periods, rows, start=0, size=2)
    assert "SEP&#x27;26" in h or "SEP'26" in h
    assert "JUN" in h and "MAR" not in h and "1,192" in h and "-49.28" in h and "7%" in h and "In Rs. crore" in h
    h2 = ui.results_table(periods, rows, start=2, size=6)
    assert "MAR" in h2 and "DEC" in h2 and "SEP" not in h2 and "–" in h2
    assert "<script" not in ui.results_table(["<script>"], [("<b>", [1.0])])


def test_standard_accounts_get_no_strong_weak_words():
    adv = ui.score_panel("Technical", 18, [("Trend", 1, 3)], "n", words=True)
    neu = ui.score_panel("Technical", 18, [("Trend", 1, 3)], "n", words=False)
    assert "WEAK" in adv and "WEAK" not in neu and "Trend" in neu
    assert "WEAK" in ui.tech_head(18, "Price trend is weak", "Nifty 50") and "WEAK" not in ui.tech_head(18, "Price trend is weak", "Nifty 50", advisory=False)
    assert "Weak 0–39" in ui.score_legend() and "Weak" not in ui.score_legend(words=False)


def test_short_history_flags_become_a_plain_language_notice():
    from stockmatrix import presenters
    assert presenters.history_notice([]) is None and presenters.history_notice(["illiquid"]) is None
    n = presenters.history_notice(["short history (34 candles): trend checks unavailable", "very short history (34 candles): most checks unavailable"])
    assert n["title"] == "Very little price history" and n["candles"] == 34 and "34 trading days" in n["body"] and "candles" not in n["body"]
    n = presenters.history_notice(["short history (80 candles): trend checks unavailable"])
    assert n["title"] == "Limited price history" and n["level"] == "warn"
    n = presenters.history_notice(["short history (150 candles): trend scored on 100-DMA, not 200-DMA"])
    assert n["level"] == "info" and "100-day average" in n["body"]
    assert "Limited price history" in ui.history_card(n | {"title": "Limited price history"}) and ui.history_card(None) == ""
