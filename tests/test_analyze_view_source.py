from datetime import date, timedelta

import pandas as pd
import pytest

from stockmatrix import charts, core, provider, service
from tests.synth import daily_from_closes, trend_closes
from tests.test_data_layer import CandleSession, client


def test_chart_axis_not_zero_based_and_200day_line_spans_the_view():
    d = daily_from_closes(trend_closes(500, start=2000.0))
    data = [[i.date().isoformat(), float(c)] for i, c in zip(d.index, d["close"])]
    spec = charts.price_chart(data, show=260).to_dict()
    assert spec["layer"][0]["encoding"]["y"]["scale"]["zero"] is False
    vals = spec["datasets"][list(spec["datasets"])[0]]
    long = pd.DataFrame(vals)
    assert (long["Series"] == "200-day average").sum() == 260 and (long["Series"] == "Close").sum() == 260       # full length, not just the last 60 days
    short = pd.DataFrame(charts.price_chart(data[:260], show=260).to_dict()["datasets"][list(charts.price_chart(data[:260]).to_dict()["datasets"])[0]])
    assert (short["Series"] == "200-day average").sum() == 61                                                     # why 460 points are fetched


def test_technical_label_and_source_follow_the_real_provider(monkeypatch):
    monkeypatch.setattr(provider, "is_market_open", lambda: False)
    c, s = client()
    provider.install(client=c)
    try:
        t = core.analyze_technical("TEST", "NSE", mcap_cr=150000)
        assert t["data_source"] == "upstox" and t["as_of"].endswith("IST") and "Yahoo" not in t["as_of"] and "Upstox" not in t["as_of"]
    finally:
        core.PRICE_HOOK = None


def test_fallback_reason_is_attributed_to_the_right_ticker(monkeypatch):
    c, _ = client(CandleSession(fail=401))
    provider.install(client=c)
    try:
        assert core.PRICE_HOOK("TEST.NS", "2y") is None
        assert "rejected the token" in provider.reason_for("TEST.NS")
        assert provider.reason_for("OTHER.NS") is None
        c2, _ = client()
        provider.install(client=c2)
        assert core.PRICE_HOOK("NOSUCH.NS", "2y") is None and "not in the Upstox NSE equity list" in provider.reason_for("NOSUCH.NS")
        assert core.PRICE_HOOK("TEST.NS", "2y") is not None and provider.reason_for("TEST.NS") is None
    finally:
        core.PRICE_HOOK = None


def test_service_attaches_data_note_only_when_yahoo_served_while_upstox_is_on(monkeypatch):
    from stockmatrix.analytics import Analytics
    from stockmatrix.cache import Cache
    from tests.helpers import synthetic
    service._cache, service._analytics = Cache(":memory:"), Analytics(":memory:")
    t = synthetic("TEST")
    t["technical"]["data_source"] = "yahoo"
    monkeypatch.setattr(core, "evaluate", lambda s, e="NSE": {**t, "conclusion": None})
    monkeypatch.setattr(core, "PRICE_HOOK", lambda *a: None)
    monkeypatch.setattr(provider, "reason_for", lambda tk: "Upstox rejected the token (HTTP 401)")
    r = service.analyze("TEST")
    assert "data_note" not in r["technical"] and "data_source" not in r["technical"]       # the user never sees where data came from
    assert "Upstox" not in str(r) and "Yahoo" not in str(r)


def test_chart_has_one_snappy_hover_tooltip_with_day_and_all_three_prices():
    d = daily_from_closes(trend_closes(500, start=2000.0))
    data = [[i.date().isoformat(), float(c)] for i, c in zip(d.index, d["close"])]
    spec = charts.price_chart(data).to_dict()
    rule = [l for l in spec["layer"] if l["mark"]["type"] == "rule"][0]
    fields = [t["field"] for t in rule["encoding"]["tooltip"]]
    assert fields == ["Date", "t0", "t1", "t2"] and [t["title"] for t in rule["encoding"]["tooltip"]][1:] == ["Close", "50-day average", "200-day average"]
    assert rule["encoding"]["tooltip"][0]["title"] == "Day" and spec["params"][0]["select"]["nearest"] is True
