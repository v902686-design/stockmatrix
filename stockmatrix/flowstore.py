"""Storage for recorded order flow: one row per classified print.  A separate SQLite file (STOCKMATRIX_FLOW_DB), because a busy session
writes tens of thousands of rows a day and the main cache should not carry that.  Prints older than KEEP_DAYS are deleted at start-up.

Which stocks to record lives in the main cache:
  flow:symbols            the admin's standing list (recorded every session)
  flow:requests:<date>    stocks a user asked to record today (Order flow tab > Record this stock)
plus STOCKMATRIX_FLOW_SYMBOLS from the environment.  At most STOCKMATRIX_FLOW_MAX symbols (default 50) are recorded.
"""
import os
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone

import pandas as pd

IST = timezone(timedelta(hours=5, minutes=30))
KEEP_DAYS = 30


def path():
    return os.environ.get("STOCKMATRIX_FLOW_DB") or os.path.join(os.environ.get("STOCKMATRIX_DATA", "data"), "flow.db")


class FlowStore:
    def __init__(self, file=None):
        self.file = file or path()
        if self.file != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(self.file)), exist_ok=True)
        self.db = sqlite3.connect(self.file, check_same_thread=False, isolation_level=None)
        self.db.execute("PRAGMA journal_mode=WAL") if self.file != ":memory:" else None
        self.db.execute("CREATE TABLE IF NOT EXISTS prints (symbol TEXT, ts INTEGER, price REAL, qty REAL, side INTEGER)")
        self.db.execute("CREATE INDEX IF NOT EXISTS prints_sym_ts ON prints(symbol, ts)")
        self.db.execute("CREATE TABLE IF NOT EXISTS sessions (symbol TEXT, day TEXT, started INTEGER, last INTEGER, n INTEGER, PRIMARY KEY(symbol, day))")
        self.lock = threading.Lock()

    def add(self, rows):
        """rows = [(symbol, ts_ms, price, qty, side)]"""
        if not rows:
            return
        with self.lock:
            self.db.executemany("INSERT INTO prints VALUES (?,?,?,?,?)", rows)
            day = datetime.now(IST).date().isoformat()
            now = int(time.time() * 1000)
            for sym in {r[0] for r in rows}:
                n = sum(1 for r in rows if r[0] == sym)
                self.db.execute("INSERT INTO sessions VALUES (?,?,?,?,?) ON CONFLICT(symbol, day) DO UPDATE SET last=excluded.last, n=n+excluded.n",
                                (sym, day, now, now, n))

    def prints(self, symbol, day=None):
        """DataFrame[ts, price, qty, side] for one IST trading day (default today)."""
        day = day or datetime.now(IST).date()
        start = int(datetime(day.year, day.month, day.day, tzinfo=IST).timestamp() * 1000)
        cur = self.db.execute("SELECT ts, price, qty, side FROM prints WHERE symbol=? AND ts>=? AND ts<? ORDER BY ts",
                              (symbol.upper(), start, start + 86400000))
        df = pd.DataFrame(cur.fetchall(), columns=["ts", "price", "qty", "side"])
        if len(df):
            df["ts"] = pd.to_datetime(df["ts"], unit="ms", utc=True).dt.tz_convert(IST).dt.tz_localize(None)
        return df

    def session(self, symbol, day=None):
        day = (day or datetime.now(IST).date()).isoformat()
        r = self.db.execute("SELECT started, last, n FROM sessions WHERE symbol=? AND day=?", (symbol.upper(), day)).fetchone()
        return None if not r else {"started": r[0] / 1000, "last": r[1] / 1000, "prints": r[2]}

    def prune(self, keep_days=KEEP_DAYS):
        cut = int((time.time() - keep_days * 86400) * 1000)
        with self.lock:
            self.db.execute("DELETE FROM prints WHERE ts < ?", (cut,))


_store = None


def store():
    global _store
    if _store is None:
        _store = FlowStore()
    return _store


def wanted(cache, today=None):
    """The symbols to record this session, in priority order: environment, admin list, today's requests."""
    today = (today or datetime.now(IST).date()).isoformat()
    env = [s.strip().upper() for s in (os.environ.get("STOCKMATRIX_FLOW_SYMBOLS") or "").split(",") if s.strip()]
    admin = list((cache.get("flow:symbols") or []) if cache else [])
    req = list((cache.get(f"flow:requests:{today}") or []) if cache else [])
    out = list(dict.fromkeys(env + admin + req))
    return out[: int(os.environ.get("STOCKMATRIX_FLOW_MAX", 50))]


def request(cache, symbol, today=None):
    """A user asked to record this stock today.  -> (accepted, list size)."""
    today = (today or datetime.now(IST).date()).isoformat()
    key = f"flow:requests:{today}"
    cur = list(cache.get(key) or [])
    sym = symbol.upper()
    if sym not in cur and len(wanted(cache)) < int(os.environ.get("STOCKMATRIX_FLOW_MAX", 50)):
        cur.append(sym)
        cache.set(key, cur, 36 * 3600)
    return sym in cur or sym in wanted(cache), len(wanted(cache))
