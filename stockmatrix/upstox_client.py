"""Read-only Upstox market-data client (Analytics Token).  Only free, read-only GET endpoints are used.

Endpoints (docs: upstox.com/developer/api-documentation):
  GET /v3/historical-candle/{instrument_key}/days/1/{to_date}/{from_date}   daily candles, newest first
  GET /v3/market-quote/ltp?instrument_key=a,b,c                              batch last price
  https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz    instrument master file

NOT yet verified against the live API (the build sandbox cannot reach Upstox).  Every parser is defensive and
raises UpstoxError on anything unexpected, so provider.py falls back to Yahoo instead of showing wrong data.
"""
import gzip
import io
import json
import os
import re
import threading
import time
from collections import deque
from datetime import date, datetime, timedelta
from urllib.parse import quote

import pandas as pd
import requests

API = "https://api.upstox.com"
INSTRUMENTS_URL = "https://assets.upstox.com/market-quote/instruments/exchange/{}.json.gz"
INDEX_KEYS = {                      # Yahoo-style ticker used by core.py  ->  Upstox instrument key
    "^NSEI": "NSE_INDEX|Nifty 50",
    "NIFTY_MIDCAP_100.NS": "NSE_INDEX|NIFTY MIDCAP 100",
    "^CNXMIDCAP": "NSE_INDEX|NIFTY MIDCAP 100",
    "^CNXSC": "NSE_INDEX|NIFTY SMLCAP 100",
    "NIFTY_SMLCAP_100.NS": "NSE_INDEX|NIFTY SMLCAP 100",
    "^CNXSMALLCAP": "NSE_INDEX|NIFTY SMLCAP 100",
}


_tl = threading.local()


def index_norm(label):
    """'NIFTY SMLCAP 100' / 'Nifty Smallcap 100' / 'NIFTY_SMALLCAP_100' -> 'NIFTYSMLCAP100' (one spelling for matching index names)."""
    t = re.sub(r"[^A-Z0-9]", "", str(label).upper())
    for long, short in (("SMALLCAP", "SMLCAP"), ("SERVICES", "SERVICE"), ("FINANCIAL", "FIN"), ("INDIA", "IND"),       # NSE's short names
                        ("CONSUMERDURABLES", "CONSRDURBL"), ("OILANDGAS", "OILGAS"), ("OIL&GAS", "OILGAS")):
        t = t.replace(long, short)
    return t


def take_calls():
    """HTTP calls this thread made to Upstox since the last take_calls(); used to attribute API usage to one request."""
    n, _tl.n = getattr(_tl, "n", 0), 0
    return n


class UpstoxError(Exception):
    pass


class RateLimited(UpstoxError):
    pass


class TokenExpired(UpstoxError):
    """HTTP 401: the token is invalid or has expired.  Analytics tokens last up to a year; ordinary access tokens expire daily (~03:30 IST)."""


class RateLimiter:
    """Client-side guard so we never trip Upstox's per-user limits (published: 25/s, 250/min, 1000 per 30 min;
    other sources list 50/500/2000, so we stay under the lower set).  Thread-safe."""

    def __init__(self, per_sec=20, per_min=200, per_30min=900):
        self.limits = ((1, per_sec), (60, per_min), (1800, per_30min))
        self.hist = deque()
        self.lock = threading.Lock()

    def acquire(self, max_wait=5.0):
        deadline = time.time() + max_wait
        while True:
            with self.lock:
                now = time.time()
                while self.hist and now - self.hist[0] > 1800:
                    self.hist.popleft()
                wait = 0.0
                for window, cap in self.limits:
                    recent = [t for t in self.hist if now - t <= window]
                    if len(recent) >= cap:
                        wait = max(wait, window - (now - recent[0]) + 0.01)
                if wait == 0.0:
                    self.hist.append(now)
                    return
            if time.time() + wait > deadline:
                raise RateLimited("client-side Upstox rate limit reached; serving from cache / fallback")
            time.sleep(min(wait, 0.25))


def clean_token(tok):
    """Trim whitespace and any straight or curly quotes (and a leading 'Bearer ') that came along when the token was pasted."""
    if not tok:
        return tok
    q = "\"'\u201c\u201d\u2018\u2019`"
    t = tok.strip().strip(q).strip()
    if t.lower().startswith("bearer "):
        t = t[7:].strip().strip(q).strip()
    return t


