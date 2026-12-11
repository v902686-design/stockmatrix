import numpy as np
import pandas as pd
import pytest

from stockmatrix import entryplan as ep
from tests.test_api import P, client, env, sign_in  # noqa: F401  (fixtures)
from tests.test_outlook import series


def frame(closes, spread=0.01, n_vol=1e6):
    c = np.asarray(closes, float)
    o = np.r_[c[0], c[:-1]]
    w = np.random.default_rng(1).uniform(0.4, 1.0, (2, len(c))) * spread / 2             # distinct wicks, so a peak is never a tie with its neighbour
    return pd.DataFrame({"open": o, "high": np.maximum(o, c) * (1 + w[0]), "low": np.minimum(o, c) * (1 - w[1]), "close": c, "volume": n_vol}, index=pd.bdate_range(end="2026-11-20", periods=len(c)))


def range_then(last, n=300):
    """A long range between about 100 and 120 with clear swings, ending at `last`."""
    t = np.arange(n - 8)
    base = 110 + 9.5 * np.sin(t / 5.5)
    return frame(np.r_[base, np.linspace(base[-1], last, 8)])


def test_levels_surround_the_price_and_distances_are_signed_the_right_way():
    pl = ep.plan(range_then(112))
    assert pl["support"] < pl["price"] < pl["resistance"] and pl["up_pct"] > 0 and pl["down_pct"] > 0
    assert pl["rr"] == pytest.approx((pl["resistance"] - pl["price"]) / (pl["price"] - pl["support"]), rel=0.02)


def test_near_resistance_with_a_poor_ratio_is_do_not_buy_at_this_price():
    pl = ep.plan(range_then(117))
    assert pl["rr"] is not None and pl["rr"] < ep.AVOID_RR
    assert pl["decision"]["action"] in ("Do not buy at this price", "Wait for the retest", "Do not buy now")


def test_near_support_with_a_good_ratio_can_say_buy_now():
    pl = ep.plan(range_then(102.5))
    if pl["rr"] and pl["rr"] >= ep.BUY_RR and pl["lean"]["daily"] != "Down":
        assert pl["decision"]["action"] == "Buy now" and pl["decision"]["tone"] == "good"
    assert pl["decision"]["action"] in ("Buy now", "Wait for a better entry", "Do not buy now")


def test_both_triggers_have_a_sane_entry_stop_and_targets():
    pl = ep.plan(range_then(112))
    ids = {t["id"]: t for t in pl["triggers"]}
    b = ids["breakout"]
    assert b["entry"][0] > pl["resistance"] and b["stop"] < pl["resistance"] and b["t1"] > b["entry"][1] and b["t2"] >= b["t1"] and b["time_stop_weeks"] == 4
    d = ids["dip"]
    assert d["stop"] < d["entry"][0] <= d["entry"][1] < d["t1"] and d["time_stop_weeks"] >= 2
    for t in (b, d):
        assert t["risk_pct"] > 0 and t["reward_pct"] > 0
    assert pl["skip_after_weeks"] >= 2 and "skip" in pl["skip_rule"].lower() and pl["summary"][0].startswith("Action today:")


def test_time_stops_scale_with_the_horizon():
    a, b = ep.plan(range_then(112), 1), ep.plan(range_then(112), 6)
    assert a["triggers"][0]["time_stop_weeks"] < b["triggers"][0]["time_stop_weeks"] and a["skip_after_weeks"] <= b["skip_after_weeks"]


def test_a_steady_downtrend_is_do_not_buy_now_and_offers_no_dip_buy():
    pl = ep.plan(series("down", seed=4))
    assert pl["decision"]["action"] == "Do not buy now" and all(t["id"] != "dip" for t in pl["triggers"])


def test_short_history_gives_a_reason():
    assert "reason" in ep.plan(range_then(112).iloc[-50:])


def test_holding_view_uses_the_same_levels_against_the_average_cost():
    pl = ep.plan(range_then(112))
    h = ep.holding(pl, 100.0)
    assert h["pnl_pct"] == pytest.approx(12.0, abs=0.1) and h["stop"] < pl["price"] and h["action"] in ("Hold", "Hold, do not add", "Reduce or exit")
    assert ep.holding(pl, None) is None and ep.holding({"reason": "x"}, 100) is None


def test_api_entry_plan_is_for_admin_and_premium_and_validates_inputs(client, env):
    from stockmatrix import service
    env.setattr(service, "entry_plan", lambda sym, exch="NSE", months=3, avg=None, booking="half": {**ep.plan(range_then(112), months, booking), "holding": ep.holding(ep.plan(range_then(112), months), avg) if avg else None})
    admin, std = sign_in(client, "boss"), sign_in(client, "asha")
    r = client.get(f"{P}/planner/entry-plan?symbol=ULTRACEMCO&months=3&avg_cost=100", headers=admin)
    assert r.status_code == 200 and r.json()["decision"]["action"] and r.json()["holding"]["pnl_pct"] > 0
    assert client.get(f"{P}/planner/entry-plan?symbol=X&months=2", headers=admin).status_code == 422
    assert client.get(f"{P}/planner/entry-plan?symbol=X&months=3", headers=std).status_code == 403


