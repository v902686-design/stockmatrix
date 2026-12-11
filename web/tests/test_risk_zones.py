import json
import itertools

import numpy as np
import pytest

from stockmatrix import risk_zones as RZ
from tests.synth import daily_from_closes, minute_sessions, trend_closes

HORIZONS = list(RZ.HORIZON_CFG)
RISKS = list(RZ.RISK_CFG)


def frame(h, seed, drift=0.0006, vol=0.012):
    if h in ("scalping", "intraday"):
        from stockmatrix import indicators as ind
        m = minute_sessions(4, drift / 10, vol / 12, seed=seed)
        return ind.resample(m, "3min" if h == "scalping" else "5min")
    d = daily_from_closes(trend_closes(1500, drift, vol, seed=seed), seed=seed)
    if h in ("quarterly", "longterm"):
        from stockmatrix import indicators as ind
        return ind.resample(d, "W-FRI")
    return d


def check_invariants(z):
    e = [x["price"] for x in z["entries"]]
    t = [x["price"] for x in z["trims"]]
    x = z["exit"]["price"]
    assert 0 < x < e[2] < e[1] < e[0] < z["price"] < t[0] < t[1], (x, e, z["price"], t)
    assert sum(a["allocation_pct"] for a in z["entries"]) == 100
    assert x < z["avg_entry"] < e[0] and z["risk_per_share"] > 0
    assert all(r is not None and r > 0 for r in z["reward_risk"]) and z["reward_risk"][1] > z["reward_risk"][0]
    json.dumps(z)                                                          # plain Python types only


@pytest.mark.parametrize("h,risk", list(itertools.product(HORIZONS, RISKS)))
def test_ordering_holds_across_many_random_markets(h, risk):
    for seed in range(12):
        for drift, vol in ((0.0008, 0.012), (-0.0006, 0.02), (0.0, 0.006)):
            check_invariants(RZ.compute_zones(frame(h, seed, drift, vol), h, risk))


def test_extreme_volatility_still_ordered_and_flagged():
    wild = daily_from_closes(trend_closes(400, 0.0, 0.18, seed=3), spread=0.25)
    z = RZ.compute_zones(wild, "positional", "Aggressive")
    check_invariants(z)
    assert z["exit"]["price"] > 0 and any("extreme" in n.lower() for n in z["notes"])


def test_risk_profile_shapes_the_ladder():
    d = frame("swing", 4)
    c, m, a = (RZ.compute_zones(d, "swing", r) for r in ("Conservative", "Moderate", "Aggressive"))
    for i in range(3):                                                                              # conservative never buys shallower than aggressive ...
        assert c["entries"][i]["price"] <= m["entries"][i]["price"] <= a["entries"][i]["price"]
    assert sum(e["price"] for e in c["entries"]) < sum(e["price"] for e in a["entries"])            # ... and is deeper overall (zones may share a structural support)
    gap = lambda z: (z["entries"][2]["price"] - z["exit"]["price"]) / z["atr"]
    assert gap(c) < gap(m) < gap(a)                                                                 # conservative stops are tighter
    assert (c["entries"][2]["allocation_pct"], a["entries"][2]["allocation_pct"]) == (40, 20)      # more capital held back for the deepest zone
    assert c["reward_risk"][0] < m["reward_risk"][0] < a["reward_risk"][0] or c["trims"][0]["basis"] != "1.5R target"   # profit booked sooner unless snapped to resistance


def test_horizons_scale_the_distances():
    d = frame("swing", 5)
    sw = RZ.compute_zones(d, "swing", "Moderate")
    po = RZ.compute_zones(d, "positional", "Moderate")
    assert abs(po["entries"][2]["pct_vs_price"]) > abs(sw["entries"][2]["pct_vs_price"])           # same candles, wider horizon -> wider zones
    assert RZ.compute_zones(frame("scalping", 1), "scalping", "Moderate")["atr_timeframe"] == "3-minute"


def test_zones_snap_to_structure_when_close():
    d = frame("swing", 6)
    z = RZ.compute_zones(d, "swing", "Moderate")
    bases = [e["basis"] for e in z["entries"]]
    assert all(isinstance(b, str) and b for b in bases)
    assert any("ATR" in b or "EMA" in b or "SMA" in b or "swing low" in b or "Bollinger" in b for b in bases)


def test_short_history_falls_back_and_says_so():
    d = daily_from_closes(trend_closes(8))
    z = RZ.compute_zones(d, "swing", "Moderate")
    check_invariants(z)
    assert any("ATR" in n for n in z["notes"])
