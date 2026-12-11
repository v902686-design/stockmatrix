"""Small persistent cache: SQLite key/value with expiry, stale fallback and single-flight.

* get(key)                    -> value or None (None once expired)
* get_stale(key)              -> value even if expired (for "serve last good result" when a refresh fails)
* get_or_compute(key, ttl, fn)-> returns cached value, or runs fn() ONCE even if many threads ask at the same time
Values must be JSON-serialisable (dates become strings).  Safe to share across threads in one process;
for several server instances, point them at one Postgres/Redis instead (same three methods).
"""
import json
import os
import sqlite3
import threading
import time


class Cache:
    SETTING = "setting:cache_enabled"

    def __init__(self, path=None):
        self.path = path or os.environ.get("CACHE_DB_PATH", os.path.expanduser("~/.cache/stockmatrix/cache.db"))
        if self.path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
        self._db = sqlite3.connect(self.path, check_same_thread=False, timeout=30)
        self._db_lock = threading.Lock()
        with self._db_lock:
            if self.path != ":memory:":
                self._db.execute("PRAGMA journal_mode=WAL")
            self._db.execute("CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT NOT NULL, expires REAL NOT NULL, stored REAL NOT NULL)")
            self._db.commit()
        self._flight_lock = threading.Lock()
        self._flights = {}          # key -> (Event, result holder)
        self.hits = self.misses = self.stale_served = 0
        row = self._row(self.SETTING)
        self.enabled = not (row and json.loads(row[0]) is False)       # the admin switch survives a restart

    # ---- basic ops
    def _row(self, key):
        with self._db_lock:
            return self._db.execute("SELECT v, expires, stored FROM kv WHERE k=?", (key,)).fetchone()

    def get(self, key):
        row = self._row(key)
        if row and row[1] > time.time():
            self.hits += 1
            return json.loads(row[0])
        return None

    def get_stale(self, key):
        """Returns (value, age_seconds) even if expired, or (None, None)."""
        row = self._row(key)
        if not row:
            return None, None
        return json.loads(row[0]), time.time() - row[2]

    def set(self, key, value, ttl):
        now = time.time()
        with self._db_lock:
            self._db.execute("INSERT OR REPLACE INTO kv (k, v, expires, stored) VALUES (?,?,?,?)",
                             (key, json.dumps(value, default=str), now + ttl, now))
            self._db.commit()

    def set_enabled(self, on):
        """Admin switch.  Off: analysis, chart, fundamentals and market data are computed fresh on every request and nothing is read or written
        (settings, tickets and the AI-summary cache are not affected).  Turning it on again resumes normal caching."""
        self.enabled = bool(on)
        self.set(self.SETTING, self.enabled, 10 * 365 * 86400)

    def clear_data(self):
        """Drop every cached data entry but keep settings (feature visibility, job switches, tickets, the cache switch)."""
        prefixes = ("analysis", "chart", "outlook", "entryplan", "fund:", "sxpage", "qres:", "strategy", "market")
        with self._db_lock:
            n = 0
            for pre in prefixes:
                n += self._db.execute("DELETE FROM kv WHERE k LIKE ?", (pre.replace("%", "") + "%",)).rowcount
            self._db.commit()
        return n

    def delete(self, key):
        with self._db_lock:
            self._db.execute("DELETE FROM kv WHERE k=?", (key,))
            self._db.commit()

    def delete_expired(self, older_than=7 * 86400):
        with self._db_lock:
            n = self._db.execute("DELETE FROM kv WHERE expires < ?", (time.time() - older_than,)).rowcount
            self._db.commit()
        return n

    def stats(self):
        with self._db_lock:
            n = self._db.execute("SELECT COUNT(*) FROM kv").fetchone()[0]
        return {"enabled": self.enabled, "entries": n, "hits": self.hits, "misses": self.misses, "stale_served": self.stale_served}

    # ---- single-flight
    def get_or_compute(self, key, ttl, fn, serve_stale_on_error=True):
        """Returns (value, meta) with meta = {"cached": bool, "stale_age": seconds or None}.
        If 200 users ask for the same key on a cold cache, fn() runs once and everyone shares the result.
        If fn() raises and an older value exists, that older value is returned (meta["stale_age"] set)."""
        if not self.enabled:
            return fn(), {"cached": False, "stale_age": None}
        v = self.get(key)
        if v is not None:
            return v, {"cached": True, "stale_age": None}
        with self._flight_lock:
            flight = self._flights.get(key)
            leader = flight is None
            if leader:
                flight = {"event": threading.Event(), "value": None, "error": None}
                self._flights[key] = flight
        if not leader:
            flight["event"].wait(timeout=120)
            if flight["error"] is None and flight["value"] is not None:
                return flight["value"], {"cached": True, "stale_age": None}
            v, age = self.get_stale(key)
            if v is not None and serve_stale_on_error:
                self.stale_served += 1
                return v, {"cached": True, "stale_age": age}
            raise flight["error"] or RuntimeError("timed out waiting for another request")
        try:
            self.misses += 1
            value = fn()
            self.set(key, value, ttl)
            flight["value"] = value
            return value, {"cached": False, "stale_age": None}
        except BaseException as e:      # incl. SystemExit raised by the analysis engine
            flight["error"] = e
            v, age = self.get_stale(key)
            if v is not None and serve_stale_on_error:
                self.stale_served += 1
                return v, {"cached": True, "stale_age": age}
            raise
        finally:
            flight["event"].set()
            with self._flight_lock:
                self._flights.pop(key, None)
