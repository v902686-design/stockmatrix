from datetime import date, datetime, timedelta

from stockmatrix import core
from tests.helpers import candles


def weekly(n, start, end_price):
    """n weekly bars rising smoothly from start to end_price."""
    d0 = date(2026, 11, 13) - timedelta(weeks=n - 1)
    out = []
    for i in range(n):
        p = start + (end_price - start) * i / (n - 1)
        out.append({"d": d0 + timedelta(weeks=i), "h": p * 1.02, "l": p * 0.98, "c": p, "v": 1e6})
    return out


def tech(long_weekly=None):
    d = candles(420, drift=0.0006, seed=4, end=date(2026, 11, 13))
    nif = candles(420, drift=0.0003, seed=9, end=date(2026, 11, 13))
    return core.technical_from_candles("TEST", "NSE", d, d[-1]["c"], nif, nif[-1]["c"], now=datetime(2026, 11, 15, 12), long_weekly=long_weekly)


def names(t):
    return {c["name"] for c in t["checks"]}


def test_without_long_history_nothing_changes():
    t = tech()
    assert "Price vs 200-week MA" not in names(t) and not any(n.startswith("Place in the") for n in names(t)) and "long" not in t["risk"]


def test_ten_years_of_weekly_bars_add_the_secular_trend_and_range_checks_and_risk_context():
    base = tech()
    price = base["price"]
    t = tech(weekly(520, price * 0.4, price))                          # a steady 10-year climb ending at today's price
    by = {c["name"]: c for c in t["checks"]}
    assert by["Price vs 200-week MA"]["got"] == 1.0 and by["Price vs 200-week MA"]["pillar"] == "Trend" and by["Price vs 200-week MA"]["w"] == 0.5
    rng = next(c for c in t["checks"] if c["name"].startswith("Place in the"))
    assert rng["pillar"] == "Position" and rng["got"] == 1.0
    assert t["risk"]["long"]["years"] == 10.0 and t["risk"]["long"]["max_drawdown_pct"] < 10


def test_a_long_decline_scores_against_the_stock():
    price = tech()["price"]
    t = tech(weekly(520, price * 3, price))                            # a decade of falling prices
    by = {c["name"]: c for c in t["checks"]}
    assert by["Price vs 200-week MA"]["got"] == 0.0
    assert next(c for c in t["checks"] if c["name"].startswith("Place in the"))["got"] == 0.0
    assert t["risk"]["long"]["max_drawdown_pct"] > 50


def test_too_little_weekly_history_adds_nothing():
    price = tech()["price"]
    t = tech(weekly(100, price * 0.8, price))
    assert "Price vs 200-week MA" not in names(t)
