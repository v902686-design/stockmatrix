import gzip
import json
from datetime import datetime, timedelta

import pytest

from stockmatrix import core, provider
from stockmatrix.upstox_client import RateLimited, RateLimiter, UpstoxClient, UpstoxError
from tests.helpers import candles


class Resp:
    def __init__(self, code=200, body=None, content=b""):
        self.status_code, self._b, self.content, self.text = code, body, content, json.dumps(body)[:100] if body else ""
        self.headers = {}

    def json(self):
        if self._b is None:
            raise ValueError
        return self._b

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests
            raise requests.HTTPError(str(self.status_code))


def upstox_candle_body(rows):
    """Upstox format: newest first, [iso timestamp +05:30, o, h, l, c, volume, oi]."""
    return {"status": "success", "data": {"candles": [
        [f"{r['d'].isoformat()}T00:00:00+05:30", r["c"], r["h"], r["l"], r["c"], r["v"], 0] for r in reversed(rows)]}}


class FakeSession:
    def __init__(self, rows, ltp=None, fail=None):
        self.rows, self.ltp, self.fail, self.calls = rows, ltp, fail, []
        inst = [{"segment": "NSE_EQ", "instrument_type": "EQ", "trading_symbol": "TEST", "instrument_key": "NSE_EQ|INE000TEST01", "name": "Test Co Ltd", "isin": "INE000TEST01"},
                {"segment": "NSE_EQ", "instrument_type": "EQ", "trading_symbol": "TESTER", "instrument_key": "NSE_EQ|INE000TEST02", "name": "Other", "isin": "X"},
                {"segment": "NSE_FO", "instrument_type": "FUT", "trading_symbol": "TEST24NOVFUT", "instrument_key": "NSE_FO|1"}]
        self.gz = gzip.compress(json.dumps(inst).encode())

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append(url)
        if self.fail:
            return Resp(self.fail, {"errors": ["x"]})
        if "assets.upstox.com" in url:
            return Resp(200, None, self.gz)
        if "historical-candle" in url:
            return Resp(200, upstox_candle_body(self.rows))
        if "market-quote/ltp" in url:
            return Resp(200, {"status": "success", "data": {"NSE_EQ:TEST": {"last_price": self.ltp, "instrument_token": "NSE_EQ|INE000TEST01", "volume": 123456}}})
        return Resp(404, {})


def client(rows=None, **kw):
    import tempfile
    rows = rows or candles(400)
    s = FakeSession(rows, **kw)
    return UpstoxClient("tok", RateLimiter(1000, 1000, 1000), s, cache_dir=tempfile.mkdtemp()), s


def test_lookup_search_and_candle_parsing():
    c, s = client()
    assert c.lookup("test") == ("NSE_EQ|INE000TEST01", "Test Co Ltd")
    assert c.lookup("NOPE") is None
    assert [x[0] for x in c.search("TES")] == ["TEST", "TESTER"]          # futures contract excluded
    rows = c.daily_candles("NSE_EQ|INE000TEST01")
    assert rows == sorted(rows, key=lambda r: r["d"]) and len(rows) == 400   # oldest -> newest
    assert set(rows[0]) == {"d", "h", "l", "c", "v"}
    assert any("NSE_EQ%7CINE000TEST01" in u for u in s.calls)               # key is URL-encoded


def test_bad_token_and_bad_format_raise_clean_errors():
    c, _ = client(fail=401)
    with pytest.raises(UpstoxError, match="rejected the token"):
        c.daily_candles("K")
    c2, s2 = client()
    s2.rows = []
    with pytest.raises(UpstoxError):
        c2.daily_candles("K")


def test_rate_limiter_blocks_instead_of_hammering():
    rl = RateLimiter(per_sec=3, per_min=100, per_30min=100)
    for _ in range(3):
        rl.acquire()
    with pytest.raises(RateLimited):
        rl.acquire(max_wait=0.1)


def test_full_analysis_runs_on_upstox_data_offline(monkeypatch):
    """Whole pipeline through the hook: stock + Nifty + benchmarks all come from the fake Upstox, no Yahoo."""
    monkeypatch.setattr(provider, "is_market_open", lambda: False)
    c, s = client()
    c.http = s
    monkeypatch.setattr(core, "PRICE_HOOK", None)
    assert provider.install(client=c)
    monkeypatch.setattr(core, "curl_fetch", lambda *a, **k: pytest.fail("Yahoo must not be used"))
    monkeypatch.setattr(core.requests, "get", lambda *a, **k: pytest.fail("Yahoo must not be used"))
    t = core.analyze_technical("TEST", "NSE", mcap_cr=150000)
    assert t["exchange"] == "NSE" and t["checks"] and t["name"] == "Test Co Ltd"
    assert provider.stats["upstox"] >= 2 and provider.stats["fallback"] == 0
    core.PRICE_HOOK = None


