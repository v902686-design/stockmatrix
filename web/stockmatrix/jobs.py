"""Scheduled jobs: one registry, one background scheduler, state kept in the cache database so it survives restarts.

Each job has a switch (default ON), a schedule in Indian time, a last-run record and a short log.  The scheduler is a single daemon
thread inside the app process; start(cache) is idempotent.  Set SCHEDULER=0 to keep it off (for example on a second web instance,
or while developing).  The Admin tab "Scheduled jobs" shows and controls everything here.

Adding a job: write a function run(log) and add one Job(...) to JOBS below.
"""
import os
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
FOREVER = 10 * 365 * 86400
RUN_MAX = 6 * 3600           # a "running" marker older than this is treated as a crashed run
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
    return "Golden crossover, momentum, 200-day reclaim and early reversal lists refreshed."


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


JOBS = [
    Job("market_scan", "Market scan", "Golden crossover, momentum breakout, 200-day reclaim and early reversal lists, from one daily-candle fetch per company. Needs the sector index.",
        (0, 1, 2, 3, 4), 16, 30, 20, _market_scan),
    Job("garp_scan", "GARP scan", "Runs daily before the market opens: refreshes each company's fundamental checks when they are over 3 days old, then rebuilds the quality-at-a-reasonable-price list and its value-trap rejects. The market scan reuses these checks for its fundamental score, so nothing is fetched twice. Resumable; the first run takes a while.",
        (0, 1, 2, 3, 4, 5, 6), 7, 0, 20, _garp_scan),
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


def running_since(cache, job_id):
    r = cache.get(_k(job_id, "running"))
    return r["since"] if r else None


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
        if job_id in _local_running or (since and time.time() - since < RUN_MAX):
            return False
        _local_running.add(job_id)
        cache.set(_k(job_id, "running"), {"since": time.time(), "source": source}, RUN_MAX)
    t = threading.Thread(target=_execute, args=(cache, job, source, fn, at), daemon=True, name=f"job-{job_id}")
    t.start()
    return t


def _execute(cache, job, source, fn=None, at=None):
    started = at or time.time()
    lines = []

    def log(msg):
        lines.append(f"{datetime.now(IST):%H:%M:%S}  {msg}")
        del lines[:-LOG_KEEP]
        if len(lines) % 10 == 0:
            cache.set(_k(job.id, "log"), lines, FOREVER)
    ok, msg = True, ""
    try:
        msg = (fn or job.run)(log) or "Done."
    except JobError as e:
        ok, msg = False, str(e)
    except BaseException as e:                                            # a job must never take the scheduler down
        ok, msg = False, f"{type(e).__name__}: {e}"[:300]
    finally:
        cache.set(_k(job.id, "log"), lines, FOREVER)
        cache.set(_k(job.id, "last"), {"started": started, "finished": max(time.time(), started), "ok": ok, "message": msg, "source": source}, FOREVER)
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
                    "running": running_since(cache, j.id), "last": last_run(cache, j.id), "next": nxt.timestamp() if nxt else None})
    return out
