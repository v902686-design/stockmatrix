"""Usage analytics for the admin: who uses the app, what they analyze, and how close we are to capacity.

Two tables (SQLite here; the same SQL works on Postgres with minor changes):
  users  one row per person: uid, provider, email, name, first_seen, last_seen, visits, consent_at
  events one row per action: ts (UTC epoch), uid, session, type, symbol, exchange, ok, cache_hit, latency_ms,
         upstox_calls, ai_generated, action (the verdict), source, error
Event types: visit (session start), analysis, ai_summary, quota_block, error.
Events hold the pseudonymous uid, never the email.  Deleting a user removes the users row and anonymises their events
(uid -> 'deleted') so aggregate history survives.  Average buy prices are never stored.
All reporting buckets use India time (IST, UTC+5:30).
"""
import os
import sqlite3
import threading
import time

import numpy as np
import pandas as pd

IST_OFFSET = 19800
_X = f"(ts + {IST_OFFSET})"
BUCKETS = {
    "hour": f"strftime('%Y-%m-%d %H:00', {_X}, 'unixepoch')",
    "day": f"strftime('%Y-%m-%d', {_X}, 'unixepoch')",
    "week": f"date({_X}, 'unixepoch', 'weekday 0', '-6 days')",       # Monday of the week
    "month": f"strftime('%Y-%m', {_X}, 'unixepoch')",
}
SCHEMA = """
CREATE TABLE IF NOT EXISTS users (uid TEXT PRIMARY KEY, provider TEXT, email TEXT, name TEXT, first_seen INTEGER,
    last_seen INTEGER, visits INTEGER DEFAULT 0, consent_at INTEGER);
CREATE TABLE IF NOT EXISTS role_audit (id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL, admin_uid TEXT, target_uid TEXT, target_name TEXT,
    old_role TEXT, new_role TEXT);
CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL, uid TEXT, session TEXT,
    type TEXT NOT NULL, symbol TEXT, exchange TEXT, ok INTEGER DEFAULT 1, cache_hit INTEGER, latency_ms INTEGER,
    upstox_calls INTEGER DEFAULT 0, ai_generated INTEGER DEFAULT 0, action TEXT, source TEXT, error TEXT);
CREATE TABLE IF NOT EXISTS watchlist (uid TEXT NOT NULL, symbol TEXT NOT NULL, added INTEGER NOT NULL, PRIMARY KEY (uid, symbol));
CREATE TABLE IF NOT EXISTS wl_lists (id INTEGER PRIMARY KEY AUTOINCREMENT, uid TEXT NOT NULL, name TEXT NOT NULL, created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS wl_items (list_id INTEGER NOT NULL, symbol TEXT NOT NULL, added INTEGER NOT NULL, PRIMARY KEY (list_id, symbol));
CREATE TABLE IF NOT EXISTS quarter_history (symbol TEXT NOT NULL, period TEXT NOT NULL, net_profit REAL NOT NULL, saved INTEGER NOT NULL, PRIMARY KEY (symbol, period));
CREATE TABLE IF NOT EXISTS wl_snapshot (symbol TEXT PRIMARY KEY, name TEXT, price REAL, low52 REAL, high52 REAL, tech_pct REAL, tech_label TEXT,
    fund_pct REAL, fund_label TEXT, action TEXT, as_of TEXT, updated INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS journal (id INTEGER PRIMARY KEY AUTOINCREMENT, uid TEXT NOT NULL, symbol TEXT NOT NULL, side TEXT NOT NULL, entry REAL NOT NULL,
    stop REAL NOT NULL, target REAL, qty INTEGER NOT NULL, opened TEXT NOT NULL, setup TEXT, thesis TEXT, status TEXT NOT NULL DEFAULT 'open',
    exit_price REAL, closed TEXT, exit_note TEXT, created INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS ix_journal_uid ON journal(uid, status);
CREATE INDEX IF NOT EXISTS ix_events_ts ON events(ts);
CREATE INDEX IF NOT EXISTS ix_events_uid_ts ON events(uid, ts);
CREATE INDEX IF NOT EXISTS ix_events_symbol ON events(symbol, ts);
"""


def period(days, now=None):
    now = int(now or time.time())
    return now - int(days * 86400), now + 1          # +1: include events logged in the current second


