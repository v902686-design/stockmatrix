"""Candle access for the strategy engine.

Daily/weekly/monthly: Upstox first (when a token is configured), Yahoo as a daily-only fallback, resampled locally.
Minute data (scalping / intraday): Upstox only.  There is no free fallback for it, and the error says so.
Everything returns DataFrames [open, high, low, close, volume] indexed by IST wall-clock time, oldest first.
"""
from datetime import date, timedelta

import pandas as pd

from . import core, indicators, provider
from .upstox_client import INDEX_KEYS, RateLimited, TokenExpired, UpstoxError

# Sector index instrument keys on Upstox (names follow NSE's index names; unverified against the live instrument file,
# so any miss degrades to "sector data unavailable" instead of failing the analysis).
SECTOR_INDEX = {
    "Banks": "NSE_INDEX|Nifty Bank", "IT": "NSE_INDEX|Nifty IT", "Pharma": "NSE_INDEX|Nifty Pharma", "Auto": "NSE_INDEX|Nifty Auto",
    "FMCG": "NSE_INDEX|Nifty FMCG", "Metals": "NSE_INDEX|Nifty Metal", "Energy": "NSE_INDEX|Nifty Energy", "Realty": "NSE_INDEX|Nifty Realty",
    "Infrastructure": "NSE_INDEX|Nifty Infra", "Financial Services": "NSE_INDEX|Nifty Fin Service",
    "Defence": "NSE_INDEX|Nifty Ind Defence", "Media": "NSE_INDEX|Nifty Media", "Consumer Durables": "NSE_INDEX|Nifty Consumer Durables",
    "Oil & Gas": "NSE_INDEX|Nifty Oil and Gas", "Healthcare": "NSE_INDEX|Nifty Healthcare"}
SECTOR_RULES = [("Defence", ("defence", "aerospace", "shipbuilding")), ("Banks", ("bank",)),
                ("IT", ("software", "it services", "it -", "computers")), ("Pharma", ("pharma", "drug")),
                ("Healthcare", ("hospital", "healthcare", "diagnostic")),
                ("Consumer Durables", ("consumer durable", "electronics", "appliance", "jewel")),
                ("Media", ("media", "entertainment", "broadcast")), ("Oil & Gas", ("oil", "gas", "refiner", "petro")),
                ("Auto", ("auto", "tyre", "two wheeler", "tractor")), ("FMCG", ("fmcg", "food", "beverage", "tobacco", "household")),
                ("Metals", ("steel", "metal", "aluminium", "copper", "mining")), ("Energy", ("power", "coal")),
                ("Realty", ("realty", "real estate", "construction - real")), ("Infrastructure", ("infra", "construction", "cement", "engineering", "port")),
                ("Financial Services", ("finance", "nbfc", "insurance", "capital market", "exchange", "broking"))]


class DataUnavailable(Exception):
    """User-presentable reason the data a strategy needs cannot be had."""


def sector_for(industry_text):
    t = (industry_text or "").lower()
    for name, needles in SECTOR_RULES:
        if any(n in t for n in needles):
            return name
    return None


class MarketData:
    def __init__(self, client=None):
        self.client = client if client is not None else provider.client()
        self._memo = {}
        self.last_error = None

    def _lookup(self, symbol, exch="NSE"):
        """(instrument key, name) or None.  A failed instrument-file download counts as 'unknown symbol', so Yahoo can still serve."""
        if self.client is None:
            return None
        try:
            return self.client.lookup(symbol, exch)
        except (UpstoxError, RateLimited) as e:
            self.last_error = str(e)
            return None

    def _key(self, symbol, exch="NSE"):
        found = self._lookup(symbol, exch)
        return found[0] if found else None

    def name(self, symbol):
        found = self._lookup(symbol, "NSE")
        return found[1] if found else None

    # ---------------------------------------------------------------- daily and above
    def daily(self, symbol, years=5, exch="NSE"):
        k = ("d", symbol, exch, years)
        if k in self._memo:
            return self._memo[k]
        df, err = None, None
        key = self._key(symbol, exch)
        if key:
            try:
                df = self.client.candles_df(key, "days", 1, date.today() - timedelta(days=int(years * 366)), date.today())
            except TokenExpired:
                raise DataUnavailable("Market data is temporarily unavailable. Please try again shortly.")
            except (UpstoxError, RateLimited) as e:
                err = str(e)
        if df is not None:
            df.attrs["source"] = "upstox"
        else:
            if self.client is None:
                why = "no Upstox token configured"
            elif key is None:
                why = self.last_error or f"{symbol} was not found in the Upstox instrument list"
            else:
                why = err or "Upstox returned no data"
            try:
                rows, _ = core.fetch_yahoo(symbol + (".NS" if exch == "NSE" else ".BO"), "10y" if years > 2 else "2y")
            except SystemExit as e:
                raise DataUnavailable(str(e.code))
            df = pd.DataFrame([{"high": r["h"], "low": r["l"], "close": r["c"], "volume": r["v"]} for r in rows],
                              index=pd.DatetimeIndex([pd.Timestamp(r["d"]) for r in rows]))
            df.insert(0, "open", df["close"].shift(1).fillna(df["close"]))          # Yahoo fallback rows carry no open
            df.attrs.update(open_is_approximate=True, source="yahoo", fallback_reason=why)
        self._memo[k] = df
        return df

    def weekly(self, symbol, years=5, exch="NSE"):
        return indicators.resample(self.daily(symbol, years, exch), "W-FRI")

    def monthly(self, symbol, years=8, exch="NSE"):
        return indicators.resample(self.daily(symbol, years, exch), "ME")

    def index_daily(self, key_or_ticker, years=2):
        """Index candles by Yahoo-style ticker (^NSEI ...) or Upstox key; None if unavailable (never raises)."""
        key = INDEX_KEYS.get(key_or_ticker, key_or_ticker)
        if self.client is None or "|" not in key:
            return None
        try:
            return self.client.candles_df(key, "days", 1, date.today() - timedelta(days=int(years * 366)), date.today())
        except (UpstoxError, RateLimited):
            return None

    # ---------------------------------------------------------------- minutes
    def intraday(self, symbol, minutes=1, days=3, exch="NSE"):
        """Minute candles for the last `days` calendar days incl. today's live session (Upstox only)."""
        key = self._key(symbol, exch)
        if self.client is None or not key:
            raise DataUnavailable("Minute-level data is not available right now. Try again shortly, or choose a longer horizon.")
        try:
            df = self.client.candles_df(key, "minutes", minutes, date.today() - timedelta(days=days), date.today())
            df.attrs["source"] = "upstox"
            return df
        except TokenExpired:
            raise DataUnavailable("Market data is temporarily unavailable. Please try again shortly.")
        except (UpstoxError, RateLimited):
            raise DataUnavailable("Minute-level data is not available right now. Try again shortly, or choose a longer horizon.")
