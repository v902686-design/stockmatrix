import pytest
import requests

from stockmatrix import core, inbox, jobs, notify, sourcehealth as sh
from stockmatrix.cache import Cache


@pytest.fixture
def cache(monkeypatch):
    for k in ("ALERT_EMAIL_TO", "ALERT_SMTP_HOST", "ALERT_TELEGRAM_BOT_TOKEN", "ALERT_TELEGRAM_CHAT_ID", "ALERT_WEBHOOK_URL"):
        monkeypatch.delenv(k, raising=False)
    c = Cache(":memory:")
    sh.reset()
    sh.install(lambda: c)
    sent = []
    monkeypatch.setattr(notify, "send", lambda subject, text, sync=False: sent.append((subject, text)) or {})
    c.sent = sent
    yield c
    sh.reset()
    sh.install(lambda: None)


def _data_tickets(c):
    return inbox.of(c).list("all", "data")[0]


def test_one_odd_page_is_not_an_alert_but_two_are(cache):
    assert not sh.fail("screener", "layout", "Missing: balance sheet", "X", now=1000)
    assert sh.fail("screener", "layout", "Missing: balance sheet", "Y", now=1010)
    t = _data_tickets(cache)
    assert len(t) == 1 and "layout changed" in t[0]["title"] and "parse_screener" in inbox.of(cache).get(t[0]["id"])["detail"]
    assert len(cache.sent) == 1 and "screener.in" in cache.sent[0][0]


def test_network_blips_need_more_and_a_success_clears_them(cache):
    for i in range(4):
        assert not sh.fail("yahoo", "network", "Timeout", now=1000 + i)
    sh.ok("yahoo", now=1005)
    assert not sh.fail("yahoo", "network", "Timeout", now=1006)
    assert not cache.sent


def test_no_repeat_alert_until_the_reminder_and_recovery_resolves_the_ticket(cache):
    for i in range(5):
        sh.fail("upstox", "network", "HTTP 503", now=1000 + i)
    for i in range(5):
        sh.fail("upstox", "network", "HTTP 503", now=2000 + i)
    assert len(cache.sent) == 1
    sh.fail("upstox", "network", "HTTP 503", now=1004 + sh.REMIND + 1)
    assert len(cache.sent) == 2
    sh.ok("upstox", now=1004 + sh.REMIND + 2)
    assert cache.sent[-1][0].startswith("Recovered")
    assert _data_tickets(cache)[0]["status"] == "resolved"
    assert sh.status()[2]["status"] == "ok"


def test_force_alerts_at_once_and_state_survives_a_restart(cache):
    assert sh.fail("screener_pe", "empty", "no P/E history", "daily check", force=True)
    sh.reset()
    sh.install(lambda: cache)
    s = {x["id"]: x for x in sh.status()}["screener_pe"]
    assert s["status"] == "failing" and s["last_kind"] == "empty"


def test_screener_missing_names_the_parts():
    good = {"top": {"Market Cap": [1], "Current Price": [2]}, "pl": {"Sales": [1], "Net Profit": [2]}, "bs": {"Total Assets": [1]},
            "q": {"Sales": [1]}, "qh": list("abcdefgh"), "cf": {"x": [1]}, "ratios": {"ROCE %": [1]}, "sh": {"Promoters": [1]}, "cls": {"sector": "IT"}}
    assert sh.screener_missing(good) == [] and sh.screener_missing(good, strict=True) == []
    bad = dict(good, bs={}, top={"Something": [1]})
    miss = sh.screener_missing(bad)
    assert any("top-ratios" in m for m in miss) and not any("balance sheet" in m for m in miss)      # some companies have no balance sheet table
    assert any("balance sheet" in m for m in sh.screener_missing(bad, strict=True))


class _R:
    def __init__(self, code, text=""):
        self.status_code, self.text = code, text


