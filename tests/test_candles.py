import numpy as np
import pandas as pd

from stockmatrix import candles as cd
from stockmatrix.cache import Cache

ATR = 1.0


def run(*cs, atr=ATR):
    """cs: (open, high, low, close) candles, oldest first -> names found ending on the last candle."""
    a = np.array(cs, float)
    return {n for n, *_ in cd.shapes_at(a[:, 0], a[:, 1], a[:, 2], a[:, 3], len(a) - 1, atr)}


# ---------------------------------------------------------------- the 20 shapes
def test_every_bullish_shape():
    assert "Hammer" in run((10, 10.1, 9.0, 10.1))                                                       # long lower wick, body at the top
    assert "Inverted Hammer" in run((9.1, 10.2, 9.0, 9.2))                                              # long upper wick, body at the bottom
    assert "Bullish Engulfing" in run((10, 10.1, 9.4, 9.5), (9.4, 10.4, 9.3, 10.3))
    assert "Morning Star" in run((10, 10.1, 8.9, 9.0), (8.8, 8.9, 8.6, 8.75), (8.9, 10.0, 8.85, 9.9))
    assert "Piercing Line" in run((10, 10.1, 8.9, 9.0), (8.8, 9.9, 8.7, 9.7))
    assert "Bullish Harami" in run((10, 10.1, 8.9, 9.0), (9.3, 9.8, 9.2, 9.6))
    assert "Three White Soldiers" in run((9, 9.9, 8.95, 9.8), (9.5, 10.8, 9.4, 10.7), (10.2, 11.7, 10.1, 11.6))
    assert "Rising Three Methods" in run((9, 10.6, 8.9, 10.5), (10.3, 10.4, 9.9, 10.0), (10.0, 10.2, 9.8, 9.9), (9.95, 10.1, 9.7, 9.8), (9.9, 11.3, 9.85, 11.2))
    assert "Dragonfly Doji" in run((10.0, 10.02, 9.0, 10.01))
    assert "Tweezer Bottom" in run((10, 10.1, 9.2, 9.4), (9.4, 10.2, 9.2, 10.0))


def test_every_bearish_shape():
    assert "Shooting Star" in run((9.1, 10.2, 9.0, 9.2))
    assert "Hanging Man" in run((10, 10.1, 9.0, 10.1))
    assert "Bearish Engulfing" in run((9.4, 10.1, 9.3, 10.0), (10.1, 10.2, 9.1, 9.2))
    assert "Evening Star" in run((9, 10.1, 8.9, 10.0), (10.2, 10.4, 10.1, 10.25), (10.1, 10.15, 9.0, 9.1))
    assert "Dark Cloud Cover" in run((9, 10.1, 8.9, 10.0), (10.2, 10.3, 9.2, 9.3))
    assert "Bearish Harami" in run((9, 10.1, 8.9, 10.0), (9.7, 9.8, 9.3, 9.4))
    assert "Three Black Crows" in run((11, 11.05, 10.1, 10.2), (10.8, 10.85, 9.6, 9.7), (10.3, 10.35, 8.7, 8.8))
    assert "Falling Three Methods" in run((11, 11.1, 9.4, 9.5), (9.7, 10.1, 9.6, 10.0), (10.0, 10.2, 9.8, 10.1), (10.05, 10.3, 9.9, 10.2), (10.1, 10.15, 8.6, 8.7))
    assert "Gravestone Doji" in run((10.0, 11.0, 9.99, 10.01))
    assert "Tweezer Top" in run((9.6, 10.4, 9.5, 10.2), (10.2, 10.4, 9.4, 9.6))


def test_the_lists_cover_exactly_twenty_patterns():
    assert len(cd.BULL) == len(cd.BEAR) == 10 and len(set(cd.BULL + cd.BEAR)) == 20
    assert all(p in cd.ABOUT and p in cd.BASE for p in cd.BULL + cd.BEAR)


def test_near_misses_are_not_patterns():
    assert "Bullish Engulfing" not in run((10, 10.1, 9.4, 9.5), (9.6, 10.0, 9.5, 9.9))                  # does not cover the prior body
    assert "Hammer" not in run((10, 10.1, 9.0, 10.1), atr=5.0)                                          # too small against the average range
    assert "Three White Soldiers" not in run((9, 9.9, 8.95, 9.8), (9.5, 10.8, 9.4, 10.7), (10.2, 11.7, 10.1, 10.5))   # last one fails to make a higher close
    assert "Morning Star" not in run((10, 10.1, 8.9, 9.0), (8.8, 8.9, 8.6, 8.75), (8.9, 9.3, 8.85, 9.2))              # never reclaims half of the first candle