def test_live_overlay_when_market_open(monkeypatch):
    monkeypatch.setattr(provider, "is_market_open", lambda: True)
    c, s = client(ltp=250.5)
    rows, meta = provider.build_rows_and_meta(c, "TEST.NS")
    assert meta["regularMarketPrice"] == 250.5 and meta["regularMarketVolume"] == 123456
    assert meta["fiftyTwoWeekHigh"] >= 250.5 and meta["longName"] == "Test Co Ltd"


def test_provider_falls_back_on_any_failure(monkeypatch):
    c, s = client(fail=500)
    monkeypatch.setattr(core, "PRICE_HOOK", None)
    provider.install(client=c)
    assert core.PRICE_HOOK("TEST.NS", "2y") is None                      # -> core.fetch_yahoo continues to Yahoo
    assert core.PRICE_HOOK("TEST.BO", "2y") is None and core.PRICE_HOOK("TEST.NS", "5y") is None
    core.PRICE_HOOK = None


def test_no_token_means_yahoo_only(monkeypatch):
    monkeypatch.delenv("UPSTOX_ANALYTICS_TOKEN", raising=False)
    monkeypatch.delenv("UPSTOX_ACCESS_TOKEN", raising=False)
    assert provider.install() is False and core.PRICE_HOOK is None


def test_fundamentals_url_and_bool_params():
    from stockmatrix.upstox_client import UpstoxClient
    c = UpstoxClient(token="t")
    seen = {}
    c._get = lambda path, params=None, retries=2: seen.update(path=path, params=params) or {"status": "success"}
    c.fundamentals("INE258A01024", "balance-sheet", type="consolidated", fs=True, skip=None)
    assert seen["path"] == "/v2/fundamentals/INE258A01024/balance-sheet"
    assert seen["params"] == {"type": "consolidated", "fs": "true"}


def test_isin_for_uses_key_suffix():
    from stockmatrix.upstox_client import UpstoxClient
    c = UpstoxClient(token="t")
    c._load_instruments = lambda: {"NSE": {"BEML": ["NSE_EQ|INE258A01024", "BEML LTD"]}}
    assert c.isin_for("beml") == "INE258A01024"
    assert c.isin_for("NOPE") is None


def test_search_by_company_name_and_listing():
    c, _ = client()
    assert c.search("test co") == [("TEST", "Test Co Ltd")]
    assert c.search("OTH")[0][0] == "TESTER"                        # matches the company name's first word
    assert c.listing() == [("TEST", "Test Co Ltd"), ("TESTER", "Other")]


def test_clean_symbol_resolves_names_and_picks(monkeypatch):
    import pytest
    from stockmatrix import service
    c, _ = client()
    monkeypatch.setattr(service.provider, "client", lambda: c)
    assert service.clean_symbol("test co") == "TEST" and service.clean_symbol("TEST — Test Co Ltd") == "TEST"
    assert service.clean_symbol("test") == "TEST"
    with pytest.raises(service.AnalysisError, match="Did you mean"):
        service.clean_symbol("tes")
    assert service.symbol_options() == ["TEST — Test Co Ltd", "TESTER — Other"]


def test_quotes_parse_net_change_and_fall_back_to_previous_close():
    class S(FakeSession):
        def get(self, url, params=None, headers=None, timeout=None):
            assert "/v2/market-quote/quotes" in url
            return Resp(200, {"status": "success", "data": {
                "NSE_EQ:A": {"instrument_token": "NSE_EQ|A", "last_price": 110, "net_change": 10, "volume": 5},
                "NSE_EQ:B": {"instrument_token": "NSE_EQ|B", "last_price": 90, "ohlc": {"close": 100}},
                "NSE_EQ:C": {"instrument_token": "NSE_EQ|C", "last_price": None},
                "NSE_EQ:D": "garbage"}})
    import tempfile
    c = UpstoxClient("tok", RateLimiter(1000, 1000, 1000), S(rows=[]), cache_dir=tempfile.mkdtemp())
    q = c.quotes(["NSE_EQ|A", "NSE_EQ|B"])
    assert round(q["NSE_EQ|A"]["pct"], 2) == 10.0 and round(q["NSE_EQ|B"]["pct"], 2) == -10.0 and "NSE_EQ|C" not in q


