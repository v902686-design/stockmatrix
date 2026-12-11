import logging

import pytest
from fastapi.testclient import TestClient

from api import API_PREFIX as P
from stockmatrix import inbox, jobs, service
from stockmatrix.cache import Cache
from tests.test_api import BOSS, client, env, sign_in  # noqa: F401  (fixtures)


@pytest.fixture
def box():
    return inbox.Inbox(Cache(":memory:"))


def test_the_same_problem_is_one_ticket_with_a_count(box):
    a = box.report("server", "KeyError: 'close'", "trace", "GET /stocks/{symbol}", now=100)
    b = box.report("server", "KeyError: 'close'", "trace2", "GET /stocks/{symbol}", now=200)
    assert a == b
    t = box.get(a)
    assert t["count"] == 2 and t["first_seen"] == 100 and t["last_seen"] == 200 and t["detail"] == "trace2"
    assert "2 times" in t["summary"]


def test_numbers_in_a_message_do_not_split_tickets(box):
    a = box.report("server", "Timeout after 31 seconds for 'TCS'", "", "x")
    b = box.report("server", "Timeout after 45 seconds for 'INFY'", "", "x")
    assert a == b


def test_different_places_are_different_tickets(box):
    assert box.report("server", "Boom", "", "GET /a") != box.report("server", "Boom", "", "GET /b")


def test_resolved_tickets_reopen_when_the_problem_returns(box):
    t = box.report("job", "Job failed: scan", "", "market_scan")
    box.set_status(t, "resolved")
    assert box.counts() == {"open": 0, "unread": 0, "resolved": 1}
    box.report("job", "Job failed: scan", "", "market_scan")
    c = box.counts()
    assert c["open"] == 1 and c["unread"] == 1 and c["resolved"] == 0


def test_reading_a_ticket_marks_it_read(box):
    t = box.report("server", "Boom", "", "")
    assert box.unread() == 1
    box.get(t)
    assert box.unread() == 0


def test_emails_tokens_and_query_strings_are_removed(box):
    t = box.report("browser", "Failed for asha@example.com", "GET /x?token=abc123 Bearer abcdefghijklmnop eyJhbGciOiJIUzI1.eyJzdWIiOiIxMjM0.sig-ature-here", "https://stockmatrix.in/research?email=a@b.com")
    d = box.get(t)
    blob = d["title"] + d["detail"] + d["where"]
    assert "asha@example.com" not in blob and "a@b.com" not in blob and "abc123" not in blob and "abcdefghijklmnop" not in blob and "eyJ" not in blob


def test_a_flood_of_new_errors_is_capped(box):
    ids = [box.report("browser", f"Distinct problem {chr(97 + i % 26)}{'x' * i}", "", "p", now=1000) for i in range(60)]
    assert sum(1 for i in ids if i) == inbox.MAX_NEW_PER_MIN


def test_list_filters_and_search(box):
    box.report("server", "Alpha failure", "", "GET /a")
    box.report("browser", "Beta failure", "", "page")
    rows, total = box.list("open", "browser")
    assert total == 1 and rows[0]["title"] == "Beta failure"
    assert box.list("open", None, "alpha")[1] == 1
    assert box.list("resolved")[1] == 0


def test_console_errors_are_filed_once_and_not_twice(env):
    inbox.install(lambda: service.cache())
    log = logging.getLogger("stockmatrix.something")
    log.error("The price feed failed")
    try:
        raise ValueError("bad value 7")
    except ValueError as e:
        log.exception("while scanning")
        e._sm_reported = True
        log.error("again", exc_info=(type(e), e, e.__traceback__))               # already reported elsewhere: skipped
    rows, total = inbox.of(service.cache()).list("open")
    titles = sorted(r["title"] for r in rows)
    assert "The price feed failed" in titles and any(t.startswith("ValueError") for t in titles)
    assert total == 2


def test_a_failed_job_becomes_a_ticket_but_a_stop_does_not():
    c = Cache(":memory:")
    j = jobs.JOBS[0]

    def boom(log):
        log("starting")
        raise RuntimeError("feed down")
    jobs.run_now(c, j.id, "manual", fn=boom)
    import time
    t0 = time.time()
    while jobs.running_since(c, j.id) and time.time() - t0 < 5:
        time.sleep(0.02)
    rows, _ = inbox.of(c).list("open")
    assert len(rows) == 1 and rows[0]["source"] == "job" and rows[0]["where"] == j.id
    d = inbox.of(c).get(rows[0]["id"])
    assert "feed down" in d["detail"] and "starting" in d["detail"]


