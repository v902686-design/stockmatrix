import numpy as np
import pandas as pd

from stockmatrix import smc
from stockmatrix.cache import Cache


def frame(bars, pre=240, base=104.0, vols=None):
    """A flat, quiet 104-ish prefix, then explicit (open, high, low, close) bars."""
    t = np.arange(pre)
    c = base + 0.45 * np.sin(t / 2.2)
    o = np.r_[c[0], c[:-1]]
    pre_df = np.column_stack([o, np.maximum(o, c) + 0.3, np.minimum(o, c) - 0.3, c])
    a = np.vstack([pre_df, np.array(bars, float)])
    v = np.full(len(a), 1e6)
    for i, x in (vols or {}).items():
        v[len(pre_df) + i] = x
    return pd.DataFrame({"open": a[:, 0], "high": a[:, 1], "low": a[:, 2], "close": a[:, 3], "volume": v}, index=pd.bdate_range(end="2026-11-19", periods=len(a)))


# a downswing to a low of 99.8, a rally to a high of 108.2, a pullback, a sweep of the low, the last red candle, a push with a gap through
# the old high, and a pullback back into the red candle
DOWN = [(104, 104.1, 102.9, 103), (103, 103.1, 101.9, 102), (102, 102.1, 100.9, 101), (101, 101.1, 99.9, 100.2), (100.2, 100.4, 99.8, 100.3),
        (100.3, 101.1, 100.2, 101), (101, 102.0, 100.9, 101.9), (101.9, 103.0, 101.8, 102.9)]
RALLY = [(102.9, 104.0, 102.8, 103.9), (103.9, 105.1, 103.8, 105), (105, 106.2, 104.9, 106.1), (106.1, 108.2, 106.0, 107.5), (107.5, 107.6, 106.4, 106.6),
         (106.6, 106.7, 105.4, 105.5), (105.5, 105.6, 104.4, 104.5), (104.5, 104.6, 103.4, 103.5), (103.5, 103.6, 102.4, 102.5), (102.5, 102.6, 101.4, 101.6)]
SWEEP = [(101.6, 101.9, 99.0, 101.2)]
OB = [(101.4, 101.6, 100.5, 100.8)]
PUSH = [(100.9, 104.2, 100.8, 104.0), (104.0, 107.3, 103.9, 107.0), (107.0, 109.3, 105.0, 109.0)]       # the last candle's low is above the first one's high: a gap
BACK = [(109.0, 109.1, 106.9, 107.0), (107.0, 107.1, 104.9, 105.0), (105.0, 105.1, 102.9, 103.0), (103.0, 103.1, 101.9, 102.0), (102.0, 102.1, 101.2, 101.7)]


def bull_df(**kw):
    return frame(DOWN + RALLY + SWEEP + OB + PUSH + BACK, vols={len(DOWN + RALLY + SWEEP + OB) + 2: 3e6, len(DOWN + RALLY + SWEEP + OB) + 1: 2.5e6}, **kw)


def test_swings_at_the_scenario_are_what_the_description_says():
    sw = [(k, round(p, 1)) for _, k, p in smc.st.swings(bull_df(), smc.PIVOT, smc.PIVOT, smc.SWING_ATR)]
    assert ("L", 99.8) in sw and ("H", 108.2) in sw


def test_sweep_then_break_then_order_block_retest_is_found():
    m = smc.analyze_df(bull_df())
    assert m and m["bias"] == "bull" and m["stage"] == "In zone"
    assert m["elements"][:2] == ["Break of structure", "Liquidity sweep"] and "Order block" in m["elements"]
    assert m["bos_level"] == 108.2 and m["sweep_level"] == 99.0 and m["sweep_ref"] == 99.8
    assert (m["zone_lo"], m["zone_hi"]) == (100.5, 101.6) and m["zone_kind"] == "Order block"
    assert m["stop"] < 99.0 and 0 < m["risk"] <= smc.MAX_RISK and m["t2"] > m["t1"] > m["price"] and m["vol_x"] >= 2
    assert 0 < m["score"] <= 100


def test_a_price_gap_is_found_until_price_trades_back_through_it():
    full = smc.analyze_df(bull_df())
    assert full["gap"] is False                                  # the pullback has already traded back through the gap: it is gone
    early = smc.analyze_df(frame(DOWN + RALLY + SWEEP + OB + PUSH + BACK[:1]))
    assert early and early["gap"] is True and "Price gap" in early["elements"] and early["stage"] == "Awaiting retest"


def test_without_a_break_there_is_no_setup():
    assert smc.analyze_df(frame(DOWN + RALLY + SWEEP + OB + [(100.9, 104.2, 100.8, 104.0), (104.0, 105.3, 103.9, 105.0)])) is None


def test_a_close_through_the_order_block_kills_it():
    broke = BACK[:4] + [(102.0, 102.1, 99.9, 100.0)]
    assert smc.analyze_df(frame(DOWN + RALLY + SWEEP + OB + PUSH + broke)) is None


def test_price_far_above_the_zone_is_not_listed():
    assert smc.analyze_df(frame(DOWN + RALLY + SWEEP + OB + PUSH + [(109.0, 112, 108.9, 111.5), (111.5, 114, 111.4, 113.9)])) is None


def test_the_bearish_mirror_is_found_with_real_prices():
    b = bull_df()
    k = 220.0
    mir = b.assign(open=k - b.open, high=k - b.low, low=k - b.high, close=k - b.close)
    m = smc.analyze_df(mir)
    assert m and m["bias"] == "bear" and m["stage"] == "In zone" and m["stop"] > m["price"]
    assert m["bos_level"] == round(k - 108.2, 2) and m["zone_lo"] < m["zone_hi"] and m["t1"] < m["price"]
    assert m["with_trend"] in (True, False) and "Break of structure" in m["elements"]


def test_short_history_gives_nothing():
    assert smc.analyze_df(bull_df().iloc[-100:]) is None


def _uni():
    return [{"symbol": f"S{i}", "name": f"Stock {i}", "sector": "X", "mcap": 1e6 - i} for i in range(4)]


def test_lists_are_split_by_side_and_ranked():
    bull = smc.analyze_df(bull_df())
    recs = {"S0": {**bull, "score": 60, "adv_cr": 50.0}, "S1": {**bull, "score": 80, "adv_cr": 50.0}, "S2": {**bull, "bias": "bear", "adv_cr": 50.0}, "S3": {**bull, "adv_cr": 0.01}}
    t = smc.build_tiers(recs, _uni(), "bull")
    assert [r["symbol"] for r in t["large"]] == ["S1", "S0"]
    assert [r["symbol"] for r in smc.build_tiers(recs, _uni(), "bear")["large"]] == ["S2"]
    assert t["large"][0]["name"] == "Stock 1" and t["large"][0]["flags"] is not None


def test_publish_writes_the_index(tmp_path, monkeypatch):
    from stockmatrix import sectorindex
    cache = Cache(str(tmp_path / "c.db"))
    uni = _uni()
    monkeypatch.setattr(sectorindex, "load_index", lambda c: {"sectors": {"X": uni}})
    bull = {**smc.analyze_df(bull_df()), "adv_cr": 50.0}
    cache.set("gcrec:S0", {"v": 2, "sm": bull}, 1000)
    cache.set("gcrec:S1", {"v": 2, "sm": {**bull, "bias": "bear"}}, 1000)
    out = smc.publish(cache)
    assert out["scanned"] == 2 and sum(len(v) for v in out["tiers"].values()) == 1 and sum(len(v) for v in out["warn"].values()) == 1
    assert cache.get("sm:index")["built"] == out["built"]
