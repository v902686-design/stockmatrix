import numpy as np
import pandas as pd

from stockmatrix import sectorindex
from stockmatrix import volumegain as vg
from stockmatrix.cache import Cache


def frame(n=260, last_vol=3e6, last_chg=0.03, drift=0.001, seed=7, close_pos=0.9):
    """A gentle uptrend on steady volume, then one last session with the given volume and % change."""
    rng = np.random.default_rng(seed)
    c = 100 * np.exp(np.cumsum(rng.normal(drift, 0.005, n)))
    c[-1] = c[-2] * (1 + last_chg)
    hi, lo = c * 1.01, c * 0.99
    rng_ = c[-1] * 0.04
    lo[-1] = c[-1] - close_pos * rng_
    hi[-1] = lo[-1] + rng_
    v = np.full(n, 1e6)
    v[-1] = last_vol
    idx = pd.bdate_range(end="2026-12-10", periods=n)
    return pd.DataFrame({"open": c, "high": hi, "low": lo, "close": c, "volume": v}, index=idx)


def test_a_high_volume_up_day_qualifies():
    m = vg.analyze_df(frame())
    assert m and m["vol_x"] == 3.0 and abs(m["chg_pct"] - 3.0) < 0.01 and m["date"] == "2026-12-10"
    assert m["above50"] and m["above200"] and m["close_pos"] >= 0.75 and m["turnover_cr"] > 0 and m["avg_days"] == vg.AVG_DAYS


def test_low_volume_or_a_down_or_flat_day_does_not_qualify():
    assert vg.analyze_df(frame(last_vol=1.5e6)) is None              # only 1.5x
    assert vg.analyze_df(frame(last_chg=-0.03)) is None              # heavy volume on a fall is selling, not a gainer
    assert vg.analyze_df(frame(last_chg=0.005)) is None              # below the 1% minimum gain
    assert vg.analyze_df(frame().iloc[:30]) is None                  # short history


def test_thresholds_can_be_passed_in():
    assert vg.analyze_df(frame(last_vol=1.5e6), vol_min=1.4)
    assert vg.analyze_df(frame(last_chg=0.005), chg_min=0.2)
    assert vg.analyze_df(frame(last_vol=3e6), vol_min=4.0) is None


def test_score_rewards_bigger_volume_and_flags_weak_closes_and_chasing():
    a, b = vg.analyze_df(frame(last_vol=6e6)), vg.analyze_df(frame(last_vol=2.2e6))
    assert vg.score(a) > vg.score(b)
    weak = vg.analyze_df(frame(close_pos=0.2))
    assert "closed in the lower half of the day's range" in vg.flags(weak)
    hot = vg.analyze_df(frame(last_chg=0.15))
    assert any("chase risk" in f for f in vg.flags(hot))
    r = vg.row_for(a, {"symbol": "T", "sector": "Power", "mcap": 1e5}, "large")
    assert 1 <= r["score10"] <= 10 and r["conviction"] == r["tech"] and r["name"] == "T"


def test_tiers_respect_liquidity_and_the_top_n():
    m = {**vg.analyze_df(frame()), "adv_cr": 50.0}
    uni = [{"symbol": f"S{i}", "name": f"Co{i}", "sector": "P", "mcap": 9e5 - i} for i in range(5)]
    recs = {u["symbol"]: dict(m) for u in uni}
    recs["S0"] = {**m, "adv_cr": 0.1}
    t = vg.build_tiers(recs, uni, top=3)
    assert [r["symbol"] for r in t["large"]] == ["S1", "S2", "S3"]


def test_publish_keeps_only_the_latest_session():
    cache = Cache(":memory:")
    m = {**vg.analyze_df(frame()), "adv_cr": 50.0}
    uni = [{"v": 2, "symbol": f"S{i}", "name": f"Co{i}", "sector": "Power", "industry": "", "pe": 10.0, "mcap": 1e6 - i} for i in range(3)]
    cache.set(sectorindex.INDEX_KEY, sectorindex.aggregate(uni), 1000)
    for i, u in enumerate(uni):
        rec = m if i else {**m, "date": "2026-12-01"}                # a stale record from an older session is left out
        cache.set(f"gcrec:{u['symbol']}", {"v": 2, "gc": None, "vg": rec}, 1000)
    out = vg.publish(cache)
    assert out["scanned"] == 3 and out["session"] == "2026-12-10" and sum(len(v) for v in out["tiers"].values()) == 2 and cache.get("vg:index")
    assert out["params"]["vol_min"] == vg.VOL_MIN


def test_the_market_scan_computes_and_publishes_volume_gainers():
    from stockmatrix import crossscan
    src = open(crossscan.__file__).read()
    assert '"ck" in old and "vg" in old' in src and "vg.analyze_df(df)" in src and "vg.publish(cache)" in src
