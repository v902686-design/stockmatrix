import numpy as np
import pandas as pd

from stockmatrix import reclaim as rc
from stockmatrix.cache import Cache


def frame(legs, vols=None):
    c = np.concatenate([np.linspace(a, b, k, endpoint=False) for a, b, k in legs])
    v = np.concatenate([np.full(k, 1e6 * (vols[i] if vols else 1.0)) for i, (_, _, k) in enumerate(legs)])
    c = c * (1 + 0.004 * np.sin(np.arange(len(c)) / 2.1))
    idx = pd.bdate_range(end="2026-11-19", periods=len(c))
    return pd.DataFrame({"open": c, "high": c * 1.006, "low": c * 0.994, "close": c, "volume": v}, index=idx)


# rise to 100, base below the average for ~40 sessions, then reclaim
BASE = [(60, 120, 150), (120, 80, 40), (80, 84, 25), (84, 106, 12)]


def test_a_reclaim_after_time_below_the_200day_qualifies_and_reports_the_golden_cross_gap():
    m = rc.analyze_df(frame(BASE + [(106, 108, 3)], vols=[1, 1, 1, 2.5, 2.5]))
    assert m and m["price"] > m["sma200"] and m["stage"] in ("Fresh reclaim", "Retest", "Holding") and m["since"] <= rc.POST_MAX
    assert isinstance(m["golden"], bool) and m["gap50"] is not None and m["ext"] <= rc.MAX_EXT


def test_a_stock_that_never_lost_the_200day_is_not_a_reclaim():
    assert rc.analyze_df(frame([(60, 140, 300)])) is None


def test_a_stock_still_below_the_200day_or_far_above_is_excluded():
    assert rc.analyze_df(frame([(60, 120, 150), (120, 90, 130)])) is None
    far = frame([(60, 120, 150), (120, 80, 40), (80, 84, 25), (84, 170, 20)])
    assert rc.analyze_df(far) is None


def test_short_history_excluded():
    assert rc.analyze_df(frame([(60, 100, 100)])) is None


def rec(**kw):
    m = {"price": 108.0, "sma50": 101.0, "sma200": 103.0, "since": 3, "stage": "Fresh reclaim", "slope200": 0.8, "vol_x": 2.1, "above50": True, "rising50": True,
         "golden": False, "gap50": -2.0, "rsi": 60.0, "adx": 22.0, "atr": 2.0, "ext": 4.9, "adv_cr": 30.0, "cross_date": "2026-11-16"}
    m.update(kw)
    return m


def test_score_rewards_volume_and_a_rising_200day():
    assert rc.score(rec()) > rc.score(rec(vol_x=1.0)) and rc.score(rec()) > rc.score(rec(slope200=-0.6))
    assert 0 <= rc.score(rec()) <= 100


def test_invalidation_is_the_tighter_of_the_200day_and_the_atr_stop():
    r = rc.row_for(rec(), {"symbol": "A", "mcap": 1e5}, "large")
    assert r["invalidation"] == round(max(103.0, 108 - 2 * 2.0), 2) == 104.0
    r2 = rc.row_for(rec(sma200=107.0), {"symbol": "A", "mcap": 1e5}, "large")
    assert r2["invalidation"] == 107.0 and r2["risk_pct"] > 0


def test_flags_call_out_weak_spots():
    f = rc.flags(rec(vol_x=1.0, slope200=-0.5, ext=12.0, above50=False))
    assert {"needs volume confirmation", "200-day still falling", "extended above the 200-day", "below the 50-day"} <= set(f)


def test_tiers_and_publish_read_the_rc_record(monkeypatch):
    from stockmatrix import sectorindex
    cache = Cache(":memory:")
    recs = [{"v": 2, "symbol": f"S{i}", "name": "Co", "sector": "P", "industry": "", "pe": 10.0, "mcap": 1e5 - i} for i in range(3)]
    cache.set(sectorindex.INDEX_KEY, sectorindex.aggregate(recs), 1000)
    cache.set("gcrec:S1", {"v": 2, "gc": None, "mo": None, "rc": rec()}, 1000)
    cache.set("gcrec:S2", {"v": 2, "gc": None, "mo": None, "rc": rec(adv_cr=0.1)}, 1000)       # below the liquidity floor
    cache.set("rc:market", True, 1000)
    out = rc.publish(cache)
    assert [r["symbol"] for r in out["tiers"]["large"]] == ["S1"] and out["market_ok"] is True and out["scanned"] == 2