@pytest.mark.parametrize("code,text,kind", [
    (200, "<html>new design</html>", "layout"),
    (200, "<title>Just a moment...</title>", "blocked"),
    (403, "", "blocked"),
    (500, "", "network"),
])
def test_get_screener_reports_why_a_page_failed(cache, monkeypatch, code, text, kind):
    monkeypatch.setattr(core.requests, "get", lambda *a, **k: _R(code, text))
    monkeypatch.setattr(core.time, "sleep", lambda s: None)
    assert core._get_screener("TCS", "consolidated/") == (None, None)
    st = {x["id"]: x for x in sh.status()}["screener"]
    assert st["last_kind"] == kind


def test_unknown_company_is_not_a_fault(cache, monkeypatch):
    monkeypatch.setattr(core.requests, "get", lambda *a, **k: _R(404))
    core._get_screener("NOSUCH", "")
    assert {x["id"]: x for x in sh.status()}["screener"]["last_fail"] is None


def test_network_error_is_reported(cache, monkeypatch):
    def boom(*a, **k):
        raise requests.ConnectionError("down")
    monkeypatch.setattr(core.requests, "get", boom)
    monkeypatch.setattr(core.time, "sleep", lambda s: None)
    core._get_screener("TCS", "")
    assert {x["id"]: x for x in sh.status()}["screener"]["last_kind"] == "network"


def test_webhook_shapes():
    assert "data" in notify.webhook_payload("https://ntfy.sh/my-topic", "S", "T")
    assert "content" in notify.webhook_payload("https://discord.com/api/webhooks/1/x", "S", "T")["json"]
    assert "text" in notify.webhook_payload("https://hooks.slack.com/services/x", "S", "T")["json"]


def test_channels_follow_the_environment(monkeypatch):
    for k in ("ALERT_EMAIL_TO", "ALERT_SMTP_HOST", "ALERT_TELEGRAM_BOT_TOKEN", "ALERT_TELEGRAM_CHAT_ID", "ALERT_WEBHOOK_URL"):
        monkeypatch.delenv(k, raising=False)
    assert notify.channels() == [] and notify.send("x", "y") == {}
    monkeypatch.setenv("ALERT_WEBHOOK_URL", "https://ntfy.sh/t")
    monkeypatch.setenv("ALERT_EMAIL_TO", "me@example.com")
    assert notify.channels() == ["webhook"]                     # email also needs a mail server
    monkeypatch.setenv("ALERT_SMTP_HOST", "smtp.example.com")
    assert notify.channels() == ["email", "webhook"]
    assert "me@example.com" not in str(notify.describe())


def test_daily_check_is_a_scheduled_job():
    j = jobs.BY_ID["source_check"]
    assert j.hour == 6 and len(j.days) == 7


class _J(_R):
    def __init__(self, code, data=None):
        super().__init__(code, "")
        self._d = data

    def json(self):
        return self._d


def _page(company="2726", warehouse="6598251"):
    from bs4 import BeautifulSoup
    return BeautifulSoup(f'<div id="company-info" data-company-id="{company}" data-warehouse-id="{warehouse}"></div>', "html.parser")


def _pe_reply():
    from datetime import date, timedelta
    d0 = date(2017, 1, 1)
    return {"datasets": [{"metric": "EPS", "values": [["2017-01-11", 22.0]]},
                         {"metric": "Price to Earning", "values": [[(d0 + timedelta(days=7 * i)).isoformat(), 15 + (i % 20)] for i in range(520)]},
                         {"metric": "Median PE", "values": [["2017-01-01", "24.0"]]}]}


def test_pe_chart_uses_the_company_id(cache, monkeypatch):
    asked = []
    monkeypatch.setattr(core.requests, "get", lambda url, **k: asked.append(url) or _J(200, _pe_reply()))
    h = core.fetch_pe_history(_page(), "consolidated")
    assert "/company/2726/chart/" in asked[0] and len(asked) == 1
    assert h and h["n"] == 520 and h["years"] > 9
    assert {x["id"]: x for x in sh.status()}["screener_pe"]["last_ok"]


