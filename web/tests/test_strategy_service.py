import pytest

from stockmatrix import ai_summarizer, core, service
from stockmatrix import strategy_engine as E
from stockmatrix.analytics import Analytics
from stockmatrix.cache import Cache
from stockmatrix.marketdata import DataUnavailable
from tests.synth import FakeMD, fund_bundle

USER = {"uid": "google:1", "provider": "google", "email": "a@x.com", "name": "A", "is_admin": False, "guest": False}


@pytest.fixture
def lab(monkeypatch):
    service._cache = Cache(":memory:")
    service._analytics = Analytics(":memory:")
    calls = {"run": 0, "fund": 0, "ai": 0}
    real_run = E.run

    def counting_run(sym, h, r, md, fund=None, sip_amount=None):
        calls["run"] += 1
        return real_run(sym, h, r, FakeMD(), fund, sip_amount)
    monkeypatch.setattr(E, "run", counting_run)

    def fake_fund(sym):
        calls["fund"] += 1
        return fund_bundle()
    monkeypatch.setattr(service, "_fundamentals", fake_fund)

    def fake_ai(res):
        calls["ai"] += 1
        return f"VERDICT: {res['risk_profile']} {res['verdict']}", None
    monkeypatch.setattr(ai_summarizer, "summarize", fake_ai)
    return calls


def test_result_is_cached_per_horizon_and_risk(lab):
    a = service.analyze_horizon("ntpc", "swing", "Moderate")
    b = service.analyze_horizon("NTPC", "swing", "Moderate")
    service.analyze_horizon("NTPC", "swing", "Aggressive")
    service.analyze_horizon("NTPC", "positional", "Moderate")
    assert lab["run"] == 3 and not a["meta"]["cached"] and b["meta"]["cached"]
    assert a["verdict"] == b["verdict"] and a["zones"] == b["zones"]


def test_fundamentals_loaded_only_for_horizons_that_gate_on_quality(lab):
    service.analyze_horizon("NTPC", "scalping", "Moderate")
    service.analyze_horizon("NTPC", "intraday", "Moderate")
    assert lab["fund"] == 0
    service.analyze_horizon("NTPC", "longterm", "Moderate")
    assert lab["fund"] == 1


def test_sip_amount_is_per_user_and_never_cached(lab):
    r1 = service.analyze_horizon("NTPC", "longterm", "Moderate", sip_amount=10000)
    r2 = service.analyze_horizon("NTPC", "longterm", "Moderate", sip_amount=5000)
    r3 = service.analyze_horizon("NTPC", "longterm", "Moderate")
    assert lab["run"] == 1
    assert r1["sip"]["this_month_amount"] == 10000 * r1["sip"]["multiplier"] and r2["sip"]["this_month_amount"] == 5000 * r2["sip"]["multiplier"]
    assert r3["sip"]["this_month_amount"] is None and r3["sip"]["table"][0]["amount"] is None
    assert "10000" not in str(service.cache().get(service._k("strategy", "NTPC", "longterm", "Moderate")))


def test_ai_summary_shared_per_profile_and_not_across_profiles(lab):
    r1 = service.analyze_horizon("NTPC", "swing", "Moderate", with_ai=True, user=USER)
    r2 = service.analyze_horizon("NTPC", "swing", "Moderate", with_ai=True, user={**USER, "uid": "google:2"})
    r3 = service.analyze_horizon("NTPC", "swing", "Conservative", with_ai=True, user=USER)
    assert lab["ai"] == 2 and r2["ai"]["cached"] and not r1["ai"]["cached"] and "Conservative" in r3["ai"]["text"]


