import json
import re
import tempfile
from datetime import date, datetime, timedelta

import pandas as pd
import pytest

from stockmatrix import core, marketdata
from stockmatrix.marketdata import DataUnavailable, MarketData
from stockmatrix.upstox_client import RateLimiter, RateLimited, TokenExpired, UpstoxClient, UpstoxError
from tests.test_upstox import FakeSession, Resp
from tests.synth import trend_closes


class CandleSession(FakeSession):
    """Serves candles for any requested [from, to] range, as Upstox does (newest first, +05:30 timestamps)."""

    def __init__(self, fail=None):
        super().__init__(rows=[], fail=fail)
        self.paths = []

    def get(self, url, params=None, headers=None, timeout=None):
        self.paths.append(url)
        if "assets.upstox.com" in url:                       # the instrument file is public: no token, never fails here
            return Resp(200, None, self.gz)
        if self.fail:
            return Resp(self.fail, {"errors": ["x"]})
        if "market-quote/ltp" in url:
            return Resp(200, {"status": "success", "data": {"NSE_EQ:TEST": {"last_price": 123.4, "instrument_token": "NSE_EQ|INE000TEST01", "volume": 1000}}})
        m = re.search(r"historical-candle/(?:intraday/)?[^/]+/(minutes|hours|days|weeks|months)/(\d+)(?:/(\d{4}-\d\d-\d\d)/(\d{4}-\d\d-\d\d))?$", url)
        if not m:
            return Resp(404, {})
        unit, interval, to, frm = m.groups()
        if "intraday" in url:
            d0, d1 = date.today(), date.today()
        else:
            d0, d1 = date.fromisoformat(frm), date.fromisoformat(to)
        out, d = [], d1
        while d >= d0:
            if d.weekday() < 5:
                if unit == "minutes":
                    for k in (1, 0):
                        ts = datetime(d.year, d.month, d.day, 9, 15 + k)
                        out.append([ts.isoformat() + "+05:30", 100, 101, 99, 100.5, 1000, 0])
                else:
                    out.append([f"{d.isoformat()}T00:00:00+05:30", 100, 101, 99, 100.5, 1000, 0])
            d -= timedelta(days=1)
        return Resp(200, {"status": "success", "data": {"candles": out}})


def client(session=None, **kw):
    s = session or CandleSession()
    return UpstoxClient("tok", RateLimiter(10000, 10000, 100000), s, cache_dir=tempfile.mkdtemp(), **kw), s


def test_candles_df_chunks_long_ranges_and_merges_without_duplicates():
    c, s = client()
    df = c.candles_df("NSE_EQ|X", "minutes", 1, date.today() - timedelta(days=70), date.today() - timedelta(days=1), include_today=False)
    chunks = [p for p in s.paths if "historical-candle" in p]
    assert len(chunks) == 3                                     # 70 days / 28-day chunks
    assert df.index.is_monotonic_increasing and not df.index.has_duplicates
    assert list(df.columns) == ["open", "high", "low", "close", "volume"]
    assert df.index.tz is None                                  # IST wall-clock, no tz
    weekdays = sum(1 for k in range(1, 71) if (date.today() - timedelta(days=k)).weekday() < 5)
    assert len(df) == weekdays * 2


def test_candles_df_adds_todays_session_for_minute_data_only():
    c, s = client()
    c.candles_df("NSE_EQ|X", "minutes", 5, date.today() - timedelta(days=2), date.today())
    assert any("/intraday/" in p for p in s.paths)
    c2, s2 = client()
    c2.candles_df("NSE_EQ|X", "days", 1, date.today() - timedelta(days=30), date.today())
    assert not any("/intraday/" in p for p in s2.paths)


@pytest.mark.parametrize("unit,interval", [("minutes", 0), ("minutes", 301), ("hours", 6), ("days", 2), ("years", 1)])
def test_candles_df_rejects_unsupported_timeframes(unit, interval):
    c, _ = client()
    with pytest.raises(UpstoxError, match="unsupported"):
        c.candles_df("K", unit, interval)


def test_token_expiry_is_a_distinct_actionable_error():
    c, _ = client(CandleSession(fail=401))
    with pytest.raises(TokenExpired, match="expired"):
        c.candles_df("K", "days", 1)
    c2, _ = client(CandleSession(fail=403))
    with pytest.raises(UpstoxError, match="403"):
        c2.candles_df("K", "days", 1)