def test_pe_chart_404_is_reported_as_a_changed_address(cache, monkeypatch):
    asked = []
    monkeypatch.setattr(core.requests, "get", lambda url, **k: asked.append(url) or _J(404))
    assert core.fetch_pe_history(_page(), "consolidated") is None
    assert len(asked) == 2 and "/6598251/" in asked[1]                     # falls back to the old id before giving up
    s = {x["id"]: x for x in sh.status()}["screener_pe"]
    assert s["last_kind"] == "layout" and "address changed" in s["last_detail"]


class _H(_J):
    def __init__(self, code, data=None, headers=None):
        super().__init__(code, data)
        self.headers = headers or {}


def test_pe_chart_is_cached_between_calls(cache, monkeypatch):
    asked = []
    monkeypatch.setattr(core.requests, "get", lambda url, **k: asked.append(url) or _J(200, _pe_reply()))
    a = core.fetch_pe_history(_page(), "consolidated")
    b = core.fetch_pe_history(_page(), "consolidated")
    assert a == b and a["n"] == 520 and len(asked) == 1
    core.fetch_pe_history(_page(), "standalone")                         # other basis is a different chart
    core.fetch_pe_history(_page(), "consolidated", fresh=True)           # the daily check always asks the site
    assert len(asked) == 3


def test_pe_chart_429_pauses_further_requests(cache, monkeypatch):
    asked = []
    monkeypatch.setattr(core.requests, "get", lambda url, **k: asked.append(url) or _H(429, headers={"Retry-After": "600"}))
    assert core.fetch_pe_history(_page(), "consolidated") is None
    assert len(asked) == 1 and 590 < core.screener_paused("chart") <= 600
    s = {x["id"]: x for x in sh.status()}["screener_pe"]
    assert s["last_kind"] == "blocked" and "429" in s["last_detail"]
    reported = []
    monkeypatch.setattr(core.sourcehealth, "fail", lambda *a, **k: reported.append(a))
    for _ in range(5):                                                   # paused: nothing is asked and nothing new is reported
        assert core.fetch_pe_history(_page("9", "9"), "consolidated") is None
    assert len(asked) == 1 and reported == []
    assert core.screener_paused("page") == 0                             # company pages are a separate lane


def test_short_retry_after_is_waited_out(cache, monkeypatch):
    replies = [_H(429, headers={"Retry-After": "3"}), _J(200, _pe_reply())]
    slept = []
    monkeypatch.setattr(core.requests, "get", lambda url, **k: replies.pop(0))
    monkeypatch.setattr(core.time, "sleep", lambda s: slept.append(s))
    assert core.fetch_pe_history(_page(), "consolidated")["n"] == 520
    assert 3 in slept and core.screener_paused("chart") == 0


def test_page_429_pauses_pages_and_reports_once(cache, monkeypatch):
    asked = []
    monkeypatch.setattr(core.requests, "get", lambda url, **k: asked.append(url) or _H(429))
    assert core._get_screener("TCS", "") == (None, None)
    assert len(asked) == 1 and core.screener_paused("page") > 25 * 60      # no Retry-After: default pause
    assert {x["id"]: x for x in sh.status()}["screener"]["last_kind"] == "blocked"
    assert core._get_screener("INFY", "") == (None, None) and len(asked) == 1


def test_requests_are_spaced_apart(monkeypatch):
    clock = [1000.0]
    slept = []
    monkeypatch.setattr(core, "SCREENER_GAP", 2.5)
    monkeypatch.setattr(core, "_scr_next", [0.0])
    monkeypatch.setattr(core.time, "time", lambda: clock[0])
    monkeypatch.setattr(core.time, "sleep", lambda s: slept.append(s))
    monkeypatch.setattr(core.requests, "get", lambda url, **k: _R(200))
    core._screener_get("page", "u")
    clock[0] += 1.0
    core._screener_get("chart", "u")
    assert slept == [1.5]


