import pytest

from stockmatrix import sizing


def test_quantity_comes_from_the_risk_budget():
    s = sizing.size(500000, 1, 100, 95)                       # risk Rs 5,000 at Rs 5 a share
    assert s["risk_amount"] == 5000 and s["per_share_risk"] == 5 and s["quantity"] == 1000
    assert s["position_value"] == 100000 and s["position_pct"] == 20 and s["max_loss"] == 5000
    assert [t["price"] for t in s["targets"]] == [105, 110, 115] and [t["gain"] for t in s["targets"]] == [5000, 10000, 15000]
    assert s["notes"] == []


def test_quantity_rounds_down_never_up():
    x = sizing.size(1000000, 1, 50, 47)
    assert x["quantity"] == 3333 and x["max_loss"] == 9999 and x["max_loss"] <= x["risk_amount"]


def test_a_tight_stop_is_capped_by_capital_and_says_so():
    s = sizing.size(100000, 2, 100, 99.5)                     # risk budget would buy 4,000 shares = Rs 4 lakh
    assert s["quantity"] == 1000 and s["position_value"] == 100000
    assert any("Limited by capital" in n for n in s["notes"])


def test_too_small_a_budget_gives_zero_with_advice():
    s = sizing.size(10000, 0.5, 2000, 1800)
    assert s["quantity"] == 0 and any("too small" in n for n in s["notes"])


def test_wide_stops_and_big_positions_are_flagged():
    s = sizing.size(100000, 2, 100, 85)
    assert any("wide" in n for n in s["notes"])
    assert any("of your capital in one stock" in n for n in sizing.size(100000, 1, 100, 98)["notes"])


@pytest.mark.parametrize("args,msg", [((0, 1, 100, 95), "Capital"), ((1e5, 0, 100, 95), "Risk per trade"), ((1e5, 9, 100, 95), "Risk per trade"),
                                      ((1e5, 1, 100, 100), "below the entry"), ((1e5, 1, 100, 120), "below the entry"), ((1e5, 1, -1, -2), "more than zero"),
                                      (("x", 1, 100, 95), "number"), ((1e5, 1, float("nan"), 95), "number"), ((1e5, 1, None, 95), "number")])
def test_bad_input_is_refused_with_a_readable_message(args, msg):
    with pytest.raises(ValueError, match=msg):
        sizing.size(*args)