# ------------------------------------------------------------------------------------------------ API
def test_an_unhandled_crash_returns_a_calm_message_and_files_a_ticket(env, monkeypatch):
    from api.main import create_app
    from stockmatrix import core
    monkeypatch.setattr(core, "evaluate", lambda sym, exch="NSE": (_ for _ in ()).throw(KeyError("close")))
    c = TestClient(create_app(init_services=False), raise_server_exceptions=False)
    h = sign_in(c)
    r = c.get(f"{P}/stocks/TCS", headers=h)
    assert r.status_code == 500 and r.json()["error"]["code"] == "server_error"
    assert "KeyError" not in r.text
    boss = sign_in(c, "boss")
    rows = c.get(f"{P}/admin/inbox", headers=boss).json()
    assert rows["counts"]["open"] >= 1
    t = rows["tickets"][0]
    assert t["source"] == "server" and "KeyError" in t["title"] and t["where"] == "GET /stocks/{symbol}"


def test_browser_errors_can_be_reported_without_signing_in(client):
    r = client.post(f"{P}/client-errors", json={"kind": "error", "message": "x is undefined", "stack": "at a.js:1", "page": "https://stockmatrix.in/market?x=1#top"})
    assert r.status_code == 202
    boss = sign_in(client, "boss")
    t = client.get(f"{P}/admin/inbox", headers=boss).json()["tickets"][0]
    assert t["source"] == "browser" and t["title"] == "x is undefined" and "x=1" not in t["where"]


def test_oversized_browser_reports_are_refused(client):
    assert client.post(f"{P}/client-errors", json={"message": "x" * 600}).status_code == 422


def test_only_admins_can_open_the_inbox(client):
    h = sign_in(client, "asha")
    assert client.get(f"{P}/admin/inbox", headers=h).status_code == 403
    assert client.get(f"{P}/me", headers=h).json()["inbox_unread"] == 0


def test_admin_can_read_resolve_and_delete(client):
    client.post(f"{P}/client-errors", json={"message": "Boom", "page": "/a"})
    client.post(f"{P}/client-errors", json={"message": "Bang", "page": "/b"})
    boss = sign_in(client, "boss")
    assert client.get(f"{P}/me", headers=boss).json()["inbox_unread"] == 2
    lst = client.get(f"{P}/admin/inbox", headers=boss).json()
    a, b = lst["tickets"][0]["id"], lst["tickets"][1]["id"]
    got = client.get(f"{P}/admin/inbox/{a}", headers=boss).json()
    assert got["counts"]["unread"] == 1 and "detail" in got["ticket"]
    assert client.put(f"{P}/admin/inbox/{a}/status", json={"status": "resolved"}, headers=boss).json()["counts"] == {"open": 1, "unread": 1, "resolved": 1}
    assert client.put(f"{P}/admin/inbox/{a}/status", json={"status": "weird"}, headers=boss).status_code == 422
    assert client.get(f"{P}/admin/inbox", params={"status": "resolved"}, headers=boss).json()["total"] == 1
    assert client.post(f"{P}/admin/inbox/read-all", headers=boss).json()["counts"]["unread"] == 0
    assert client.post(f"{P}/admin/inbox/clear-resolved", headers=boss).json()["deleted"] == 1
    assert client.delete(f"{P}/admin/inbox/{b}", headers=boss).status_code == 200
    assert client.delete(f"{P}/admin/inbox/{b}", headers=boss).status_code == 404
    assert client.get(f"{P}/admin/inbox/9999", headers=boss).status_code == 404


def test_streamlit_admin_inbox_tab_renders(env):
    from streamlit.testing.v1 import AppTest
    inbox.report(service.cache(), "server", "KeyError: 'close'", "trace line", "GET /stocks/{symbol}")

    def app():
        from stockmatrix import admin_view, service as s
        admin_view.inbox_panel(s.cache())
    # AppTest runs the function in its own process-like scope but shares module state, so the ticket above is visible
    at = AppTest.from_function(app).run()
    assert not at.exception
    assert any("KeyError" in m.value for m in at.markdown)