def test_daily_check_skips_screener_while_paused(cache, monkeypatch):
    core._scr_set_pause("page", 900)
    monkeypatch.setattr(core.requests, "get", lambda *a, **k: (_ for _ in ()).throw(AssertionError("asked the site")))
    monkeypatch.setattr(core, "fetch_yahoo", lambda *a, **k: ([1] * 200, {}))
    out = sh.run_checks(log=lambda *a: None)
    assert "screener" not in out and "screener_pe" not in out and out["yahoo"][0]


def test_empty_pe_series_is_a_company_fact_not_a_layout_change(cache, monkeypatch):
    empty = {"datasets": [{"metric": "EPS", "values": []}, {"metric": "Price to Earning", "values": []}, {"metric": "Median PE", "values": None}]}
    monkeypatch.setattr(core.requests, "get", lambda url, **k: _J(200, empty))
    assert core.fetch_pe_history(_page("150", "150"), "consolidated", fresh=True) is None
    s = {x["id"]: x for x in sh.status()}["screener_pe"]
    assert s["last_kind"] is None and s["last_ok"] and not _data_tickets(cache)
    monkeypatch.setattr(core.requests, "get", lambda url, **k: _J(200, {"datasets": [{"metric": "EPS", "values": []}]}))
    assert core.fetch_pe_history(_page("151", "151"), "consolidated", fresh=True) is None
    assert {x["id"]: x for x in sh.status()}["screener_pe"]["last_kind"] == "layout"      # the series itself is gone: that is a change


def test_a_page_without_quarters_is_not_a_layout_change_but_the_daily_check_still_needs_it():
    p = {"top": {"Market Cap": [1.0]}, "pl": {"Sales": [1.0]}, "bs": {}, "q": {}}
    assert sh.screener_missing(p) == []
    assert any("#quarters" in m for m in sh.screener_missing(p, strict=True))


def test_old_layout_failures_do_not_keep_a_source_failing_and_recovery_resolves_every_ticket(cache):
    sh.fail("upstox", "layout", "reply could not be read", "X", now=1000)
    sh.fail("upstox", "layout", "reply could not be read", "Y", now=1001)             # alert 1 (layout)
    sh.fail("upstox", "network", "ConnectionError", "daily check", now=100000, force=True)  # alert 2 (network), a day later
    assert len([t for t in _data_tickets(cache) if t["status"] == "open"]) == 2
    sh.ok("upstox", now=100010)                                                      # the layout failures are far older than WINDOW
    assert sh.status()[2]["status"] == "ok" and cache.sent[-1][0].startswith("Recovered")
    assert all(t["status"] == "resolved" for t in _data_tickets(cache))


def test_a_passing_daily_check_clears_layout_failures(cache):
    sh.fail("screener", "layout", "Missing: x", "A", now=1000)
    sh.fail("screener", "layout", "Missing: x", "B", now=1001)
    sh.ok("screener", now=1002)                                                      # one good page: still failing
    assert {x["id"]: x for x in sh.status()}["screener"]["status"] == "failing"
    sh.ok("screener", now=1003, full=True)
    assert {x["id"]: x for x in sh.status()}["screener"]["status"] == "ok"


def test_one_network_failure_in_the_daily_check_is_not_an_alert(cache, monkeypatch):
    def boom(*a, **k):
        raise requests.ConnectionError("offline")
    monkeypatch.setattr(core.requests, "get", boom)
    monkeypatch.setattr(core.time, "sleep", lambda s: None)
    monkeypatch.setattr(core, "fetch_yahoo", lambda *a, **k: ([1] * 200, {}))
    out = sh.run_checks(log=lambda *a: None)
    assert out["screener"][0] is False and not cache.sent and not _data_tickets(cache)