class UpstoxClient:
    def __init__(self, token=None, limiter=None, session=None, cache_dir=None):
        self.token = clean_token(token or os.environ.get("UPSTOX_ANALYTICS_TOKEN") or os.environ.get("UPSTOX_ACCESS_TOKEN"))
        if not self.token:
            raise UpstoxError("UPSTOX_ANALYTICS_TOKEN is not set")
        if not self.token.isascii() or " " in self.token:
            raise UpstoxError("UPSTOX_ANALYTICS_TOKEN has stray characters (usually curly quotes pasted from a document). "
                              'Re-enter it with plain quotes: export UPSTOX_ANALYTICS_TOKEN="your-token"')
        self.limiter = limiter or RateLimiter()
        self.http = session or requests.Session()
        self.cache_dir = cache_dir or os.path.expanduser("~/.cache/stockmatrix")
        self._inst = None
        self._inst_lock = threading.Lock()

    # ---- HTTP
    def _get(self, path, params=None, retries=2):
        err = None
        for attempt in range(retries + 1):
            self.limiter.acquire()
            _tl.n = getattr(_tl, "n", 0) + 1
            try:
                r = self.http.get(API + path, params=params, timeout=20,
                                  headers={"Accept": "application/json", "Authorization": f"Bearer {self.token}"})
            except requests.RequestException as e:
                err = f"network error {type(e).__name__}"
                time.sleep(1 + attempt)
                continue
            if r.status_code == 429:
                err = "HTTP 429"
                time.sleep(2 * (attempt + 1))
                continue
            if r.status_code == 401:
                raise TokenExpired("Upstox rejected the token (HTTP 401): it is invalid or expired. Generate a new Analytics Token "
                                   "(Developer Apps -> Analytics) and restart the app.")
            if r.status_code == 403:
                raise UpstoxError("Upstox rejected the token (HTTP 403); check the token type and the app's permissions")
            if r.status_code != 200:
                raise UpstoxError(f"Upstox HTTP {r.status_code}: {r.text[:120]}")
            try:
                body = r.json()
            except ValueError:
                raise UpstoxError("Upstox returned non-JSON")
            if body.get("status") not in (None, "success"):
                raise UpstoxError(f"Upstox error: {str(body)[:150]}")
            return body
        raise RateLimited(f"Upstox unavailable after retries ({err})")

    # ---- instruments (symbol -> key), refreshed daily, stored compactly
    def _inst_path(self):
        return os.path.join(self.cache_dir, "upstox_instruments.json")

    def _load_instruments(self):
        with self._inst_lock:
            if self._inst is not None:
                return self._inst
            path = self._inst_path()
            try:
                if time.time() - os.path.getmtime(path) < 20 * 3600:
                    with open(path) as f:
                        cached = json.load(f)
                    if "IDX" in cached:                   # files saved before index keys were kept are downloaded again once
                        self._inst = cached
                        return self._inst
            except (OSError, ValueError):
                pass
            inst = {"NSE": {}, "BSE": {}, "IDX": {}}
            for exch in ("NSE", "BSE"):
                try:
                    r = self.http.get(INSTRUMENTS_URL.format(exch), timeout=120)
                    r.raise_for_status()
                    rows = json.load(io.TextIOWrapper(gzip.GzipFile(fileobj=io.BytesIO(r.content)), encoding="utf-8"))
                except (requests.RequestException, OSError, ValueError) as e:
                    if exch == "NSE":
                        raise UpstoxError(f"could not download the Upstox instrument file: {e}")
                    continue
                for x in rows:
                    seg, typ = x.get("segment"), x.get("instrument_type")
                    if seg == f"{exch}_EQ" and typ == "EQ" and x.get("trading_symbol"):
                        inst[exch][x["trading_symbol"].upper()] = [x["instrument_key"], x.get("name") or "", x.get("isin") or ""]
                    elif seg == f"{exch}_INDEX" and x.get("instrument_key"):    # index keys, so a guessed spelling resolves to the real one
                        for label in (x.get("trading_symbol"), x.get("name"), x["instrument_key"].split("|", 1)[-1]):
                            if label:
                                inst["IDX"].setdefault(f"{exch}:{index_norm(label)}", x["instrument_key"])
            if not inst["NSE"]:
                raise UpstoxError("instrument file contained no NSE equities (format changed?)")
            try:
                os.makedirs(self.cache_dir, exist_ok=True)
                with open(path, "w") as f:
                    json.dump(inst, f)
            except OSError:
                pass
            self._inst = inst
            return inst

    def resolve(self, instrument_key):
        """An index key as Upstox spells it in its instrument file ('NSE_INDEX|NIFTY MIDCAP 100' -> 'NSE_INDEX|Nifty Midcap 100').
        Keys are case-sensitive and the published spellings vary, so index keys are looked up by a normalised name; any other key, or one
        not found (or an unavailable instrument file), is returned unchanged."""
        if not instrument_key or "_INDEX|" not in instrument_key:
            return instrument_key
        seg, label = instrument_key.split("|", 1)
        try:
            idx = self._load_instruments().get("IDX") or {}
        except UpstoxError:
            return instrument_key
        return idx.get(f"{seg.split('_')[0]}:{index_norm(label)}", instrument_key)

    def lookup(self, symbol, exchange="NSE"):
        """-> (instrument_key, company name) or None."""
        row = self._load_instruments().get(exchange, {}).get(symbol.upper())
        return (row[0], row[1]) if row else None

    def search(self, text, limit=10):
        """Symbol/name prefix search for the UI's search box -> [(symbol, name)]."""
        clean = lambda x: re.sub(r"[^A-Z0-9& ]", " ", x.upper())
        toks = clean(text).split()
        if not toks:
            return []
        joined = "".join(toks)
        out = []
        for s, v in self._load_instruments()["NSE"].items():
            name = clean(v[1])
            words = name.split()
            if s == joined:
                r = 0
            elif s.startswith(joined):
                r = 1
            elif all(any(w.startswith(t) for w in words) for t in toks):
                r = 2 if name.startswith(toks[0]) else 3
            elif joined in s:
                r = 4
            elif joined in name.replace(" ", ""):
                r = 5
            else:
                continue
            out.append((r, s, v[1]))
        out.sort()
        return [(s, n) for _, s, n in out[:limit]]

    def listing(self):
        """Every NSE equity as [(symbol, company name)], sorted by symbol (for the search box)."""
        return sorted((s, v[1]) for s, v in self._load_instruments()["NSE"].items())


    def isin_for(self, symbol, exchange="NSE"):
        """ISIN for a symbol (from the instrument file; falls back to the key's suffix) or None."""
        row = self._load_instruments().get(exchange, {}).get(symbol.upper())
        if not row:
            return None
        if len(row) > 2 and row[2]:
            return row[2]
        key = row[0]
        return key.split("|")[1] if "|" in key else None

    def fundamentals(self, isin, endpoint, **params):
        """GET /v2/fundamentals/{isin}/{endpoint} -> parsed JSON body.  Booleans become 'true'/'false'."""
        q = {k: ("true" if v is True else "false" if v is False else v) for k, v in params.items() if v is not None}
        return self._get(f"/v2/fundamentals/{isin}/{endpoint}", q or None)

    # ---- data
    def daily_candles(self, instrument_key, days=760):
        instrument_key = self.resolve(instrument_key)
        """Daily OHLCV, oldest -> newest, as [{'d': date, 'h','l','c','v'}] (same shape core.py uses)."""
        to_d = date.today()
        frm = to_d - timedelta(days=days)
        path = f"/v3/historical-candle/{quote(instrument_key, safe='')}/days/1/{to_d.isoformat()}/{frm.isoformat()}"
        body = self._get(path)
        try:
            raw = body["data"]["candles"]
            rows = {}
            for c in raw:
                d = datetime.fromisoformat(str(c[0])[:10]).date()
                close = float(c[4])
                if close <= 0:
                    continue
                rows[d] = {"d": d, "h": float(c[2]) or close, "l": float(c[3]) or close, "c": close, "v": float(c[5] or 0)}
        except (KeyError, IndexError, TypeError, ValueError) as e:
            raise UpstoxError(f"unexpected candle format ({type(e).__name__})")
        out = [rows[d] for d in sorted(rows)]
        if len(out) < 20:
            raise UpstoxError("too few candles returned")
        return out

    # unit -> (allowed intervals, max days per request).  Chunk sizes are deliberately conservative (docs allow more).
    UNITS = {"minutes": (range(1, 301), 28), "hours": (range(1, 6), 80), "days": ((1,), 3000), "weeks": ((1,), 3000), "months": ((1,), 3000)}

    def candles_df(self, instrument_key, unit="days", interval=1, start=None, end=None, include_today=True):
        """Any timeframe -> DataFrame[open, high, low, close, volume], IST wall-clock index, oldest first.
        Long ranges are split into chunks; minute/hour data also gets today's session from the intraday endpoint."""
        instrument_key = self.resolve(instrument_key)
        if unit not in self.UNITS or interval not in self.UNITS[unit][0]:
            raise UpstoxError(f"unsupported timeframe {interval} {unit}")
        end = end or date.today()
        start = start or end - timedelta(days=30)
        span = self.UNITS[unit][1]
        frames, hi = [], end
        while hi >= start:
            lo = max(start, hi - timedelta(days=span - 1))
            path = f"/v3/historical-candle/{quote(instrument_key, safe='')}/{unit}/{interval}/{hi.isoformat()}/{lo.isoformat()}"
            frames.append(self._parse_candles(self._get(path)))
            hi = lo - timedelta(days=1)
        if include_today and unit in ("minutes", "hours") and end >= date.today():
            try:
                path = f"/v3/historical-candle/intraday/{quote(instrument_key, safe='')}/{unit}/{interval}"
                frames.append(self._parse_candles(self._get(path)))
            except UpstoxError as e:
                if isinstance(e, (TokenExpired, RateLimited)):
                    raise
        df = pd.concat([f for f in frames if not f.empty]) if any(not f.empty for f in frames) else pd.DataFrame()
        if df.empty:
            raise UpstoxError("no candles returned")
        return df[~df.index.duplicated(keep="last")].sort_index()

    @staticmethod
    def _parse_candles(body):
        try:
            raw = body["data"]["candles"]
            idx, vals = [], []
            for c in raw:
                ts = pd.Timestamp(str(c[0])).tz_localize(None) if pd.Timestamp(str(c[0])).tzinfo else pd.Timestamp(str(c[0]))
                o, h, l_, cl, v = float(c[1]), float(c[2]), float(c[3]), float(c[4]), float(c[5] or 0)
                if cl <= 0:
                    continue
                idx.append(ts)
                vals.append((o or cl, h or cl, l_ or cl, cl, v))
        except (KeyError, IndexError, TypeError, ValueError) as e:
            raise UpstoxError(f"unexpected candle format ({type(e).__name__})")
        return pd.DataFrame(vals, index=pd.DatetimeIndex(idx), columns=["open", "high", "low", "close", "volume"])

    def quotes(self, instrument_keys):
        """Batch quotes -> {instrument_key: {'price', 'pct' (change vs previous close, %), 'volume'}} (100 keys per call)."""
        out = {}
        asked = {self.resolve(k): k for k in instrument_keys}                 # index keys go out as Upstox spells them and come back as asked
        keys = list(asked)
        for i in range(0, len(keys), 100):
            body = self._get("/v2/market-quote/quotes", {"instrument_key": ",".join(keys[i:i + 100])})
            for _, v in ((body.get("data") or {}) if isinstance(body, dict) else {}).items():
                try:
                    key = v.get("instrument_token") or v.get("instrument_key")
                    last = v.get("last_price")
                    if not key or last is None:
                        continue
                    last = float(last)
                    if v.get("net_change") is not None:
                        prev = last - float(v["net_change"])
                    else:
                        c = (v.get("ohlc") or {}).get("close")
                        prev = float(c) if c else None
                    out[asked.get(key, key)] = {"price": last, "pct": (last / prev - 1) * 100 if prev else None,
                                                "volume": float(v["volume"]) if v.get("volume") else None}
                except (AttributeError, TypeError, ValueError):
                    continue
        return out

    def ltp(self, instrument_keys):
        """Batch last price -> {instrument_key: {'price': float, 'volume': float|None}}.  One call for up to 500 keys."""
        out = {}
        asked = {self.resolve(k): k for k in instrument_keys}
        keys = list(asked)
        for i in range(0, len(keys), 100):
            chunk = keys[i:i + 100]
            body = self._get("/v3/market-quote/ltp", {"instrument_key": ",".join(chunk)})
            try:
                for _, v in (body.get("data") or {}).items():
                    key = v.get("instrument_token") or v.get("instrument_key")
                    if key and v.get("last_price") is not None:
                        out[asked.get(key, key)] = {"price": float(v["last_price"]), "volume": float(v["volume"]) if v.get("volume") else None}
            except (AttributeError, TypeError, ValueError) as e:
                raise UpstoxError(f"unexpected quote format ({type(e).__name__})")
        return out
