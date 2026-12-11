"""Scheduled jobs: one registry, one background scheduler, state kept in the cache database so it survives restarts.

Each job has a switch (default ON), a schedule in Indian time, a last-run record and a short log.  The scheduler is a single daemon
thread inside the app process; start(cache) is idempotent.  Set SCHEDULER=0 to keep it off (for example on a second web instance,
or while developing).  The Admin tab "Scheduled jobs" shows and controls everything here.

Adding a job: write a function run(log) and add one Job(...) to JOBS below.
"""
import os
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from . import inbox

IST = ZoneInfo("Asia/Kolkata")
FOREVER = 10 * 365 * 86400
RUN_MAX = 6 * 3600           # the longest a run may last (the marker expires after this)
BEAT = 15                    # a running job writes a heartbeat this often (seconds)
STALE = 600                  # no heartbeat for this long (10 min) = the app stopped mid-run: the job is marked interrupted
TICK = 30
LOG_KEEP = 80
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


@dataclass(frozen=True)
class Job:
    id: str
    title: str
    about: str
    days: tuple            # 0 = Monday
    hour: int
    minute: int
    catch_up_h: int        # if the app was down at the slot, still run when it is back within this many hours
    run: callable          # run(log) -> short result text; raise to fail


class JobError(Exception):
    pass


# ----------------------------------------------------------------------------- the jobs
def _client_and_cache():
    from . import service
    c = service.provider.client()
    if c is None:
        raise JobError("Live market data is not configured (no token), so this job cannot run.")
    return c, service.cache()


def _market_scan(log):
    from . import crossscan
    client, cache = _client_and_cache()
    try:
        crossscan.scan(client, cache, log=log)
    except SystemExit as e:                       # the scan stops this way on an invalid token
        raise JobError(str(e).strip() or "stopped")
    return "Golden crossover, momentum, higher-top higher-bottom, 200-day reclaim, early reversal and volume gainer lists refreshed."


def _sector_refresh(log):
    from . import sectorindex
    client, cache = _client_and_cache()
    try:
        sectorindex.build(client, cache, log=log)
    except SystemExit as e:
        raise JobError(str(e).strip() or "stopped")
    return "Sector index refreshed."


def _garp_scan(log):
    from . import garp, sectorindex
    from . import service
    cache = service.cache()
    if not sectorindex.load_index(cache):
        raise JobError("The sector index is not built yet. Run the sector index refresh first.")
    try:
        out = garp.scan(cache, log=log)
    except SystemExit as e:
        raise JobError(str(e).strip() or "stopped")
    return f"Quality-at-a-reasonable-price list refreshed: {len((out or {}).get('picks', []))} qualifying, {len((out or {}).get('rejected', []))} rejected."


def _source_check(log):
    from . import service, sourcehealth
    service.cache()
    res = sourcehealth.run_checks(log=log, client=service.provider.client())
    bad = [s for s, (good, _) in res.items() if not good]
    if not bad:
        return "All data sources OK: " + ", ".join(res) + "."
    return "Problem found with " + ", ".join(bad) + ". An alert is in the Inbox (and sent to email / Telegram / webhook if set up)."


JOBS = [
    Job("market_scan", "Market scan", "Golden crossover, momentum breakout, higher top higher bottom, 200-day reclaim, early reversal and volume gainer lists, from one daily-candle fetch per company. Needs the sector index.",
        (0, 1, 2, 3, 4), 16, 30, 20, _market_scan),
    Job("garp_scan", "GARP scan", "Runs daily before the market opens: refreshes each company's fundamental checks when they are over 3 days old, then rebuilds the quality-at-a-reasonable-price list and its value-trap rejects. The market scan reuses these checks for its fundamental score, so nothing is fetched twice. Resumable; the first run takes a while.",
        (0, 1, 2, 3, 4, 5, 6), 7, 0, 20, _garp_scan),
    Job("source_check", "Data source check", "Loads three known-good companies from each outside source and checks every part the app reads is still there. "
        "A missing part (the site changed its layout), a refusal or an outage raises an Inbox alert, copied to email / Telegram / webhook when set up.",
        (0, 1, 2, 3, 4, 5, 6), 6, 30, 20, _source_check),
    Job("sector_index", "Sector index refresh", "Sector, industry, P/E and market cap for every listed company (feeds the Sectors tab and the size groups).",
        (6,), 8, 0, 48, _sector_refresh),
]
BY_ID = {j.id: j for j in JOBS}