def test_index_keys_resolve_to_the_spelling_in_the_instrument_file():
    import tempfile
    from stockmatrix.upstox_client import index_norm
    s = FakeSession(candles(400))
    inst = json.loads(gzip.decompress(s.gz)) + [
        {"segment": "NSE_INDEX", "instrument_type": "INDEX", "trading_symbol": "NIFTY MIDCAP 100", "name": "Nifty Midcap 100", "instrument_key": "NSE_INDEX|Nifty Midcap 100"},
        {"segment": "NSE_INDEX", "instrument_type": "INDEX", "trading_symbol": "NIFTY SMLCAP 100", "name": "Nifty Smallcap 100", "instrument_key": "NSE_INDEX|Nifty Smallcap 100"}]
    s.gz = gzip.compress(json.dumps(inst).encode())
    c = UpstoxClient("tok", RateLimiter(1000, 1000, 1000), s, cache_dir=tempfile.mkdtemp())
    assert c.resolve("NSE_INDEX|NIFTY MIDCAP 100") == "NSE_INDEX|Nifty Midcap 100"
    assert c.resolve("NSE_INDEX|NIFTY SMLCAP 100") == "NSE_INDEX|Nifty Smallcap 100"
    assert c.resolve("NSE_INDEX|Nifty Unknown") == "NSE_INDEX|Nifty Unknown"          # unknown: unchanged, the request decides
    assert c.resolve("NSE_EQ|INE000TEST01") == "NSE_EQ|INE000TEST01"
    c.daily_candles("NSE_INDEX|NIFTY MIDCAP 100")
    assert any("NSE_INDEX%7CNifty%20Midcap%20100" in u for u in s.calls)
    assert index_norm("NIFTY_SMALLCAP_100") == index_norm("Nifty Smlcap 100")
    c2 = UpstoxClient("tok", RateLimiter(1000, 1000, 1000), s, cache_dir=c.cache_dir)     # the saved file keeps the index keys
    assert c2.resolve("NSE_INDEX|NIFTY MIDCAP 100") == "NSE_INDEX|Nifty Midcap 100"


def test_a_failed_benchmark_is_retried_and_a_good_one_is_refreshed(monkeypatch):
    from stockmatrix import core
    calls = []

    def fake(t, rng="2y"):
        calls.append(t)
        if len(calls) <= 2:
            raise SystemExit("rate limited")
        return candles(300), {"source": "upstox"}

    monkeypatch.setattr(core, "fetch_yahoo", fake)
    core._BENCH_MEMO.clear()
    assert core.get_benchmark("mid") is None and "rate limited" in core.BENCH_ERRORS["mid"]
    assert core.get_benchmark("mid") is None and len(calls) == 2                       # within 5 minutes: not retried
    t0 = core._BENCH_MEMO["mid"][0]
    core._BENCH_MEMO["mid"] = (t0 - core.BENCH_FAIL_TTL - 1, None)
    got = core.get_benchmark("mid")
    assert got and got[0] == "Nifty Midcap 100" and core.BENCH_ERRORS["mid"] is None
    core._BENCH_MEMO["mid"] = (t0 - core.BENCH_TTL - 1, got)
    core.get_benchmark("mid")
    assert len(calls) == 4                                                             # refreshed after 30 minutes
    core._BENCH_MEMO.clear()


def test_index_spellings_from_the_live_instrument_file():
    """Keys as Upstox's instrument file lists them (checked against the live file on 25 Nov 2026)."""
    import tempfile
    from stockmatrix.marketdata import SECTOR_INDEX
    s = FakeSession(candles(400))
    inst = json.loads(gzip.decompress(s.gz)) + [
        {"segment": "NSE_INDEX", "instrument_type": "INDEX", "trading_symbol": t, "name": n, "instrument_key": k} for k, t, n in (
            ("NSE_INDEX|Nifty Ind Defence", "NIFTY IND DEFENCE", "Nifty Ind Defence"),
            ("NSE_INDEX|NIFTY MIDCAP 100", "NIFTY MIDCAP 100", "NIFTY MIDCAP 100"),
            ("NSE_INDEX|NIFTY SMLCAP 100", "NIFTY SMLCAP 100", "NIFTY SMLCAP 100"))]
    s.gz = gzip.compress(json.dumps(inst).encode())
    c = UpstoxClient("tok", RateLimiter(1000, 1000, 1000), s, cache_dir=tempfile.mkdtemp())
    assert c.resolve("NSE_INDEX|NIFTY MIDCAP 100") == "NSE_INDEX|NIFTY MIDCAP 100"       # the spelling that works stays as it is
    assert c.resolve("NSE_INDEX|Nifty Midcap 100") == "NSE_INDEX|NIFTY MIDCAP 100"       # the forum spelling (rejected by the API) is corrected
    assert c.resolve(SECTOR_INDEX["Defence"]) == "NSE_INDEX|Nifty Ind Defence"
    assert c.resolve("NSE_INDEX|Nifty India Defence") == "NSE_INDEX|Nifty Ind Defence"
