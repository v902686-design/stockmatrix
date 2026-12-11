"""The HTTP API, end to end, offline: market data and analysis are stubbed with fixtures; sign-in uses a fake Google verifier."""
import math
import time

import pytest
from fastapi.testclient import TestClient

from api import API_PREFIX as P
from api import security
from api.jsonutil import clean
from api.main import create_app
from stockmatrix import core, features, presenters, sectorindex, service
from stockmatrix.analytics import Analytics
from stockmatrix.cache import Cache
from tests.helpers import candles, synthetic

BOSS = "boss@example.com"
MARKET = {"as_of": "20 Nov 2026, 16:00 IST", "open": False, "indices": [{"name": "Nifty 50", "price": 24000.0, "pct": 0.4}],
          "gainers": [{"symbol": "ABB", "name": "ABB India", "price": 5000.0, "pct": 3.2}], "losers": [{"symbol": "TCS", "name": "TCS", "price": 3000.0, "pct": -1.1}],
          "sectors": [{"name": "Banks", "pct": 1.2}, {"name": "IT", "pct": -0.8}], "breadth": {"advances": 30, "declines": 20, "unchanged": 0, "ratio": 1.5, "sentiment": "Bullish"}}
SECTOR_INDEX = {"sectors": {"Banks": [{"symbol": "HDFCBANK", "name": "HDFC Bank", "industry": "Private banks", "pe": 18.0, "mcap": 1200000.0},
                                      {"symbol": "SBIN", "name": "State Bank", "industry": "Public banks", "pe": 9.0, "mcap": 700000.0}],
                            "IT": [{"symbol": "TCS", "name": "TCS", "industry": "IT services", "pe": 28.0, "mcap": 1400000.0}]}}


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("API_SECRET", "test-secret-" + "x" * 32)
    monkeypatch.setenv("ADMIN_EMAILS", BOSS)
    monkeypatch.setenv("GOOGLE_CLIENT_IDS", "web-client")
    monkeypatch.delenv("API_DEV_AUTH", raising=False)
    monkeypatch.delenv("STOCKMATRIX_DEV_ADMIN", raising=False)
    service._cache, service._analytics = Cache(":memory:"), Analytics(":memory:")
    monkeypatch.setattr(core, "evaluate", lambda sym, exch="NSE": {**synthetic(sym), "conclusion": None})
    monkeypatch.setattr(core, "ai_summary", lambda res: ("VERDICT: ok", None))
    monkeypatch.setattr(service, "price_series", lambda sym, exch="NSE", days=460: [[d["d"].isoformat(), d["c"]] for d in candles(460)])
    monkeypatch.setattr(service, "market_today", lambda refresh=False: dict(MARKET))
    monkeypatch.setattr(service, "refresh_snapshots", lambda symbols, force=False, only_stale=True, limit=None, now=None: 0)
    monkeypatch.setattr(security, "google_verifier", lambda tok: {"iss": "https://accounts.google.com", "sub": tok, "email": f"{tok}@example.com" if tok != "boss" else BOSS,
                                                                  "name": tok.title(), "email_verified": True})
    service.cache().set(sectorindex.INDEX_KEY, SECTOR_INDEX, 3600)
    return monkeypatch


@pytest.fixture
def client(env):
    return TestClient(create_app(init_services=False))


def sign_in(client, who="asha", consent=True):
    r = client.post(f"{P}/auth/google", json={"id_token": who})
    assert r.status_code == 200, r.text
    h = {"Authorization": "Bearer " + r.json()["token"]}
    if consent:
        assert client.post(f"{P}/me/consent", headers=h).status_code == 200
    return h


def make_premium(client, h):
    uid = client.get(f"{P}/me", headers=h).json()["user"]["uid"]
    service.analytics().set_role(uid, "premium")


def test_reading_guide_is_hidden_from_standard_accounts(client):
    h = sign_in(client)
    me = client.get(f"{P}/me", headers=h).json()
    assert me["advisory"] is False and me["read_guide"] is None
    make_premium(client, h)
    guide = client.get(f"{P}/me", headers=h).json()["read_guide"]
    assert guide and guide[0].startswith("BUY")


def test_screen_groups_use_the_catchy_names(client):
    h = sign_in(client)
    make_premium(client, h)
    groups = client.get(f"{P}/screens", headers=h).json()["groups"]
    names = [s["title"] for g in groups for s in g["screens"]]
    assert names == ["Trend Setters", "Breakout Watch", "Staircase Climbers", "Chart Setups", "Weakness Signals", "Smart-Money Setups", "Volume Gainers", "Comeback Trail", "First Light", "Sweet Spot", "All 5 Yes"]


# ------------------------------------------------------------------------------------------------ public + sign-in
def test_health_and_config_need_no_sign_in(client):
    assert client.get(f"{P}/health").json() == {"ok": True}
    c = client.get(f"{P}/config").json()
    assert c["brand"]["name"] == "StockMatrix" and c["auth"]["google_client_ids"] == ["web-client"] and "SEBI" in c["disclaimer"]["reg"]
    assert "upstox" not in str(c).lower()


def test_public_market_snapshot_for_the_landing_page(client):
    assert client.get(f"{P}/public/market").json()["market"]["indices"][0]["name"] == "Nifty 50"


def test_public_market_is_null_when_the_feed_is_down(client, env):
    def down(refresh=False):
        raise service.AnalysisError("down")
    env.setattr(service, "market_today", down)
    assert client.get(f"{P}/public/market").json() == {"market": None}


def test_google_sign_in_returns_a_session_token(client):
    h = sign_in(client)
    me = client.get(f"{P}/me", headers=h).json()
    assert me["user"]["email"] == "asha@example.com" and me["role"] == "standard" and me["consent"] is True and me["user"]["uid"] == "google:asha"


