import numpy as np
import pandas as pd

from stockmatrix import crossscan, goldencross as gc, indicators as ix, service
from stockmatrix.cache import Cache


def frame(back=0, n=300, vol_burst=3.0, flat_volume=2_000_000):
    """Slow fall, then a rise that lifts the 50-day above the 200-day; `back` trims the last sessions to move the cross earlier."""
    c = np.concatenate([np.linspace(120, 90, 190), np.linspace(90, 150, n - 190)])
    c = c + np.sin(np.arange(n) / 3) * 1.2
    v = np.full(n, float(flat_volume))
    v[225:231] *= vol_burst
    idx = pd.bdate_range(end="2026-11-19", periods=n)
    df = pd.DataFrame({"open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": v}, index=idx)
    return df.iloc[:n - back] if back else df


def test_adx_reads_a_strong_trend_high_and_a_flat_market_low():
    up = frame()
    cl = 100.0 + np.sin(np.arange(120) * 1.7)
    flat = pd.DataFrame({"open": cl, "high": cl + 0.8 + (np.arange(120) % 3) * 0.2, "low": cl - 0.8 - (np.arange(120) % 2) * 0.2, "close": cl, "volume": 1e6},
                        index=pd.bdate_range(end="2026-11-19", periods=120))
    assert ix.adx(up).iloc[-1] > 25 and ix.adx(flat).iloc[-1] < 25


def test_analyze_finds_the_cross_and_measures_it():
    m = None
    for back in range(0, 40):
        m = gc.analyze_df(frame(back))
        if m and m["since"] <= 20:
            break
    assert m and m["sma50"] > m["sma200"] and m["price"] > m["sma200"] and m["slope200"] >= 0
    assert m["since"] <= 60 and m["adv_cr"] > 0 and m["rsi"] is not None and m["adx"] is not None
    assert m["vol_x"] is None or m["vol_x"] >= 0


def test_no_cross_or_a_downtrend_does_not_qualify():
    down = frame()
    down["close"] = np.linspace(150, 90, len(down))
    down["open"], down["high"], down["low"] = down["close"], down["close"] * 1.01, down["close"] * 0.99
    assert gc.analyze_df(down) is None
    assert gc.analyze_df(frame().iloc[:100]) is None                     # too little history


def test_old_cross_is_dropped():
    # cross lies far back: keep the whole rise but extend the series so more than POST_MAX sessions have passed
    c = np.concatenate([np.linspace(120, 90, 190), np.linspace(90, 150, 60), np.linspace(150, 155, 120)])
    df = pd.DataFrame({"open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": 2e6}, index=pd.bdate_range(end="2026-11-19", periods=len(c)))
    assert gc.analyze_df(df) is None


def rec(**kw):
    base = {"price": 100.0, "sma50": 95.0, "sma200": 90.0, "since": 8, "cross_date": "2026-11-05", "slope200": 1.5, "vol_x": 1.8, "vol_now_x": 1.1,
            "rsi": 62.0, "adx": 27.0, "atr": 2.0, "atr_pct": 2.0, "adv_cr": 50.0, "above50": True, "ext_atr": 1.5}
    base.update(kw)
    return base


def test_score_rewards_quality_and_flags_weakness():
    good, _ = gc.score(rec(), "large")
    weak, flags = gc.score(rec(vol_x=0.7, rsi=82.0, adx=15.0, ext_atr=4.0, since=50, adv_cr=0.2), "large")
    assert good >= 90 and weak < good - 40
    assert any("volume" in f for f in flags) and any("overheated" in f for f in flags) and any("stretched" in f for f in flags)


