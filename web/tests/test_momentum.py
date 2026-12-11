import numpy as np
import pandas as pd

from stockmatrix import momentum as mo
from stockmatrix.cache import Cache


def mk(parts, vols=None):
    """Closes from (start, end, bars) legs; volume 1e6 unless a per-leg multiple is given."""
    c = np.concatenate([np.linspace(a, b, k, endpoint=False) for a, b, k in parts])
    v = np.concatenate([np.full(k, 1e6 * (vols[i] if vols else 1.0)) for i, (_, _, k) in enumerate(parts)])
    idx = pd.bdate_range(end="2026-11-19", periods=len(c))
    return pd.DataFrame({"open": c, "high": c * 1.004, "low": c * 0.996, "close": c, "volume": v}, index=idx)


def wobble(df, amp):
    k = np.arange(len(df))
    f = 1 + amp * np.sin(k / 2.3)
    for col in ("open", "high", "low", "close"):
        df[col] = df[col] * f
    return df


UP = (50, 100, 200)


def test_resistance_breakout_on_volume_and_a_weak_volume_one_is_dropped():
    base = [UP, (100, 107, 20), (107, 101, 20), (101, 107, 19), (111, 111.5, 1), (112, 112.5, 4)]
    strong = mo.analyze_df(wobble(mk(base, vols=[1, 1, 1, 1, 3.0, 1.5]), 0.001))
    assert strong and strong["status"] == "Breakout" and strong["vol_x"] >= 1.5 and strong["pivot"] > 0
    weak = mo.analyze_df(mk(base, vols=[1, 1, 1, 1, 1.0, 1.0]))
    assert weak is None or weak["pattern"] != "Resistance breakout"


def test_downtrend_and_far_from_high_are_excluded():
    down = mk([(150, 80, 300)])
    assert mo.analyze_df(down) is None
    far = mk([(50, 150, 200), (150, 100, 100)])
    assert mo.analyze_df(far) is None


def test_short_history_is_excluded():
    assert mo.analyze_df(mk([(50, 100, 100)])) is None


def rec(**kw):
    m = {"price": 112.0, "status": "Breakout", "pattern": "VCP", "detail": {"ranges": [20, 12, 6], "base_len": 60, "vol_dry": 0.6}, "pivot": 110.0, "since": 1,
         "vol_x": 2.4, "rsi": 64.0, "adx": 28.0, "atr": 2.0, "rs_pp": 18.0, "off_high": 2.0, "hi52": 114.0, "ext_pct": 1.8, "adv_cr": 30.0,
         "golden_since": 20, "height": 12.0, "targets": [114.0, 122.0]}
    m.update(kw)
    return m


def test_score_rewards_volume_and_penalises_extension():
    assert mo.score(rec()) > mo.score(rec(vol_x=1.0)) and mo.score(rec()) > mo.score(rec(ext_pct=20.0, rsi=85.0))
    assert 0 <= mo.score(rec()) <= 100


def test_row_invalidation_is_tighter_of_the_two_and_below_price():
    r = mo.row_for(rec(), {"symbol": "A", "name": "A Ltd", "mcap": 1e5}, "large")
    assert r["invalidation"] == round(max(110 - 0.5 * 2, 112 - 2 * 2), 2) == 109.0 and r["risk_pct"] > 0
    assert 1 <= r["score10"] <= 10


def test_tiers_floor_and_ranking():
    uni = [{"symbol": f"S{i}", "name": f"Co{i}", "sector": "X", "mcap": 1e6 - i} for i in range(300)]
    recs = {"S0": rec(), "S1": rec(vol_x=1.0), "S2": rec(adv_cr=0.1), "S120": rec(), "S280": rec(adv_cr=2.0)}
    t = mo.build_tiers(recs, uni)
    assert [r["symbol"] for r in t["large"]] == ["S0", "S1"]            # S2 is below the liquidity floor
    assert [r["symbol"] for r in t["mid"]] == ["S120"] and [r["symbol"] for r in t["small"]] == ["S280"]


