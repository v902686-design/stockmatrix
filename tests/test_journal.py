import pytest

from stockmatrix import journal as jn
from tests.test_api import P, client, env, sign_in  # noqa: F401  (fixtures)


def trade(**kw):
    return {"symbol": "tcs", "side": "long", "entry": 100, "stop": 95, "target": 110, "qty": 20, "opened": "2026-11-01", "setup": "Breakout", "thesis": "20-day high on volume", **kw}


# ---------------------------------------------------------------- the rules
def test_a_valid_trade_is_cleaned():
    t = jn.validate(trade())
    assert t["symbol"] == "TCS" and t["qty"] == 20 and t["opened"] == "2026-11-01"


@pytest.mark.parametrize("bad,why", [({"stop": 105}, "below the entry"), ({"target": 99}, "profit side"), ({"qty": 2.5}, "whole number"), ({"qty": 0}, "above 0"),
                                     ({"symbol": " "}, "symbol"), ({"entry": "abc"}, "number"), ({"opened": "2999-01-01"}, "future"), ({"side": "flat"}, "long or short")])
def test_bad_trades_are_refused_in_plain_words(bad, why):
    with pytest.raises(ValueError, match=why):
        jn.validate(trade(**bad))


def test_short_trades_need_the_stop_above_the_entry():
    assert jn.validate(trade(side="short", stop=105, target=90))["side"] == "short"
    with pytest.raises(ValueError):
        jn.validate(trade(side="short", stop=95, target=90))


def test_r_and_pnl_for_long_and_short():
    L = jn.enrich({**jn.validate(trade()), "status": "closed", "exit_price": 110})
    assert L["r"] == 2.0 and L["pnl"] == 200 and L["risk_amount"] == 100 and L["planned_rr"] == 2.0
    S = jn.enrich({**jn.validate(trade(side="short", stop=105, target=90)), "status": "closed", "exit_price": 95})
    assert S["r"] == 1.0 and S["pnl"] == 100
    stopped = jn.enrich({**jn.validate(trade()), "status": "closed", "exit_price": 95})
    assert stopped["r"] == -1.0 and stopped["pnl"] == -100


def test_summary_win_rate_expectancy_and_the_small_sample_warning():
    rows = [{**jn.validate(trade()), "status": "closed", "exit_price": x} for x in (110, 95, 105, 95)] + [{**jn.validate(trade()), "status": "open"}]
    s = jn.summary(rows)
    assert s["closed"] == 4 and s["open"] == 1 and s["win_rate"] == 50.0 and s["avg_r"] == 0.25 and s["profit_factor"] == 1.5 and s["open_risk"] == 100
    assert "too few" in s["note"] and s["by_setup"][0]["setup"] == "Breakout"
    assert jn.summary([])["note"] == "Close a trade to see your results."


# ---------------------------------------------------------------- the API
def test_journal_is_private_and_for_admin_and_premium_only(client):
    admin, std = sign_in(client, "boss"), sign_in(client, "asha")
    assert "Trade Journal" in client.get(f"{P}/me", headers=admin).json()["nav"] and "Trade Journal" not in client.get(f"{P}/me", headers=std).json()["nav"]
    assert client.get(f"{P}/journal", headers=std).status_code == 403
    assert client.post(f"{P}/journal", json=trade(), headers=std).status_code == 403
    tid = client.post(f"{P}/journal", json=trade(), headers=admin).json()["id"]
    assert client.get(f"{P}/journal", headers=admin).json()["trades"][0]["symbol"] == "TCS"
    client.put(f"{P}/admin/features", json={"id": "tab.journal", "role": "standard", "visible": True}, headers=admin)
    assert client.get(f"{P}/journal", headers=std).json()["trades"] == []                      # another user's trades are never visible
    assert client.patch(f"{P}/journal/{tid}", json={"thesis": "x"}, headers=std).status_code == 404
    assert client.delete(f"{P}/journal/{tid}", headers=std).status_code == 404


def test_open_edit_close_and_delete_a_trade(client):
    admin = sign_in(client, "boss")
    r = client.post(f"{P}/journal", json=trade(), headers=admin)
    assert r.status_code == 201 and r.json()["summary"]["open"] == 1
    tid = r.json()["id"]
    assert client.post(f"{P}/journal", json=trade(stop=120), headers=admin).status_code == 422
    assert client.patch(f"{P}/journal/{tid}", json={"stop": 120}, headers=admin).status_code == 422                  # a stop above a long entry is refused on edit too
    assert client.patch(f"{P}/journal/{tid}", json={"stop": 97, "thesis": "moved up"}, headers=admin).json()["trades"][0]["stop"] == 97
    assert client.post(f"{P}/journal/{tid}/close", json={"exit_price": 110, "closed": "2026-10-01"}, headers=admin).status_code == 422     # before it opened
    done = client.post(f"{P}/journal/{tid}/close", json={"exit_price": 109, "closed": "2026-11-05", "exit_note": "target"}, headers=admin).json()
    assert done["trades"][0]["status"] == "closed" and done["trades"][0]["r"] == 3.0 and done["summary"]["closed"] == 1 and done["summary"]["win_rate"] == 100.0
    assert client.post(f"{P}/journal/{tid}/close", json={"exit_price": 109}, headers=admin).status_code == 422          # already closed
    assert client.delete(f"{P}/journal/{tid}", headers=admin).json()["trades"] == []
