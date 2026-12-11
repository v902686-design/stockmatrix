import json

import pytest

from stockmatrix import ai_research as air


def _res():
    tech = {"symbol": "HINDUNILVR", "exchange": "NSE", "price": 2141.8, "as_of": "2026-11-26", "verdict": "Mixed", "pct": 47, "benchmark": "Nifty 50",
            "checks": [{"name": "200-DMA", "status": "PASS", "value": "above"}], "returns": {}, "risk": {}, "flags": [], "levels": {"full_exit": 2109.9}}
    fund = {"available": True, "label": "Good", "pct": 74, "quality_pct": 80, "profile": "fmcg", "rich": True, "loss_making": False,
            "checks": [{"name": "ROE", "status": "PASS", "value": "20%"}], "info": {"P/E": 51}, "notes": []}
    con = {"action": "BUY NOW", "detail": "x", "holding": {"avg": 2150}, "decision": {"call": "BUY NOW"}}
    return {"symbol": "HINDUNILVR", "name": "Hindustan Unilever", "technical": tech, "fundamental": fund, "conclusion": con}


REPLY = {"as_of": "2026-11-26", "one_line": "Volume growth is the swing factor.", "business_snapshot": "FMCG.",
         "bull_case": [{"point": "Rural recovery", "evidence": "Q2 volume +4% (Oct 2026)", "sources": [1]},
                       {"point": "Invented", "evidence": "x", "sources": [9]}],
         "bear_case": [{"point": "Price war", "evidence": "y", "sources": [2]}],
         "growth_drivers": [], "price_drivers": [], "upcoming_events": [], "thesis_breakers": [], "questions_to_verify": [],
         "not_covered": [{"area": "Policy and regulation", "finding": "not found", "direction": "unclear", "sources": []}],
         "scorecard_check": {"valuation": {"view": "weakens", "why": "51x"}},
         "sources": [{"id": 1, "title": "Q2 results", "url": "https://www.bseindia.com/x/", "publisher": "BSE", "date": None},
                     {"id": 2, "title": "ET", "url": "https://economictimes.com/y", "publisher": "ET", "date": "2026-10-30"},
                     {"id": 9, "title": "Made up", "url": "https://nowhere.example/z", "publisher": "?", "date": None}]}


def test_brief_has_the_scorecard_and_the_gaps_and_no_user_data():
    b = air.brief(_res())
    assert b["SCORECARD"]["price_rs"] == 2141.8 and "conclusion" not in b["SCORECARD"] and "2150" not in json.dumps(b)
    assert {a["area"] for a in b["NOT_COVERED"]} >= {"Management and governance", "Growth pipeline", "What moves the stock"}
    p = air.prompt_text(_res())
    assert "HINDUNILVR" in p and '"bull_case"' in p and '"bear_case"' in p          # the copied prompt carries the JSON shape it asks for
    assert "markdown" not in p.lower()                                              # one format only


def test_the_scorecard_sent_for_research_holds_no_instructions():
    r = _res()
    r["conclusion"]["decision"] = {"call": "WAIT FOR TREND", "scores": {"business": 74, "business_word": "YES", "entry": 72},
                                   "you": {"own": "The exit line has broken: the rule is to sell."}, "rules": [{"when": "Now", "then": "Sell"}]}
    r["technical"]["entry"] = {"plan": {"pullback_zone": [1, 2]}}
    text = json.dumps(air.brief(r)).lower()
    for word in ("rule is to sell", "wait for trend", "buy now", '"call"', '"you"', '"rules"', "pullback_zone", '"holding"', "investor call"):
        assert word not in text, word
    sc = air.brief(r)["SCORECARD"]
    assert sc["scores"]["business"] == 74 and sc["technical"]["levels"]["dma200"] == 2109.9


def test_a_pasted_reply_becomes_the_same_report_marked_unchecked():
    rep, err = air.from_pasted("Here it is:\n" + json.dumps(REPLY))
    assert err is None and rep["sources_checked"] is False and len(rep["sources"]) == 3
    assert air.from_pasted("hello")[1] and air.from_pasted('{"a": 1}')[1]