def test_usage_logged_with_horizon_and_risk(lab):
    service.analyze_horizon("NTPC", "swing", "Moderate", user=USER, session="s1")
    service.analyze_horizon("TCS", "swing", "Moderate", user=USER, session="s1")
    service.analyze_horizon("NTPC", "longterm", "Aggressive", user=USER, session="s1")
    ev = service.analytics().q("SELECT symbol, horizon, risk, action, source FROM events WHERE type='analysis' ORDER BY id")
    assert ev["horizon"].tolist() == ["swing", "swing", "longterm"] and ev["risk"].tolist() == ["Moderate", "Moderate", "Aggressive"]
    assert ev["action"].notna().all()
    mix = service.analytics().horizon_mix(0, 2_000_000_000).set_index(["horizon", "risk"])
    assert mix.loc[("swing", "Moderate"), "requests"] == 2 and mix.loc[("swing", "Moderate"), "users"] == 1


def test_quota_applies_to_the_strategy_lab_too(lab, monkeypatch):
    monkeypatch.setenv("DAILY_ANALYSIS_LIMIT", "2")
    service.analyze_horizon("NTPC", "swing", "Moderate", user=USER)
    service.analyze("TCS", user=USER) if False else service.analyze_horizon("TCS", "swing", "Moderate", user=USER)
    with pytest.raises(service.QuotaExceeded):
        service.analyze_horizon("INFY", "swing", "Moderate", user=USER)
    assert lab["run"] == 2                                     # blocked before any computation


def test_bad_inputs_and_data_failures_are_friendly(lab, monkeypatch):
    for kw in ({"horizon": "yearly", "risk": "Moderate"}, {"horizon": "swing", "risk": "YOLO"}):
        with pytest.raises(service.AnalysisError, match="valid"):
            service.analyze_horizon("NTPC", **kw)
    with pytest.raises(service.AnalysisError, match="SIP"):
        service.analyze_horizon("NTPC", "longterm", "Moderate", sip_amount=-5)
    with pytest.raises(service.AnalysisError, match="NSE symbol"):
        service.analyze_horizon("N$$", "swing", "Moderate")

    def no_minutes(*a, **k):
        raise DataUnavailable("Scalping and intraday strategies need minute candles, which come from Upstox only.")
    monkeypatch.setattr(E, "run", no_minutes)
    with pytest.raises(service.AnalysisError, match="our data provider only"):
        service.analyze_horizon("NTPC", "scalping", "Moderate", user=USER)
    ev = service.analytics().q("SELECT ok, horizon, error FROM events").iloc[-1]
    assert ev["ok"] == 0 and ev["horizon"] == "scalping" and "Upstox" in ev["error"]
    assert service.analytics().count_today(USER["uid"], "analysis") == 0      # failures don't burn quota


def test_stale_result_served_when_source_fails_after_expiry(lab, monkeypatch):
    first = service.analyze_horizon("NTPC", "swing", "Moderate")
    key = service._k("strategy", "NTPC", "swing", "Moderate")
    val, _ = service.cache().get_stale(key)
    service.cache().set(key, val, ttl=0.001)
    import time
    time.sleep(0.01)
    monkeypatch.setattr(E, "run", lambda *a, **k: (_ for _ in ()).throw(DataUnavailable("source down")))
    again = service.analyze_horizon("NTPC", "swing", "Moderate")
    assert again["meta"]["stale_age"] is not None and again["verdict"] == first["verdict"]


def test_analytics_migration_adds_columns_to_old_databases(tmp_path):
    import sqlite3
    p = str(tmp_path / "old.db")
    db = sqlite3.connect(p)
    db.executescript("CREATE TABLE events (id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL, uid TEXT, session TEXT, type TEXT NOT NULL, symbol TEXT, exchange TEXT, "
                     "ok INTEGER DEFAULT 1, cache_hit INTEGER, latency_ms INTEGER, upstox_calls INTEGER DEFAULT 0, ai_generated INTEGER DEFAULT 0, action TEXT, source TEXT, error TEXT);"
                     "INSERT INTO events (ts, type, symbol) VALUES (1, 'analysis', 'OLD');")
    db.commit()
    db.close()
    a = Analytics(p)
    a.log("analysis", "u", "s", symbol="NEW", horizon="swing", risk="Moderate")
    rows = a.q("SELECT symbol, horizon FROM events ORDER BY id")
    assert rows["symbol"].tolist() == ["OLD", "NEW"] and rows["horizon"].tolist()[1] == "swing"