def test_tiers_follow_market_cap_rank_floors_and_the_top_ten_cap():
    universe = [{"symbol": f"S{i:03d}", "name": f"Co {i}", "sector": "X", "mcap": 100000.0 - i * 100} for i in range(300)]
    records = {u["symbol"]: rec(since=1 + i % 50, adv_cr=60.0) for i, u in enumerate(universe)}
    records["S000"] = rec(adv_cr=0.5)                                      # below the large-cap liquidity floor
    t = gc.build_tiers(records, universe)
    assert all(len(t[k]) <= 10 for k in gc.TIERS) and len(t["large"]) == 10
    assert "S000" not in [r["symbol"] for r in t["large"]]
    assert all(int(r["symbol"][1:]) < 100 for r in t["large"]) and all(100 <= int(r["symbol"][1:]) < 250 for r in t["mid"])
    assert all(int(r["symbol"][1:]) >= 250 for r in t["small"])
    assert t["small"][0]["atr_mult"] == 3.0 and t["large"][0]["atr_mult"] == 2.0
    assert [r["conviction"] for r in t["mid"]] == sorted((r["conviction"] for r in t["mid"]), reverse=True)


def test_fundamentals_blend_into_conviction_only_for_the_shortlist():
    universe = [{"symbol": f"S{i:03d}", "name": "Co", "sector": "X", "mcap": 1e5 - i} for i in range(20)]
    records = {u["symbol"]: rec(since=5 + i) for i, u in enumerate(universe)}
    t = gc.build_tiers(records, universe, enrich=lambda s: 90.0 if s == "S019" else 20.0)
    assert all(r["fund"] is not None for r in t["large"])                         # the shortlist (15) fills the top 10
    top = {r["symbol"]: r for r in t["large"]}
    assert all(r["conviction"] == round(0.7 * r["tech"] + 0.3 * r["fund"]) for r in top.values())


def test_publish_and_service(monkeypatch):
    from stockmatrix import sectorindex
    cache = Cache(":memory:")
    monkeypatch.setattr(service, "_cache", cache)
    import pytest
    with pytest.raises(service.AnalysisError):
        service.golden_cross()
    recs = [{"v": 2, "symbol": f"S{i}", "name": f"Co {i}", "sector": "Power", "industry": "", "pe": 10.0, "mcap": 1e5 - i} for i in range(5)]
    cache.set(sectorindex.INDEX_KEY, sectorindex.aggregate(recs), 1000)
    cache.set("gcrec:S1", {"v": 2, "gc": rec(), "mo": None}, 1000)
    cache.set("gcrec:S2", {"v": 2, "gc": None, "mo": None}, 1000)
    out = gc.publish(cache)
    assert [r["symbol"] for r in out["tiers"]["large"]] == ["S1"] and out["scanned"] == 2
    assert service.golden_cross()["tiers"]["large"][0]["symbol"] == "S1"


def test_scan_is_resumable_and_pauses_on_rate_limit(monkeypatch):
    from stockmatrix import sectorindex
    from stockmatrix.upstox_client import RateLimited
    cache = Cache(":memory:")
    recs = [{"v": 2, "symbol": f"S{i}", "name": "Co", "sector": "P", "industry": "", "pe": 1.0, "mcap": 1e5 - i} for i in range(3)]
    cache.set(sectorindex.INDEX_KEY, sectorindex.aggregate(recs), 1000)
    calls = []

    def fm(client, sym, bench=None):
        calls.append(sym)
        if len(calls) == 2:
            raise RateLimited("slow")
        return {"gc": rec() if sym == "S0" else None, "mo": None}
    monkeypatch.setattr(crossscan, "fetch_metrics", fm)
    monkeypatch.setattr(crossscan, "_fund_enricher", lambda cache, on=True: None)
    logs = []
    crossscan.scan(None, cache, log=logs.append, wait=0)
    assert any("pausing" in m for m in logs) and calls == ["S0", "S1", "S1", "S2"]       # the limited company is retried, nobody is lost
    n = len(calls)
    crossscan.scan(None, cache, log=lambda *_: None, wait=0)
    assert len(calls) == n                                                              # a fresh rerun fetches nothing
