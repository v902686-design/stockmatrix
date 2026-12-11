import numpy as np
import pandas as pd

from stockmatrix import outlook as ol


def series(kind, n=420, seed=3):
    rng = np.random.default_rng(seed)
    t = np.arange(n)
    drift = {"up": 0.0015, "down": -0.0018, "flat": 0.0}[kind]
    wave = 0.03 * np.sin(t / 9) if kind == "flat" else 0.006 * np.sin(t / 7)
    c = 100 * np.exp(np.cumsum(drift + rng.normal(0, 0.006, n))) * (1 + wave)
    o = np.r_[c[0], c[:-1]] * (1 + rng.normal(0, 0.002, n))
    h = np.maximum(o, c) * (1 + np.abs(rng.normal(0.004, 0.002, n)))
    l = np.minimum(o, c) * (1 - np.abs(rng.normal(0.004, 0.002, n)))
    return pd.DataFrame({"open": o, "high": h, "low": l, "close": c, "volume": rng.uniform(0.8e6, 1.2e6, n)}, index=pd.bdate_range(end="2026-11-20", periods=n))


def test_a_steady_uptrend_leans_up_on_both_charts():
    r = ol.analyze(series("up"))
    assert r["daily"]["direction"] == "Up" and r["weekly"]["direction"] == "Up" and r["alignment"] == "Aligned"
    assert r["daily"]["score"] >= ol.LEAN and r["daily"]["candles"] == 126 and r["weekly"]["candles"] == 52
    assert {p["id"] for p in r["daily"]["parts"]} == {"trend", "pressure", "patterns", "momentum"}


def test_a_steady_downtrend_leans_down():
    for seed in (4, 5):
        r = ol.analyze(series("down", seed=seed))
        assert r["daily"]["direction"] == "Down" and r["weekly"]["direction"] == "Down" and r["daily"]["score"] <= -ol.LEAN


def test_scores_stay_inside_their_part_limits():
    for kind in ("up", "down", "flat"):
        for tf in ("daily", "weekly"):
            v = ol.analyze(series(kind))[tf]
            assert all(abs(p["score"]) <= p["max"] for p in v["parts"]) and -100 <= v["score"] <= 100


def test_levels_surround_the_price_and_the_view_says_what_would_change_it():
    v = ol.analyze(series("flat"))["daily"]
    if v["support"] is not None:
        assert v["support"] < v["price"]
    if v["resistance"] is not None:
        assert v["resistance"] > v["price"]
    assert v["change_view"] is None or "close" in v["change_view"]


def test_a_bullish_engulfing_after_a_fall_is_counted():
    df = series("flat")
    c = df.copy()
    n = len(c)
    for k, px in enumerate(np.linspace(110, 100, 8)):                                           # a fall into the pattern
        i = n - 10 + k
        c.iloc[i, c.columns.get_indexer(["open", "high", "low", "close"])] = [px + .5, px + .7, px - .3, px]
    c.iloc[-2] = [100.6, 100.8, 99.9, 100.0, 1e6]
    c.iloc[-1] = [99.9, 101.9, 99.8, 101.8, 1e6]
    v = ol.view(c, "daily")
    assert any(p["name"] == "Bullish Engulfing" and p["age"] == 0 for p in v["patterns"])


def test_short_history_gives_a_reason_not_a_guess():
    assert "reason" in ol.analyze(series("up", n=100))


def test_standard_sees_no_lean_score_or_confidence():
    p = ol.plain(ol.analyze(series("up")))
    for tf in ("daily", "weekly"):
        assert not {"direction", "score", "confidence", "parts", "change_view"} & set(p[tf])
        assert "support" in p[tf] and p[tf]["facts"]
    assert "alignment" not in p and "direction" not in str(p)


# ---------------------------------------------------------------- the chart pattern from explicit swings
def shape(swings, last, n=300, tf="daily"):
    """A flat frame of n bars closing at `last`, and the given (bars from the end, kind, price) swings."""
    df = series("flat", n=n)
    df["close"] = df["open"] = last
    df["high"], df["low"] = last * 1.002, last * 0.998
    sw = [(n - 1 - back, k, px) for back, k, px in swings]
    return ol._chart_pattern(df, sw, tf)


def test_double_bottom_forming_then_confirmed_with_a_measured_target():
    sw = [(60, "H", 120), (45, "L", 100), (30, "H", 112), (12, "L", 101)]
    f = shape(sw, 108)
    assert f["name"] == "Double bottom" and f["status"] == "Forming" and f["level"] == 112 and f["bias"] == "bull"
    c = shape(sw, 114)
    assert c["status"] == "Confirmed" and c["target"] == 124


