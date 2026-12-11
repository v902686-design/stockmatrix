import pytest

from stockmatrix import core, service
from stockmatrix.analytics import Analytics
from stockmatrix.cache import Cache
from tests.helpers import synthetic


@pytest.fixture
def svc(monkeypatch):
    service._cache = Cache(":memory:")
    service._analytics = Analytics(":memory:")
    calls = {"eval": 0, "ai": 0}

    def fake_eval(sym, exch="NSE"):
        calls["eval"] += 1
        r = synthetic(sym)
        return {**r, "conclusion": None}
    monkeypatch.setattr(core, "evaluate", fake_eval)

    def fake_ai(res):
        calls["ai"] += 1
        assert "avg_price" not in str(res["conclusion"].get("holding"))     # shared summary must be user-neutral
        return "VERDICT: ok", None
    monkeypatch.setattr(core, "ai_summary", fake_ai)
    return calls


def test_second_request_is_served_from_cache(svc):
    a = service.analyze("ntpc")
    b = service.analyze("NTPC.NS")
    assert svc["eval"] == 1 and not a["meta"]["cached"] and b["meta"]["cached"]
    assert a["conclusion"]["action"] == b["conclusion"]["action"]


def test_avg_price_is_per_user_and_never_cached(svc):
    plain = service.analyze("NTPC")
    mine = service.analyze("NTPC", avg_price=100.0)
    other = service.analyze("NTPC", avg_price=500.0)
    assert plain["conclusion"]["holding"] is None
    assert mine["conclusion"]["holding"]["avg_price"] == 100.0 and other["conclusion"]["holding"]["avg_price"] == 500.0
    assert svc["eval"] == 1
    assert "avg_price" not in str(service.cache().get(service._k(service.ANALYSIS_KIND, "NTPC", "NSE")))


def test_ai_summary_generated_once_per_stock_per_day(svc):
    r1 = service.analyze("NTPC", with_ai=True)
    r2 = service.analyze("NTPC", avg_price=90, with_ai=True)
    r3 = service.analyze("TCS", with_ai=True)
    assert svc["ai"] == 2 and r1["ai"]["text"] == r2["ai"]["text"] and r2["ai"]["cached"] and not r3["ai"]["cached"]


def test_ai_error_is_not_cached(svc, monkeypatch):
    monkeypatch.setattr(core, "ai_summary", lambda res: (None, "ANTHROPIC_API_KEY is not set"))
    r = service.analyze("NTPC", with_ai=True)
    assert r["ai"]["error"] and r["technical"]                  # report still works without the AI
    monkeypatch.setattr(core, "ai_summary", lambda res: ("VERDICT: later", None))
    assert service.analyze("NTPC", with_ai=True)["ai"]["text"] == "VERDICT: later"


@pytest.mark.parametrize("bad", ["", "  ", "NTPC; DROP TABLE", "../etc", "A" * 40, "<script>"])
def test_bad_symbols_rejected(svc, bad):
    with pytest.raises(service.AnalysisError):
        service.analyze(bad)
    assert svc["eval"] == 0


def test_bad_avg_price_rejected(svc):
    for bad in (0, -5):
        with pytest.raises(service.AnalysisError):
            service.analyze("NTPC", avg_price=bad)


def test_data_source_failure_becomes_friendly_error_or_stale(svc, monkeypatch):
    def down(sym, exch="NSE"):
        raise SystemExit("Could not fetch NTPC.NS from Yahoo: rate limited")
    monkeypatch.setattr(core, "evaluate", down)
    with pytest.raises(service.AnalysisError, match="Could not fetch"):
        service.analyze("NTPC")
    service.cache().set(service._k(service.ANALYSIS_KIND, "NTPC", "NSE", "consolidated"), {"symbol": "NTPC", "name": "Test", "technical": synthetic()["technical"], "fundamental": synthetic()["fundamental"]}, ttl=0.001)
    import time
    time.sleep(0.01)
    r = service.analyze("NTPC")                                   # expired + source down -> last good result, flagged stale
    assert r["meta"]["stale_age"] is not None


USER = {"uid": "google:1", "provider": "google", "email": "a@x.com", "name": "A", "is_admin": False, "guest": False}


def test_usage_is_logged_with_cache_and_source(svc):
    service.analyze("NTPC", user=USER, session="s1")
    service.analyze("NTPC", user=USER, session="s1")
    ev = service.analytics().q("SELECT symbol, ok, cache_hit, source, action FROM events WHERE type='analysis' ORDER BY id")
    assert ev["cache_hit"].tolist() == [0, 1] and ev["source"].tolist() == ["yahoo", "cache"] and ev["symbol"].tolist() == ["NTPC", "NTPC"]
    assert ev["action"].notna().all()
    assert "avg" not in str(service.analytics().q("SELECT * FROM events").columns.tolist())     # nothing about holdings is recorded