def test_a_rejected_google_token_gives_401(client, env):
    def bad(tok):
        raise security.AuthError("Google sign-in could not be verified. Please try again.")
    env.setattr(security, "google_verifier", bad)
    r = client.post(f"{P}/auth/google", json={"id_token": "x"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "google_rejected"


def test_missing_id_token_is_a_clean_422(client):
    r = client.post(f"{P}/auth/google", json={})
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_request"


def test_google_verification_needs_configured_client_ids(env):
    env.delenv("GOOGLE_CLIENT_IDS")
    with pytest.raises(security.AuthError):
        security.verify_google("anything")


def test_every_data_route_needs_a_session(client):
    for path in ("/me", "/market", "/stocks/NTPC", "/watchlists", "/admin/users"):
        r = client.get(P + path)
        assert r.status_code == 401 and r.json()["error"]["code"] == "not_signed_in", path
    r = client.get(P + "/me", headers={"Authorization": "Bearer not-a-token"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "session_expired"


def test_a_token_signed_with_another_secret_is_refused(client, env):
    h = sign_in(client)
    env.setenv("API_SECRET", "another-secret-" + "y" * 32)
    assert client.get(f"{P}/me", headers=h).status_code == 401


def test_an_expired_session_is_refused(client):
    tok = security.issue({"uid": "google:old", "provider": "google", "email": "o@x.com", "name": "O"}, days=-1)
    assert client.get(f"{P}/me", headers={"Authorization": f"Bearer {tok}"}).status_code == 401


def test_dev_login_is_off_unless_enabled(client, env):
    assert client.post(f"{P}/auth/dev").status_code == 404
    env.setenv("API_DEV_AUTH", "1")
    env.setenv("STOCKMATRIX_DEV_ADMIN", "1")
    r = client.post(f"{P}/auth/dev")
    h = {"Authorization": "Bearer " + r.json()["token"]}
    me = client.get(f"{P}/me", headers=h).json()
    assert me["user"]["guest"] and me["is_admin"] and me["consent"]


def test_the_server_refuses_a_short_secret(monkeypatch):
    monkeypatch.setenv("API_SECRET", "short")
    monkeypatch.delenv("API_DEV_AUTH", raising=False)
    with pytest.raises(RuntimeError):
        create_app(init_services=False)


def test_the_server_refuses_to_start_without_a_secret(monkeypatch):
    monkeypatch.delenv("API_SECRET", raising=False)
    monkeypatch.delenv("API_DEV_AUTH", raising=False)
    with pytest.raises(RuntimeError):
        create_app(init_services=False)


# ------------------------------------------------------------------------------------------------ consent, roles, wording
def test_data_routes_wait_for_consent(client):
    h = sign_in(client, consent=False)
    me = client.get(f"{P}/me", headers=h).json()
    assert me["consent"] is False
    r = client.get(f"{P}/market", headers=h)
    assert r.status_code == 403 and r.json()["error"]["code"] == "consent_required"
    client.post(f"{P}/me/consent", headers=h)
    assert client.get(f"{P}/market", headers=h).status_code == 200


def test_standard_user_nav_and_hidden_features(client):
    me = client.get(f"{P}/me", headers=sign_in(client)).json()
    assert me["nav"] == ["Market", "Stock Research", "Sectors", "Watch List"] and "tab.planner" in me["hidden"] and me["advisory"] is False
    assert me["usage"]["analyses"]["limit"] == service.limits()["analyses"]


def test_admin_from_the_server_settings_sees_everything(client):
    me = client.get(f"{P}/me", headers=sign_in(client, "boss")).json()
    assert me["is_admin"] and me["role"] == "admin" and me["hidden"] == [] and "Admin" in me["nav"] and "Trade Planner" in me["nav"]
    assert me["usage"]["analyses"]["limit"] is None


def test_admin_can_preview_the_app_as_a_standard_user(client):
    h = {**sign_in(client, "boss"), "X-Preview-Role": "standard"}
    me = client.get(f"{P}/me", headers=h).json()
    assert me["is_admin"] and me["serving_role"] == "standard" and "tab.planner" in me["hidden"] and me["advisory"] is False


def test_preview_header_is_ignored_for_non_admins(client):
    h = {**sign_in(client), "X-Preview-Role": "premium"}
    assert client.get(f"{P}/me", headers=h).json()["serving_role"] == "standard"


def test_erasing_the_account_removes_the_user_and_watchlists(client):
    h = sign_in(client)
    lid = client.get(f"{P}/watchlists", headers=h).json()["lists"][0]["id"]
    client.post(f"{P}/watchlists/{lid}/stocks", json={"symbol": "NTPC"}, headers=h)
    r = client.delete(f"{P}/me", headers=h)
    assert r.json()["deleted"] is True
    assert service.analytics().q("SELECT COUNT(*) n FROM users WHERE uid='google:asha'").iloc[0]["n"] == 0


# ------------------------------------------------------------------------------------------------ stock research
def test_stock_analysis_has_result_view_and_chart(client):
    h = sign_in(client, "boss")
    r = client.get(f"{P}/stocks/ntpc", params={"avg_price": 100}, headers=h)
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["result"]["symbol"] == "NTPC" and b["result"]["conclusion"]["holding"]["avg_price"] == 100
    labels = [f["label"] for f in b["view"]["facts"]]
    assert "52-week range" in labels and b["view"]["report_allowed"] is True
    assert len(b["chart"]["dates"]) == 260 and b["chart"]["sma200"][-1] is not None and b["watched"] is False
    assert "upstox" not in r.text.lower() and "yahoo" not in r.text.lower()


def test_standard_users_read_the_neutral_wording(client):
    adv = client.get(f"{P}/stocks/NTPC", headers=sign_in(client, "boss")).json()["result"]
    neu = client.get(f"{P}/stocks/NTPC", headers=sign_in(client, "asha")).json()["result"]
    assert adv["conclusion"]["action"] == neu["conclusion"]["action"]            # same call, different sentences
    text = lambda r: str(r["technical"]["advice"]) + str(r["conclusion"]["detail"])
    assert text(adv) != text(neu)


def test_invalid_symbol_is_a_422_with_a_message(client):
    r = client.get(f"{P}/stocks/%24%24", headers=sign_in(client))
    assert r.status_code == 422 and r.json()["error"]["code"] == "analysis_error"


def test_daily_quota_gives_429(client, env):
    env.setenv("DAILY_ANALYSIS_LIMIT", "2")
    h = sign_in(client)
    assert client.get(f"{P}/stocks/NTPC", headers=h).status_code == 200
    assert client.get(f"{P}/stocks/TCS", headers=h).status_code == 200
    r = client.get(f"{P}/stocks/ABB", headers=h)
    assert r.status_code == 429 and r.json()["error"]["code"] == "quota_exceeded"
    assert client.get(f"{P}/me", headers=h).json()["usage"]["analyses"] == {"used": 2, "limit": 2}


def test_admin_is_not_limited(client, env):
    env.setenv("DAILY_ANALYSIS_LIMIT", "1")
    h = sign_in(client, "boss")
    assert all(client.get(f"{P}/stocks/{s}", headers=h).status_code == 200 for s in ("NTPC", "TCS", "ABB"))


def test_bad_avg_price_is_rejected(client):
    assert client.get(f"{P}/stocks/NTPC", params={"avg_price": -5}, headers=sign_in(client)).status_code == 422


def test_ai_summary_needs_the_ai_tab_to_be_visible(client):
    h = sign_in(client)
    r = client.get(f"{P}/stocks/NTPC", params={"ai": "true"}, headers=h)
    assert r.status_code == 403 and r.json()["error"]["feature"] == "research.tab.ai"
    assert client.get(f"{P}/stocks/NTPC", params={"ai": "true"}, headers=sign_in(client, "boss")).json()["result"]["ai"]["text"] == "VERDICT: ok"


def test_chart_range_and_quarterly(client, env):
    h = sign_in(client, "boss")
    c = client.get(f"{P}/stocks/NTPC/chart", params={"range": "3M"}, headers=h).json()
    assert c["range"] == "3M" and len(c["close"]) == 64
    env.setattr(service, "quarterly_results", lambda sym, basis="consolidated", n=10: {"basis": "consolidated", "periods": ["Sep 2026", "Jun 2026"],
                                                                                      "rows": [("Sales", [1.0, float("nan")])]})
    q = client.get(f"{P}/stocks/NTPC/quarterly", headers=h).json()
    assert q["rows"] == [{"label": "Sales", "values": [1.0, None]}]          # NaN becomes null


def test_pdf_report_for_admin_but_not_for_standard(client):
    r = client.get(f"{P}/stocks/NTPC/report.pdf", headers=sign_in(client, "boss"))
    assert r.status_code == 200 and r.content[:4] == b"%PDF" and "StockMatrix_NTPC_" in r.headers["content-disposition"]
    r = client.get(f"{P}/stocks/NTPC/report.pdf", headers=sign_in(client, "asha"))
    assert r.status_code == 403 and r.json()["error"]["code"] == "feature_hidden"


def test_the_pdf_does_not_use_up_the_daily_allowance(client, env):
    env.setenv("DAILY_ANALYSIS_LIMIT", "5")
    h = sign_in(client, "boss")
    make_premium(client, sign_in(client, "pam"))
    ph = sign_in(client, "pam")
    client.get(f"{P}/stocks/NTPC/report.pdf", headers=ph)
    assert client.get(f"{P}/me", headers=ph).json()["usage"]["analyses"]["used"] == 0


def test_search_and_symbols_work_without_an_instrument_list(client):
    h = sign_in(client)
    assert client.get(f"{P}/search", params={"q": "tata"}, headers=h).json() == {"results": []}
    assert client.get(f"{P}/symbols", headers=h).json() == {"symbols": []}


def test_search_returns_symbol_and_name(client, env):
    env.setattr(service, "search", lambda q, limit=8: [("TCS", "Tata Consultancy Services")])
    assert client.get(f"{P}/search", params={"q": "tata"}, headers=sign_in(client)).json()["results"] == [{"symbol": "TCS", "name": "Tata Consultancy Services"}]


# ------------------------------------------------------------------------------------------------ planner
def test_planner_is_hidden_from_standard_users(client):
    h = sign_in(client)
    for r in (client.get(f"{P}/planner/options", headers=h), client.post(f"{P}/planner", json={"symbol": "NTPC"}, headers=h)):
        assert r.status_code == 403 and r.json()["error"]["feature"] == "tab.planner"


def test_planner_options_and_plan_for_admin(client, env):
    h = sign_in(client, "boss")
    o = client.get(f"{P}/planner/options", headers=h).json()
    assert [x["id"] for x in o["horizons"]] == ["swing", "positional", "quarterly", "longterm"] and [x["plan_months"] for x in o["horizons"]] == [1, 3, 6, 6] and o["defaults"]["horizon"] == "positional" and {r["id"] for r in o["risk_profiles"]} == {"Conservative", "Moderate", "Aggressive"}
    fake = {"symbol": "NTPC", "horizon": "longterm", "risk_profile": "Moderate", "verdict": "ACCUMULATE", "checks": [], "ai": None}
    seen = {}
    env.setattr(service, "analyze_horizon", lambda *a, **k: (seen.update(k), fake)[1])
    from stockmatrix import level_plan
    env.setattr(level_plan, "planner_plan", lambda res: {"title": "Your plan for NTPC", "basis": "x", "intro": "i", "steps": [["a", "b", "good"]]})
    r = client.post(f"{P}/planner", json={"symbol": "ntpc", "horizon": "swing", "risk": "Aggressive", "sip_amount": 5000}, headers=h)
    assert r.status_code == 200 and r.json()["result"]["verdict"] == "ACCUMULATE" and r.json()["plan"]["steps"] == [["a", "b", "good"]] and seen["sip_amount"] == 5000 and seen["user"]["uid"] == "google:boss"


def test_planner_validation(client):
    h = sign_in(client, "boss")
    assert client.post(f"{P}/planner", json={"symbol": "NTPC", "sip_amount": -1}, headers=h).status_code == 422
    r = client.post(f"{P}/planner", json={"symbol": "NTPC", "horizon": "forever"}, headers=h)
    assert r.status_code == 422 and r.json()["error"]["code"] == "analysis_error"


# ------------------------------------------------------------------------------------------------ market, screens, sectors
def test_market_for_admin_has_every_section(client):
    m = client.get(f"{P}/market", headers=sign_in(client, "boss")).json()["market"]
    assert m["indices"] and m["gainers"] and m["sectors"] and m["breadth"]["sentiment"] == "Bullish"


def test_market_sections_switched_off_for_standard_users_are_left_out(client):
    m = client.get(f"{P}/market", headers=sign_in(client)).json()["market"]
    assert m["indices"] == [] and m["gainers"] == [] and m["losers"] == [] and m["sectors"] == [] and m["breadth"] is None and m["as_of"]


def test_market_feed_down_is_a_message_not_an_error(client, env):
    def down(refresh=False):
        raise service.AnalysisError("The market snapshot is not available right now.")
    env.setattr(service, "market_today", down)
    b = client.get(f"{P}/market", headers=sign_in(client, "boss")).json()
    assert b["market"] is None and "not available" in b["message"]


def test_screens_listing_and_data(client):
    c = service.cache()
    row = {"symbol": "ABB", "pattern": "Bull Flag", "detail": {"pole_gain": 25.0, "base_len": 8, "depth": 6.0}, "status": "Breakout", "vol_x": 2.0, "pivot": 100.0, "since": 1,
           "ext_pct": 2.0, "targets": [110.0], "height": 8.0, "invalidation": 95.0, "risk_pct": 5.0, "tier": "large", "rs_pp": 4.0}
    c.set("mo:index", {"built": 1700000050, "scanned": 100, "tiers": {"large": [row, {**row, "symbol": "X"}, {**row, "symbol": "Y"}, {**row, "symbol": "Z"}], "mid": [], "small": []}}, 3600)
    c.set("gc:index", {"built": 1700000000, "scanned": 100, "tiers": {"large": [{"symbol": "ABB"}], "mid": [{"symbol": "X"}], "small": []}}, 3600)
    c.set("garp:index", {"built": 1700000100, "scanned": 100, "universe": 90, "picks": [{"symbol": "TCS"}], "rejected": [], "sectors": {"IT": 1}}, 3600)
    h = sign_in(client, "boss")
    s = client.get(f"{P}/screens", headers=h).json()
    ids = {x["id"]: x for g in s["groups"] for x in g["screens"]}
    assert set(ids) == {"golden_cross", "momentum", "structure", "trader", "trader_warn", "smc", "volume", "reclaim", "reversal", "garp", "checklist"}
    assert ids["golden_cross"]["count"] == 2 and ids["garp"]["count"] == 1 and ids["momentum"]["count"] == 4 and s["scanned"] == 1700000100
    d = client.get(f"{P}/screens/golden_cross", headers=h).json()["data"]
    assert d["tiers"]["large"][0]["symbol"] == "ABB"
    mo = client.get(f"{P}/screens/momentum", headers=h).json()["data"]["tiers"]["large"]
    assert [("breakdown" in r) for r in mo] == [True, True, True, False] and "Bull Flag" not in mo[0]["breakdown"]["valid"] and mo[0]["breakdown"]["base"].startswith("A sharp 25.0%")
    assert client.get(f"{P}/screens/garp", headers=h).json()["data"]["picks"][0]["confirm"] == []


def test_screens_are_hidden_from_standard_users(client):
    service.cache().set("gc:index", {"built": 1, "tiers": {}}, 3600)
    h = sign_in(client)
    assert client.get(f"{P}/screens", headers=h).json()["groups"] == []
    r = client.get(f"{P}/screens/golden_cross", headers=h)
    assert r.status_code == 403 and r.json()["error"]["feature"] == "market.golden_cross"
    assert client.get(f"{P}/screens/nope", headers=h).status_code == 404


def test_an_admin_can_switch_a_screen_on_for_standard_users(client):
    service.cache().set("gc:index", {"built": 1, "tiers": {"large": []}}, 3600)
    admin, user = sign_in(client, "boss"), sign_in(client, "asha")
    assert client.put(f"{P}/admin/features", json={"id": "market.golden_cross", "role": "standard", "visible": True}, headers=admin).status_code == 200
    assert client.get(f"{P}/screens/golden_cross", headers=user).status_code == 200
    assert "market.golden_cross" not in client.get(f"{P}/me", headers=user).json()["hidden"]


def test_sectors_industries_and_companies(client):
    h = sign_in(client)
    s = client.get(f"{P}/sectors", headers=h).json()
    assert [x["title"] for x in s["sectors"]] == ["Banks", "IT"] and s["performance"] == []              # sector moves are off for Standard
    assert client.get(f"{P}/sectors/industries", params={"path": "Banks"}, headers=h).json()["industries"] == [
        {"path": "Banks||Private banks", "title": "Private banks"}, {"path": "Banks||Public banks", "title": "Public banks"}]
    c = client.get(f"{P}/sectors/companies", params={"path": "Banks"}, headers=h).json()
    assert [r["symbol"] for r in c["companies"]] == ["HDFCBANK", "SBIN"] and c["summary"] == {"count": 2, "median_pe": 13.5, "total_mcap_cr": 1900000.0}
    one = client.get(f"{P}/sectors/companies", params={"path": "Banks||Public banks"}, headers=h).json()
    assert [r["symbol"] for r in one["companies"]] == ["SBIN"]


def test_sector_moves_show_for_admin(client):
    s = client.get(f"{P}/sectors", headers=sign_in(client, "boss")).json()
    assert {x["title"]: x["pct"] for x in s["sectors"]} == {"Banks": 1.2, "IT": -0.8} and len(s["performance"]) == 2


def test_sectors_before_the_index_is_built(client):
    service.cache().delete(sectorindex.INDEX_KEY)
    r = client.get(f"{P}/sectors", headers=sign_in(client))
    assert r.status_code == 422 and "prepared" in r.json()["error"]["message"]


# ------------------------------------------------------------------------------------------------ watchlists
def test_watchlist_lifecycle(client):
    h = sign_in(client)
    lists = client.get(f"{P}/watchlists", headers=h).json()
    assert lists["stocks_max"] == 25 and lists["lists_max"] == 5 and len(lists["lists"]) == 1
    first = lists["lists"][0]["id"]
    assert client.post(f"{P}/watchlists/{first}/stocks", json={"symbol": "ntpc"}, headers=h).status_code == 201
    new = client.post(f"{P}/watchlists", json={"name": "Defence"}, headers=h).json()
    assert new["lists"][-1]["name"] == "Defence"
    assert client.post(f"{P}/watchlists", json={"name": "defence"}, headers=h).status_code == 422                       # names are unique
    assert client.patch(f"{P}/watchlists/{new['id']}", json={"name": "Defence stocks"}, headers=h).json()["lists"][-1]["name"] == "Defence stocks"
    st = client.get(f"{P}/watchlists/{first}/stocks", headers=h).json()["stocks"]
    assert [s["symbol"] for s in st] == ["NTPC"]
    assert client.delete(f"{P}/watchlists/{first}/stocks/NTPC", headers=h).status_code == 200
    assert client.get(f"{P}/watchlists/{first}/stocks", headers=h).json()["stocks"] == []
    assert client.delete(f"{P}/watchlists/{new['id']}", headers=h).json()["lists"][0]["id"] == first
    r = client.delete(f"{P}/watchlists/{first}", headers=h)
    assert r.status_code == 409 and r.json()["error"]["code"] == "last_list"


def test_snapshot_fields_follow_visibility(client):
    h = sign_in(client)
    first = client.get(f"{P}/watchlists", headers=h).json()["lists"][0]["id"]
    client.post(f"{P}/watchlists/{first}/stocks", json={"symbol": "NTPC"}, headers=h)
    service.analytics().snap_put("NTPC", {"name": "NTPC", "price": 300.0, "low52": 200.0, "high52": 350.0, "tech_pct": 70, "tech_label": "Strong", "fund_pct": 65,
                                          "fund_label": "Good", "action": "BUY / ACCUMULATE", "as_of": "20 Nov"})
    snap = client.get(f"{P}/watchlists/{first}/stocks", headers=h).json()["stocks"][0]["snapshot"]
    assert "price" not in snap and "action" not in snap and snap["fund_pct"] == 65 and snap["tech_pct"] == 70                # Standard: no price, no call
    adm = sign_in(client, "boss")
    af = client.get(f"{P}/watchlists", headers=adm).json()["lists"][0]["id"]
    client.post(f"{P}/watchlists/{af}/stocks", json={"symbol": "NTPC"}, headers=adm)
    full = client.get(f"{P}/watchlists/{af}/stocks", headers=adm).json()["stocks"][0]["snapshot"]
    assert full["price"] == 300.0 and full["action"] == "BUY / ACCUMULATE"


def test_a_watchlist_holds_at_most_25_stocks(client):
    h = sign_in(client)
    first = client.get(f"{P}/watchlists", headers=h).json()["lists"][0]["id"]
    for i in range(25):
        assert client.post(f"{P}/watchlists/{first}/stocks", json={"symbol": f"S{i}"}, headers=h).status_code == 201
    r = client.post(f"{P}/watchlists/{first}/stocks", json={"symbol": "EXTRA"}, headers=h)
    assert r.status_code == 409 and r.json()["error"]["code"] == "list_full"


def test_one_users_lists_are_invisible_to_another(client):
    a, b = sign_in(client, "asha"), sign_in(client, "ben")
    mine = client.get(f"{P}/watchlists", headers=a).json()["lists"][0]["id"]
    for r in (client.get(f"{P}/watchlists/{mine}/stocks", headers=b), client.patch(f"{P}/watchlists/{mine}", json={"name": "x"}, headers=b),
              client.delete(f"{P}/watchlists/{mine}", headers=b), client.post(f"{P}/watchlists/{mine}/stocks", json={"symbol": "TCS"}, headers=b)):
        assert r.status_code == 404


def test_the_star_toggles_a_stock(client):
    h = sign_in(client, "boss")
    assert client.put(f"{P}/watchlists/star/NTPC", headers=h).json() == {"watched": True}
    assert client.get(f"{P}/stocks/NTPC", headers=h).json()["watched"] is True
    assert client.put(f"{P}/watchlists/star/NTPC", headers=h).json() == {"watched": False}


# ------------------------------------------------------------------------------------------------ admin
def test_admin_routes_refuse_everyone_else(client):
    h = sign_in(client)
    for path in ("/admin/overview", "/admin/users", "/admin/features", "/admin/jobs", "/admin/capacity", "/admin/export/users.csv"):
        r = client.get(P + path, headers=h)
        assert r.status_code == 403 and r.json()["error"]["code"] == "admin_only", path


def test_admin_dashboard_endpoints_return_json(client):
    h = sign_in(client, "boss")
    client.get(f"{P}/stocks/NTPC", headers=h)
    sign_in(client, "asha")
    o = client.get(f"{P}/admin/overview", params={"days": 7}, headers=h).json()
    assert o["kpis"]["total_users"] == 2 and o["kpis"]["analyses"] == 1 and isinstance(o["analyses"], list)
    for path in ("/admin/stocks", "/admin/people", "/admin/traffic", "/admin/capacity", "/admin/system"):
        r = client.get(P + path, headers=h)
        assert r.status_code == 200, (path, r.text)
    assert client.get(f"{P}/admin/stocks", headers=h).json()["top"][0]["symbol"] == "NTPC"


def test_admin_user_management_and_safety_rules(client):
    h = sign_in(client, "boss")
    sign_in(client, "asha")
    u = client.get(f"{P}/admin/users", params={"q": "asha"}, headers=h).json()
    assert u["total"] == 1 and u["users"][0]["role"] == "standard" and u["counts"]["standard"] >= 1
    uid = u["users"][0]["uid"]
    assert client.put(f"{P}/admin/users/{uid}/role", json={"role": "premium"}, headers=h).json()["role"] == "premium"
    assert client.get(f"{P}/admin/users", params={"role": "premium"}, headers=h).json()["total"] == 1
    assert client.put(f"{P}/admin/users/{uid}/role", json={"role": "king"}, headers=h).status_code == 422
    assert client.put(f"{P}/admin/users/nobody/role", json={"role": "premium"}, headers=h).status_code == 404
    r = client.put(f"{P}/admin/users/google:boss/role", json={"role": "standard"}, headers=h)
    assert r.status_code == 409 and r.json()["error"]["code"] == "own_role"
    other = sign_in(client, "ceo")
    service.analytics().db.execute("UPDATE users SET email=? WHERE uid='google:ceo'", (BOSS,))
    r = client.put(f"{P}/admin/users/google:ceo/role", json={"role": "standard"}, headers=h)
    assert r.status_code == 409 and r.json()["error"]["code"] == "locked"


def test_a_new_role_applies_on_the_next_request(client):
    user, admin = sign_in(client, "asha"), sign_in(client, "boss")
    assert "Trade Planner" not in client.get(f"{P}/me", headers=user).json()["nav"]
    client.put(f"{P}/admin/users/google:asha/role", json={"role": "premium"}, headers=admin)
    me = client.get(f"{P}/me", headers=user).json()
    assert me["role"] == "premium" and "Trade Planner" in me["nav"] and me["advisory"] is True


def test_admin_visibility_switches(client):
    h = sign_in(client, "boss")
    f = client.get(f"{P}/admin/features", headers=h).json()
    row = next(x for x in f["features"] if x["id"] == "tab.planner")
    assert row["visible"] == {"premium": True, "standard": False} and "Tabs" in f["groups"]
    assert client.put(f"{P}/admin/features", json={"id": "nope", "role": "standard", "visible": True}, headers=h).status_code == 422
    client.put(f"{P}/admin/features", json={"id": "tab.planner", "role": "standard", "visible": True}, headers=h)
    assert "Trade Planner" in client.get(f"{P}/me", headers=sign_in(client, "asha")).json()["nav"]
    client.post(f"{P}/admin/features/restore-defaults", headers=h)
    assert "Trade Planner" not in client.get(f"{P}/me", headers=sign_in(client, "asha")).json()["nav"]
    client.post(f"{P}/admin/features/show-all", params={"role": "standard"}, headers=h)
    assert client.get(f"{P}/me", headers=sign_in(client, "asha")).json()["hidden"] == []


def test_admin_scheduled_jobs(client, env):
    h = sign_in(client, "boss")
    j = client.get(f"{P}/admin/jobs", headers=h).json()
    ids = [x["id"] for x in j["jobs"]]
    assert {"sector_index", "garp_scan", "market_scan"} <= set(ids) and all(x["enabled"] for x in j["jobs"])
    assert client.put(f"{P}/admin/jobs/garp_scan", json={"enabled": False}, headers=h).json()["enabled"] is False
    assert next(x for x in client.get(f"{P}/admin/jobs", headers=h).json()["jobs"] if x["id"] == "garp_scan")["enabled"] is False
    assert client.put(f"{P}/admin/jobs/nope", json={"enabled": True}, headers=h).status_code == 404
    started = []
    from stockmatrix import jobs
    env.setattr(jobs, "run_now", lambda cache, job_id, source="manual", fn=None, at=None: started.append(job_id) or True)
    assert client.post(f"{P}/admin/jobs/market_scan/run", headers=h).status_code == 202 and started == ["market_scan"]
    # a stuck "Running" job can be stopped from the console
    import time
    service.cache().set(jobs._k("market_scan", "running"), {"since": time.time(), "beat": time.time(), "source": "manual", "token": "x"}, 3600)
    row = next(x for x in client.get(f"{P}/admin/jobs", headers=h).json()["jobs"] if x["id"] == "market_scan")
    assert row["running"] and row["beat"]
    assert client.post(f"{P}/admin/jobs/market_scan/stop", headers=h).json() == {"id": "market_scan", "stopped": True}
    assert next(x for x in client.get(f"{P}/admin/jobs", headers=h).json()["jobs"] if x["id"] == "market_scan")["running"] is None
    assert client.post(f"{P}/admin/jobs/market_scan/stop", headers=h).json()["stopped"] is False
    assert client.post(f"{P}/admin/jobs/nope/stop", headers=h).status_code == 404


def test_admin_exports_and_purge(client):
    h = sign_in(client, "boss")
    sign_in(client, "asha")
    u = client.get(f"{P}/admin/export/users.csv", headers=h)
    assert u.headers["content-type"].startswith("text/csv") and "asha@example.com" in u.text
    assert client.get(f"{P}/admin/export/events.csv", headers=h).status_code == 200
    assert client.post(f"{P}/admin/purge", params={"days": 400}, headers=h).json() == {"deleted": 0}
    assert client.post(f"{P}/admin/purge", params={"days": 5}, headers=h).status_code == 422


# ------------------------------------------------------------------------------------------------ helpers
def test_clean_makes_everything_json_safe():
    import numpy as np
    import pandas as pd
    from datetime import date
    out = clean({"a": float("nan"), "b": float("inf"), "c": np.float64(1.5), "d": np.int64(3), "e": (1, 2), "f": date(2026, 11, 20), "g": pd.DataFrame({"x": [1.0, math.nan]}),
                 "h": np.array([1, 2]), "i": {1, }})
    assert out == {"a": None, "b": None, "c": 1.5, "d": 3, "e": [1, 2], "f": "2026-11-20", "g": [{"x": 1.0}, {"x": None}], "h": [1, 2], "i": [1]}


def test_rolling_mean_and_chart_payload():
    assert presenters.rolling_mean([1, 2, 3, 4], 2) == [None, 1.5, 2.5, 3.5]
    data = [[f"2026-01-{i:02d}", float(i)] for i in range(1, 31)]
    p = presenters.chart_payload(data, show=10)
    assert len(p["dates"]) == len(p["close"]) == len(p["sma50"]) == 10 and p["sma50"][-1] is None and p["low52"] == 1.0 and p["high52"] == 30.0
    assert round(p["day_change_pct"], 2) == round((30 / 29 - 1) * 100, 2)
    assert presenters.chart_payload(None)["close"] == []


def test_facts_show_size_group_and_debt():
    r = synthetic("TEST")
    fund = {**r["fundamental"], "mcap_cr": 150000.0}
    facts = {k: (v, sub) for k, v, sub in presenters.facts_items(fund, r["technical"], 100.0, 200.0, 150.0)}
    assert facts["Market cap"][0] == "Rs 150,000 Cr" and facts["Size group"][0] == "Large cap" and facts["52-week range"] == ("100 – 200", "50% of the range")


def test_structure_screen_is_served_with_its_rows_and_hidden_for_standard(client, monkeypatch):
    rows = {"large": [{"symbol": "AAA", "stage": "Breakout", "conviction": 88, "fund": None, "flags": []}], "mid": [], "small": []}
    monkeypatch.setattr(service, "structure_picks", lambda: {"built": 1, "scanned": 5, "tiers": rows})
    monkeypatch.setitem(__import__("api.routes.market", fromlist=["x"]).SCREEN_FN, "market.structure", lambda: {"built": 1, "scanned": 5, "tiers": rows})
    std = sign_in(client, "asha")
    assert client.get(f"{P}/screens/structure", headers=std).status_code == 403          # off for Standard until an admin enables it
    h = sign_in(client)
    make_premium(client, h)
    r = client.get(f"{P}/screens/structure", headers=h).json()
    assert r["id"] == "structure" and r["data"]["tiers"]["large"][0]["symbol"] == "AAA"
    listed = {s["id"]: s["count"] for g in client.get(f"{P}/screens", headers=h).json()["groups"] for s in g["screens"]}
    assert listed["structure"] == 1


def test_trader_screens_hide_the_verdict_fields_from_standard_users(client, monkeypatch):
    row = {"symbol": "AAA", "name": "Aaa Ltd", "pattern": "Hammer", "kind": "Candlestick", "bias": "bull", "status": "Confirmed", "level": "200-day average", "vol_x": 1.8,
           "score": 80, "score10": 8.0, "tech": 80, "conviction": 82, "fund": 70, "stop": 95.0, "risk": 4.0, "risk_pct": 4.0, "t1": 105.0, "t2": 110.0,
           "invalidation": 95.0, "flags": ["x"], "others": [], "price": 100.0}
    tiers = {"large": [row], "mid": [], "small": []}
    mk = __import__("api.routes.market", fromlist=["x"])
    for fid in ("market.trader", "market.trader_warn"):
        monkeypatch.setitem(mk.SCREEN_FN, fid, lambda: {"built": 1, "scanned": 5, "tiers": tiers})
    admin, std = sign_in(client, "boss"), sign_in(client, "asha")
    assert client.get(f"{P}/screens/trader", headers=std).status_code == 403                 # off for Standard by default
    got = client.get(f"{P}/screens/trader", headers=admin).json()["data"]["tiers"]["large"][0]
    assert got["stop"] == 95.0 and got["score"] == 80 and got["pattern"] == "Hammer"          # Premium and Admin read the full row
    for fid in ("market.trader", "market.trader_warn"):
        client.put(f"{P}/admin/features", json={"id": fid, "role": "standard", "visible": True}, headers=admin)
    seen = client.get(f"{P}/screens/trader_warn", headers=std).json()["data"]["tiers"]["large"][0]
    assert seen["pattern"] == "Hammer" and seen["status"] == "Confirmed" and seen["symbol"] == "AAA"
    for k in ("score", "score10", "tech", "conviction", "stop", "risk", "t1", "t2", "invalidation", "flags", "fund"):
        assert k not in seen


def test_planner_has_no_minute_horizons_and_refuses_them(client, env):
    h = sign_in(client, "boss")
    r = client.post(f"{P}/planner", json={"symbol": "NTPC", "horizon": "intraday"}, headers=h)
    assert r.status_code == 422


def test_position_size_endpoint(client):
    admin, std = sign_in(client, "boss"), sign_in(client, "asha")
    body = {"capital": 500000, "risk_pct": 1, "entry": 100, "stop": 95}
    r = client.post(f"{P}/planner/size", json=body, headers=admin)
    assert r.status_code == 200 and r.json()["quantity"] == 1000 and r.json()["targets"][1]["price"] == 110
    bad = client.post(f"{P}/planner/size", json={**body, "stop": 105}, headers=admin)
    assert bad.status_code == 422 and "below the entry" in bad.json()["error"]["message"]
    assert client.post(f"{P}/planner/size", json=body, headers=std).status_code == 403          # the planner is off for Standard accounts


def test_smart_money_screen_serves_both_sides_and_strips_the_verdict_for_standard(client, monkeypatch):
    row = {"symbol": "AAA", "name": "Aaa Ltd", "bias": "bull", "elements": ["Break of structure", "Liquidity sweep", "Order block"], "stage": "In zone", "zone_kind": "Order block",
           "zone_lo": 100.5, "zone_hi": 101.6, "bos_level": 108.2, "bos_age": 5, "sweep_level": 99.0, "price": 101.7, "vol_x": 2.4, "rsi": 48.0, "date": "2026-11-12",
           "score": 85, "score10": 8.5, "tech": 85, "conviction": 85, "fund": None, "stop": 98.4, "risk": 3.3, "risk_pct": 3.3, "t1": 105.0, "t2": 108.3, "target_swing": 110.0,
           "invalidation": 98.4, "flags": ["x"]}
    data = {"built": 1, "scanned": 4, "tiers": {"large": [row], "mid": [], "small": []}, "warn": {"large": [{**row, "bias": "bear", "symbol": "BBB"}], "mid": [], "small": []}}
    monkeypatch.setitem(__import__("api.routes.market", fromlist=["x"]).SCREEN_FN, "market.smc", lambda: data)
    admin, std = sign_in(client, "boss"), sign_in(client, "asha")
    assert client.get(f"{P}/screens/smc", headers=std).status_code == 403
    full = client.get(f"{P}/screens/smc", headers=admin).json()["data"]
    assert full["tiers"]["large"][0]["stop"] == 98.4 and full["warn"]["large"][0]["symbol"] == "BBB"
    client.put(f"{P}/admin/features", json={"id": "market.smc", "role": "standard", "visible": True}, headers=admin)
    seen = client.get(f"{P}/screens/smc", headers=std).json()["data"]
    for side in ("tiers", "warn"):
        r = seen[side]["large"][0]
        assert r["elements"] and r["stage"] == "In zone" and r["zone_lo"] == 100.5
        for k in ("score", "conviction", "stop", "risk", "t1", "t2", "target_swing", "flags", "invalidation"):
            assert k not in r


def _with_fair_value(env):
    env.setenv("STOCKMATRIX_FAIR_VALUE", "1")
    from tests.test_fairvalue import layout
    from stockmatrix import fairvalue
    fvr = fairvalue.estimate(layout())
    def ev(sym, exch="NSE"):
        r = synthetic(sym)
        r["fundamental"]["fair_value"] = fvr
        r["technical"]["price"] = fvr["base"]["value"] * 1.1
        return {**r, "conclusion": None}
    env.setattr(core, "evaluate", ev)


def test_fair_value_is_for_admin_and_premium_and_standard_sees_multiples_only(client, env):
    _with_fair_value(env)
    admin, std = sign_in(client, "boss"), sign_in(client, "asha")
    fv = client.get(f"{P}/stocks/NTPC", headers=admin).json()["result"]["fundamental"]["fair_value"]
    assert fv["base"]["cautious"] <= fv["base"]["value"] <= fv["base"]["optimistic"] and fv["position"] in ("below", "near", "above") and "to_value_pct" in fv
    assert client.get(f"{P}/stocks/NTPC", headers=std).json()["result"]["fundamental"]["fair_value"] is None        # off for Standard by default
    client.put(f"{P}/admin/features", json={"id": "research.fairvalue", "role": "standard", "visible": True}, headers=admin)
    seen = client.get(f"{P}/stocks/NTPC", headers=std).json()["result"]["fundamental"]["fair_value"]
    assert seen == {"facts": {"pe": 20.0, "sector_pe": 25.0, "own_median_pe": 22.0, "own_years": 3.4}}
    assert client.get(f"{P}/stocks/NTPC/fair-value", headers=std).status_code == 403                              # the what-if is never for Standard


def test_what_if_recomputes_with_the_callers_rate_and_roe(client, env):
    _with_fair_value(env)
    admin = sign_in(client, "boss")
    base = client.get(f"{P}/stocks/NTPC/fair-value", headers=admin).json()
    harsh = client.get(f"{P}/stocks/NTPC/fair-value", params={"rate": 15, "roe": 8}, headers=admin).json()
    assert harsh["base"]["value"] < base["base"]["value"] and harsh["base"]["rate"] == 0.15 and harsh["base"]["roe_used"] == 8.0 and "position" in harsh
    assert client.get(f"{P}/stocks/NTPC/fair-value", params={"rate": 6}, headers=admin).status_code == 422
    assert client.get(f"{P}/stocks/NTPC/fair-value", params={"rate": 8, "terminal": 7}, headers=admin).status_code == 422       # rate must clear the terminal rate by a point


def test_what_if_says_so_when_there_is_no_estimate(client, env):
    env.setenv("STOCKMATRIX_FAIR_VALUE", "1")
    r = client.get(f"{P}/stocks/NTPC/fair-value", headers=sign_in(client, "boss"))
    assert r.status_code == 422 and r.json()["error"]["code"] == "analysis_error"


def test_candle_outlook_lean_is_for_admin_and_standard_sees_patterns_and_levels(client, env):
    from tests.test_outlook import series
    from stockmatrix import outlook, service
    env.setattr(service, "candle_outlook", lambda sym, exch="NSE": outlook.analyze(series("up")))
    admin, std = sign_in(client, "boss"), sign_in(client, "asha")
    a = client.get(f"{P}/planner/charts?symbol=NTPC", headers=admin).json()
    assert a["advisory"] and a["daily"]["direction"] == "Up" and a["alignment"] == "Aligned"
    assert client.get(f"{P}/planner/charts?symbol=NTPC", headers=std).status_code == 403                  # the Planner and its Charts are off for Standard by default
    client.put(f"{P}/admin/features", json={"id": "tab.planner", "role": "standard", "visible": True}, headers=admin)
    client.put(f"{P}/admin/features", json={"id": "planner.charts", "role": "standard", "visible": True}, headers=admin)
    s = client.get(f"{P}/planner/charts?symbol=NTPC", headers=std).json()
    assert not s["advisory"] and "direction" not in str(s) and "score" not in str(s) and s["daily"]["support"] is not None
    client.put(f"{P}/admin/features", json={"id": "planner.charts", "role": "standard", "visible": False}, headers=admin)
    assert client.get(f"{P}/planner/charts?symbol=NTPC", headers=std).status_code == 403


def test_fair_value_is_off_by_default(client, env):
    _with_fair_value(env)
    env.delenv("STOCKMATRIX_FAIR_VALUE")
    admin = sign_in(client, "boss")
    assert client.get(f"{P}/stocks/NTPC", headers=admin).json()["result"]["fundamental"]["fair_value"] is None
    assert client.get(f"{P}/stocks/NTPC/fair-value", headers=admin).status_code == 404
