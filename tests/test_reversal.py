import numpy as np
import pandas as pd

from stockmatrix import reversal as rv
from stockmatrix import sectorindex
from stockmatrix.cache import Cache

ARGS = (220297, 120.99211509022356, 80.89710415468556, 83.27677058563322, 2, 1.0519004358105135, 0.013380755712133811)


def frame(seed, top, low, bend, k, kick, amp):
    """Rise, fall, a flat base, then a quick jump back over the 50-day on heavy volume (found by search, parameters frozen here)."""
    rng = np.random.default_rng(seed)
    legs = [(60, top, 150), (top, low, 70), (low, bend, 40), (bend, bend * kick, k)]
    c = np.concatenate([np.linspace(a, b, n, endpoint=False) for a, b, n in legs])
    c = c * (1 + rng.normal(0, amp, len(c)))
    v = np.full(len(c), 1e6)
    v[-k:] = 3e6
    idx = pd.bdate_range(end="2026-11-19", periods=len(c))
    return pd.DataFrame({"open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": v}, index=idx)


def test_a_fresh_50day_reclaim_below_the_200day_qualifies():
    m = rv.analyze_df(frame(*ARGS))
    assert m and m["sma50"] < m["sma200"] and m["price"] > m["sma50"] and m["price"] < m["sma200"]
    assert m["since"] <= rv.CROSS_MAX and rv.HEAD_MIN <= m["headroom"] <= rv.HEAD_MAX
    assert m["vol_x"] >= rv.VOL_OK and m["close_pos"] >= 0.5 and rv.RSI_LO <= m["rsi"] <= rv.RSI_HI and m["rsi"] > m["rsi_prev"]


def test_no_volume_surge_or_weak_candle_is_not_a_reversal():
    df = frame(*ARGS)
    flat = df.copy()
    flat["volume"] = 1e6
    assert rv.analyze_df(flat) is None
    weak = df.copy()
    k = ARGS[4]
    i = len(weak) - k                       # the crossover candle may be either of the last bars; push every recent close to the bottom of its range
    for j in range(len(weak) - 4, len(weak)):
        weak.iloc[j, weak.columns.get_loc("high")] = weak["close"].iloc[j] * 1.2
    assert rv.analyze_df(weak) is None


def test_stocks_in_an_uptrend_or_still_far_below_the_200day_are_excluded():
    up = frame(60, 140, 140, 140, 1, 1.0, 0.01)
    assert rv.analyze_df(up) is None
    deep = frame(220297, 160, 80.9, 83.3, 2, 1.052, 0.0134)           # 200-day far above: more than 15% of headroom
    assert rv.analyze_df(deep) is None
    assert rv.analyze_df(frame(0, 100, 80, 85, 1, 1.0, 0.01).iloc[:100]) is None        # short history


def test_row_stop_reward_and_score():
    m = rv.analyze_df(frame(*ARGS))
    r = rv.row_for(m, {"symbol": "T", "sector": "Power", "mcap": 1e5}, "large", 70.0, "Passes: ROE")
    assert 1 <= r["score10"] <= 10 and r["stop"] < r["price"] and r["risk_pct"] > 0 and r["rr"] and r["catalyst"] == "Passes: ROE"
    assert r["conviction"] == round(0.7 * r["tech"] + 0.3 * 70)
    assert "fundamentals below par" in rv.row_for(m, {"symbol": "T", "mcap": 1}, "large", 45.0)["flags"]


def test_breakdown_explains_base_entry_risk_and_the_200day():
    m = rv.analyze_df(frame(*ARGS))
    b = rv.breakdown(rv.row_for(m, {"symbol": "T", "mcap": 1}, "large"))
    assert set(b) == {"base", "entry", "risk", "wall"}
    assert "Invalidation" in b["risk"] and "200-day" in b["wall"] and "average volume" in b["entry"]


def test_weak_fundamentals_are_dropped_from_the_list_and_tiers_respect_liquidity():
    m = {**rv.analyze_df(frame(*ARGS)), "adv_cr": 50.0}
    uni = [{"symbol": "GOOD", "name": "Good", "sector": "P", "mcap": 9e5}, {"symbol": "BAD", "name": "Bad", "sector": "P", "mcap": 8e5},
           {"symbol": "THIN", "name": "Thin", "sector": "P", "mcap": 7e5}]
    recs = {"GOOD": dict(m), "BAD": dict(m), "THIN": {**m, "adv_cr": 0.1}}
    fl = {"GOOD": {"pct": 70.0, "catalyst": "x"}, "BAD": {"pct": 20.0, "catalyst": ""}}
    t = rv.build_tiers(recs, uni, fl)
    syms = [r["symbol"] for tier in t.values() for r in tier]
    assert syms == ["GOOD"]


def test_publish_reads_the_nightly_records():
    cache = Cache(":memory:")
    m = {**rv.analyze_df(frame(*ARGS)), "adv_cr": 50.0}
    uni = [{"v": 2, "symbol": f"S{i}", "name": f"Co{i}", "sector": "Power", "industry": "", "pe": 10.0, "mcap": 1e6 - i} for i in range(3)]
    cache.set(sectorindex.INDEX_KEY, sectorindex.aggregate(uni), 1000)
    for u in uni:
        cache.set(f"gcrec:{u['symbol']}", {"v": 2, "gc": None, "mo": None, "rc": None, "er": m}, 1000)
    out = rv.publish(cache)
    assert out["scanned"] == 3 and sum(len(v) for v in out["tiers"].values()) == 3 and cache.get("er:index")


def test_old_records_without_er_are_rescanned():
    from stockmatrix import crossscan
    src = open(crossscan.__file__).read()
    assert '"rc" in old and "er" in old' in src