# ----------------------------------------------------------------------------- state
def _k(job_id, what):
    return f"job:{job_id}:{what}"


def is_enabled(cache, job_id):
    v = cache.get(_k(job_id, "enabled"))
    return True if v is None else bool(v)             # ON by default


def set_enabled(cache, job_id, on):
    cache.set(_k(job_id, "enabled"), bool(on), FOREVER)


def last_run(cache, job_id):
    return cache.get(_k(job_id, "last"))


def _marker(cache, job_id):
    return cache.get(_k(job_id, "running"))


def reap(cache, job_id):
    """If a job is marked running but has stopped sending heartbeats (the app was closed or crashed mid-run), record it as interrupted and
    clear the marker, so it never shows 'Running' for hours.  Returns True if it cleaned one up."""
    m = _marker(cache, job_id)
    if m and time.time() - m.get("beat", m["since"]) > STALE:
        cache.set(_k(job_id, "last"), {"started": m["since"], "finished": time.time(), "ok": False, "source": m.get("source", "schedule"),
                                       "message": "Interrupted: the app stopped while this job was running. Run it again."}, FOREVER)
        cache.delete(_k(job_id, "running"))
        return True
    return False


def running_since(cache, job_id):
    reap(cache, job_id)
    r = _marker(cache, job_id)
    return r["since"] if r else None


def last_beat(cache, job_id):
    r = _marker(cache, job_id)
    return (r.get("beat", r["since"]) if r else None)


def stop(cache, job_id):
    """Admin 'Stop': clear the running marker and record the run as stopped.  A job still alive in some process notices the marker is gone
    the next time it logs and ends itself.  Returns True if something was running."""
    m = _marker(cache, job_id)
    if not m:
        return False
    cache.set(_k(job_id, "last"), {"started": m["since"], "finished": time.time(), "ok": False, "source": m.get("source", "manual"),
                                   "message": "Stopped by an admin."}, FOREVER)
    cache.delete(_k(job_id, "running"))
    return True


def log_lines(cache, job_id):
    return cache.get(_k(job_id, "log")) or []


# ----------------------------------------------------------------------------- schedule maths
def last_slot(job, now):
    """The most recent scheduled moment at or before `now` (aware datetime), or None."""
    for back in range(0, 8):
        d = (now - timedelta(days=back)).astimezone(IST).replace(hour=job.hour, minute=job.minute, second=0, microsecond=0)
        if d.weekday() in job.days and d <= now:
            return d
    return None


def next_slot(job, now):
    for ahead in range(0, 8):
        d = (now + timedelta(days=ahead)).astimezone(IST).replace(hour=job.hour, minute=job.minute, second=0, microsecond=0)
        if d.weekday() in job.days and d > now:
            return d
    return None


def is_due(job, now, last_started):
    """Run when the latest slot has passed, this job has not started since, and the slot is not older than the catch-up window."""
    slot = last_slot(job, now)
    if slot is None or now - slot > timedelta(hours=job.catch_up_h):
        return False
    return last_started is None or last_started < slot.timestamp()


def schedule_text(job):
    d = job.days
    days = "Every day" if len(d) == 7 else "Weekdays" if d == (0, 1, 2, 3, 4) else ", ".join(DAYS[i] for i in d)
    return f"{days} at {job.hour:02d}:{job.minute:02d} IST"


# ----------------------------------------------------------------------------- running
_lock = threading.Lock()
_local_running = set()


def run_now(cache, job_id, source="manual", fn=None, at=None):
    """Start the job in a background thread.  False if it is already running."""
    job = BY_ID.get(job_id)
    if job is None:
        return False
    with _lock:
        since = running_since(cache, job_id)
        if job_id in _local_running or since:           # still running, or a stopped run is still winding down in this process
            return False
        _local_running.add(job_id)
        token = uuid.uuid4().hex
        now = time.time()
        cache.set(_k(job_id, "running"), {"since": now, "beat": now, "source": source, "token": token}, RUN_MAX)
    t = threading.Thread(target=_execute, args=(cache, job, source, fn, at, token), daemon=True, name=f"job-{job_id}")
    t.start()
    return t