def test_rate_limit_surfaces_as_error_not_hang():
    s = CandleSession()
    c = UpstoxClient("tok", RateLimiter(1, 1, 1), s, cache_dir=tempfile.mkdtemp())
    c.candles_df("K", "days", 1, date.today() - timedelta(days=5), date.today())
    with pytest.raises(RateLimited):
        c.limiter.acquire(max_wait=0.05)


def test_empty_response_is_an_error():
    s = CandleSession()
    s.get = lambda *a, **k: Resp(200, {"status": "success", "data": {"candles": []}})
    c, _ = client(s)
    with pytest.raises(UpstoxError, match="no candles"):
        c.candles_df("K", "days", 1)


# ---------------------------------------------------------------- MarketData
def test_marketdata_daily_prefers_upstox_and_memoises():
    c, s = client()
    md = MarketData(c)
    d1 = md.daily("TEST", 2)
    n = len([p for p in s.paths if "historical-candle" in p])
    assert len(d1) > 300 and md.daily("TEST", 2) is d1
    assert len([p for p in s.paths if "historical-candle" in p]) == n


def test_marketdata_falls_back_to_yahoo_and_marks_open_approximate(monkeypatch):
    rows = [{"d": date(2026, 1, 1) + timedelta(days=i), "h": 101 + i, "l": 99 + i, "c": 100 + i, "v": 1000.0} for i in range(30)]
    monkeypatch.setattr(core, "fetch_yahoo", lambda t, rng="2y": (rows, {}))
    md = MarketData(None)
    df = md.daily("TEST", 2)
    assert df.attrs["open_is_approximate"] and df["open"].iloc[5] == df["close"].iloc[4] and len(df) == 30
    c, _ = client(CandleSession(fail=500))
    monkeypatch.setattr(core, "fetch_yahoo", lambda t, rng="2y": (rows, {}))
    assert len(MarketData(c).daily("TEST", 2)) == 30                      # Upstox error -> Yahoo


def test_marketdata_errors_are_user_presentable(monkeypatch):
    c, _ = client(CandleSession(fail=401))
    with pytest.raises(DataUnavailable, match="temporarily unavailable"):
        MarketData(c).daily("TEST", 2)
    with pytest.raises(DataUnavailable, match="Minute-level"):
        MarketData(None).intraday("TEST", 1, 3)

    def boom(t, rng="2y"):
        raise SystemExit("Could not fetch TEST.NS from Yahoo")
    monkeypatch.setattr(core, "fetch_yahoo", boom)
    with pytest.raises(DataUnavailable, match="Could not fetch"):
        MarketData(None).daily("TEST", 2)
    c2, _ = client()
    with pytest.raises(DataUnavailable, match="Minute-level"):
        MarketData(c2).intraday("UNKNOWNSYM", 1, 3)                        # symbol not in the instrument file


def test_index_daily_never_raises():
    c, _ = client(CandleSession(fail=500))
    assert MarketData(c).index_daily("^NSEI") is None
    assert MarketData(None).index_daily("^NSEI") is None
    c2, _ = client()
    assert len(MarketData(c2).index_daily("^NSEI", 1)) > 100


def test_sector_mapping_covers_all_index_keys():
    assert set(name for name, _ in marketdata.SECTOR_RULES) == set(marketdata.SECTOR_INDEX)


def test_instrument_file_outage_degrades_to_yahoo_not_a_crash(monkeypatch):
    class NoAssets(CandleSession):
        def get(self, url, **k):
            return Resp(500, {}) if "assets.upstox.com" in url else super().get(url, **k)
    rows = [{"d": date(2026, 1, 1) + timedelta(days=i), "h": 101.0, "l": 99.0, "c": 100.0, "v": 1000.0} for i in range(30)]
    monkeypatch.setattr(core, "fetch_yahoo", lambda t, rng="2y": (rows, {}))
    c, _ = client(NoAssets())
    md = MarketData(c)
    assert len(md.daily("TEST", 2)) == 30 and "instrument file" in md.last_error
    with pytest.raises(DataUnavailable, match="Minute-level"):
        MarketData(c).intraday("TEST", 1, 3)