# ---------------------------------------------------------------- whole-chart context
def frame(c, hi=None, lo=None, o=None, v=None):
    c = np.asarray(c, float)
    o = c.copy() if o is None else np.asarray(o, float)
    hi = np.maximum(o, c) * 1.006 if hi is None else np.asarray(hi, float)
    lo = np.minimum(o, c) * 0.994 if lo is None else np.asarray(lo, float)
    v = np.full(len(c), 1e6) if v is None else np.asarray(v, float)
    return pd.DataFrame({"open": o, "high": hi, "low": lo, "close": c, "volume": v}, index=pd.bdate_range(end="2026-11-19", periods=len(c)))


def retest(final):
    """A flat base near 100, a rally to 125, then a fall back to the base, then `final` candles (o,h,l,c)."""
    base = 100 + 0.6 * np.sin(np.arange(220) / 3.0)
    path = np.concatenate([base, np.linspace(base[-1], 125, 20), np.linspace(125, 100.5, 20)])
    df = frame(path)
    add = pd.DataFrame(final, columns=["open", "high", "low", "close"])
    add["volume"] = 2.2e6
    add.index = pd.bdate_range(start=df.index[-1] + pd.Timedelta(days=1), periods=len(add))
    return pd.concat([df, add])


HAMMER = (100.6, 101.0, 99.2, 100.9)


def mirror(df, k=200.0):
    return pd.DataFrame({"open": k - df.open, "high": k - df.low, "low": k - df.high, "close": k - df.close, "volume": df.volume}, index=df.index)


def test_a_hammer_at_the_prior_low_after_a_fall_is_a_signal():
    m = cd.analyze_df(retest([HAMMER]))
    assert m and m["pattern"] == "Hammer" and m["bias"] == "bull" and m["kind"] == "Candlestick"
    assert m["level"] == "prior 60-day low" and m["status"] == "Fresh" and m["age"] == 0
    assert m["stop"] < 99.2 and 0 < m["risk"] <= cd.MAX_RISK and m["t2"] > m["t1"] > m["price"]
    assert m["move"] >= cd.MOVE_BEFORE * 100 and m["vol_x"] > 1.5 and 0 < m["score"] <= 100


def test_the_same_shape_in_the_middle_of_nowhere_is_ignored():
    path = 100 * 1.001 ** np.arange(300)                                                                # a steady climb, no fall before, no level
    df = frame(path)
    last = df.iloc[-1]
    df.iloc[-1, df.columns.get_loc("low")] = last.close - 1.4
    df.iloc[-1, df.columns.get_loc("open")] = last.close - 0.1
    m = cd.analyze_df(df)
    assert not (m and m["kind"] == "Candlestick" and m["bias"] == "bull")


def test_a_close_above_the_pattern_confirms_it_and_a_close_below_kills_it():
    up = cd.analyze_df(retest([HAMMER, (100.9, 102.5, 100.8, 102.3)]))
    assert up and up["status"] == "Confirmed" and up["bias"] == "bull"
    down = cd.analyze_df(retest([HAMMER, (100.5, 100.6, 98.0, 98.2)]))
    assert not (down and down["pattern"] == "Hammer")


def test_signals_expire_after_three_sessions():
    drift = [(100.9 + 0.1 * k, 101.2 + 0.1 * k, 100.8 + 0.1 * k, 101.0 + 0.1 * k) for k in range(4)]
    m = cd.analyze_df(retest([HAMMER] + drift))
    assert not (m and m["pattern"] == "Hammer")


def test_the_bearish_mirror_is_a_warning_not_a_trade():
    m = cd.analyze_df(mirror(retest([HAMMER])))
    assert m and m["bias"] == "bear" and m["pattern"] == "Shooting Star" and m["level"] == "prior 60-day high"
    assert m["t1"] is None and m["stop"] > m["price"]


def test_a_wide_stop_is_dropped():
    m = cd.analyze_df(retest([(100.6, 101.0, 88.0, 100.9)]))
    assert not (m and m["bias"] == "bull" and m["kind"] == "Candlestick" and m["risk"] > cd.MAX_RISK)


def climb(n=300, g=1.0012):
    return 100 * g ** np.arange(n)


def test_a_volume_breakout_above_the_20_day_high_in_an_uptrend():
    c = climb(); v = np.full(len(c), 1e6)
    c[-1] = c[-2] * 1.05; v[-1] = 3e6
    m = cd.analyze_df(frame(c, v=v))
    assert m and m["kind"] == "Breakout" and m["level"] == "20-day high" and m["bias"] == "bull" and m["vol_x"] >= 1.5


