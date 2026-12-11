from datetime import date, timedelta

import pytest

from stockmatrix import core, service
from stockmatrix import strategy_engine as E
from stockmatrix import strategy_view as V
from stockmatrix.analytics import Analytics
from stockmatrix.cache import Cache
from stockmatrix.marketdata import MarketData
from tests.synth import FakeMD, daily_from_closes, fund_bundle, trend_closes
from tests.test_data_layer import CandleSession, client
from tests.test_upstox import FakeSession


YROWS = [{"d": date(2026, 1, 1) + timedelta(days=i), "h": 101.0, "l": 99.0, "c": 100.0, "v": 1000.0} for i in range(30)]


def test_upstox_source_and_each_fallback_reason_are_recorded(monkeypatch):
    monkeypatch.setattr(core, "fetch_yahoo", lambda t, rng="2y": (YROWS, {}))
    c, _ = client()
    assert MarketData(c).daily("TEST", 2).attrs["source"] == "upstox"
    a = MarketData(None).daily("TEST", 2).attrs
    assert a["source"] == "yahoo" and "no Upstox token" in a["fallback_reason"]
    b = MarketData(c).daily("NOSUCHSYM", 2).attrs
    assert "not found in the Upstox instrument list" in b["fallback_reason"]
    c500, _ = client(CandleSession(fail=500))
    assert "500" in MarketData(c500).daily("TEST", 2).attrs["fallback_reason"]


def test_engine_reports_source_and_reason_in_result_and_warning(monkeypatch):
    monkeypatch.setattr(core, "fetch_yahoo", lambda t, rng="2y": (YROWS, {}))
    d = daily_from_closes(trend_closes(1500))
    d.attrs.update(source="yahoo", fallback_reason="no Upstox token configured", open_is_approximate=True)
    r = E.run("T", "swing", "Moderate", FakeMD(daily=d), fund_bundle())
    assert r["data_source"] == "yahoo" and r["data_note"] == "no Upstox token configured"      # internal only; service.public() strips these
    assert any("opening prices are approximated" in w for w in r["warnings"]) and not any("Yahoo" in w or "Upstox" in w for w in r["warnings"])
    d2 = daily_from_closes(trend_closes(1500))
    d2.attrs["source"] = "upstox"
    r2 = E.run("T", "swing", "Moderate", FakeMD(daily=d2), fund_bundle())
    assert r2["data_source"] == "upstox" and not any("Yahoo" in w for w in r2["warnings"])


def test_stale_note_logic():
    res = {"horizon": "swing", "as_of": "2026-11-16 00:00:00"}
    wed = date(2026, 11, 18)
    assert "16 Nov 2026" in V.stale_note(res, today=wed) and "17 Nov 2026" in V.stale_note(res, today=wed)
    assert V.stale_note({"horizon": "swing", "as_of": "2026-11-17 00:00:00"}, today=wed) is None
    assert V.stale_note({"horizon": "swing", "as_of": "2026-11-13 00:00:00"}, today=date(2026, 11, 16)) is None      # Friday's candle on a Monday is current
    assert V.stale_note({"horizon": "scalping", "as_of": "2020-01-01 09:15:00"}, today=wed) is None


def test_refresh_bypasses_cache_and_cache_delete(monkeypatch):
    service._cache, service._analytics = Cache(":memory:"), Analytics(":memory:")
    n = {"run": 0}
    real = E.run

    def counting(sym, h, r, md, fund=None, sip_amount=None):
        n["run"] += 1
        return real(sym, h, r, FakeMD(), fund, sip_amount)
    monkeypatch.setattr(E, "run", counting)
    monkeypatch.setattr(service, "_fundamentals", lambda s: fund_bundle())
    service.analyze_horizon("NTPC", "swing", "Moderate")
    assert service.analyze_horizon("NTPC", "swing", "Moderate")["meta"]["cached"] and n["run"] == 1
    fresh = service.analyze_horizon("NTPC", "swing", "Moderate", refresh=True)
    assert n["run"] == 2 and not fresh["meta"]["cached"]
    c = Cache(":memory:")
    c.set("k", {"a": 1}, 60)
    c.delete("k")
    assert c.get("k") is None and c.get_stale("k") == (None, None)
