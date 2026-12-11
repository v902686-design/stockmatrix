"""Admin inbox: every error the app hits becomes a ticket an admin can read, resolve or delete.

Sources
  server   an unhandled error while answering a request, or anything logged at ERROR level (the server console)
  job      a scheduled job that failed
  browser  an error in a visitor's browser console (reported by the web app)
  data     an outside data source stopped working or changed its layout (sourcehealth.py), copied to email / Telegram / webhook

The same problem is ONE ticket: it counts how many times it happened and when it was last seen, instead of
filling the inbox with copies.  A resolved ticket re-opens by itself if the problem comes back.
Tickets never hold emails, tokens or query strings: those are removed before anything is saved.
"""
import hashlib
import logging
import re
import threading
import time
import traceback
from collections import deque

SOURCES = ("server", "job", "browser", "data")
STATUSES = ("open", "resolved")
KEEP = 500                      # newest tickets kept; the oldest resolved ones go first
MAX_NEW_PER_MIN = 20            # a flood of different errors cannot swamp the database
MAX_WRITES_PER_MIN = 120

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_JWT = re.compile(r"eyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]*")
_BEARER = re.compile(r"(?i)bearer\s+[\w.~+/=-]{8,}")
_SECRET = re.compile(r"\b[A-Za-z0-9_\-]{40,}\b")
_QUERY = re.compile(r"\?[^\s\"'<>)]*")
_NUM = re.compile(r"\b\d+(\.\d+)?\b|0x[0-9a-fA-F]+")
_QUOTED = re.compile(r"'[^']*'|\"[^\"]*\"")


def clean(text, limit=2000):
    """Remove anything personal or secret, then cut to length."""
    s = str(text or "")
    for rx, to in ((_JWT, "[token]"), (_BEARER, "Bearer [token]"), (_EMAIL, "[email]"), (_QUERY, ""), (_SECRET, "[secret]")):
        s = rx.sub(to, s)
    return s[:limit]


def describe(exc, frames=6):
    """A short technical summary of an exception: the last few frames and the error line."""
    tb = traceback.extract_tb(exc.__traceback__)[-frames:]
    lines = []
    for f in tb:
        path = f.filename.replace("\\", "/")
        for marker in ("/stockmatrix/", "/api/", "/site-packages/"):
            if marker in path:
                path = path[path.rindex(marker) + 1:]
                break
        lines.append(f"{path}:{f.lineno} in {f.name}")
    lines.append(f"{type(exc).__name__}: {exc}")
    return "\n".join(lines)


def _fingerprint(source, title, where):
    shape = _NUM.sub("N", _QUOTED.sub("'…'", title or ""))[:160]
    return hashlib.sha1(f"{source}|{shape}|{where}".encode()).hexdigest()[:16]


