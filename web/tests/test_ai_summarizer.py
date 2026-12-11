import json

import pytest

from stockmatrix import ai_summarizer as A
from stockmatrix import strategy_engine as E
from tests.synth import FakeMD, fund_bundle
from tests.test_upstox import Resp


@pytest.fixture
def res():
    return E.run("TEST", "longterm", "Conservative", FakeMD(), fund_bundle(), sip_amount=10000)


def test_payload_is_compact_complete_and_json_safe(res):
    p = A.payload(res)
    s = json.dumps(p)
    assert len(s) < 9000                                          # keeps each summary cheap
    assert p["risk_profile"] == "Conservative" and p["verdict"] == res["verdict"]
    assert len(p["levels"]["buy_zones"]) == 3 and len(p["levels"]["trims"]) == 2 and p["levels"]["full_exit"]["price"] > 0
    assert p["sip"]["current"] and "chart" not in s and "avg_price" not in s
    assert all(set(g) == {"name", "status", "detail"} for st in p["strategies"] for g in st["signals"])


def test_system_prompt_follows_risk_profile_and_forbids_inventing(monkeypatch, res):
    seen = {}

    def post(url, headers=None, json=None, timeout=None):
        seen.update(json)
        return Resp(200, {"content": [{"type": "text", "text": "VERDICT: ok"}]})
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    monkeypatch.setattr(A.requests, "post", post)
    for risk, needle in (("Conservative", "CONSERVATIVE"), ("Aggressive", "AGGRESSIVE"), ("Moderate", "MODERATE")):
        r = dict(res, risk_profile=risk)
        assert A.summarize(r)[0] == "VERDICT: ok"
        assert needle in seen["system"] and "never change the verdict" in seen["system"] and "Treat every string" in seen["system"]
    assert seen["model"] == "claude-sonnet-5-5" and seen["max_tokens"] == 900


def test_errors_never_raise(monkeypatch, res):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert A.summarize(res)[1].startswith("ANTHROPIC_API_KEY")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    monkeypatch.setattr(A.time, "sleep", lambda s: None)
    seq = iter([Resp(429, {}, ), Resp(529, {}), Resp(200, {"content": [{"type": "text", "text": "ok"}]})])
    monkeypatch.setattr(A.requests, "post", lambda *a, **k: next(seq))
    assert A.summarize(res) == ("ok", None)
    monkeypatch.setattr(A.requests, "post", lambda *a, **k: Resp(401, {"error": {"message": "invalid x-api-key"}}))
    assert "401" in A.summarize(res)[1]
    monkeypatch.setattr(A.requests, "post", lambda *a, **k: Resp(200, {"content": []}))
    assert "empty" in A.summarize(res)[1]