def _execute(cache, job, source, fn=None, at=None, token=None):
    started = at or time.time()
    lines, done, last_flush, last_check = [], threading.Event(), [time.time()], [0.0]
    mine = lambda m: bool(m) and m.get("token") == token

    def alive():
        """True while our running marker is still there (an admin 'Stop' removes it)."""
        return token is None or mine(_marker(cache, job.id))

    def beat():                                       # heartbeat: proves the job is really running, even when it is quiet for a minute
        while not done.wait(BEAT):
            m = _marker(cache, job.id)
            if mine(m):
                cache.set(_k(job.id, "running"), {**m, "beat": time.time()}, RUN_MAX)
    threading.Thread(target=beat, daemon=True, name=f"beat-{job.id}").start()

    def log(msg):
        lines.append(f"{datetime.now(IST):%H:%M:%S}  {msg}")
        del lines[:-LOG_KEEP]
        if time.time() - last_flush[0] > 3:           # keep the saved log fresh, not just every 10th line
            last_flush[0] = time.time()
            cache.set(_k(job.id, "log"), lines, FOREVER)
        if time.time() - last_check[0] > 1:
            last_check[0] = time.time()
            if not alive():
                raise JobError("Stopped by an admin.")
    ok, msg, crash = True, "", ""
    try:
        msg = (fn or job.run)(log) or "Done."
    except JobError as e:
        ok, msg = False, str(e)
        crash = msg
    except BaseException as e:                                            # a job must never take the scheduler down
        ok, msg = False, f"{type(e).__name__}: {e}"[:300]
        crash = inbox.describe(e) if isinstance(e, Exception) else msg
    finally:
        done.set()
        if not ok and msg != "Stopped by an admin.":
            inbox.report(cache, "job", f"Job failed: {job.title}", (crash or msg) + "\n\nLast log lines:\n" + "\n".join(lines[-8:]), job.id)
        cache.set(_k(job.id, "log"), lines, FOREVER)
        m = _marker(cache, job.id)
        if token is None or mine(m) or m is None:     # a run that was stopped keeps its 'Stopped by an admin' record
            stopped = token is not None and m is None
            if not (stopped and (cache.get(_k(job.id, "last")) or {}).get("message") == "Stopped by an admin."):
                cache.set(_k(job.id, "last"), {"started": started, "finished": max(time.time(), started), "ok": ok, "message": msg, "source": source}, FOREVER)
        if mine(m):
            cache.delete(_k(job.id, "running"))
        with _lock:
            _local_running.discard(job.id)


def tick(cache, now=None, jobs=None, fn=None):
    """One scheduler pass: start every enabled job that is due.  Returns the ids started."""
    now = now or datetime.now(IST)
    cache.set("jobs:heartbeat", time.time(), 3600)
    started = []
    for job in (jobs or JOBS):
        if not is_enabled(cache, job.id):
            continue
        last = last_run(cache, job.id)
        if is_due(job, now, last["started"] if last else None) and run_now(cache, job.id, "schedule", fn, now.timestamp()):
            started.append(job.id)
    return started


_started = False


def start(cache):
    """Start the scheduler thread once per process.  Returns True if it is (now) running here."""
    global _started
    if os.environ.get("SCHEDULER", "1") == "0":
        return False
    with _lock:
        if _started:
            return True
        _started = True

    def loop():
        while True:
            try:
                tick(cache)
            except Exception:
                pass
            time.sleep(TICK)
    threading.Thread(target=loop, daemon=True, name="scheduler").start()
    return True


def scheduler_alive(cache):
    hb = cache.get("jobs:heartbeat")
    return hb is not None and time.time() - hb < 4 * TICK


def status(cache, now=None):
    now = now or datetime.now(IST)
    out = []
    for j in JOBS:
        on = is_enabled(cache, j.id)
        nxt = next_slot(j, now) if on else None
        out.append({"id": j.id, "title": j.title, "about": j.about, "schedule": schedule_text(j), "enabled": on,
                    "running": running_since(cache, j.id), "beat": last_beat(cache, j.id), "last": last_run(cache, j.id), "next": nxt.timestamp() if nxt else None})
    return out
