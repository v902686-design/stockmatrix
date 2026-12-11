from datetime import datetime, timedelta, timezone

import pytest

from stockmatrix import marketboard, service
from stockmatrix.analytics import Analytics
from stockmatrix.cache import Cache

IST = timezone(timedelta(hours=5, minutes=30))


class FakeClient:
    def __init__(self, fail_index=False, empty=False):
        self.fail_index, self.empty = fail_index, empty
        self.eq = {f"S{i}": [f"NSE_EQ|S{i}", f"Company {i}", ""] for i in range(30)}

    def _load_instruments(self):
        return {"NSE": self.eq, "BSE": {}}

    def quotes(self, keys):
        if self.empty:
            return {}
        out = {}
        for k in keys:
            if k.startswith("NSE_EQ|S"):
                i = int(k.split("|S")[1])
                out[k] = {"price": 100.0, "pct": (i - 14) * 0.5 if i != 20 else None, "volume": 2e6 if i % 3 else 1000.0}
            elif k in ("NSE_INDEX|Nifty 50", "NSE_INDEX|Nifty IT", "NSE_INDEX|Nifty Bank"):
                if self.fail_index:
                    raise RuntimeError("x")
                out[k] = {"price": 20000.0, "pct": {"Nifty 50": 0.4, "Nifty IT": -1.1, "Nifty Bank": 0.9}[k.split("|")[1]], "volume": None}
        return out


def test_snapshot_movers_breadth_and_sectors():
    s = marketboard.snapshot(FakeClient(), now=datetime(2026, 11, 18, 11, 0, tzinfo=IST))
    assert s["open"] and s["as_of"].startswith("18 Nov 2026, 11:00")
    assert [g["pct"] for g in s["gainers"]] == sorted((g["pct"] for g in s["gainers"]), reverse=True) and all(g["pct"] > 0 for g in s["gainers"])
    assert all(l["pct"] < 0 for l in s["losers"]) and s["losers"][0]["pct"] <= s["losers"][-1]["pct"]
    assert all(r["symbol"] not in ("S0", "S3") for r in s["gainers"] + s["losers"])          # thin turnover (volume 1000) is excluded
    b = s["breadth"]
    assert b["advances"] + b["declines"] + b["unchanged"] == 29 and b["advances"] > 0 and b["declines"] > 0   # S20 has no change figure
    assert [x["name"] for x in s["sectors"]] == ["Banks", "IT"] and s["sectors"][0]["pct"] > s["sectors"][1]["pct"]
    assert {i["name"] for i in s["indices"]} == {"Nifty 50", "Bank Nifty"}


def test_snapshot_survives_index_failure_and_raises_when_empty():
    s = marketboard.snapshot(FakeClient(fail_index=True))
    assert s["indices"] == [] and s["gainers"]
    with pytest.raises(RuntimeError):
        marketboard.snapshot(FakeClient(empty=True))


def test_sentiment_labels():
    assert marketboard._sentiment(3, 1) == "Bullish" and marketboard._sentiment(1, 3) == "Bearish" and marketboard._sentiment(5, 5) == "Mixed"
    assert marketboard._sentiment(0, 0) == "n/a"


def test_service_market_today_is_cached_and_hides_sources(monkeypatch):
    service._cache, service._analytics = Cache(":memory:"), Analytics(":memory:")
    c = FakeClient()
    calls = []
    monkeypatch.setattr(service.provider, "client", lambda: c)
    orig = c.quotes
    c.quotes = lambda keys: (calls.append(1), orig(keys))[1]
    a = service.market_today(); n = len(calls)
    b = service.market_today()
    assert a == b and len(calls) == n                                        # second call served from cache
    monkeypatch.setattr(service.provider, "client", lambda: None)
    with pytest.raises(service.AnalysisError, match="not available"):
        service.market_today(refresh=True)
