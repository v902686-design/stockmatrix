"""Price-data provider: Upstox first, Yahoo as fallback.

install() plugs a hook into core.fetch_yahoo.  The analysis code keeps calling fetch_yahoo(ticker) and never
knows which source answered.  Any Upstox problem (no token, rate limit, bad format, unknown symbol) returns None
from the hook, so core falls through to Yahoo.  `provider.stats` counts which source served each request.
"""
import os
import time
import threading
from datetime import date, datetime, time as dtime, timedelta

from . import core, fundamentals, sourcehealth
from .market import IST, is_market_open, now_ist
from .upstox_client import INDEX_KEYS, RateLimited, UpstoxClient, UpstoxError

stats = {"upstox": 0, "fallback": 0, "last_error": None}
_lock = threading.Lock()
_client = None
_tl = threading.local()


def _set_reason(ticker, reason):
    d = getattr(_tl, "reasons", None)
    if d is None:
        d = _tl.reasons = {}
    if reason:
        d[ticker] = str(reason)[:200]
    else:
        d.pop(ticker, None)


def reason_for(ticker):
    """Why the last fetch of `ticker` on this thread fell back to Yahoo (None if Upstox served it or it was never tried)."""
    return getattr(_tl, "reasons", {}).get(ticker)


def _bump(k, err=None):
    with _lock:
        stats[k] += 1
        if err:
            stats["last_error"] = str(err)[:200]


def _split(ticker):
    if ticker.endswith(".NS"):
        return ticker[:-3], "NSE"
    if ticker.endswith(".BO"):
        return ticker[:-3], "BSE"
    return ticker, None


def build_rows_and_meta(client, ticker):
    """-> (rows, meta) in the exact shape core.fetch_yahoo returns, or None if this ticker is not ours to serve."""
    if ticker in INDEX_KEYS:
        key, name = client.resolve(INDEX_KEYS[ticker]), ticker
    else:
        sym, exch = _split(ticker)
        if exch != "NSE":                 # BSE codes differ between Yahoo and Upstox: let Yahoo handle .BO
            return None
        found = client.lookup(sym, exch)
        if not found:
            return None
        key, name = found
    rows = client.daily_candles(key)
    last = rows[-1]
    price, when, vol = last["c"], last["d"], 0.0
    if is_market_open():                  # overlay the live price; core.py adds/updates today's bar from it
        q = client.ltp([key]).get(key)
        if q:
            price, when, vol = q["price"], now_ist().date(), (q["volume"] or 0.0)
    hi52 = max(r["h"] for r in rows[-252:])
    meta = {"regularMarketPrice": price,
            "regularMarketTime": int(datetime.combine(when, dtime(12, 0), tzinfo=IST).timestamp()),
            "regularMarketVolume": vol,
            "fiftyTwoWeekHigh": max(hi52, price),
            "longName": name, "shortName": name, "source": "upstox"}
    return rows, meta


def install(token=None, client=None):
    """Enable Upstox as the primary source.  Returns True if enabled, False if no token (Yahoo only)."""
    global _client
    try:
        _client = client or UpstoxClient(token)
    except UpstoxError as e:
        stats["last_error"] = str(e)
        core.PRICE_HOOK = None
        core.LONG_HOOK = None
        core.FUNDAMENTALS_HOOK = None
        core.SECTOR_HOOK = None
        return False

    def hook(ticker, rng):
        if rng != "2y":
            return None
        try:
            out = build_rows_and_meta(_client, ticker)
        except (UpstoxError, RateLimited) as e:
            _bump("fallback", e)
            _set_reason(ticker, e)
            sourcehealth.fail("upstox", "blocked" if isinstance(e, RateLimited) or "401" in str(e) or "403" in str(e) else "network", str(e)[:200], ticker)
            return None
        except OSError as e:              # local problem (TLS certificate bundle, sockets): not a change on Upstox's side
            _bump("fallback", f"{type(e).__name__}: {e}")
            _set_reason(ticker, f"{type(e).__name__}: {e}")
            sourcehealth.fail("upstox", "network", f"{type(e).__name__}: {e}"[:200], ticker)
            return None
        except Exception as e:            # never let a provider bug break the analysis
            _bump("fallback", f"{type(e).__name__}: {e}")
            _set_reason(ticker, f"{type(e).__name__}: {e}")
            sourcehealth.fail("upstox", "layout", f"reply could not be read: {type(e).__name__}: {e}"[:200], ticker)
            return None
        if out:
            sourcehealth.ok("upstox")
        _bump("upstox" if out else "fallback")
        _set_reason(ticker, None if out else ("not in the Upstox NSE equity list" if ticker.endswith(".NS") else "only NSE symbols are served by Upstox here"))
        return out

    def long_hook(ticker, years):
        """Weekly bars for up to `years` years (Upstox), oldest first; None when this ticker is not ours or the request fails."""
        try:
            if ticker in INDEX_KEYS:
                key = INDEX_KEYS[ticker]
            else:
                sym, exch = _split(ticker)
                found = _client.lookup(sym, exch) if exch == "NSE" else None
                key = found[0] if found else None
            if not key:
                return None
            df = _client.candles_df(key, "weeks", 1, date.today() - timedelta(days=int(years * 366)), date.today())
            return [{"d": i.date(), "h": float(r.high), "l": float(r.low), "c": float(r.close), "v": float(r.volume or 0)} for i, r in df.iterrows() if r.close > 0]
        except (UpstoxError, RateLimited):
            return None
        except Exception as e:
            _bump("fallback", f"long history: {type(e).__name__}: {e}")
            return None

    _sector_memo = {}

    def sector_hook(industry):
        """(index name, daily rows) for the stock's sector index, or None.  Memoised for 30 minutes: every stock in a sector shares it."""
        from .marketdata import SECTOR_INDEX, sector_for
        name = sector_for(industry)
        key = SECTOR_INDEX.get(name) if name else None
        if not key:
            return None
        hit = _sector_memo.get(key)
        if hit and time.time() - hit[0] < 1800:
            return hit[1]
        try:
            df = _client.candles_df(key, "days", 1, date.today() - timedelta(days=400), date.today())
            rows = [{"d": i.date(), "h": float(r.high), "l": float(r.low), "c": float(r.close), "v": float(r.volume or 0)}
                    for i, r in df.iterrows() if r.close > 0]
        except (UpstoxError, RateLimited):
            rows = None
        out = (key.split("|", 1)[1], rows) if rows else None
        _sector_memo[key] = (time.time(), out)
        return out

    core.PRICE_HOOK = hook
    core.LONG_HOOK = long_hook
    core.SECTOR_HOOK = sector_hook
    if os.environ.get("STOCKMATRIX_FUNDAMENTALS_SOURCE", "upstox") == "upstox":
        core.FUNDAMENTALS_HOOK = lambda symbol, basis: fundamentals.load(_client, symbol, basis)
    else:
        core.FUNDAMENTALS_HOOK = None
    return True


def client():
    return _client