def test_api_entry_plan_adds_a_position_size_to_each_trigger(client, env):
    from stockmatrix import service
    env.setattr(service, "entry_plan", lambda sym, exch="NSE", months=3, avg=None, booking="half": {**ep.plan(range_then(112), months, booking), "holding": None})
    admin = sign_in(client, "boss")
    r = client.get(f"{P}/planner/entry-plan?symbol=TCS&months=3&capital=500000&risk_pct=1", headers=admin).json()
    for t in r["triggers"]:
        sz = t["sizing"]
        by_risk, by_cap = int(5000 // (t["entry_mid"] - t["stop"])), int(500000 * 0.20 // t["entry_mid"])   # Moderate: at most 20% of capital in one stock
        assert sz["quantity"] == min(by_risk, by_cap) and sz["max_loss"] <= 5000 and t["entry"][0] <= t["entry_mid"] <= t["entry"][1]
        assert sz["position_pct"] <= 20.0 + 1e-6
    assert r["score_levels"] == {"watch_pct": 45, "buy_pct": 60, "risk": "Moderate"} and "investor" in r
    assert "sizing" not in client.get(f"{P}/planner/entry-plan?symbol=TCS&months=3", headers=admin).json()["triggers"][0]
    assert client.get(f"{P}/planner/entry-plan?symbol=TCS&months=3&capital=500000&risk_pct=9", headers=admin).status_code == 422


def test_dip_zone_never_sits_above_the_price_or_the_resistance():
    for last in (101, 104, 108, 112, 117):
        pl = ep.plan(range_then(last))
        for t in pl["triggers"]:
            if t["id"] == "dip":
                assert pl["support"] < t["entry"][0] < t["entry"][1] <= pl["price"] and t["entry"][1] < pl["resistance"]
                assert t["stop"] < t["entry"][0]


def test_dip_condition_says_so_when_the_price_is_already_at_support():
    pl = ep.plan(range_then(101))
    dip = [t for t in pl["triggers"] if t["id"] == "dip"]
    if dip and pl["price"] <= pl["support"] + pl["atr"]:
        assert "already near support" in dip[0]["condition"]


def test_breakout_first_target_stops_at_the_resistance_in_its_way(monkeypatch):
    import pandas as pd
    closes = [100.0] * 196 + [102.0, 102.0, 102.0, 105.0]          # a range under 102, then a breakout close at 105
    idx = pd.bdate_range("2025-01-01", periods=len(closes))
    df = pd.DataFrame({"open": closes, "high": [c + 1 for c in closes], "low": [c - 1 for c in closes], "close": closes, "volume": 1e6}, index=idx)
    n = len(df)
    monkeypatch.setattr(ep.st, "swings", lambda *a, **k: [(n - 60, "H", 108.0), (n - 30, "L", 97.0)])   # resistance 108 overhead, support 97
    monkeypatch.setattr(ep.ol, "analyze", lambda d: {"weekly": {"direction": "Up"}, "daily": {"direction": "Up"}})
    pl = ep.plan(df, 3)
    assert pl["breakout_level"] and pl["resistance"] == 108.0
    br = next(t for t in pl["triggers"] if t["id"] == "breakout")
    mid = (br["entry"][0] + br["entry"][1]) / 2
    assert mid + 2 * (mid - br["stop"]) > 108                        # 2x the risk would have targeted beyond the resistance
    assert br["t1"] == 108.0 and "next resistance" in br["t1_rule"] and br["rr"] < 2


def test_each_holding_period_reads_its_own_chart():
    df = range_then(112)
    p1, p3, p6 = ep.plan(df, 1), ep.plan(df, 3), ep.plan(df, 6)
    assert p1.get("bar") == "daily" and p3.get("bar") == "daily"
    if "reason" not in p6:
        assert p6["bar"] == "weekly" and "weekly" in p6["frame"] and all("weekly" in t["stop_rule"] for t in p6["triggers"])
        assert p6["as_of"] == str(df.index[-1])[:10]                     # the daily date, not the weekly bar's Friday
    assert "6 months" in p1["frame"] and "12 months" in p3["frame"]


def test_api_overview_and_long_term_plan(client, env):
    from stockmatrix import service
    rows = {"swing": ("WATCH / WAIT", 45.0), "positional": ("AVOID", 27.8), "quarterly": ("AVOID", 38.8), "longterm": ("ACCUMULATE", 70.4)}
    env.setattr(service, "analyze_horizon", lambda sym, h, risk, **k: {"verdict": rows[h][0], "score_pct": rows[h][1], "thresholds": {"watch_pct": 45, "buy_pct": 60}, "as_of": "2026-11-26"})
    dec = {"call": "BUY NOW", "headline": "Good business", "business": 74, "trend": 47, "entry": 72, "levels": {"price": 2141.8, "exit_line": 2109.91, "dma_label": 200},
           "rules": [], "you": {}, "change": [], "valid_until": "14 Feb 2027"}
    env.setattr(service, "investor_peek", lambda *a, **k: dec)
    admin = sign_in(client, "boss")
    r = client.get(f"{P}/planner/overview?symbol=HINDUNILVR&risk=Moderate", headers=admin).json()
    assert [h["id"] for h in r["horizons"]][:2] == ["swing", "positional"] and r["investor"]["call"] == "BUY NOW"
    assert "buys in parts" in r["summary"]
    lt = client.get(f"{P}/planner/investor?symbol=HINDUNILVR&risk=Moderate", headers=admin).json()
    assert lt["decision"]["levels"]["exit_line"] == 2109.91              # the same exit line as Research, not a swing level


def _series(closes, start="2024-06-03"):
    import numpy as np
    import pandas as pd
    c = np.asarray(closes, float)
    idx = pd.bdate_range(start, periods=len(c))
    o = np.r_[c[0], c[:-1]]
    return pd.DataFrame({"open": o, "high": np.maximum(o, c) * 1.006, "low": np.minimum(o, c) * 0.994, "close": c, "volume": 1e6}, index=idx)


def _wave(n, a, b, amp=0.04, period=18):
    import numpy as np
    t = np.arange(n)
    return np.linspace(a, b, n) * (1 + amp * np.sin(2 * np.pi * t / period))


def test_checklist_has_the_five_questions_and_a_clear_verdict():
    pl = ep.plan(_series(_wave(320, 100, 160)), 3)
    ck = pl["checklist"]
    assert [i["q"] for i in ck["items"]] == ["Is the price in a buy zone?", "Is the stop clear?", "Is reward:risk 2 or more?", "Is RSI below 70?", "Am I buying without FOMO?"]
    assert ck["passed"] == sum(i["ok"] for i in ck["items"])
    assert ck["verdict"].startswith("All 5 yes") if ck["ok"] else ck["verdict"].startswith("Wait: ")


def test_fomo_run_up_is_never_a_buy_now():
    import numpy as np
    closes = list(_wave(300, 100, 120)) + list(np.linspace(120, 135, 6)[1:])          # +12% in five sessions
    pl = ep.plan(_series(closes), 3)
    fomo = pl["checklist"]["items"][4]
    assert pl["daily"]["fomo"] and not fomo["ok"] and "five sessions" in fomo["detail"]
    assert pl["decision"]["action"] != "Buy now"


def test_rsi_below_30_is_a_dip_signal_only_in_an_uptrend():
    import numpy as np
    up = list(np.linspace(100, 200, 300)) + list(np.linspace(200, 180, 9)[1:])        # a sharp dip, still far above the 200-DMA
    pu = ep.plan(_series(up), 3)
    assert pu["daily"]["rsi"] < 30 and pu["daily"]["uptrend"] and pu["daily"]["rsi_dip"]
    assert pu["checklist"]["items"][3]["ok"] and "dip-buy signal" in pu["checklist"]["items"][3]["detail"]
    down = list(np.linspace(200, 100, 300)) + list(np.linspace(100, 85, 9)[1:])       # the same dip inside a long downtrend
    pd_ = ep.plan(_series(down), 3)
    if "daily" in pd_:
        assert pd_["daily"]["rsi"] < 30 and not pd_["daily"]["uptrend"]
        if not pd_["daily"]["at_weekly_support"]:
            assert pd_["daily"]["falling_knife"] and not pd_["checklist"]["items"][3]["ok"] and "falling knife" in pd_["checklist"]["items"][3]["detail"]


def test_three_levels_each_way_are_real_steps():
    pl = ep.plan(_series(_wave(320, 100, 160, amp=0.08, period=24)), 3)
    for key in ("supports", "resistances"):
        lv = [x["level"] for x in pl[key]]
        assert len(lv) <= 3 and all(abs(a - b) >= pl["atr"] - 1e-6 for a, b in zip(lv, lv[1:]))
    assert all(x["pct"] < 0 for x in pl["supports"]) and all(x["pct"] > 0 for x in pl["resistances"])


def test_30_30_40_booking():
    pl = ep.plan(_series(_wave(320, 100, 160, amp=0.08, period=24)), 3, "30-30-40")
    assert pl["booking"] == "30-30-40"
    for t in pl["triggers"]:
        tg = t["targets"]
        assert [x["pct"] for x in tg] == [30, 30, 40]
        prices = [x["price"] for x in tg if x["price"]]
        assert prices == sorted(prices) and len(set(prices)) == len(prices)
    half = ep.plan(_series(_wave(320, 100, 160, amp=0.08, period=24)), 3)
    assert all([x["pct"] for x in t["targets"]] == [50, 50] for t in half["triggers"])
