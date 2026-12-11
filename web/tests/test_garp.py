from stockmatrix import garp, sectorindex
from stockmatrix.cache import Cache
from tests.helpers import synthetic


def rec(**over):
    r = garp.record_from(synthetic("T")["fundamental"])
    for k, v in over.items():
        if k in r["checks"]:
            r["checks"][k].update(v)
        else:
            r[k] = v
    return r


def test_a_clean_company_scores_and_qualifies():
    r = garp.row_for({"symbol": "T", "name": "T", "sector": "Power", "mcap": 1e5}, rec(), "large")
    assert r["gates"] == [] and 1 <= r["score"] <= 10 and r["quality"] >= 70
    assert r["sound"] and r["cheap"] and r["breakers"] and r["catalyst"]


def test_a_failed_gate_blocks_the_pick():
    bad = rec(cfo={"s": "FAIL", "got": 0.0, "v": "0.2x (3-yr CFO 100 / profit 900 Cr)"})
    r = garp.row_for({"symbol": "T", "mcap": 1e5}, bad, "large")
    assert any("cash flow" in g for g in r["gates"]) and not garp.qualifies(r)


def test_stalled_growth_and_loss_making_are_gates():
    r = garp.row_for({"symbol": "T", "mcap": 1}, rec(pcagr={"s": "FAIL", "got": 0}, ttm_p={"s": "FAIL", "got": 0}), "small")
    assert any("growth has stalled" in g for g in r["gates"])
    r = garp.row_for({"symbol": "T", "mcap": 1}, rec(loss_making=True), "small")
    assert any("loss-making" in g for g in r["gates"])


def test_cyclical_peak_margin_caps_the_score_and_is_flagged():
    cyc = rec(profile_key="cyclical", opm={"v": "26.0% vs 3-yr avg 18.0% (+8.0 pts)"})
    r = garp.row_for({"symbol": "C", "mcap": 1e4}, cyc, "mid")
    assert r["cyclical"] and r["peak"] and r["score"] <= 6
    assert "peak earnings" in r["breakers"][0] and "+8.0 pts above" in r["breakers"][0]


def test_cheap_but_weak_goes_to_rejected_not_picks():
    weak = rec(roe={"s": "FAIL", "got": 0.0, "v": "3.0%"}, pe={"s": "PASS", "got": 1.0}, peg={"s": "PASS", "got": 1.0}, pb={"s": "PASS", "got": 1.0})
    picks, rej = garp.build({"T": weak}, [{"symbol": "T", "name": "T", "sector": "X", "mcap": 1e5}])
    assert not picks and rej and "return on equity is weak (3.0%)" in rej[0]["reasons"][0]


def test_publish_ranks_filters_by_tier_and_sector_fields():
    cache = Cache(":memory:")
    uni = [{"v": 2, "symbol": f"S{i}", "name": f"Co{i}", "sector": "Power" if i % 2 else "Auto", "industry": "", "pe": 10.0, "mcap": 1e6 - i * 100} for i in range(6)]
    cache.set(sectorindex.INDEX_KEY, sectorindex.aggregate(uni), 1000)
    for u in uni:
        cache.set(f"garp:rec:{u['symbol']}", rec(), 1000)
    out = garp.publish(cache)
    assert out["scanned"] == 6 and len(out["picks"]) == 6
    assert set(out["sectors"]) == {"Power", "Auto"} and sum(out["sectors"].values()) == 6
    assert all(r["tier"] in ("large", "mid", "small") and r["sector"] in ("Power", "Auto") for r in out["picks"])
    assert [r["score"] for r in out["picks"]] == sorted((r["score"] for r in out["picks"]), reverse=True)


def test_record_is_none_without_fundamentals():
    assert garp.record_from({"available": False}) is None and garp.record_from(None) is None


def test_confirmation_reads_the_nightly_scan_record():
    c = Cache(":memory:")
    assert garp.confirmation(c, "A") == []
    c.set("gcrec:A", {"v": 2, "gc": {"since": 3}, "mo": {"pattern": "Cup & Handle", "status": "Fresh"}, "rc": {"stage": "Retest"}}, 1000)
    assert garp.confirmation(c, "A") == ["Golden crossover", "Breakout: Cup & Handle (Fresh)", "200-day reclaim (Retest)"]
    c.set("gcrec:B", {"v": 2, "gc": None, "mo": None, "rc": None}, 1000)
    c.set("gcrec:C", {"v": 1, "gc": {"since": 3}}, 1000)
    assert garp.confirmation(c, "B") == [] and garp.confirmation(c, "C") == []


def test_scan_skips_fresh_records_and_refetches_old_ones(monkeypatch):
    import time as _t
    from stockmatrix import service
    c = Cache(":memory:")
    uni = [{"v": 2, "symbol": s, "name": s, "sector": "P", "industry": "", "pe": 10.0, "mcap": m} for s, m in (("A", 3e5), ("B", 2e5))]
    c.set(sectorindex.INDEX_KEY, sectorindex.aggregate(uni), 1000)
    fresh, old = rec(), rec()
    old["at"] = _t.time() - 4 * 86400
    c.set("garp:rec:A", fresh, 1000)
    c.set("garp:rec:B", old, 1000)
    calls = []
    monkeypatch.setattr(service, "_fundamentals", lambda s: calls.append(s) or {"res": synthetic("T")["fundamental"]})
    garp.scan(c, log=lambda *_: None, pause=0)
    assert calls == ["B"] and c.get("garp:index")["scanned"] == 2


def test_market_scan_reuses_the_garp_records_instead_of_refetching(monkeypatch):
    from stockmatrix import crossscan, service
    c = Cache(":memory:")
    c.set("garp:rec:AAA", rec(), 1000)
    monkeypatch.setattr(service, "analyze", lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not fetch again")))
    got = crossscan._fund_enricher(c)("AAA")
    assert got["pct"] == rec()["pct"] and got["catalyst"].startswith("Passes: ") and c.get("gcfund:AAA") == got
    assert garp.fund_summary(None) is None and garp.fund_summary({"v": 9, "pct": 5}) is None


def test_market_scan_falls_back_to_a_full_analysis_without_a_garp_record(monkeypatch):
    from stockmatrix import crossscan, service
    c = Cache(":memory:")
    monkeypatch.setattr(service, "analyze", lambda *a, **k: {"fundamental": {"available": True, "pct": 61.0, "checks": []}})
    assert crossscan._fund_enricher(c)("ZZZ")["pct"] == 61.0
