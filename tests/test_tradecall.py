import json
from pathlib import Path

from stockmatrix import tradecall as tc

CASES = json.loads((Path(__file__).parents[1] / "web/src/tradecall_cases.json").read_text())


def test_shared_cases_match_the_web_copy():
    for c in CASES["cases"]:
        r = tc.resolve(c["chart"], c["verdict"], c["score"], CASES["levels"], c["holding"])
        assert (r["call"], r["size_factor"]) == (c["call"], c["size_factor"]), c


def test_one_answer_for_the_screenshot_case():
    r = tc.resolve("Wait for the retest", "AVOID", 44.6, {"watch_pct": 45, "buy_pct": 60, "risk": "Moderate"})
    assert r["call"] == "NO TRADE" and r["size_factor"] == 0 and "44.6%" in r["headline"] and "45%" in r["headline"]


def test_the_table():
    lv = {"watch_pct": 45, "buy_pct": 60}
    assert tc.resolve("Buy now", "BUY / ENTER", 70, lv)["call"] == "BUY NOW"
    assert tc.resolve("Buy now", "WATCH / WAIT", 50, lv)["size_factor"] == 0.5
    assert tc.resolve("Do not buy at this price", "BUY / ENTER", 70, lv)["call"] == "WAIT FOR TRIGGER"
    assert tc.resolve("Do not buy now", "BUY / ENTER", 90, lv)["call"] == "NO TRADE"
    assert tc.resolve("Wait for a better entry", None, None, lv)["call"] == "WAIT FOR TRIGGER"
    assert tc.resolve("x", "AVOID", 20, lv, "Hold")["call"] == "HOLD, DO NOT ADD"
    assert tc.resolve("x", "BUY / ENTER", 90, lv, "Reduce or exit")["call"] == "REDUCE OR EXIT"


def test_investor_note_explains_a_different_answer():
    n = tc.investor_note("NO TRADE", "BUY NOW", 3)
    assert "3-month trade" in n and "good business can be a poor trade" in n
    assert "not an investment" in tc.investor_note("BUY NOW", "AVOID", 1)
    assert tc.investor_note("BUY NOW", "BUY NOW", 3).endswith("same way.")
    assert tc.investor_note("NO TRADE", None, 3) is None


def test_pct_format():
    assert tc.pct(44.6) == "44.6%" and tc.pct(45.0) == "45%" and tc.pct(None) == "n/a"


def test_sizing_cap_and_half_size():
    from stockmatrix import sizing
    full = sizing.size(50000, 1, 2132, 2083.36)                     # the screenshot's dip case: 1% risk gave 10 shares = 43% of capital
    capped = sizing.size(50000, 1, 2132, 2083.36, sizing.MAX_POSITION["Moderate"])
    assert full["position_pct"] > 40 and capped["position_pct"] <= 20 and capped["quantity"] == 4
    assert any("Limited to 20%" in n for n in capped["notes"])
    half = sizing.size(50000, 1, 2132, 2083.36, None, 0.5)
    assert half["quantity"] == 5 and any("Half size" in n for n in half["notes"])


def _hz(i, label, v, s):
    return {"id": i, "label": label, "verdict": v, "score_pct": s, "thresholds": {"watch_pct": 45, "buy_pct": 60}}


def test_hindunilvr_case_reads_as_one_story():
    """Research BUY NOW; swing 45 watch; 1-3M 27.8 avoid; 3-6M 38.8 avoid; long-term 70.4 accumulate (the screens of 26 Nov 2026)."""
    rows = [_hz("swing", "Swing", "WATCH / WAIT", 45.0), _hz("positional", "1-3 months", "AVOID", 27.8),
            _hz("quarterly", "3-6 months", "AVOID", 38.8), _hz("longterm", "Long-term", "ACCUMULATE", 70.4)]
    line = tc.synthesis("BUY NOW", rows)
    assert line.startswith("Long-term: buy now") and "no trade yet" in line and "Swing is on watch" in line
    assert "buys in parts" in line                                      # says WHY long-term yes and short-term no are both true


def test_synthesis_other_shapes():
    rows = [_hz("swing", "Swing", "BUY / ENTER", 66), _hz("positional", "1-3 months", "AVOID", 20)]
    assert "not an investment" in tc.synthesis("AVOID", rows)
    rows = [_hz("swing", "Swing", "AVOID", 40), _hz("positional", "1-3 months", "AVOID", 20)]
    assert "closest is Swing at 40%, 5.0 points below" in tc.synthesis("WATCH", rows)
    assert tc.synthesis(None, rows).startswith("Long-term: open Stock Research")


def test_no_signal_is_not_scored_zero():
    from stockmatrix import strategy_engine as se
    quiet = se.strategy("RSI divergence", [se.NT("RSI divergence", "no divergence: no trigger", 2.0)])
    assert quiet["score_pct"] is None and quiet["covered_weight"] == 0 and quiet["answered_weight"] == 2.0
    mixed = se.strategy("X", [se.S("a", "PASS", "", 1.0), se.NT("b", "", 1.0)])
    assert mixed["score_pct"] == 100.0                                   # the silent rule does not halve it


def test_borderline_is_said_out_loud():
    from stockmatrix import strategy_engine as se
    v, why = se.decide("swing", "Moderate", 44.6, 1.0, None)
    assert v == "AVOID" and "44.6%" in why and "Borderline: 0.4 points" in why
    assert "Borderline" not in se.decide("swing", "Moderate", 30, 1.0, None)[1]


def test_every_horizon_refreshes_on_the_same_clock():
    from stockmatrix import service
    assert service._horizon_ttl("longterm") == service._horizon_ttl("swing") == service.cache_ttl()


def test_verdict_does_not_flip_on_a_wobble(monkeypatch):
    from stockmatrix import service
    from stockmatrix.cache import Cache
    c = Cache(":memory:")
    monkeypatch.setattr(service, "cache", lambda: c)
    th = {"watch_pct": 45, "buy_pct": 60}
    r = {"verdict": "WATCH / WAIT", "score_pct": 46.0, "thresholds": th, "reason": ""}
    service._hysteresis(r, "X", "swing", "Moderate")
    r2 = {"verdict": "AVOID", "score_pct": 44.2, "thresholds": th, "reason": "Score 44.2%."}
    service._hysteresis(r2, "X", "swing", "Moderate")
    assert r2["verdict"] == "WATCH / WAIT" and r2["verdict_held"] and "Label held" in r2["reason"] and r2["score_pct"] == 44.2
    r3 = {"verdict": "AVOID", "score_pct": 40.0, "thresholds": th, "reason": ""}
    service._hysteresis(r3, "X", "swing", "Moderate")
    assert r3["verdict"] == "AVOID" and "verdict_held" not in r3       # a clear move changes the label