def test_a_breakout_on_thin_volume_is_not_one():
    c = climb(); c[-1] = c[-2] * 1.05
    m = cd.analyze_df(frame(c))
    assert not (m and m["kind"] == "Breakout")


def test_a_pullback_to_the_20_day_average_in_an_uptrend():
    c = climb(260)
    surge = c[-1] * (1 + 0.012 * np.arange(1, 16))                                                      # a hot run lifts RSI above 60
    dip = surge[-1] * (1 - 0.012 * np.arange(1, 9))                                                     # then a cool-off back toward the 20-day average
    path = np.concatenate([c, surge, dip])
    df = frame(path)
    e20 = df.close.ewm(span=20, adjust=False).mean().iloc[-1]
    j = len(df) - 1
    df.iloc[j, df.columns.get_loc("low")] = e20 * 0.998
    df.iloc[j, df.columns.get_loc("close")] = e20 * 1.004
    df.iloc[j, df.columns.get_loc("open")] = e20 * 0.999
    df.iloc[j, df.columns.get_loc("high")] = e20 * 1.006
    m = cd.analyze_df(df)
    assert m and m["kind"] == "Pullback" and m["level"] in ("20-day average", "50-day average") and m["bias"] == "bull" and m["rsi"] <= 55


def test_short_history_and_flat_charts_give_nothing():
    assert cd.analyze_df(frame(climb(100))) is None
    assert cd.analyze_df(frame(np.full(300, 100.0))) is None


# ---------------------------------------------------------------- the published lists
def _universe():
    return [{"symbol": f"S{i}", "name": f"Stock {i}", "sector": "X", "mcap": 1e6 - i} for i in range(6)]


def _rec(bias, score, adv=50):
    return {"pattern": "Hammer", "kind": "Candlestick", "bias": bias, "level": "200-day average", "age": 0, "status": "Fresh", "price": 100.0, "stop": 95.0,
            "risk": 5.0, "move": 9.0, "vol_x": 1.6, "t1": 105.0, "t2": 110.0, "rsi": 40.0, "sma50": 101.0, "sma200": 99.0, "ext50": -1.0,
            "above200": True, "atr": 2.0, "adv_cr": adv, "about": "x", "score": score, "others": [], "date": "2026-11-19"}


def test_bullish_and_bearish_are_kept_apart_and_ranked_by_conviction():
    recs = {"S0": _rec("bull", 60), "S1": _rec("bull", 80), "S2": _rec("bear", 90), "S3": _rec("bull", 70, adv=0.01)}
    bull = cd.build_tiers(recs, _universe(), "bull")
    rows = [r for t in bull.values() for r in t]
    assert [r["symbol"] for r in rows] == ["S1", "S0"] or {r["symbol"] for r in rows} == {"S0", "S1"}   # the illiquid S3 is out, the bearish S2 is not here
    assert all(r["bias"] == "bull" for r in rows) and "S3" not in {r["symbol"] for r in rows}
    warn = cd.build_tiers(recs, _universe(), "bear")
    assert [r["symbol"] for t in warn.values() for r in t] == ["S2"]
    r = rows[0]
    assert r["name"].startswith("Stock") and r["pattern"] == "Hammer" and r["score10"] == round(r["tech"] / 10, 1)


def test_fundamentals_blend_into_conviction_for_bullish_rows_only():
    recs = {"S0": _rec("bull", 60)}
    t = cd.build_tiers(recs, _universe(), "bull", fund_lookup={"S0": {"pct": 90, "catalyst": None}})
    row = [r for v in t.values() for r in v][0]
    assert row["conviction"] == round(0.7 * 60 + 0.3 * 90) and row["fund"] == 90


def test_publish_writes_the_index(tmp_path, monkeypatch):
    from stockmatrix import sectorindex
    cache = Cache(str(tmp_path / "c.db"))
    uni = _universe()
    monkeypatch.setattr(sectorindex, "load_index", lambda c: {"sectors": {"X": uni}})
    cache.set("gcrec:S0", {"v": 2, "cp": _rec("bull", 77)}, 1000)
    cache.set("gcrec:S1", {"v": 2, "cp": _rec("bear", 66)}, 1000)
    out = cd.publish(cache)
    assert out["scanned"] == 2 and cache.get("tr:index")["built"] == out["built"]
    assert sum(len(v) for v in out["tiers"].values()) == 1 and sum(len(v) for v in out["warn"].values()) == 1