def ist_day_start(ts=None):
    """Epoch (UTC) of 00:00 IST for the day containing ts."""
    ts = int(ts or time.time())
    return ((ts + IST_OFFSET) // 86400) * 86400 - IST_OFFSET


class Analytics:
    def __init__(self, path=None):
        self.path = path or os.environ.get("ANALYTICS_DB_PATH", os.path.expanduser("~/.cache/stockmatrix/analytics.db"))
        if self.path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
        self.db = sqlite3.connect(self.path, check_same_thread=False, timeout=30)
        self.lock = threading.Lock()
        with self.lock:
            if self.path != ":memory:":
                self.db.execute("PRAGMA journal_mode=WAL")
            self.db.executescript(SCHEMA)
            if "role" not in {r[1] for r in self.db.execute("PRAGMA table_info(users)")}:      # databases created before roles existed
                self.db.execute("ALTER TABLE users ADD COLUMN role TEXT")
            have = {r[1] for r in self.db.execute("PRAGMA table_info(events)")}
            for col in ("horizon", "risk"):                      # migration for databases created before the strategy lab existed
                if col not in have:
                    self.db.execute(f"ALTER TABLE events ADD COLUMN {col} TEXT")
            self.db.commit()

    # ------------------------------------------------------------------ writes
    def upsert_user(self, uid, provider, email, name, now=None):
        """Returns True if this is the user's first ever visit."""
        now = int(now or time.time())
        with self.lock:
            row = self.db.execute("SELECT uid FROM users WHERE uid=?", (uid,)).fetchone()
            if row:
                self.db.execute("UPDATE users SET last_seen=?, email=COALESCE(?, email), name=COALESCE(?, name), provider=? WHERE uid=?",
                                (now, email, name, provider, uid))
            else:
                self.db.execute("INSERT INTO users (uid, provider, email, name, first_seen, last_seen, visits) VALUES (?,?,?,?,?,?,0)",
                                (uid, provider, email, name, now, now))
            self.db.commit()
        return row is None

    # ------------------------------------------------------------------ roles (admin / premium / standard; no stored role means standard)
    def get_role(self, uid):
        with self.lock:
            r = self.db.execute("SELECT role FROM users WHERE uid=?", (uid,)).fetchone()
        return r[0] if r and r[0] else None

    def set_role(self, uid, role, by=None, now=None):
        """Store a role (None clears it back to standard).  Returns False if the user does not exist."""
        with self.lock:
            row = self.db.execute("SELECT role, name, email FROM users WHERE uid=?", (uid,)).fetchone()
            if row is None:
                return False
            self.db.execute("UPDATE users SET role=? WHERE uid=?", (role, uid))
            self.db.execute("INSERT INTO role_audit (ts, admin_uid, target_uid, target_name, old_role, new_role) VALUES (?,?,?,?,?,?)",
                            (int(now or time.time()), by, uid, row[1] or row[2] or uid, row[0] or "standard", role or "standard"))
            self.db.commit()
        return True

    def role_counts(self):
        with self.lock:
            rows = self.db.execute("SELECT COALESCE(role, 'standard'), COUNT(*) FROM users GROUP BY 1").fetchall()
        return dict(rows)

    def list_users(self, search="", role=None, limit=25, offset=0):
        """-> (DataFrame page, total matching).  Search matches name, email or uid."""
        where, args = [], []
        if search.strip():
            where.append("(LOWER(COALESCE(name,'')) LIKE ? OR LOWER(COALESCE(email,'')) LIKE ? OR LOWER(uid) LIKE ?)")
            args += [f"%{search.strip().lower()}%"] * 3
        if role == "standard":
            where.append("(role IS NULL OR role='standard')")
        elif role:
            where.append("role=?")
            args.append(role)
        w = (" WHERE " + " AND ".join(where)) if where else ""
        total = self.q(f"SELECT COUNT(*) n FROM users{w}", tuple(args)).iloc[0]["n"]
        df = self.q(f"SELECT uid, name, email, provider, COALESCE(role,'standard') AS role, first_seen, last_seen, visits FROM users{w} "
                    "ORDER BY last_seen DESC LIMIT ? OFFSET ?", tuple(args) + (int(limit), int(offset)))
        return df, int(total)

    def role_changes(self, limit=10):
        return self.q("SELECT ts, target_name, old_role, new_role, admin_uid FROM role_audit ORDER BY id DESC LIMIT ?", (int(limit),))

    def record_consent(self, uid, now=None):
        with self.lock:
            self.db.execute("UPDATE users SET consent_at=? WHERE uid=?", (int(now or time.time()), uid))
            self.db.commit()

    def has_consent(self, uid):
        with self.lock:
            r = self.db.execute("SELECT consent_at FROM users WHERE uid=?", (uid,)).fetchone()
        return bool(r and r[0])

    def log(self, etype, uid=None, session=None, symbol=None, exchange=None, ok=True, cache_hit=None, latency_ms=None,
            upstox_calls=0, ai_generated=0, action=None, source=None, error=None, ts=None, horizon=None, risk=None):
        """Never raises: analytics must not break the app."""
        try:
            with self.lock:
                self.db.execute(
                    "INSERT INTO events (ts, uid, session, type, symbol, exchange, ok, cache_hit, latency_ms, upstox_calls, ai_generated, action, source, error, horizon, risk)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (int(ts or time.time()), uid, session, etype, symbol, exchange, int(bool(ok)),
                     None if cache_hit is None else int(bool(cache_hit)), latency_ms, upstox_calls, int(ai_generated), action, source,
                     (error or None) and str(error)[:200], horizon, risk))
                if etype == "visit" and uid:
                    self.db.execute("UPDATE users SET visits = visits + 1, last_seen=? WHERE uid=?", (int(ts or time.time()), uid))
                self.db.commit()
        except Exception:
            pass

    def count_today(self, uid, etype, now=None):
        """How many `etype` events this user has had since 00:00 IST (used for daily quotas)."""
        ok_clause = " AND ok=1" if etype == "analysis" else ""
        d0 = ist_day_start(now)
        with self.lock:
            return self.db.execute(f"SELECT COUNT(*) FROM events WHERE uid=? AND type=? AND ts>=? AND ts<?{ok_clause}",
                                   (uid, etype, d0, d0 + 86400)).fetchone()[0]

    def delete_user(self, uid):
        """Right-to-erasure: remove the person, keep anonymous aggregates."""
        with self.lock:
            self.db.execute("DELETE FROM users WHERE uid=?", (uid,))
            self.db.execute("DELETE FROM watchlist WHERE uid=?", (uid,))
            self.db.execute("DELETE FROM journal WHERE uid=?", (uid,))
            self.db.execute("DELETE FROM wl_items WHERE list_id IN (SELECT id FROM wl_lists WHERE uid=?)", (uid,))
            self.db.execute("DELETE FROM wl_lists WHERE uid=?", (uid,))
            n = self.db.execute("UPDATE events SET uid='deleted', session=NULL WHERE uid=?", (uid,)).rowcount
            self.db.commit()
        return n

    # ------------------------------------------------------------------ trade journal (private to the user)
    JOURNAL_MAX = 2000
    _JCOLS = "id, symbol, side, entry, stop, target, qty, opened, setup, thesis, status, exit_price, closed, exit_note"

    def journal_list(self, uid):
        with self.lock:
            rows = self.db.execute(f"SELECT {self._JCOLS} FROM journal WHERE uid=? ORDER BY (status='open') DESC, COALESCE(closed, opened) DESC, id DESC", (uid,)).fetchall()
        keys = self._JCOLS.split(", ")
        return [dict(zip(keys, r)) for r in rows]

    def journal_get(self, uid, tid):
        with self.lock:
            r = self.db.execute(f"SELECT {self._JCOLS} FROM journal WHERE uid=? AND id=?", (uid, tid)).fetchone()
        return dict(zip(self._JCOLS.split(", "), r)) if r else None

    def journal_add(self, uid, t, now=None):
        with self.lock:
            if self.db.execute("SELECT COUNT(*) FROM journal WHERE uid=?", (uid,)).fetchone()[0] >= self.JOURNAL_MAX:
                raise ValueError("The journal is full. Delete old trades first.")
            cur = self.db.execute("INSERT INTO journal (uid, symbol, side, entry, stop, target, qty, opened, setup, thesis, status, created) VALUES (?,?,?,?,?,?,?,?,?,?,'open',?)",
                                  (uid, t["symbol"], t["side"], t["entry"], t["stop"], t["target"], t["qty"], t["opened"], t["setup"], t["thesis"], int(now or time.time())))
            self.db.commit()
            return cur.lastrowid

    def journal_update(self, uid, tid, fields):
        ok = {"stop", "target", "thesis", "setup", "exit_note"}
        sets = {k: v for k, v in fields.items() if k in ok}
        if not sets:
            return
        with self.lock:
            self.db.execute(f"UPDATE journal SET {', '.join(k + '=?' for k in sets)} WHERE uid=? AND id=?", (*sets.values(), uid, tid))
            self.db.commit()

    def journal_close(self, uid, tid, exit_price, closed, note):
        with self.lock:
            self.db.execute("UPDATE journal SET status='closed', exit_price=?, closed=?, exit_note=? WHERE uid=? AND id=? AND status='open'", (exit_price, closed, note, uid, tid))
            self.db.commit()

    def journal_delete(self, uid, tid):
        with self.lock:
            n = self.db.execute("DELETE FROM journal WHERE uid=? AND id=?", (uid, tid)).rowcount
            self.db.commit()
        return n

    # ------------------------------------------------------------------ watchlists (per user: up to 5 named lists, 25 stocks each)
    WATCHLIST_MAX = 25
    LISTS_MAX = 5
    DEFAULT_LIST = "My watchlist"

    def _migrate_old_watchlist(self, uid):
        """Rows from the first (single-list) version move into a default list."""
        old = self.db.execute("SELECT symbol, added FROM watchlist WHERE uid=?", (uid,)).fetchall()
        if old:
            lid = self.db.execute("INSERT INTO wl_lists (uid, name, created) VALUES (?,?,?)", (uid, self.DEFAULT_LIST, int(time.time()))).lastrowid
            self.db.executemany("INSERT OR IGNORE INTO wl_items (list_id, symbol, added) VALUES (?,?,?)", [(lid, a, b) for a, b in old])
            self.db.execute("DELETE FROM watchlist WHERE uid=?", (uid,))
            return lid

    def wl_lists(self, uid):
        """[{id, name, count}] oldest first; the first list is created on demand."""
        with self.lock:
            if not self.db.execute("SELECT 1 FROM wl_lists WHERE uid=?", (uid,)).fetchone():
                if self._migrate_old_watchlist(uid) is None:
                    self.db.execute("INSERT INTO wl_lists (uid, name, created) VALUES (?,?,?)", (uid, self.DEFAULT_LIST, int(time.time())))
                self.db.commit()
            rows = self.db.execute("SELECT l.id, l.name, (SELECT COUNT(*) FROM wl_items i WHERE i.list_id=l.id) FROM wl_lists l "
                                   "WHERE l.uid=? ORDER BY l.id", (uid,)).fetchall()
        return [{"id": r[0], "name": r[1], "count": r[2]} for r in rows]

    @staticmethod
    def _clean_name(name):
        name = " ".join(str(name or "").split())[:30]
        if not name:
            raise ValueError("Give the watchlist a name.")
        return name

    def _name_taken(self, uid, name, except_id=None):
        return any(r[0].lower() == name.lower() and r[1] != except_id
                   for r in self.db.execute("SELECT name, id FROM wl_lists WHERE uid=?", (uid,)).fetchall())

    def wl_create(self, uid, name):
        """-> new list id.  ValueError with a user-presentable message when the name is empty/duplicate or the limit is reached."""
        name = self._clean_name(name)
        self.wl_lists(uid)
        with self.lock:
            if self.db.execute("SELECT COUNT(*) FROM wl_lists WHERE uid=?", (uid,)).fetchone()[0] >= self.LISTS_MAX:
                raise ValueError(f"You can keep up to {self.LISTS_MAX} watchlists.")
            if self._name_taken(uid, name):
                raise ValueError("You already have a watchlist with that name.")
            lid = self.db.execute("INSERT INTO wl_lists (uid, name, created) VALUES (?,?,?)", (uid, name, int(time.time()))).lastrowid
            self.db.commit()
        return lid

    def wl_rename(self, uid, list_id, name):
        name = self._clean_name(name)
        with self.lock:
            if self._name_taken(uid, name, except_id=list_id):
                raise ValueError("You already have a watchlist with that name.")
            self.db.execute("UPDATE wl_lists SET name=? WHERE id=? AND uid=?", (name, list_id, uid))
            self.db.commit()

    def wl_delete_list(self, uid, list_id):
        """Deletes a list and its stocks.  The last remaining list cannot be deleted (returns False)."""
        with self.lock:
            if self.db.execute("SELECT COUNT(*) FROM wl_lists WHERE uid=?", (uid,)).fetchone()[0] <= 1:
                return False
            if self.db.execute("SELECT 1 FROM wl_lists WHERE id=? AND uid=?", (list_id, uid)).fetchone():
                self.db.execute("DELETE FROM wl_items WHERE list_id=?", (list_id,))
                self.db.execute("DELETE FROM wl_lists WHERE id=?", (list_id,))
                self.db.commit()
            return True

    def _list_id(self, uid, list_id):
        lists = self.wl_lists(uid)
        ids = [l["id"] for l in lists]
        return list_id if list_id in ids else ids[0]

    def wl_add(self, uid, symbol, list_id=None, now=None):
        """True if added (or already there); False if the list is full."""
        lid = self._list_id(uid, list_id)
        with self.lock:
            if self.db.execute("SELECT 1 FROM wl_items WHERE list_id=? AND symbol=?", (lid, symbol)).fetchone():
                return True
            if self.db.execute("SELECT COUNT(*) FROM wl_items WHERE list_id=?", (lid,)).fetchone()[0] >= self.WATCHLIST_MAX:
                return False
            self.db.execute("INSERT INTO wl_items (list_id, symbol, added) VALUES (?,?,?)", (lid, symbol, int(now or time.time())))
            self.db.commit()
        return True

    def wl_remove(self, uid, symbol, list_id=None):
        """Removes from one list, or from all of this user's lists when list_id is None."""
        with self.lock:
            ids = [r[0] for r in self.db.execute("SELECT id FROM wl_lists WHERE uid=?", (uid,)).fetchall()]
            if list_id is not None:
                ids = [i for i in ids if i == list_id]
            self.db.executemany("DELETE FROM wl_items WHERE list_id=? AND symbol=?", [(i, symbol) for i in ids])
            self.db.commit()

    def wl_has(self, uid, symbol):
        with self.lock:
            return self.db.execute("SELECT 1 FROM wl_items i JOIN wl_lists l ON l.id=i.list_id WHERE l.uid=? AND i.symbol=?", (uid, symbol)).fetchone() is not None

    def wl_list(self, uid, list_id=None):
        """[{symbol, added}] newest first for one list (the first list when list_id is None)."""
        lid = self._list_id(uid, list_id)
        with self.lock:
            rows = self.db.execute("SELECT symbol, added FROM wl_items WHERE list_id=? ORDER BY added DESC, symbol", (lid,)).fetchall()
        return [{"symbol": r[0], "added": r[1]} for r in rows]

    def wl_all_symbols(self):
        """Every symbol on anybody's watchlist (for the after-close refresh job)."""
        with self.lock:
            return [r[0] for r in self.db.execute("SELECT DISTINCT symbol FROM wl_items ORDER BY symbol").fetchall()]

    # shared end-of-day snapshot of each watched stock (the numbers are the same for every user)
    SNAP_FIELDS = ("name", "price", "low52", "high52", "tech_pct", "tech_label", "fund_pct", "fund_label", "action", "as_of")

    def snap_put(self, symbol, snap, now=None):
        with self.lock:
            self.db.execute("INSERT OR REPLACE INTO wl_snapshot (symbol, name, price, low52, high52, tech_pct, tech_label, fund_pct, fund_label, action, as_of, updated)"
                            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (symbol, *[snap.get(k) for k in self.SNAP_FIELDS], int(now or time.time())))
            self.db.commit()

    def snap_get(self, symbols):
        """{symbol: {fields..., updated}} for the symbols that have a snapshot."""
        symbols = list(symbols)
        if not symbols:
            return {}
        with self.lock:
            rows = self.db.execute(f"SELECT symbol, {', '.join(self.SNAP_FIELDS)}, updated FROM wl_snapshot WHERE symbol IN ({','.join('?' * len(symbols))})", symbols).fetchall()
        return {r[0]: dict(zip(self.SNAP_FIELDS + ("updated",), r[1:])) for r in rows}

    # quarterly net profit saved per stock (feeds the post-earnings-drift check; grows over time)
    def qh_put(self, symbol, series, now=None):
        rows = [(symbol, k, float(v), int(now or time.time())) for k, v in series.items() if v is not None]
        with self.lock:
            self.db.executemany("INSERT OR REPLACE INTO quarter_history (symbol, period, net_profit, saved) VALUES (?,?,?,?)", rows)
            self.db.commit()

    def qh_get(self, symbol):
        with self.lock:
            return {r[0]: r[1] for r in self.db.execute("SELECT period, net_profit FROM quarter_history WHERE symbol=?", (symbol,)).fetchall()}

    def purge_events_older_than(self, days):
        with self.lock:
            n = self.db.execute("DELETE FROM events WHERE ts<?", (int(time.time() - days * 86400),)).rowcount
            self.db.commit()
        return n

    # ------------------------------------------------------------------ reads
    def q(self, sql, params=()):
        with self.lock:
            return pd.read_sql_query(sql, self.db, params=params)

    def volume(self, start, end, gran="day", etype="analysis"):
        """Requests and distinct users per hour/day/week/month."""
        b = BUCKETS[gran]
        df = self.q(f"SELECT {b} AS period, COUNT(*) AS requests, COUNT(DISTINCT uid) AS users FROM events "
                    f"WHERE type=? AND ts>=? AND ts<? GROUP BY period ORDER BY period", (etype, start, end))
        return df

    def kpis(self, start, end):
        a = self.q("SELECT COUNT(*) n, COUNT(DISTINCT uid) u, SUM(ok) good, SUM(COALESCE(cache_hit,0)) hits, "
                   "SUM(upstox_calls) up FROM events WHERE type='analysis' AND ts>=? AND ts<?", (start, end)).iloc[0]
        lat = self.q("SELECT latency_ms FROM events WHERE type='analysis' AND ts>=? AND ts<? AND latency_ms IS NOT NULL", (start, end))["latency_ms"]
        ai = self.q("SELECT COUNT(*) n, COALESCE(SUM(ai_generated),0) gen FROM events WHERE type='ai_summary' AND ts>=? AND ts<?", (start, end)).iloc[0]
        n = int(a["n"] or 0)

        def active(days):
            return int(self.q("SELECT COUNT(DISTINCT uid) c FROM events WHERE type IN ('visit','analysis') AND uid IS NOT NULL AND uid!='deleted' "
                              "AND ts>=? AND ts<?", (end - days * 86400, end)).iloc[0]["c"])
        new = int(self.q("SELECT COUNT(*) c FROM users WHERE first_seen>=? AND first_seen<?", (start, end)).iloc[0]["c"])
        return {"analyses": n, "active_users": int(a["u"] or 0), "dau": active(1), "wau": active(7), "mau": active(30),
                "new_users": new, "total_users": int(self.q("SELECT COUNT(*) c FROM users").iloc[0]["c"]),
                "analyses_per_active_user": round(n / a["u"], 2) if a["u"] else 0.0,
                "cache_hit_pct": round(100 * a["hits"] / n, 1) if n else 0.0,
                "error_pct": round(100 * (n - a["good"]) / n, 1) if n else 0.0,
                "latency_p50_ms": int(lat.quantile(.5)) if len(lat) else None,
                "latency_p95_ms": int(lat.quantile(.95)) if len(lat) else None,
                "ai_summaries": int(ai["n"]), "ai_generated": int(ai["gen"]), "upstox_calls": int(a["up"] or 0)}

    def top_stocks(self, start, end, limit=20):
        df = self.q("SELECT symbol, COUNT(*) AS analyses, COUNT(DISTINCT uid) AS users, "
                    "ROUND(100.0*SUM(COALESCE(cache_hit,0))/COUNT(*),1) AS cache_hit_pct, MAX(ts) AS last_ts "
                    "FROM events WHERE type='analysis' AND ok=1 AND symbol IS NOT NULL AND ts>=? AND ts<? "
                    "GROUP BY symbol ORDER BY analyses DESC, users DESC LIMIT ?", (start, end, limit))
        if not df.empty:
            act = self.q("SELECT symbol, action, COUNT(*) c FROM events WHERE type='analysis' AND ok=1 AND action IS NOT NULL AND ts>=? AND ts<? "
                         "GROUP BY symbol, action", (start, end))
            top = act.sort_values("c", ascending=False).drop_duplicates("symbol").set_index("symbol")["action"]
            df["usual_verdict"] = df["symbol"].map(top)
            df["last_seen"] = pd.to_datetime(df.pop("last_ts") + IST_OFFSET, unit="s").dt.strftime("%Y-%m-%d %H:%M")
        return df

    def trending_stocks(self, days=7, end=None, min_requests=3, limit=15):
        """Stocks whose request count grew most versus the previous equal-length period."""
        end = int(end or time.time())
        cur_s, prev_s = end - days * 86400, end - 2 * days * 86400
        df = self.q("SELECT symbol, SUM(ts>=?) AS current, SUM(ts<?) AS previous FROM events WHERE type='analysis' AND ok=1 "
                    "AND symbol IS NOT NULL AND ts>=? AND ts<? GROUP BY symbol", (cur_s, cur_s, prev_s, end))
        if df.empty:
            return df
        df["change_pct"] = ((df["current"] - df["previous"]) / df["previous"].clip(lower=1) * 100).round(0)
        df = df[df["current"] >= min_requests]
        return df.sort_values(["change_pct", "current"], ascending=False).head(limit).reset_index(drop=True)

    def verdict_mix(self, start, end):
        return self.q("SELECT action, COUNT(*) AS requests FROM events WHERE type='analysis' AND ok=1 AND action IS NOT NULL "
                      "AND ts>=? AND ts<? GROUP BY action ORDER BY requests DESC", (start, end))

    def horizon_mix(self, start, end):
        """Strategy-lab usage: which horizon / risk profile combinations people run."""
        return self.q("SELECT horizon, COALESCE(risk,'n/a') AS risk, COUNT(*) AS requests, COUNT(DISTINCT uid) AS users FROM events "
                      "WHERE type='analysis' AND ok=1 AND horizon IS NOT NULL AND ts>=? AND ts<? GROUP BY horizon, risk ORDER BY requests DESC", (start, end))

    def source_mix(self, start, end):
        return self.q("SELECT COALESCE(source,'unknown') AS source, COUNT(*) AS requests FROM events WHERE type='analysis' "
                      "AND ts>=? AND ts<? GROUP BY source ORDER BY requests DESC", (start, end))

    def heatmap(self, start, end):
        """Requests by weekday x hour (IST): when is the app busy?"""
        df = self.q(f"SELECT CAST(strftime('%w', {_X}, 'unixepoch') AS INTEGER) AS dow, CAST(strftime('%H', {_X}, 'unixepoch') AS INTEGER) AS hour, "
                    f"COUNT(*) AS requests FROM events WHERE type='analysis' AND ts>=? AND ts<? GROUP BY dow, hour", (start, end))
        names = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
        df["weekday"] = df["dow"].map(lambda i: names[i])
        return df

    def top_users(self, start, end, limit=20):
        return self.q("SELECT u.name, u.email, u.provider, COUNT(*) AS analyses, COUNT(DISTINCT e.symbol) AS stocks, MAX(e.ts) AS last_ts "
                      "FROM events e JOIN users u ON u.uid=e.uid WHERE e.type='analysis' AND e.ok=1 AND e.ts>=? AND e.ts<? "
                      "GROUP BY e.uid ORDER BY analyses DESC LIMIT ?", (start, end, limit))

    def signups(self, start, end, gran="day"):
        b = BUCKETS[gran].replace("ts", "first_seen")
        return self.q(f"SELECT {b} AS period, COUNT(*) AS signups FROM users WHERE first_seen>=? AND first_seen<? GROUP BY period ORDER BY period", (start, end))

    def provider_mix(self):
        return self.q("SELECT provider, COUNT(*) AS users FROM users GROUP BY provider ORDER BY users DESC")

    def new_vs_returning(self, start, end, gran="day"):
        """Per period: users active for the first time vs users who had been seen before the period began."""
        ev = self.q(f"SELECT {BUCKETS[gran]} AS period, uid FROM events WHERE type IN ('visit','analysis') AND uid IS NOT NULL AND uid!='deleted' "
                    f"AND ts>=? AND ts<? GROUP BY period, uid", (start, end))
        if ev.empty:
            return pd.DataFrame(columns=["period", "new", "returning"])
        us = self.q(f"SELECT uid, {BUCKETS[gran].replace('ts', 'first_seen')} AS first_period FROM users")
        m = ev.merge(us, on="uid", how="left")
        m["kind"] = np.where(m["first_period"] == m["period"], "new", "returning")
        return m.pivot_table(index="period", columns="kind", values="uid", aggfunc="count", fill_value=0).reset_index() \
                .reindex(columns=["period", "new", "returning"], fill_value=0)

    def retention(self, weeks=8):
        """Weekly cohorts: % of each signup-week cohort that came back N weeks later."""
        us = self.q(f"SELECT uid, {BUCKETS['week'].replace('ts', 'first_seen')} AS cohort FROM users")
        ev = self.q(f"SELECT uid, {BUCKETS['week']} AS wk FROM events WHERE type IN ('visit','analysis') AND uid IS NOT NULL GROUP BY uid, wk")
        if us.empty or ev.empty:
            return pd.DataFrame()
        m = ev.merge(us, on="uid")
        m["n"] = ((pd.to_datetime(m["wk"]) - pd.to_datetime(m["cohort"])).dt.days // 7)
        m = m[(m["n"] >= 0) & (m["n"] <= weeks)]
        size = us.groupby("cohort")["uid"].nunique()
        act = m.groupby(["cohort", "n"])["uid"].nunique().unstack(fill_value=0)
        pct = (act.div(size, axis=0) * 100).round(0)
        this_week = pd.Timestamp(self.q(f"SELECT {BUCKETS['week'].replace('ts', str(int(time.time())))} AS w").iloc[0]["w"])
        for cohort in pct.index:                           # weeks that have not happened yet are blank, not 0%
            for n in pct.columns:
                if pd.Timestamp(cohort) + pd.Timedelta(weeks=int(n)) > this_week:
                    pct.loc[cohort, n] = np.nan
        return pct.assign(users=size).sort_index()

    # ------------------------------------------------------------------ capacity
    def capacity(self, start, end, upstox_limit_30min=1000, ai_daily_budget=None, ai_cost_inr=0.63, capacity_per_day=None):
        """How close are we to the limits that matter, and where is the trend heading?"""
        ev = self.q("SELECT ts, ok, cache_hit, latency_ms, upstox_calls, ai_generated, type FROM events WHERE ts>=? AND ts<?", (start, end))
        an = ev[ev["type"] == "analysis"]
        out = {"analyses": len(an)}
        if an.empty:
            return {**out, "daily": pd.DataFrame(columns=["day", "analyses"]), "projection": None}
        per_min = an.groupby(an["ts"] // 60).size()
        lat = an["latency_ms"].dropna()
        p95 = float(lat.quantile(.95)) / 1000 if len(lat) else 0.0
        out.update({"peak_requests_per_min": int(per_min.max()), "latency_p95_s": round(p95, 2),
                    "est_peak_concurrency": round(per_min.max() / 60 * p95, 2)})            # Little's law: L = rate x time
        up = ev.groupby(ev["ts"] // 1800)["upstox_calls"].sum()
        out["upstox_peak_30min"] = int(up.max()) if len(up) else 0
        out["upstox_util_pct"] = round(100 * out["upstox_peak_30min"] / upstox_limit_30min, 1)
        ai = ev[ev["type"] == "ai_summary"].copy()
        ai["day"] = (ai["ts"] + IST_OFFSET) // 86400
        gen_per_day = ai.groupby("day")["ai_generated"].sum()
        out["ai_generated_total"] = int(ai["ai_generated"].sum())
        out["ai_peak_day"] = int(gen_per_day.max()) if len(gen_per_day) else 0
        out["ai_cost_inr"] = round(out["ai_generated_total"] * ai_cost_inr, 2)
        out["ai_util_pct"] = round(100 * out["ai_peak_day"] / ai_daily_budget, 1) if ai_daily_budget else None
        out["cache_hit_pct"] = round(100 * an["cache_hit"].fillna(0).mean(), 1)
        d = an.assign(day=((an["ts"] + IST_OFFSET) // 86400)).groupby("day").size().rename("analyses").reset_index()
        d["day"] = pd.to_datetime(d["day"] * 86400, unit="s").dt.strftime("%Y-%m-%d")
        d["avg_7d"] = d["analyses"].rolling(7, min_periods=1).mean().round(1)
        out["daily"] = d
        out["projection"] = self._project(d, capacity_per_day)
        out["capacity_per_day"] = capacity_per_day
        out["capacity_util_pct"] = round(100 * d["analyses"].max() / capacity_per_day, 1) if capacity_per_day else None
        return out

    @staticmethod
    def _project(d, capacity_per_day, horizon=30, window=28):
        """Straight-line trend of daily requests over the last `window` days -> value in `horizon` days and days to capacity."""
        d = d.tail(window)
        if len(d) < 5:
            return None
        x, y = np.arange(len(d)), d["analyses"].to_numpy(float)
        slope, icpt = np.polyfit(x, y, 1)
        now_level = max(slope * (len(d) - 1) + icpt, 0.0)
        res = {"slope_per_day": round(float(slope), 2), "now_level": round(float(now_level), 1),
               "in_30_days": round(max(float(slope * (len(d) - 1 + horizon) + icpt), 0.0), 1), "days_to_capacity": None}
        flat = abs(slope) < max(0.01, 0.001 * float(np.mean(y)))          # ignore floating-point noise on flat series
        if flat:
            res["slope_per_day"] = 0.0
        elif capacity_per_day and slope > 0:
            days = int(np.ceil((capacity_per_day - now_level) / slope))
            res["days_to_capacity"] = max(0, days) if days <= 3650 else None
        return res

    # ------------------------------------------------------------------ exports
    def export_events(self, start, end):
        return self.q("SELECT datetime(ts+?, 'unixepoch') AS time_ist, uid, type, symbol, exchange, ok, cache_hit, latency_ms, upstox_calls, "
                      "ai_generated, action, source, error, horizon, risk FROM events WHERE ts>=? AND ts<? ORDER BY ts", (IST_OFFSET, start, end))

    def export_users(self):
        return self.q("SELECT uid, provider, email, name, COALESCE(role,'standard') AS role, datetime(first_seen+?, 'unixepoch') AS first_seen_ist, "
                      "datetime(last_seen+?, 'unixepoch') AS last_seen_ist, visits, consent_at IS NOT NULL AS consented FROM users ORDER BY last_seen DESC",
                      (IST_OFFSET, IST_OFFSET))