def test_only_sources_from_this_runs_searches_survive():
    seen = air._searched([{"type": "web_search_tool_result", "content": [{"type": "web_search_result", "url": "https://www.bseindia.com/x", "title": "Q2", "page_age": "Oct 2026"}]},
                          {"type": "text", "text": "..", "citations": [{"url": "https://economictimes.com/y/", "title": "ET"}]}])
    rep = air.verify(json.loads(json.dumps(REPLY)), seen)
    assert [s["id"] for s in rep["sources"]] == [1, 2] and rep["dropped_sources"] == 1
    assert rep["sources"][0]["date"] == "Oct 2026"                               # page age fills a missing date
    bull = {b["point"]: b for b in rep["bull_case"]}
    assert not bull["Rural recovery"]["unverified"] and bull["Invented"]["unverified"] and bull["Invented"]["sources"] == []
    assert not rep["not_covered"][0]["unverified"]                               # "not found" is an honest answer, not an unsourced claim


def test_parse_tolerates_fences_and_chatter():
    assert air.parse('Here you go:\n```json\n{"a": 1}\n```')["a"] == 1
    with pytest.raises(ValueError):
        air.parse("sorry, no")


class _R:
    def __init__(self, data):
        self.status_code, self._d, self.headers = 200, data, {}

    def json(self):
        return self._d


def test_research_runs_search_continues_a_paused_turn_and_verifies(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    calls = []
    first = {"stop_reason": "pause_turn", "usage": {"server_tool_use": {"web_search_requests": 3}},
             "content": [{"type": "server_tool_use", "id": "s1", "name": "web_search", "input": {"query": "HUL Q2"}},
                         {"type": "web_search_tool_result", "tool_use_id": "s1", "content": [{"type": "web_search_result", "url": "https://www.bseindia.com/x", "title": "Q2"},
                                                                                              {"type": "web_search_result", "url": "https://economictimes.com/y", "title": "ET"}]}]}
    second = {"stop_reason": "end_turn", "usage": {"server_tool_use": {"web_search_requests": 2}}, "content": [{"type": "text", "text": json.dumps(REPLY)}]}

    def post(url, headers, json, timeout):
        calls.append(json)
        return _R(first if len(calls) == 1 else second)
    monkeypatch.setattr(air.requests, "post", post)
    rep, err = air.research(_res())
    assert err is None and rep["searches"] == 5 and rep["dropped_sources"] == 1 and rep["sources_checked"] is True
    t = calls[0]["tools"][0]
    assert t["name"] == "web_search" and t["user_location"]["country"] == "IN" and t["max_uses"] == air.MAX_SEARCHES
    assert calls[1]["messages"][-1]["role"] == "assistant"                       # the paused turn was sent back to continue


def test_no_key_is_a_clear_error(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert air.research(_res()) == (None, "ANTHROPIC_API_KEY is not set on the server")


from tests.test_api import P, client, env, sign_in  # noqa: E402,F401  (fixtures)


def test_api_runs_once_a_day_shares_it_and_keeps_standard_out(client, env):
    from stockmatrix import service
    env.setenv("ANTHROPIC_API_KEY", "k")
    env.setattr(service, "analyze", lambda *a, **k: _res())
    runs = []
    env.setattr(air, "research", lambda res, max_searches=None: runs.append(1) or ({"one_line": "x", "sources": [], "searches": 4, "model": "m"}, None))
    admin = sign_in(client, "boss")
    none = client.get(f"{P}/stocks/HINDUNILVR/ai-research", headers=admin).json()
    assert none["report"] is None and none["available"] is True and not runs                    # opening the tab costs nothing
    r = client.get(f"{P}/stocks/HINDUNILVR/ai-research?run=true", headers=admin).json()
    assert r["report"]["one_line"] == "x" and r["cached"] is False and len(runs) == 1
    again = client.get(f"{P}/stocks/HINDUNILVR/ai-research?run=true", headers=admin).json()
    assert again["cached"] is True and len(runs) == 1                                             # one run per stock per day, shared
    pr = client.get(f"{P}/stocks/HINDUNILVR/ai-research/prompt", headers=admin).json()
    assert '"bull_case"' in pr["prompt"] and "HINDUNILVR" in pr["prompt"]
    imp = client.post(f"{P}/stocks/HINDUNILVR/ai-research/import", headers=admin, json={"text": json.dumps(REPLY)}).json()
    assert imp["pasted"] and imp["report"]["sources_checked"] is False
    assert client.post(f"{P}/stocks/HINDUNILVR/ai-research/import", headers=admin, json={"text": "nope"}).status_code == 422
