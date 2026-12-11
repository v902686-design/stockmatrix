from datetime import date, datetime

from stockmatrix import core, fund_score
from tests.helpers import candles
from tests.test_topup import U, sx12


def test_calibrate_finds_the_informative_check_and_ignores_noise():
    import random
    rnd = random.Random(1)
    samples = []
    for _ in range(200):
        good, noise = rnd.random(), rnd.random()
        samples.append(({"good": good, "noise": noise, "missing": None}, 50.0, good * 10 + rnd.random()))
    r = core.calibrate(samples)
    assert r["ic"]["good"] > 0.8 and abs(r["ic"]["noise"]) < 0.25 and r["ic"]["missing"] is None and r["n"] == 200


def test_calibrate_needs_enough_samples():
    assert core.calibrate([({"a": 1.0}, 50.0, 1.0)] * 5)["ic"]["a"] is None


def _tech(nifty_drift):
    d = candles(420, drift=0.0008, seed=4, end=date(2026, 11, 13))
    nif = candles(420, drift=nifty_drift, seed=9, end=date(2026, 11, 13))
    return core.technical_from_candles("T", "NSE", d, d[-1]["c"], nif, nif[-1]["c"], now=datetime(2026, 11, 15, 12))


def test_market_regime_is_reported_and_warns_only_in_a_falling_market():
    up, down = _tech(0.0005), _tech(-0.002)
    assert up["risk"]["regime"]["state"] == "up" and not any("market regime" in f for f in up["flags"])
    assert down["risk"]["regime"]["state"] == "down"
    assert any("market regime" in f for f in down["flags"]) == (down["level"] in ("strong", "mixed"))


def test_improvement_signals_are_scored_with_the_longer_history():
    r = fund_score.score(dict(U(), sx=sx12()), today=date(2026, 11, 18))
    c = next((c for c in r["checks"] if c["key"] == "fscore"), None)
    assert c is not None and c["group"] == "Quality" and c["got"] is not None and " of " in c["value"]


def test_cyclical_peak_margin_caps_the_pe_credit():
    D = dict(U(), sx=sx12(), cls_text="Iron & Steel")
    S = D["sx"]
    n = len(S["pl"]["Sales"])
    S["pl"]["Net Profit"] = [60.0] * (n - 2) + [600.0, 600.0]                      # a one-year profit spike (last full year), then the TTM column
    base = fund_score.score(D, today=date(2026, 11, 18))
    assert any("cyclical peak" in x for x in base["notes"])
    pe = next(c for c in base["checks"] if c["key"] == "pe_abs")
    assert pe["got"] is None or pe["got"] <= 0.5
    S["pl"]["Net Profit"] = [60.0] * n
    assert not any("cyclical peak" in x for x in fund_score.score(D, today=date(2026, 11, 18))["notes"])


def test_cache_switch_bypasses_data_caching_and_survives_restart(tmp_path):
    from stockmatrix.cache import Cache
    p = str(tmp_path / "c.db")
    c, calls = Cache(p), []
    f = lambda: calls.append(1) or {"v": len(calls)}
    assert c.get_or_compute("analysis:x", 60, f)[1]["cached"] is False and c.get_or_compute("analysis:x", 60, f)[1]["cached"] is True
    c.set_enabled(False)
    assert c.get_or_compute("analysis:x", 60, f)[0] == {"v": 2} and len(calls) == 2         # recomputed, nothing read
    c.set("features:hidden", ["a"], 60)
    assert c.get("features:hidden") == ["a"] and Cache(p).enabled is False                    # settings still work; the switch persists
    c.set_enabled(True)
    assert c.get_or_compute("analysis:x", 60, f)[1]["cached"] is True
    assert c.clear_data() >= 1 and c.get("features:hidden") == ["a"] and c.enabled