def test_failures_are_logged_and_do_not_use_quota(svc, monkeypatch):
    monkeypatch.setattr(core, "evaluate", lambda s, e="NSE": (_ for _ in ()).throw(SystemExit("No price data returned for ZZZ.")))
    with pytest.raises(service.AnalysisError):
        service.analyze("ZZZ", user=USER, session="s1")
    assert service.analytics().count_today(USER["uid"], "analysis") == 0
    assert service.analytics().q("SELECT ok, error FROM events").iloc[0]["ok"] == 0


def test_daily_quota_blocks_then_admin_is_exempt(svc, monkeypatch):
    monkeypatch.setenv("DAILY_ANALYSIS_LIMIT", "2")
    service.analyze("NTPC", user=USER)
    service.analyze("TCS", user=USER)
    with pytest.raises(service.QuotaExceeded, match="limit of 2"):
        service.analyze("INFY", user=USER)
    assert svc["eval"] == 2                                                   # blocked before any data fetch
    assert service.analytics().q("SELECT COUNT(*) c FROM events WHERE type='quota_block'").iloc[0]["c"] == 1
    admin = {**USER, "uid": "google:9", "is_admin": True}
    for sym in ("A1", "A2", "A3"):
        service.analyze(sym, user=admin)


def test_ai_quota_and_ai_events(svc, monkeypatch):
    monkeypatch.setenv("DAILY_AI_LIMIT", "1")
    service.analyze("NTPC", with_ai=True, user=USER)
    with pytest.raises(service.QuotaExceeded, match="AI summaries"):
        service.analyze("TCS", with_ai=True, user=USER)
    service.analyze("TCS", with_ai=False, user=USER)                          # still allowed without AI
    ai = service.analytics().q("SELECT ai_generated, cache_hit FROM events WHERE type='ai_summary'")
    assert len(ai) == 1 and ai.iloc[0]["ai_generated"] == 1


def test_watchlist_snapshot_refresh_after_close(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from stockmatrix import service
    from stockmatrix.analytics import Analytics
    from stockmatrix.cache import Cache
    from tests.helpers import candles, synthetic
    IST = timezone(timedelta(hours=5, minutes=30))
    service._cache, service._analytics = Cache(":memory:"), Analytics(":memory:")
    monkeypatch.setattr(service.core, "evaluate", lambda sym, exch="NSE": {**synthetic(sym), "conclusion": None})
    monkeypatch.setattr(service, "price_series", lambda sym, exch="NSE", days=460: [[c["d"].isoformat(), c["c"]] for c in candles(260)])
    wed_noon = datetime(2026, 11, 18, 12, 0, tzinfo=IST)
    wed_eve = datetime(2026, 11, 18, 16, 0, tzinfo=IST)
    sat = datetime(2026, 11, 21, 11, 0, tzinfo=IST)
    assert datetime.fromtimestamp(service.last_close_ts(wed_noon), IST) == datetime(2026, 11, 17, 15, 45, tzinfo=IST)
    assert datetime.fromtimestamp(service.last_close_ts(sat), IST) == datetime(2026, 11, 20, 15, 45, tzinfo=IST)
    snap = service.compute_snapshot("NTPC")
    assert snap["low52"] < snap["price"] + 1 and snap["high52"] >= snap["low52"] and 0 <= snap["tech_pct"] <= 100 and "NTPC" not in (snap["action"] or "")
    a = service.analytics()
    assert service.refresh_snapshots(["NTPC"], now=wed_noon) == 1
    assert service.refresh_snapshots(["NTPC"], now=wed_noon) == 0              # fresh enough before today's close
    a.db.execute("UPDATE wl_snapshot SET updated=?", (int(wed_noon.timestamp()),)); a.db.commit()
    assert service.refresh_snapshots(["NTPC"], now=wed_eve) == 1               # taken before the 15:45 close -> stale


def test_market_cap_falls_back_to_the_stored_sector_list(monkeypatch):
    from stockmatrix import service
    monkeypatch.setattr(service, "_sector_index", lambda: {"sectors": {"IT": [{"symbol": "TCS", "mcap": 850000.0}, {"symbol": "INFY", "mcap": 1.0}]}})
    assert service._mcap_from_index("TCS") == 850000.0 and service._mcap_from_index("NOPE") is None
    monkeypatch.setattr(service, "_sector_index", lambda: (_ for _ in ()).throw(service.AnalysisError("none")))
    assert service._mcap_from_index("TCS") is None