class Inbox:
    def __init__(self, cache):
        self._db, self._lock = cache._db, cache._db_lock
        self._writes, self._news = deque(), deque()
        with self._lock:
            self._db.execute("""CREATE TABLE IF NOT EXISTS tickets (
                id INTEGER PRIMARY KEY AUTOINCREMENT, fingerprint TEXT UNIQUE NOT NULL, source TEXT NOT NULL, severity TEXT NOT NULL DEFAULT 'error',
                title TEXT NOT NULL, place TEXT NOT NULL DEFAULT '', detail TEXT NOT NULL DEFAULT '', count INTEGER NOT NULL DEFAULT 1,
                first_seen REAL NOT NULL, last_seen REAL NOT NULL, status TEXT NOT NULL DEFAULT 'open', unread INTEGER NOT NULL DEFAULT 1,
                resolved_at REAL)""")
            self._db.execute("CREATE INDEX IF NOT EXISTS tickets_status ON tickets (status, last_seen)")
            self._db.commit()

    @staticmethod
    def _trim(q, now, secs=60):
        while q and now - q[0] > secs:
            q.popleft()

    def report(self, source, title, detail="", where="", severity="error", now=None):
        """Record one occurrence.  Returns the ticket id, or None when rate-limited."""
        now = now or time.time()
        if source not in SOURCES:
            source = "server"
        title = clean(title, 160).strip().splitlines()[0] if clean(title, 160).strip() else "Unknown error"
        where, detail = clean(where, 160), clean(detail, 3000)
        fp = _fingerprint(source, title, where)
        with self._lock:
            self._trim(self._writes, now)
            if len(self._writes) >= MAX_WRITES_PER_MIN:
                return None
            row = self._db.execute("SELECT id, status FROM tickets WHERE fingerprint=?", (fp,)).fetchone()
            if row:
                self._db.execute("UPDATE tickets SET count=count+1, last_seen=?, unread=1, detail=CASE WHEN ?<>'' THEN ? ELSE detail END, "
                                 "status='open', resolved_at=NULL WHERE id=?", (now, detail, detail, row[0]))
                tid = row[0]
            else:
                self._trim(self._news, now)
                if len(self._news) >= MAX_NEW_PER_MIN:
                    return None
                self._news.append(now)
                cur = self._db.execute("INSERT INTO tickets (fingerprint, source, severity, title, place, detail, first_seen, last_seen) VALUES (?,?,?,?,?,?,?,?)",
                                       (fp, source, severity, title, where, detail, now, now))
                tid = cur.lastrowid
                self._db.execute("DELETE FROM tickets WHERE id IN (SELECT id FROM tickets ORDER BY (status='open'), last_seen DESC LIMIT -1 OFFSET ?)", (KEEP,))
            self._writes.append(now)
            self._db.commit()
        return tid

    # ------------------------------------------------------------------ reading
    _COLS = "id, source, severity, title, place, detail, count, first_seen, last_seen, status, unread, resolved_at"

    @staticmethod
    def _dict(r):
        d = dict(zip(("id", "source", "severity", "title", "where", "detail", "count", "first_seen", "last_seen", "status", "unread", "resolved_at"), r))
        d["unread"] = bool(d["unread"])
        d["summary"] = summarize(d)
        return d

    def list(self, status="open", source=None, q="", limit=25, offset=0):
        where, args = [], []
        if status in STATUSES:
            where.append("status=?"); args.append(status)
        if source in SOURCES:
            where.append("source=?"); args.append(source)
        if q.strip():
            where.append("(title LIKE ? OR place LIKE ? OR detail LIKE ?)"); args += [f"%{q.strip()}%"] * 3
        w = (" WHERE " + " AND ".join(where)) if where else ""
        with self._lock:
            total = self._db.execute(f"SELECT COUNT(*) FROM tickets{w}", args).fetchone()[0]
            rows = self._db.execute(f"SELECT {self._COLS} FROM tickets{w} ORDER BY last_seen DESC, id DESC LIMIT ? OFFSET ?", [*args, limit, offset]).fetchall()
        out = []
        for r in rows:
            d = self._dict(r)
            d["detail"] = d["detail"][:240]               # the list shows a preview; open a ticket for the whole thing
            out.append(d)
        return out, total

    def counts(self):
        with self._lock:
            o, u, r = self._db.execute("SELECT COALESCE(SUM(status='open'),0), COALESCE(SUM(unread=1 AND status='open'),0), COALESCE(SUM(status='resolved'),0) FROM tickets").fetchone()
        return {"open": o, "unread": u, "resolved": r}

    def unread(self):
        return self.counts()["unread"]

    def get(self, tid, mark_read=True):
        with self._lock:
            r = self._db.execute(f"SELECT {self._COLS} FROM tickets WHERE id=?", (tid,)).fetchone()
            if r and mark_read:
                self._db.execute("UPDATE tickets SET unread=0 WHERE id=?", (tid,))
                self._db.commit()
        return self._dict(r) if r else None

    # ------------------------------------------------------------------ changing
    def set_status(self, tid, status):
        if status not in STATUSES:
            return False
        with self._lock:
            cur = self._db.execute("UPDATE tickets SET status=?, unread=0, resolved_at=? WHERE id=?", (status, time.time() if status == "resolved" else None, tid))
            self._db.commit()
        return cur.rowcount > 0

    def mark_all_read(self):
        with self._lock:
            self._db.execute("UPDATE tickets SET unread=0")
            self._db.commit()

    def delete(self, tid):
        with self._lock:
            cur = self._db.execute("DELETE FROM tickets WHERE id=?", (tid,))
            self._db.commit()
        return cur.rowcount > 0

    def clear_resolved(self):
        with self._lock:
            cur = self._db.execute("DELETE FROM tickets WHERE status='resolved'")
            self._db.commit()
        return cur.rowcount


def summarize(t):
    """One plain-language line: what happened, where, how often."""
    kind = {"server": "The server hit an error", "job": "A scheduled job failed", "browser": "A browser reported an error",
            "data": "A data source needs attention"}.get(t["source"], "An error")
    where = f" ({t['where']})" if t["where"] else ""
    times = "once" if t["count"] == 1 else f"{t['count']} times"
    return f"{kind}{where}. Seen {times}."


# ---------------------------------------------------------------------------------------------- module helpers
_make_lock = threading.Lock()


def of(cache):
    with _make_lock:
        inb = getattr(cache, "_inbox", None)
        if inb is None:
            inb = cache._inbox = Inbox(cache)
        return inb


def report(cache, source, title, detail="", where="", severity="error"):
    """Never raises: reporting a problem must not cause another one."""
    try:
        return of(cache).report(source, title, detail, where, severity)
    except Exception:
        return None


class _Handler(logging.Handler):
    """Sends everything logged at ERROR or above (the server console) to the inbox."""

    def __init__(self, get_cache):
        super().__init__(level=logging.ERROR)
        self.get_cache = get_cache

    def emit(self, record):
        try:
            if record.name.startswith(("uvicorn.access", "stockmatrix.inbox")):
                return
            ex = record.exc_info[1] if record.exc_info else None
            if ex is not None and getattr(ex, "_sm_reported", False):           # already ticketed where it happened
                return
            cache = self.get_cache()
            if cache is None:
                return
            title = f"{type(ex).__name__}: {ex}" if ex is not None else record.getMessage()
            detail = describe(ex) if ex is not None else record.getMessage()
            report(cache, "server", title, detail, record.name)
        except Exception:
            pass


_handler = None


def install(get_cache):
    """Start collecting console errors.  Safe to call again: it only swaps where tickets are stored."""
    global _handler
    if _handler is None:
        _handler = _Handler(get_cache)
        for name in ("", "uvicorn"):                              # uvicorn does not pass its messages on to the root logger
            logging.getLogger(name).addHandler(_handler)
    else:
        _handler.get_cache = get_cache
