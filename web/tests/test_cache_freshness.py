from stockmatrix import core, service
from stockmatrix.analytics import Analytics
from stockmatrix.cache import Cache
from tests.helpers import synthetic


def setup_service(monkeypatch):
    service._cache, service._analytics = Cache(":memory:"), Analytics(":memory:")
    n = {"eval": 0}

    def fake_eval(sym, exch="NSE"):
        n["eval"] += 1
        r = synthetic(sym)
        r["technical"]["name_tag"] = "up" if core.PRICE_HOOK else "yh"
        return {**r, "conclusion": None}
    monkeypatch.setattr(core, "evaluate", fake_eval)
    return n


def test_result_cached_under_yahoo_is_not_reused_once_upstox_is_on(monkeypatch):
    n = setup_service(monkeypatch)
    monkeypatch.setattr(core, "PRICE_HOOK", None)
    a = service.analyze("BEML")
    assert "data_source" not in a["technical"] and a["technical"]["name_tag"] == "yh" and service.analyze("BEML")["meta"]["cached"] and n["eval"] == 1
    monkeypatch.setattr(core, "PRICE_HOOK", lambda *a: None)                  # the user now configures an Upstox token
    b = service.analyze("BEML")
    assert not b["meta"]["cached"] and b["technical"]["name_tag"] == "up" and n["eval"] == 2
    assert service.analyze("BEML")["meta"]["cached"]                          # and the new result caches normally


def test_refresh_skips_the_cache_for_analysis_and_chart(monkeypatch):
    n = setup_service(monkeypatch)
    monkeypatch.setattr(core, "PRICE_HOOK", None)
    calls = {"chart": 0}
    monkeypatch.setattr(core, "fetch_yahoo", lambda t, rng="2y": (calls.__setitem__("chart", calls["chart"] + 1) or
                                                                    [{"d": __import__("datetime").date(2026, 1, 1), "h": 1.0, "l": 1.0, "c": 1.0, "v": 1.0}], {}))
    service.analyze("BEML")
    service.price_series("BEML")
    assert service.analyze("BEML")["meta"]["cached"] and n["eval"] == 1
    fresh = service.analyze("BEML", refresh=True)
    service.price_series("BEML")
    assert not fresh["meta"]["cached"] and n["eval"] == 2 and calls["chart"] == 2


def test_cached_result_reports_when_it_was_computed(monkeypatch):
    setup_service(monkeypatch)
    first = service.analyze("BEML")
    again = service.analyze("BEML")
    assert again["meta"]["cached"] and again["meta"]["computed_at"] == first["meta"]["computed_at"] and "T" in again["meta"]["computed_at"]