def test_double_top_and_head_and_shoulders_are_bearish():
    d = shape([(60, "L", 90), (45, "H", 110), (30, "L", 100), (12, "H", 109)], 99)
    assert d["name"] == "Double top" and d["status"] == "Confirmed" and d["bias"] == "bear"
    hs = shape([(70, "L", 95), (60, "H", 108), (48, "L", 100), (36, "H", 118), (24, "L", 101), (12, "H", 109)], 104)
    assert hs["name"] == "Head and shoulders" and hs["level"] == 100 and hs["status"] == "Forming"
    inv = shape([(70, "H", 105), (60, "L", 92), (48, "H", 100), (36, "L", 82), (24, "H", 99), (12, "L", 91)], 97)
    assert inv["name"] == "Inverse head and shoulders" and inv["bias"] == "bull"


def test_triangles():
    asc = shape([(70, "L", 90), (55, "H", 110), (40, "L", 96), (25, "H", 110.5), (10, "L", 102)], 106)
    assert asc["name"] == "Ascending triangle" and asc["bias"] == "bull"
    desc = shape([(70, "H", 130), (55, "L", 110), (40, "H", 124), (25, "L", 110.5), (10, "H", 118)], 114)
    assert desc["name"] == "Descending triangle" and desc["bias"] == "bear"
    con = shape([(70, "L", 90), (55, "H", 120), (40, "L", 96), (25, "H", 114), (10, "L", 102)], 108)
    assert con["name"] == "Converging triangle" and con["bias"] is None


def test_no_pattern_without_swings_gives_a_range_or_nothing():
    r = shape([], 100)
    assert r is None or r["name"] == "Sideways range"


def test_every_view_names_a_pattern_or_says_none_and_gives_a_one_line_summary():
    r = ol.analyze(series("up"))
    for tf in ("daily", "weekly"):
        v = r[tf]
        assert v["summary"].startswith(f"The {tf} chart leans") and v["direction"].lower() in v["summary"]
        assert v["chart_pattern"] is None or {"name", "status", "text", "implication", "bias"} <= set(v["chart_pattern"])


def test_standard_sees_the_pattern_name_but_no_bias_or_implication():
    p = ol.plain(ol.analyze(series("up")))["weekly"]["chart_pattern"]
    assert p and set(p) == {"name", "status", "text", "level"}


def test_each_view_carries_a_drawable_series_with_the_right_window():
    r = ol.analyze(series("up"))
    for tf, n in (("daily", 126), ("weekly", 52)):
        s = r[tf]["series"]
        assert len(s["dates"]) == len(s["o"]) == len(s["h"]) == len(s["l"]) == len(s["c"]) == len(s["v"]) == n
        assert all(l <= min(o, c) and h >= max(o, c) for o, h, l, c in zip(s["o"], s["h"], s["l"], s["c"]))
        assert len(s["ma"]) == 2 and all(len(m["values"]) == n for m in s["ma"])
        assert all(0 <= m["i"] < n for m in s["markers"]) and all(0 <= w["i"] < n for w in s["swings"])


def test_summary_has_a_line_per_chart_and_standards_has_no_lean_words():
    r = ol.analyze(series("up"))
    assert any(l.startswith("Weekly") for l in r["summary"]) and any(l.startswith("Daily") for l in r["summary"])
    std = ol.plain(r)
    assert len(std["summary"]) == 2 and not any(w in " ".join(std["summary"]).lower() for w in ("leans", "confidence", "bullish", "bearish"))
    assert all("bias" not in m for tf in ("daily", "weekly") for m in std[tf]["series"]["markers"])


def test_a_result_cached_before_the_chart_series_existed_does_not_crash_plain():
    r = ol.analyze(series("up"))
    for tf in ("daily", "weekly"):
        r[tf].pop("series")
    r.pop("summary", None), r.pop("summary_plain", None)
    p = ol.plain(r)
    assert p["daily"]["series"] is None and p["summary"] == []


def test_a_sideways_reading_has_no_confidence_wording_and_names_the_lean_threshold():
    r = ol.analyze(series("flat"))
    for tf in ("daily", "weekly"):
        v = r[tf]
        if v["direction"] == "Sideways":
            assert "has no clear lean" in v["summary"] and "confidence" not in v["summary"] and str(ol.LEAN) in v["summary"]
