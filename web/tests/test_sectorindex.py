import pytest

from stockmatrix import service, sectorindex
from stockmatrix.cache import Cache


class FakeClient:
    def __init__(self):
        self.calls = 0
        self.data = {
            "AAA": ({"sector": "Power", "industry": "Generation", "market_cap": 5e11, "sector_market_cap_inr": {"value": 999.0, "unit": "crore"}}, [{"name": "P/E", "company_value": "10.5"}]),
            "BBB": ({"sector": "Power", "industry": "Transmission"}, [{"name": "P/E", "company_value": "20"}]),
            "CCC": ({"sector": "Banks"}, [{"name": "P/E", "company_value": "-3"}]),
            "DDD": ({}, []),
        }

    def listing(self):
        return [(k, f"{k} Ltd") for k in self.data]

    def isin_for(self, sym):
        return "INE" + sym

    def fundamentals(self, isin, ep, **kw):
        sym = isin[3:]
        prof, ratios = self.data[sym]
        self.calls += 1
        if ep == "profile":
            return {"data": prof}
        if ep == "key-ratios":
            return {"data": ratios}
        # yearly income statement with a profit line, used as the market-cap fallback
        return {"data": {"full_statement": [{"particular": "Profit After Tax", "history": [{"period": "2025", "value": "100"}]}]}}


def test_fetch_record_units_and_fallbacks():
    c = FakeClient()
    a = sectorindex.fetch_record(c, "AAA", "AAA Ltd")
    assert a["sector"] == "Power" and a["industry"] == "Generation" and a["pe"] == 10.5 and a["mcap"] == 50000.0   # rupees -> crore
    assert sectorindex.fetch_record(c, "BBB")["mcap"] == 2000.0                      # P/E x latest profit when no market cap field
    assert sectorindex.fetch_record(c, "DDD") is None                                  # no sector: skipped
    assert sectorindex.fetch_record(c, "CCC")["pe"] is None                           # negative P/E is not shown


def test_build_is_resumable_and_aggregates():
    cache, c = Cache(":memory:"), FakeClient()
    sectorindex.build(c, cache, log=lambda *_: None)
    first = c.calls
    idx = sectorindex.load_index(cache)
    assert idx["n"] == 3 and sorted(idx["sectors"]) == ["Banks", "Power"] and len(idx["sectors"]["Power"]) == 2
    sectorindex.build(c, cache, log=lambda *_: None)
    assert c.calls == first                                                            # second run fetches nothing new


def test_service_reads_the_index(monkeypatch):
    cache, c = Cache(":memory:"), FakeClient()
    monkeypatch.setattr(service, "_cache", cache)
    with pytest.raises(service.AnalysisError) as e:
        service.sector_children("")
    assert "being prepared" in str(e.value) and "Upstox" not in str(e.value)
    sectorindex.build(c, cache, log=lambda *_: None)
    assert service.sector_children("") == [("Banks", "Banks"), ("Power", "Power")]
    assert service.sector_children("Banks") == []                                       # a single industry is not worth a picker
    assert service.sector_children("Power") == [("Power||Generation", "Generation"), ("Power||Transmission", "Transmission")]
    rows = service.sector_constituents("Power")
    assert [r["symbol"] for r in rows] == ["AAA", "BBB"]                                # largest market cap first
    assert [r["symbol"] for r in service.sector_constituents("Power||Transmission")] == ["BBB"]


def test_sector_market_cap_is_never_used_as_the_company_cap():
    prof = {"sector": "Power", "sector_market_cap_inr": {"value": 310293.32, "unit": "crore", "formatted": "310,293.32 Cr"}}
    assert sectorindex._mcap_cr(prof, {}) is None
    assert sectorindex._mcap_cr({"market_cap_inr": {"value": 52000.0, "unit": "crore"}}, {}) == 52000.0


def test_rate_limit_pauses_then_continues_and_old_records_are_refetched():
    from stockmatrix.upstox_client import RateLimited
    cache, c = Cache(":memory:"), FakeClient()
    real, hits = c.fundamentals, {"n": 0}

    def flaky(isin, ep, **kw):
        hits["n"] += 1
        if hits["n"] == 3:
            raise RateLimited("slow down")
        return real(isin, ep, **kw)
    c.fundamentals = flaky
    logs = []
    sectorindex.build(c, cache, log=logs.append, wait=0)
    assert any("pausing" in m for m in logs) and sectorindex.load_index(cache)["n"] == 3     # nobody was lost to the limit
    cache.set("secrec:AAA", {"symbol": "AAA", "sector": "Power", "mcap": 1.0}, 99999)           # a version-1 record
    assert sectorindex._publish(cache, ["AAA"]) == 0                                             # old records are not shown
    n_before = hits["n"]
    sectorindex.build(c, cache, log=lambda *_: None, wait=0)
    assert hits["n"] > n_before and cache.get("secrec:AAA")["v"] == sectorindex.REC_VER