def test_enrichment_blends_fundamentals_and_keeps_catalyst():
    uni = [{"symbol": "S0", "name": "A", "sector": "X", "mcap": 1e6}]
    t = mo.build_tiers({"S0": rec()}, uni, enrich=lambda s: {"pct": 90, "catalyst": "Passes: ROE"})
    r = t["large"][0]
    assert r["fund"] == 90 and r["catalyst"] == "Passes: ROE" and r["conviction"] == round(0.75 * r["tech"] + 0.25 * 90)


def test_breakdown_text_for_confirmed_and_unconfirmed():
    r = mo.row_for(rec(), {"symbol": "A", "mcap": 1}, "large")
    b = mo.breakdown(r)
    assert "Valid" in b["valid"] and "109.00" in b["risk"] and "Rs 122.00" in b["targets"]
    s = mo.breakdown(mo.row_for(rec(status="Setup", vol_x=None, ext_pct=-1.5), {"symbol": "A", "mcap": 1}, "large"))
    assert "Confirmation needed" in s["valid"]
    w = mo.breakdown(mo.row_for(rec(vol_x=0.9), {"symbol": "A", "mcap": 1}, "large"))
    assert "Not fully confirmed" in w["valid"]


def test_publish_reads_v2_records(monkeypatch):
    from stockmatrix import sectorindex, service
    cache = Cache(":memory:")
    monkeypatch.setattr(service, "_cache", cache)
    recs = [{"v": 2, "symbol": f"S{i}", "name": "Co", "sector": "P", "industry": "", "pe": 10.0, "mcap": 1e5 - i} for i in range(3)]
    cache.set(sectorindex.INDEX_KEY, sectorindex.aggregate(recs), 1000)
    cache.set("gcrec:S1", {"v": 2, "gc": None, "mo": rec()}, 1000)
    cache.set("gcrec:S2", {"v": 2, "gc": None, "mo": None}, 1000)
    out = mo.publish(cache)
    assert [r["symbol"] for r in out["tiers"]["large"]] == ["S1"] and out["scanned"] == 2


def _sw(hi, lo, k):
    return [(hi, lo, k // 2), (lo, hi, k - k // 2)]


def test_vcp_is_decoded():
    df = mk([UP] + _sw(110, 88, 20) + _sw(110, 97, 20) + _sw(110, 103, 20) + [(111, 111, 1), (112, 113, 3)], vols=[1, 1.2, 1.2, .9, .9, .6, .6, 3.0, 1.5])
    m = mo.analyze_df(df)
    assert m and m["pattern"] == "VCP" and m["status"] == "Breakout" and m["vol_x"] >= 2 and len(m["detail"]["ranges"]) == 3


def test_cup_and_handle_is_decoded():
    df = mk([UP, (100, 120, 30), (120, 90, 35), (90, 119, 35), (119, 111, 8), (111, 119, 6), (123, 123, 1), (124, 125, 3)], vols=[1, 1, 1, 1, .9, .6, .6, 3.0, 1.5])
    assert mo.analyze_df(df)["pattern"] == "Cup & Handle"


def test_bull_flag_is_decoded():
    df = mk([(50, 80, 200), (80, 110, 25), (110, 103, 12), (111, 111, 1), (112, 113, 3)], vols=[1, 2, .6, 3.0, 1.5])
    m = mo.analyze_df(df)
    assert m["pattern"] == "Bull Flag" and m["detail"]["pole_gain"] >= 20


def test_trendline_breakout_is_decoded():
    df = mk([(50, 100, 150), (100, 120, 15), (120, 100, 20), (100, 114, 15), (114, 98, 20), (98, 108, 15), (108, 96, 20), (96, 106, 12), (106, 111, 6), (111, 112, 3)],
            vols=[1, 1, 1, 1, 1, 1, 1, 1, 3.0, 1.5])
    m = mo.analyze_df(df)
    assert m["pattern"] == "Trendline breakout" and m["detail"]["touches"] == 3


def test_relative_strength_uses_the_benchmark():
    df = mk([(50, 80, 200), (80, 110, 25), (110, 103, 12), (111, 111, 1), (112, 113, 3)], vols=[1, 2, .6, 3.0, 1.5])
    flat = pd.Series(np.full(len(df), 100.0))
    assert mo.analyze_df(df, flat)["rs_pp"] > 0 and mo.analyze_df(df, None)["rs_pp"] is None
