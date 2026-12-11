import time
from datetime import datetime

from stockmatrix import jobs
from stockmatrix.cache import Cache

J = jobs.BY_ID["market_scan"]            # weekdays 16:30 IST, 20h catch-up
W = jobs.BY_ID["sector_index"]           # Sundays 08:00 IST, 48h catch-up


def ist(y, m, d, h, mi=0):
    return datetime(y, m, d, h, mi, tzinfo=jobs.IST)


def wait(cache, jid, secs=5):
    t0 = time.time()
    while jobs.running_since(cache, jid) and time.time() - t0 < secs:
        time.sleep(0.02)


def test_jobs_default_on_and_the_switch_persists():
    c = Cache(":memory:")
    assert all(jobs.is_enabled(c, j.id) for j in jobs.JOBS)
    jobs.set_enabled(c, J.id, False)
    assert not jobs.is_enabled(c, J.id) and jobs.is_enabled(c, W.id)
    jobs.set_enabled(c, J.id, True)
    assert jobs.is_enabled(c, J.id)


def test_schedule_slots_follow_weekdays_in_indian_time():
    fri = ist(2026, 11, 20, 17)                              # Friday 5 pm: today's 4:30 pm slot has passed
    assert jobs.last_slot(J, fri) == ist(2026, 11, 20, 16, 30)
    assert jobs.next_slot(J, fri) == ist(2026, 11, 23, 16, 30)       # next is Monday, the weekend is skipped
    assert jobs.last_slot(J, ist(2026, 11, 22, 12)) == ist(2026, 11, 20, 16, 30)
    assert jobs.next_slot(W, fri) == ist(2026, 11, 22, 8, 0)
    assert jobs.schedule_text(J) == "Weekdays at 16:30 IST" and jobs.schedule_text(W) == "Sun at 08:00 IST"


def test_due_logic_runs_once_per_slot_and_catches_up_only_briefly():
    now = ist(2026, 11, 20, 17)
    slot = ist(2026, 11, 20, 16, 30).timestamp()
    assert jobs.is_due(J, now, None)                                  # never run, slot just passed
    assert not jobs.is_due(J, now, slot + 5)                          # already started for this slot
    assert jobs.is_due(J, now, slot - 86400)                          # last started yesterday
    assert not jobs.is_due(J, ist(2026, 11, 22, 18), None)            # Sunday evening: Friday's slot is too old to catch up


def test_tick_starts_due_jobs_records_the_result_and_does_not_repeat():
    c = Cache(":memory:")
    calls = []
    now = ist(2026, 11, 20, 17)
    started = jobs.tick(c, now, jobs=[J], fn=lambda log: (calls.append(1), log("hello"))[0] or "ok")
    assert started == [J.id]
    wait(c, J.id)
    last = jobs.last_run(c, J.id)
    assert last["ok"] and last["source"] == "schedule" and "hello" in " ".join(jobs.log_lines(c, J.id))
    assert jobs.tick(c, now, jobs=[J], fn=lambda log: calls.append(1)) == [] and len(calls) == 1
    assert jobs.scheduler_alive(c)


def test_a_switched_off_job_does_not_run_and_a_failure_is_recorded():
    c = Cache(":memory:")
    jobs.set_enabled(c, J.id, False)
    assert jobs.tick(c, ist(2026, 11, 20, 17), jobs=[J], fn=lambda log: "x") == []
    jobs.set_enabled(c, J.id, True)

    def boom(log):
        raise jobs.JobError("token expired")
    jobs.tick(c, ist(2026, 11, 20, 17), jobs=[J], fn=boom)
    wait(c, J.id)
    last = jobs.last_run(c, J.id)
    assert last["ok"] is False and last["message"] == "token expired"
    assert jobs.status(c)[0]["last"]["ok"] is False


def test_run_now_refuses_a_second_copy_while_running():
    c = Cache(":memory:")
    import threading
    gate = threading.Event()
    t = jobs.run_now(c, J.id, "manual", fn=lambda log: gate.wait(5) and "ok")
    assert t and jobs.running_since(c, J.id)
    assert jobs.run_now(c, J.id, "manual", fn=lambda log: "x") is False
    gate.set()
    wait(c, J.id)
    assert jobs.last_run(c, J.id)["source"] == "manual" and not jobs.running_since(c, J.id)


def test_status_reports_next_run_only_when_on():
    c = Cache(":memory:")
    s = {x["id"]: x for x in jobs.status(c, ist(2026, 11, 20, 17))}
    assert s[J.id]["enabled"] and s[J.id]["next"] == ist(2026, 11, 23, 16, 30).timestamp()
    jobs.set_enabled(c, J.id, False)
    assert {x["id"]: x for x in jobs.status(c, ist(2026, 11, 20, 17))}[J.id]["next"] is None


def test_scheduler_can_be_disabled_by_env(monkeypatch):
    monkeypatch.setenv("SCHEDULER", "0")
    assert jobs.start(Cache(":memory:")) is False


def test_garp_job_runs_every_day_before_the_market_scan_so_the_scan_can_reuse_its_fundamentals():
    from stockmatrix import jobs
    j, m = jobs.BY_ID["garp_scan"], jobs.BY_ID["market_scan"]
    assert j.days == (0, 1, 2, 3, 4, 5, 6) and (j.hour, j.minute) < (m.hour, m.minute)


# ---- a run that dies with the app must not show "Running" forever; an admin can always stop a job
def test_a_run_whose_app_died_is_marked_interrupted_not_running():
    c = Cache(":memory:")
    old = time.time() - jobs.STALE - 60                      # marker left behind by a process that was killed, no heartbeat since
    c.set(jobs._k(J.id, "running"), {"since": old - 3600, "beat": old, "source": "schedule", "token": "dead"}, 3600)
    assert jobs.running_since(c, J.id) is None               # cleaned up on first look
    last = jobs.last_run(c, J.id)
    assert last["ok"] is False and "Interrupted" in last["message"]
    assert jobs.run_now(c, J.id, fn=lambda log: "ok")        # and it can be started again straight away
    wait(c, J.id)
    assert jobs.last_run(c, J.id)["ok"] is True


def test_old_markers_without_a_heartbeat_are_also_cleaned_up():
    c = Cache(":memory:")
    c.set(jobs._k(J.id, "running"), {"since": time.time() - 3 * 3600, "source": "manual"}, 3600)      # written by the previous version
    assert jobs.status(c)[0]["running"] is None or jobs.running_since(c, J.id) is None


def test_a_live_run_keeps_a_fresh_heartbeat_and_stop_ends_it():
    c = Cache(":memory:")
    started, release = [], []

    def work(log):
        started.append(1)
        for _ in range(300):
            log("working")
            time.sleep(0.02)
            if release:
                return "finished"
        return "finished"
    assert jobs.run_now(c, J.id, fn=work)
    t0 = time.time()
    while not started and time.time() - t0 < 3:
        time.sleep(0.01)
    assert jobs.running_since(c, J.id) and jobs.last_beat(c, J.id) >= time.time() - 5
    assert jobs.stop(c, J.id) is True
    assert jobs.running_since(c, J.id) is None and jobs.last_run(c, J.id)["message"] == "Stopped by an admin."
    t0 = time.time()
    while J.id in jobs._local_running and time.time() - t0 < 5:     # the worker notices the marker is gone and ends itself
        time.sleep(0.02)
    assert J.id not in jobs._local_running
    assert jobs.last_run(c, J.id)["message"] == "Stopped by an admin."
    assert jobs.stop(c, J.id) is False                                # nothing left to stop
