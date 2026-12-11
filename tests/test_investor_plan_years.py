import pytest

from stockmatrix import level_plan as lp
from tests.test_api import P, client, env, sign_in  # noqa: F401

LV = {"full_exit": 100.0, "trim1": 140.0, "entries": [{"price": 120.0}, {"price": 112.0}, {"price": 105.0}]}


def plan(**kw):
    return lp.investor_plan("BUY / ACCUMULATE", 120.0, LV, **kw)


def test_holding_period_is_at_least_a_year_and_buckets_to_1_3_or_5():
    assert [lp.year_bucket(y) for y in (0.5, 1, 2.9, 3, 4.9, 5, 12, None, "x")] == [1, 1, 1, 3, 3, 5, 5, 3, 3]


def test_longer_horizon_builds_more_slowly_and_reviews_less_often():
    one, five = plan(years=1), plan(years=5)
    assert "over 3 to 6 months" in one["intro"] and "over 9 to 12 months" in five["intro"]
    assert "full review at 12 months" in dict((t, b) for t, b, _ in one["steps"])["How often to review"]
    assert "Ignore day-to-day" in dict((t, b) for t, b, _ in five["steps"])["How often to review"]
    assert "5 years or more" in five["basis"] and "1 year" in one["basis"]


def test_risk_profile_sets_pace_trim_and_how_patient_the_stop_is():
    c, m, a = (plan(risk=r) for r in ("Conservative", "Moderate", "Aggressive"))
    assert "5 tranches" in c["intro"] and "4 tranches" in m["intro"] and "3 tranches" in a["intro"]
    trim = lambda p: [b for t, b, _ in p["steps"] if t.startswith("If it rallies")][0]
    assert "33%" in trim(c) and "25%" in trim(m) and "15%" in trim(a)
    stop = lambda p: [t for t, _, _ in p["steps"] if "below Rs 100.00" in t][0]
    assert "closes a week below" in stop(m) and "two weeks in a row" in stop(a) and "two weeks in a row" in stop(plan(years=5))


def test_average_price_adds_the_holding_steps_and_changes_the_adding_maths():
    none = plan()
    assert not any(t.startswith("Your holding") for t, _, _ in none["steps"]) and "your average" not in none["basis"]
    inprofit = plan(avg_price=90.0)
    t = [x[0] for x in inprofit["steps"]]
    assert t[0].startswith("Your holding: +33.3%") and "still book about +11.1%" in inprofit["steps"][1][1].replace("would still book", "still book")
    assert any("If you add near Rs 112.00" in x for x in t)
    below = plan(avg_price=150.0)                                                                          # underwater: adding is averaging down
    add = [b for t_, b, _ in below["steps"] if t_.startswith("If you add near")][0]
    assert "about Rs 131.00" in add and "business is unchanged" in add
    assert "your average Rs 150.00" in below["basis"]


def test_avoid_call_never_suggests_averaging_down():
    p = lp.investor_plan("AVOID", 80.0, {"full_exit": 100.0}, avg_price=120.0)
    assert any(t == "Do not average down" for t, _, _ in p["steps"])
    q = lp.investor_plan("AVOID", 130.0, {"full_exit": 100.0}, avg_price=100.0)
    assert any(t == "Consider selling in stages" for t, _, _ in q["steps"])


def test_plan_endpoint_follows_inputs_and_rejects_bad_ones(client):
    h = sign_in(client, "boss")
    ok = client.get(f"{P}/stocks/NTPC/plan", params={"risk": "Aggressive", "years": 5, "avg_price": 100}, headers=h)
    assert ok.status_code == 200
    d = ok.json()
    assert d["years"] == 5 and d["risk"] == "Aggressive" and "your average Rs 100.00" in d["plan"]["basis"]
    assert client.get(f"{P}/stocks/NTPC/plan", params={"risk": "Reckless"}, headers=h).status_code == 422
    assert client.get(f"{P}/stocks/NTPC/plan", params={"years": 0.5}, headers=h).status_code == 422          # shorter than a year is not a long-term plan
