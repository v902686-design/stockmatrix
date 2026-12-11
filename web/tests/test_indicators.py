import numpy as np
import pandas as pd
import pytest

from stockmatrix import indicators as ind
from tests.helpers import SCREENER_DATA
from tests.synth import daily_from_closes, minute_sessions, trend_closes


def test_rsi_edge_cases_and_range():
    flat = pd.Series([100.0] * 40)
    assert ind.rsi(flat).iloc[-1] == 50.0
    assert ind.rsi(pd.Series(np.arange(1, 60, dtype=float))).iloc[-1] == 100.0
    assert ind.rsi(pd.Series(np.arange(60, 1, -1, dtype=float))).iloc[-1] < 1.0
    r = ind.rsi(pd.Series(trend_closes(500))).dropna()
    assert r.between(0, 100).all()


def test_ema_sma_known_values():
    s = pd.Series([1.0, 2, 3, 4, 5, 6, 7, 8, 9, 10])
    assert ind.sma(s, 5).iloc[-1] == 8.0 and np.isnan(ind.sma(s, 5).iloc[3])
    e = ind.ema(s, 3)
    k = 2 / 4
    manual = s.iloc[0]
    for v in s.iloc[1:]:
        manual = k * v + (1 - k) * manual
    assert e.iloc[-1] == pytest.approx(manual)


def test_bollinger_matches_numpy_and_flat_series():
    c = pd.Series(trend_closes(60, seed=4))
    bb = ind.bollinger(c, 20, 2)
    w = c.iloc[-20:].to_numpy()
    assert bb["mid"].iloc[-1] == pytest.approx(w.mean())
    assert bb["upper"].iloc[-1] == pytest.approx(w.mean() + 2 * w.std())           # population std
    flat = ind.bollinger(pd.Series([50.0] * 30))
    assert flat["bandwidth"].iloc[-1] == 0 and np.isnan(flat["pct_b"].iloc[-1])    # no division by zero blow-up


def test_atr_true_range_uses_previous_close_gaps():
    df = pd.DataFrame({"open": [10, 10, 20], "high": [11, 11, 21], "low": [9, 9, 19], "close": [10, 10, 20], "volume": [1, 1, 1]})
    assert ind.true_range(df).tolist()[1:] == [2.0, 11.0]                           # the gap up to 20 counts in full


def test_macd_histogram_identity():
    m = ind.macd(pd.Series(trend_closes(200)))
    assert (m["hist"] - (m["macd"] - m["signal"])).abs().max() < 1e-12


def test_vwap_resets_each_session_and_matches_manual():
    m = minute_sessions(days=2, seed=3)
    v = ind.vwap(m)
    day1 = m[m.index.date == m.index[0].date()]
    tp = (day1["high"] + day1["low"] + day1["close"]) / 3
    assert v.loc[day1.index[-1]] == pytest.approx((tp * day1["volume"]).sum() / day1["volume"].sum())
    first_of_day2 = m.index[m.index.date != m.index[0].date()][0]
    assert v.loc[first_of_day2] == pytest.approx((m.loc[first_of_day2, "high"] + m.loc[first_of_day2, "low"] + m.loc[first_of_day2, "close"]) / 3)


def test_pivots_known_and_last_bars_unconfirmed():
    s = pd.Series([1, 2, 3, 9, 3, 2, 1, 2, 3, 0, 3, 2, 1, 5, 4.0])
    assert ind.pivots(s, 3, 3, "high") == [3]
    assert ind.pivots(s, 3, 3, "low") == [9]            # the 5 at the end can't be confirmed: needs 3 later bars
    assert ind.pivots(pd.Series([1, 5, 5, 1, 1, 1, 1.0]), 1, 1, "high") == []   # a flat top is not a unique pivot


def test_resample_weekly_ohlcv():
    d = daily_from_closes(np.arange(100, 120, dtype=float))
    w = ind.resample(d, "W-FRI")
    first_week = d.iloc[:w.index.get_loc(w.index[0]) + 1]
    assert w["close"].iloc[-1] == d["close"].iloc[-1] and w["high"].max() == d["high"].max() and w["volume"].sum() == pytest.approx(d["volume"].sum())
    assert set(w.index.dayofweek) == {4}


def test_resample_minutes_aligns_to_market_open_and_drops_overnight():
    m = minute_sessions(days=2)
    m3 = ind.resample(m, "3min")
    assert len(m3) == 2 * 125 and m3.index[0].strftime("%H:%M") == "09:15" and m3["volume"].sum() == pytest.approx(m["volume"].sum())


def test_add_indicators_columns_and_no_mutation():
    d = daily_from_closes(trend_closes(300))
    before = d.copy()
    x = ind.add_indicators(d)
    assert {"ema_20", "ema_50", "sma_200", "rsi_14", "macd", "bb_upper", "atr_14"} <= set(x.columns) and "vwap" not in x
    pd.testing.assert_frame_equal(d, before)
    assert "vwap" in ind.add_indicators(minute_sessions(1), intraday=True)


def test_fundamentals_snapshot():
    s = ind.fundamentals_snapshot(SCREENER_DATA, {"available": True, "pct": 81, "label": "STRONG"})
    assert s["pe"] == 16 and s["roe"] == 17 and s["roce"] == 18 and s["fund_pct"] == 81
    assert s["debt_to_equity"] == pytest.approx(450 / 2800, abs=0.01)
    assert s["eps_cagr_3y"] == pytest.approx(((5 / 3.8) ** (1 / 3) - 1) * 100, abs=0.1)      # TTM column excluded
    assert s["peg"] == pytest.approx(16 / s["eps_cagr_3y"], abs=0.02)
    empty = ind.fundamentals_snapshot(None)
    assert all(v is None for v in empty.values())


def test_matches_pandas_ta_when_installed():
    ta = pytest.importorskip("pandas_ta")
    d = daily_from_closes(trend_closes(600, seed=7), seed=7)
    c = d["close"]
    tol = dict(rel=1e-3, abs=1e-3)
    assert ind.rsi(c).iloc[-1] == pytest.approx(ta.rsi(c, 14).iloc[-1], rel=2e-2)
    assert ind.atr(d).iloc[-1] == pytest.approx(ta.atr(d["high"], d["low"], d["close"], 14).iloc[-1], rel=2e-2)
    assert ind.ema(c, 20).iloc[-1] == pytest.approx(ta.ema(c, 20).iloc[-1], **tol)
    assert ind.sma(c, 50).iloc[-1] == pytest.approx(ta.sma(c, 50).iloc[-1], **tol)
    mac = ta.macd(c)
    assert ind.macd(c)["macd"].iloc[-1] == pytest.approx(mac.iloc[-1, 0], rel=1e-2, abs=1e-2)
    bb = ta.bbands(c, 20, 2)
    assert ind.bollinger(c)["mid"].iloc[-1] == pytest.approx(bb.filter(like="BBM").iloc[-1, 0], **tol)
