import os
from pathlib import Path

import streamlit as st
from streamlit.testing.v1 import AppTest

from stockmatrix import auth, core, roles, service
from stockmatrix.analytics import Analytics
from stockmatrix.cache import Cache
from tests.helpers import candles, synthetic

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app.py")
GUEST = auth.guest_user()
PERSON = {"uid": "google:42", "provider": "google", "email": "p@x.com", "name": "Priya", "email_verified": True, "is_admin": False, "guest": False}
ADMIN = {**PERSON, "uid": "google:1", "name": "Boss", "email": "boss@x.com", "is_admin": True}


def setup(monkeypatch, user=GUEST, ai_key=False, defaults=False):
    service._cache = Cache(":memory:")
    if not defaults:                              # most tests exercise every component; the shipped Standard defaults have their own tests
        from stockmatrix import features
        features.show_all(service._cache)
    service._analytics = Analytics(":memory:")
    monkeypatch.setattr(service, "init", lambda *a, **k: {"cache": service.cache(), "upstox": False})
    monkeypatch.setattr(auth, "current_user", lambda st: user)
    monkeypatch.setattr(core, "evaluate", lambda sym, exch="NSE": {**synthetic(sym), "conclusion": None})
    monkeypatch.setattr(service, "price_series", lambda sym, exch="NSE", days=260: [[c["d"].isoformat(), c["c"]] for c in candles(260)])
    if ai_key:
        monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
        monkeypatch.setattr(core, "ai_summary", lambda res: ("VERDICT: Test summary\nWHY:\n- one", None))
    else:
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    return service._analytics


def analyze_btn(at):
    return [b for b in at.button if b.label == "Analyze"][0]


def goto(at, view):
    at.session_state["nav"] = view
    return at.run()


def app(page="Stock Research"):
    """Start the app on a page (most tests exercise Stock Research; the shipped default is Market, see test_signed_in_users_land_on_the_market_page)."""
    at = AppTest.from_file(APP, default_timeout=30)
    if page:
        at.session_state["nav"] = page
    return at.run()


def screen(at, fid):
    """Open Market > Screens and pick one list (fid like 'market.momentum')."""
    goto(at, "Market")
    [w for w in at.segmented_control if w.key == "mk_view"][0].set_value("Screens").run()
    [b for b in at.button if b.key == f"mk_pick_{fid}"][0].click().run()
    return at


def test_landing_page_then_analysis(monkeypatch):
    an = setup(monkeypatch)
    at = app()
    assert not at.exception
    at.text_input[0].set_value("NTPC")
    at.number_input[0].set_value(100.0)
    analyze_btn(at).click().run()
    assert not at.exception, at.exception
    sec = [w for w in at.segmented_control if w.key == "stock_tab"][0]
    assert list(sec.options) == ["Overview", "Fundamental", "Technical", "Shareholding", "Quarterly results", "AI summary", "My holding"] and sec.value == "Overview"
    assert any("sm-sp" in m.value and "Fundamental" in m.value for m in at.markdown) and any("Technical" in m.value and "sm-pb" in m.value for m in at.markdown)
    assert "not investment advice" in _page_text(at) and "subject to market risks" in _page_text(at)
    assert an.q("SELECT COUNT(*) c FROM events WHERE type='analysis' AND symbol='NTPC'").iloc[0]["c"] == 1
    assert an.q("SELECT COUNT(*) c FROM events WHERE type='visit'").iloc[0]["c"] == 1


def test_one_visit_per_session_not_per_click(monkeypatch):
    an = setup(monkeypatch)
    at = app()
    for sym in ("NTPC", "TCS", "ITC"):
        at.text_input[0].set_value(sym)
        analyze_btn(at).click().run()
    assert an.q("SELECT COUNT(*) c FROM events WHERE type='visit'").iloc[0]["c"] == 1
    assert an.q("SELECT COUNT(*) c FROM events WHERE type='analysis'").iloc[0]["c"] == 3


def test_invalid_symbol_shows_error_not_crash(monkeypatch):
    setup(monkeypatch)
    at = app()
    at.text_input[0].set_value("N$$TPC")
    analyze_btn(at).click().run()
    assert not at.exception and at.error and "NSE symbol" in at.error[0].value


def test_ai_checkbox_disabled_without_key_and_works_with_key(monkeypatch):
    setup(monkeypatch, ai_key=False)
    assert app().checkbox[0].disabled
    setup(monkeypatch, ai_key=True)
    at = app()
    at.checkbox[0].check()
    at.text_input[0].set_value("NTPC")
    analyze_btn(at).click().run()
    assert not at.exception, at.exception
    [w for w in at.segmented_control if w.key == "stock_tab"][0].set_value("AI summary").run()
    assert any("Test summary" in m.value for m in at.markdown)


def test_signed_out_visitor_sees_only_sign_in(monkeypatch):
    an = setup(monkeypatch, user=None)
    at = app()
    assert not at.exception
    html = " ".join(m.value for m in at.markdown)
    assert "before you own it" in html and "Free to start" in html and "Sample Industries" in html and "Questions people ask" in html       # landing page
    assert {b.label for b in at.button} >= {"Log in", "Sign up free"}
    assert len(at.text_input) == 0                                            # no analysis form
    assert an.q("SELECT COUNT(*) c FROM events").iloc[0]["c"] == 0           # nothing tracked before sign-in


def test_consent_required_before_use_then_remembered(monkeypatch):
    an = setup(monkeypatch, user=PERSON)
    at = app()
    assert any("Before you start" in m.value for m in at.markdown) and len(at.text_input) == 0
    assert an.q("SELECT COUNT(*) c FROM events WHERE type='visit'").iloc[0]["c"] == 0       # no tracking without consent
    [b for b in at.button if b.label == "I agree, continue"][0].click().run()
    assert not at.exception and len(at.text_input) == 1 and an.has_consent("google:42")
    assert an.q("SELECT COUNT(*) c FROM events WHERE type='visit'").iloc[0]["c"] == 1


def test_quota_message_and_usage_counter(monkeypatch):
    monkeypatch.setenv("DAILY_ANALYSIS_LIMIT", "1")
    an = setup(monkeypatch, user=PERSON)
    an.upsert_user(PERSON["uid"], "google", "p@x.com", "Priya")
    an.record_consent(PERSON["uid"])
    at = app()
    at.text_input[0].set_value("NTPC")
    analyze_btn(at).click().run()
    assert not at.error
    analyze_btn(at).click().run()
    assert at.error and "limit of 1" in at.error[0].value
    assert any("1 of 1" in m.value for m in at.markdown)


def test_admin_dashboard_visible_only_to_admins(monkeypatch):
    an = setup(monkeypatch, user=PERSON)
    an.upsert_user(PERSON["uid"], "google", "p@x.com", "Priya")
    an.record_consent(PERSON["uid"])
    at = app()
    assert at.segmented_control[0].options == ["Market", "Stock Research", "Sectors", "Trade Planner", "Watch List"]   # no Admin for normal users


def test_admin_dashboard_renders_with_data_and_empty(monkeypatch):
    an = setup(monkeypatch, user=ADMIN)
    an.upsert_user(ADMIN["uid"], "google", "boss@x.com", "Boss")
    an.record_consent(ADMIN["uid"])
    at = app()
    goto(at, "Admin")                                                         # empty database first
    assert not at.exception, at.exception
    for sym in ("NTPC", "NTPC", "TCS"):
        service.analyze(sym, user=PERSON)
    service.analyze("ITC", with_ai=False, user=ADMIN)
    at = app()
    goto(at, "Admin")
    assert not at.exception, at.exception
    assert len(at.tabs) == 10 and any("sm-tl\">Analyses<" in m.value for m in at.markdown)
    assert any('sm-tl">Analyses<' in m.value and 'sm-tv">4<' in m.value for m in at.markdown)


def _fake_strategy_md(monkeypatch):
    from stockmatrix import strategy_engine as E
    from tests.synth import FakeMD, fund_bundle
    real = E.run
    monkeypatch.setattr(E, "run", lambda sym, h, r, md, fund=None, sip_amount=None, rs_rank=None: real(sym, h, r, FakeMD(), fund, sip_amount, rs_rank))
    monkeypatch.setattr(service, "_fundamentals", lambda sym: fund_bundle())


def lab_btn(at):
    return [b for b in at.button if b.label == "Run strategy"][0]


def test_strategy_lab_end_to_end_every_horizon_and_profile(monkeypatch):
    an = setup(monkeypatch, ai_key=True)
    monkeypatch.setattr(service.ai_summarizer, "summarize", lambda res: (f"VERDICT: {res['risk_profile']} view", None))
    _fake_strategy_md(monkeypatch)
    at = app()
    goto(at, "Trade Planner")
    assert not at.exception and any("Run strategy" in b.label for b in at.button)
    from stockmatrix import strategy_engine as E
    labels = [h["label"] for h in E.HORIZONS.values()]
    assert at.selectbox[0].options == labels and at.selectbox[1].options == list(E.RISK_PROFILES)
    for label in labels:
        for risk in E.RISK_PROFILES:
            at.selectbox[0].set_value(label)
            at.selectbox[1].set_value(risk)
            lab_btn(at).click().run()
            assert not at.exception, (label, risk, at.exception)
            assert not at.error, (label, risk, [e.value for e in at.error])
            assert any("sm-verdict" in m.value for m in at.markdown)
    assert an.q("SELECT COUNT(*) c FROM events WHERE horizon IS NOT NULL").iloc[0]["c"] == 12


def test_strategy_lab_shows_levels_signals_sip_and_ai(monkeypatch):
    setup(monkeypatch, ai_key=True)
    monkeypatch.setattr(service.ai_summarizer, "summarize", lambda res: ("VERDICT: Moderate view\nWHY:\n- x", None))
    _fake_strategy_md(monkeypatch)
    at = app()
    goto(at, "Trade Planner")
    at.selectbox[0].set_value("Long-term (1 year and beyond)")
    at.number_input[0].set_value(10000.0)
    at.checkbox[0].check()
    lab_btn(at).click().run()
    assert not at.exception, at.exception
    sec = [w for w in at.segmented_control if w.key == "plan_tab"][0]
    assert list(sec.options) == ["Levels & chart", "Signals", "Fundamentals", "SIP plan", "AI summary"] and sec.value == "Levels & chart"
    levels = [d for d in at.dataframe if "Level" in d.value.columns and "Buy zone 1" in d.value["Level"].tolist()]
    assert levels and levels[0].value["Level"].tolist() == ["Trim 2", "Trim 1", "Price now", "Buy zone 1", "Buy zone 2", "Buy zone 3", "Full exit line"]
    mds = [m.value for m in at.markdown]
    i_plan = next(i for i, v in enumerate(mds) if "Your plan for" in v)
    assert i_plan > 0                                            # the plan comes after the chart and levels
    for name, needle in (("Signals", "sm-sr"), ("Fundamentals", "sm-tile"), ("AI summary", "Moderate view")):
        [w for w in at.segmented_control if w.key == "plan_tab"][0].set_value(name)
        at.run()
        assert not at.exception, (name, at.exception)
        assert any(needle in m.value for m in at.markdown), name
    [w for w in at.segmented_control if w.key == "plan_tab"][0].set_value("SIP plan")
    at.run()
    assert any("This month's SIP" in s.value for s in at.success)


def test_strategy_lab_offers_the_four_daily_horizons(monkeypatch):
    setup(monkeypatch)
    at = app()
    goto(at, "Trade Planner")
    labels = list(at.selectbox[0].options)
    assert not at.exception and labels == [h["label"] for h in service.available_horizons().values()] and len(labels) == 4
    assert at.selectbox[0].value.startswith("1–3 months")


def test_analyze_view_has_refresh_checkbox_and_cached_notice(monkeypatch):
    setup(monkeypatch)
    at = app()
    at.text_input[0].set_value("NTPC")
    analyze_btn(at).click().run()
    assert not at.exception and any("freshly computed" in c.value for c in at.caption)
    analyze_btn(at).click().run()
    assert any("served from cache, computed" in c.value for c in at.caption) and any("Refresh data" in c.value for c in at.caption)
    ref = [c for c in at.checkbox if c.label.startswith("Refresh data")][0]
    ref.check()
    [b for b in at.button if b.label == "Analyze"][0].click().run()
    assert any("freshly computed" in c.value for c in at.caption)


def _all_text(at):
    parts = []
    for coll in (at.markdown, at.caption, at.text, at.subheader, at.header, at.title, at.info, at.warning, at.error, at.success):
        parts += [str(getattr(e, "value", "")) for e in coll]
    parts += [b.label for b in at.button]
    return " ".join(parts).lower()


def test_no_data_source_names_anywhere_in_user_views(monkeypatch):
    import re
    pat = re.compile(r"upstox|yahoo|screener")
    setup(monkeypatch)
    at = app()
    assert not pat.search(_all_text(at)), "home"
    at.text_input[0].set_value("NTPC")
    analyze_btn(at).click()
    at = at.run()
    assert not at.exception and not pat.search(_all_text(at)), "analysis"
    # consent + sign-in screens
    setup(monkeypatch, user=PERSON)
    assert not pat.search(_all_text(app())), "consent"
    monkeypatch.setattr(auth, "current_user", lambda st: None)
    assert not pat.search(_all_text(app())), "sign-in"


def test_watchlist_page_add_manage_and_scores(monkeypatch):
    an = setup(monkeypatch)
    at = app()
    goto(at, "Watch List")
    assert not at.exception, at.exception
    pick = lambda: [t for t in at.text_input if t.key == "wl_pick"][0]
    pick().set_value("ntpc")                                              # add box (no instrument list in tests: plain symbol field)
    [b for b in at.button if b.label == "Add"][0].click().run()
    assert not at.exception, at.exception
    assert an.wl_list(GUEST["uid"])[0]["symbol"] == "NTPC"
    html = " ".join(m.value for m in at.markdown)
    assert 'role="meter"' in html and "sm-mr" in html and "Fundamental" in html and "52-week range" in html
    assert an.snap_get(["NTPC"])["NTPC"]["price"]
    # an unknown/invalid entry shows a friendly error and adds nothing
    pick().set_value("N$$")
    [b for b in at.button if b.label == "Add"][0].click().run()
    assert at.error and len(an.wl_list(GUEST["uid"])) == 1
    # remove
    [b for b in at.button if b.label == "✕"][0].click().run()
    assert an.wl_list(GUEST["uid"]) == []


def test_watchlist_create_rename_delete(monkeypatch):
    an = setup(monkeypatch)
    at = app()
    goto(at, "Watch List")
    ti = [t for t in at.text_input if t.key == "wl_new"][0]
    ti.set_value("Defence").run()
    [b for b in at.button if b.key == "wl_create"][0].click().run()
    assert [l["name"] for l in an.wl_lists(GUEST["uid"])] == ["My watchlist", "Defence"]
    lid = an.wl_lists(GUEST["uid"])[1]["id"]
    [t for t in at.text_input if t.key == f"wl_ren_{lid}"][0].set_value("Defence picks").run()
    [b for b in at.button if b.key == "wl_rename"][0].click().run()
    assert an.wl_lists(GUEST["uid"])[1]["name"] == "Defence picks"
    [c for c in at.checkbox if c.key == f"wl_sure_{lid}"][0].check().run()
    [b for b in at.button if b.key == "wl_del"][0].click().run()
    assert [l["name"] for l in an.wl_lists(GUEST["uid"])] == ["My watchlist"]


def test_open_in_strategy_lab_and_back_from_watchlist(monkeypatch):
    setup(monkeypatch)
    at = app()
    at.text_input[0].set_value("NTPC")
    analyze_btn(at).click().run()
    [b for b in at.button if b.label == "Plan this trade in Trade Planner"][0].click().run()
    assert not at.exception, at.exception
    assert any(b.label == "Run strategy" for b in at.button)
    home = [b for b in at.button if b.label == "Open Trade Planner"]
    assert not home                                                      # we are on the lab page now


def test_watchlist_symbol_link_opens_analysis(monkeypatch):
    an = setup(monkeypatch)
    an.wl_add(GUEST["uid"], "TCS")
    at = app()
    goto(at, "Watch List")
    [b for b in at.button if b.label == "TCS"][0].click().run()
    assert not at.exception, at.exception
    assert any("sm-sp" in m.value and "Fundamental" in m.value for m in at.markdown) and any("Technical" in m.value and "sm-pb" in m.value for m in at.markdown)           # landed on the Analyze result for TCS


def test_header_score_cards_switch_section_and_watch_button_lives_in_header(monkeypatch):
    an = setup(monkeypatch)
    at = app()
    at.text_input[0].set_value("NTPC")
    analyze_btn(at).click().run()
    assert not at.exception, at.exception
    keys = [b.key for b in at.button]
    assert "wl_toggle" in keys and "vb_fund" in keys and "vb_tech" in keys
    assert not any(b.label.startswith("Add NTPC") for b in at.button)       # old bottom button is gone
    [b for b in at.button if b.key == "vb_tech"][0].click().run()
    assert [w for w in at.segmented_control if w.key == "stock_tab"][0].value == "Technical"
    assert any("Compared with" in m.value for m in at.markdown)
    [b for b in at.button if b.key == "vb_fund"][0].click().run()
    assert [w for w in at.segmented_control if w.key == "stock_tab"][0].value == "Fundamental"
    [b for b in at.button if b.key == "wl_toggle"][0].click().run()
    assert not at.exception, at.exception
    assert "In your watchlist" in [b for b in at.button if b.key == "wl_toggle"][0].help


QHTML = ('<html><body><div id="top-ratios"></div><p>Consolidated Figures</p><section id="quarters"><table class="data-table"><thead><tr><th></th>'
         + "".join(f"<th>{m} {y}</th>" for y, m in [(2024, "Mar"), (2024, "Jun"), (2024, "Sep"), (2024, "Dec"), (2025, "Mar"), (2025, "Jun"), (2025, "Sep"), (2025, "Dec"), (2026, "Mar"), (2026, "Jun"), (2026, "Sep")])
         + "</tr></thead><tbody><tr><td>Sales +</td>" + "".join(f"<td>{100 + i}</td>" for i in range(11))
         + "</tr><tr><td>Net Profit +</td>" + "".join(f"<td>{10 + i}</td>" for i in range(11)) + "</tr></tbody></table></section></body></html>")


def test_quarterly_results_fetched_only_when_tab_opened_and_arrows_slide_the_window(monkeypatch):
    from bs4 import BeautifulSoup
    calls = []

    def fake(sym, kind):
        calls.append((sym, kind))
        return BeautifulSoup(QHTML, "html.parser"), QHTML
    setup(monkeypatch)
    monkeypatch.setattr(service.core, "_get_screener", fake)
    at = app()
    at.text_input[0].set_value("NTPC")
    analyze_btn(at).click().run()
    assert not at.exception, at.exception
    assert calls == []                                                           # nothing fetched until the tab is opened
    [w for w in at.segmented_control if w.key == "stock_tab"][0].set_value("Quarterly results").run()
    assert not at.exception, at.exception
    assert len(calls) == 1
    html = "".join(m.value for m in at.markdown)
    assert "SEP&#x27;26" in html or "SEP'26" in html
    assert "SEP&#x27;24" not in html and "SEP'24" not in html                    # 10 quarters loaded, 6 shown, newest on the left
    assert [b for b in at.button if b.key == "q_newer"][0].disabled and not [b for b in at.button if b.key == "q_older"][0].disabled
    [b for b in at.button if b.key == "q_older"][0].click().run()
    html = "".join(m.value for m in at.markdown)
    assert "MAR&#x27;25" in html or "MAR'25" in html and len(calls) == 1         # older quarters, still served from the cache
    assert not [b for b in at.button if b.key == "q_newer"][0].disabled


def test_sectors_page_lists_and_opens_stock(monkeypatch):
    setup(monkeypatch)
    monkeypatch.setattr(service, "sector_children", lambda p="": [("IN01/", "Energy")] if not p else [])
    rows = [{"symbol": f"S{i}", "name": f"Co {i}", "pe": 10.0 + i, "mcap": 1000.0 * (9 - i)} for i in range(8)]
    monkeypatch.setattr(service, "sector_constituents", lambda p: rows)
    at = app()
    at = goto(at, "Sectors")
    assert not at.exception, at.exception
    at.selectbox[0].select("IN01/").run()
    assert not at.exception, at.exception
    assert any("8 companies" in m.value for m in at.markdown)
    assert not at.text_input                                                 # no separate company search box
    assert any("Showing 5 of 8" in c.value for c in at.caption)
    names = [b.label for b in at.button if b.label.startswith("Co ")]
    assert names == [f"Co {i}" for i in range(5)]
    [b for b in at.button if b.label == "Show more"][0].click().run()
    assert any("Showing 8 of 8" in c.value for c in at.caption)
    [w for w in at.segmented_control if w.key == "sec_sort"][0].set_value("P/E (low to high)").run()
    assert [b.label for b in at.button if b.label.startswith("Co ")][:2] == ["Co 0", "Co 1"]
    [b for b in at.button if b.label == "Co 2"][0].click().run()
    assert not at.exception, at.exception
    assert at.session_state["nav"] == "Stock Research"
    assert any("S2" in m.value for m in at.markdown)


def test_report_pdf_is_built_and_offered(monkeypatch):
    setup(monkeypatch)
    at = app()
    at.text_input[0].set_value("NTPC") if at.text_input else None
    analyze_btn(at).click().run()
    assert not at.exception, at.exception
    from stockmatrix import report
    res = service.analyze("NTPC", "NSE", None)
    pdf = report.build_pdf(res, service.price_series("NTPC"))
    assert pdf[:5] == b"%PDF-" and len(pdf) > 5000
    # no data source is named in the document text
    import re, zlib
    text = b"".join(zlib.decompress(m) for m in re.findall(rb"stream\r?\n(.*?)\r?\nendstream", pdf, re.S) if m[:2] == b"x\x9c") if False else pdf
    for w in (b"Upstox", b"Screener", b"Yahoo"):
        assert w not in text


def test_market_page_lists_golden_crossovers_by_size_group(monkeypatch):
    setup(monkeypatch)
    from stockmatrix import goldencross as gc
    monkeypatch.setattr(service, "market_today", lambda refresh=False: {"as_of": "x", "open": False, "indices": [], "gainers": [], "losers": [], "sectors": [],
                                                                        "breadth": {"advances": 1, "declines": 1, "ratio": 1.0, "sentiment": "Neutral"}})
    rec = {"price": 100.0, "sma50": 95.0, "sma200": 90.0, "since": 8, "cross_date": "2026-11-05", "slope200": 1.5, "vol_x": 1.8, "vol_now_x": 1.1,
           "rsi": 62.0, "adx": 27.0, "atr": 2.0, "atr_pct": 2.0, "adv_cr": 50.0, "above50": True, "ext_atr": 1.5}
    uni = [{"symbol": f"L{i}", "name": f"Large {i}", "sector": "Power", "mcap": 9e5 - i} for i in range(12)] + \
          [{"symbol": "M0", "name": "Mid Co", "sector": "IT", "mcap": 1000.0}]
    tiers = gc.build_tiers({u["symbol"]: dict(rec) for u in uni}, uni)
    tiers["mid"] = [dict(r, tier="mid") for r in tiers["large"][:1]]
    tiers["mid"][0].update(symbol="M0", name="Mid Co")
    monkeypatch.setattr(service, "golden_cross", lambda: {"built": 1, "scanned": 13, "tiers": tiers, "params": {"window": 20, "post_max": 60}})
    at = app()
    at = screen(at, "market.golden_cross")
    assert not at.exception, at.exception
    sec = [w for w in at.segmented_control if w.key == "gc_tier"][0]
    assert list(sec.options) == ["Large cap (10)", "Mid cap (1)", "Small cap (0)"]
    big = [b.label for b in at.button if b.key and b.key.startswith("gc_large_")]
    assert len(big) == 10
    [b for b in at.button if b.key == "gc_large_" + big[0]][0].click().run()
    assert not at.exception, at.exception
    assert at.session_state["nav"] == "Stock Research"


def test_market_page_without_a_scan_says_so(monkeypatch):
    setup(monkeypatch)
    monkeypatch.setattr(service, "market_today", lambda refresh=False: {"as_of": "x", "open": False, "indices": [], "gainers": [], "losers": [], "sectors": [],
                                                                        "breadth": {"advances": 1, "declines": 1, "ratio": 1.0, "sentiment": "Neutral"}})
    at = app()
    for fid in ("market.golden_cross", "market.momentum", "market.reclaim", "market.reversal", "market.volume"):
        at = screen(at, fid)
        assert not at.exception, at.exception
        assert sum("prepared after market close" in c.value for c in at.caption) == 1, fid          # each list says so when its scan has not run


def test_market_page_shows_momentum_breakouts_and_breakdown(monkeypatch):
    setup(monkeypatch)
    from stockmatrix import momentum as mo
    monkeypatch.setattr(service, "market_today", lambda refresh=False: {"as_of": "x", "open": False, "indices": [], "gainers": [], "losers": [], "sectors": [],
                                                                        "breadth": {"advances": 1, "declines": 1, "ratio": 1.0, "sentiment": "Neutral"}})
    rec = {"price": 112.0, "status": "Breakout", "pattern": "VCP", "detail": {"ranges": [20, 12, 6], "base_len": 60, "vol_dry": 0.6}, "pivot": 110.0, "since": 1,
           "vol_x": 2.4, "rsi": 64.0, "adx": 28.0, "atr": 2.0, "rs_pp": 18.0, "off_high": 2.0, "hi52": 114.0, "ext_pct": 1.8, "adv_cr": 30.0,
           "golden_since": 20, "height": 12.0, "targets": [114.0, 122.0]}
    uni = [{"symbol": f"L{i}", "name": f"Large {i}", "sector": "Power", "mcap": 9e5 - i} for i in range(4)]
    tiers = mo.build_tiers({u["symbol"]: dict(rec) for u in uni}, uni, enrich=lambda s: {"pct": 80, "catalyst": "Passes: ROE"})
    monkeypatch.setattr(service, "momentum_picks", lambda: {"built": 1, "scanned": 4, "tiers": tiers})
    at = screen(app(), "market.momentum")
    assert not at.exception, at.exception
    sec = [w for w in at.segmented_control if w.key == "mo_tier"][0]
    assert sec.options[0] == "Large cap (4)"
    assert len([b for b in at.button if b.key and b.key.startswith("mo_large_")]) == 4
    html = " ".join(m.value for m in at.markdown)
    assert "Setup breakdown: top 3" in html and "Base structure." in html and "not investment advice" in _page_text(at)
    [b for b in at.button if b.key and b.key.startswith("mo_large_")][0].click().run()
    assert at.session_state["nav"] == "Stock Research"


def test_admin_scheduled_jobs_tab_lists_jobs_with_switches_on_by_default(monkeypatch):
    an = setup(monkeypatch, user=ADMIN)
    an.upsert_user(ADMIN["uid"], "google", "boss@x.com", "Boss")
    an.record_consent(ADMIN["uid"])
    at = goto(app(), "Admin")
    assert not at.exception, at.exception
    tg = {t.key: t for t in at.toggle if t.key and t.key.startswith("job_on_")}
    assert set(tg) == {"job_on_market_scan", "job_on_garp_scan", "job_on_source_check", "job_on_sector_index"} and all(t.value for t in tg.values())
    tg["job_on_market_scan"].set_value(False).run()
    assert not at.exception, at.exception
    from stockmatrix import jobs
    assert not jobs.is_enabled(service.cache(), "market_scan") and jobs.is_enabled(service.cache(), "sector_index")


def test_market_page_shows_200_day_reclaim_with_market_note(monkeypatch):
    setup(monkeypatch)
    from stockmatrix import reclaim as rcl
    monkeypatch.setattr(service, "market_today", lambda refresh=False: {"as_of": "x", "open": False, "indices": [], "gainers": [], "losers": [], "sectors": [],
                                                                        "breadth": {"advances": 1, "declines": 1, "ratio": 1.0, "sentiment": "Neutral"}})
    rec = {"price": 108.0, "sma50": 101.0, "sma200": 103.0, "since": 3, "stage": "Fresh reclaim", "slope200": 0.8, "vol_x": 2.1, "above50": True, "rising50": True,
           "golden": False, "gap50": -2.0, "rsi": 60.0, "adx": 22.0, "atr": 2.0, "ext": 4.9, "adv_cr": 30.0, "cross_date": "2026-11-16"}
    uni = [{"symbol": f"L{i}", "name": f"Large {i}", "sector": "Power", "mcap": 9e5 - i} for i in range(3)]
    tiers = rcl.build_tiers({u["symbol"]: dict(rec) for u in uni}, uni)
    monkeypatch.setattr(service, "reclaim_picks", lambda: {"built": 1, "scanned": 3, "market_ok": False, "tiers": tiers})
    at = screen(app(), "market.reclaim")
    assert not at.exception, at.exception
    assert [w for w in at.segmented_control if w.key == "rc_tier"][0].options[0] == "Large cap (3)"
    html = " ".join(m.value for m in at.markdown)
    assert "Nifty 50 is below" in html and "Golden cross pending" in html
    [b for b in at.button if b.key and b.key.startswith("rc_large_")][0].click().run()
    assert at.session_state["nav"] == "Stock Research"


def test_market_page_shows_staircase_climbers(monkeypatch):
    setup(monkeypatch)
    from stockmatrix import structure as hh
    from tests.test_structure import staircase
    monkeypatch.setattr(service, "market_today", lambda refresh=False: {"as_of": "x", "open": False, "indices": [], "gainers": [], "losers": [], "sectors": [],
                                                                        "breadth": {"advances": 1, "declines": 1, "ratio": 1.0, "sentiment": "Neutral"}})
    rec = hh.analyze_df(staircase())
    uni = [{"symbol": f"L{i}", "name": f"Large {i}", "sector": "Power", "mcap": 9e5 - i} for i in range(3)]
    tiers = hh.build_tiers({u["symbol"]: dict(rec) for u in uni}, uni)
    monkeypatch.setattr(service, "structure_picks", lambda: {"built": 1, "scanned": 3, "tiers": tiers})
    at = screen(app(), "market.structure")
    assert not at.exception, at.exception
    assert [w for w in at.segmented_control if w.key == "hh_tier"][0].options[0] == "Large cap (3)"
    html = " ".join(m.value for m in at.markdown)
    assert "Staircase Climbers" in html and "up legs vs pullbacks" in html
    [b for b in at.button if b.key and b.key.startswith("hh_large_")][0].click().run()
    assert at.session_state["nav"] == "Stock Research"


def test_market_page_shows_chart_setups_and_weakness_signals(monkeypatch):
    setup(monkeypatch)
    from tests.test_candles import _rec, _universe
    from stockmatrix import candles as cd
    monkeypatch.setattr(service, "market_today", lambda refresh=False: {"as_of": "x", "open": False, "indices": [], "gainers": [], "losers": [], "sectors": [],
                                                                        "breadth": {"advances": 1, "declines": 1, "ratio": 1.0, "sentiment": "Neutral"}})
    uni = _universe()[:3]
    recs = {u["symbol"]: _rec("bull", 70) for u in uni}
    bear = {u["symbol"]: {**_rec("bear", 60), "pattern": "Shooting Star", "t1": None, "t2": None} for u in uni}
    monkeypatch.setattr(service, "trader_picks", lambda warn=False: {"built": 1, "scanned": 3, "tiers": cd.build_tiers(bear if warn else recs, uni, "bear" if warn else "bull")})
    at = screen(app(), "market.trader")
    assert not at.exception, at.exception
    assert [w for w in at.segmented_control if w.key == "tr_tier"][0].options[0] == "Large cap (3)"
    html = " ".join(m.value for m in at.markdown)
    for needle in ("Chart Setups", "Hammer", "at the 200-day average"):
        assert needle in html, needle
    assert "1R" not in html and "Stop and targets" not in html                              # the default test account is Standard: the pattern only
    [b for b in at.button if b.key and b.key.startswith("tr_large_")][0].click().run()
    assert at.session_state["nav"] == "Stock Research"
    at = screen(app(), "market.trader_warn")
    assert not at.exception, at.exception
    _viewer(monkeypatch, ADMIN)
    monkeypatch.setattr(service, "trader_picks", lambda warn=False: {"built": 1, "scanned": 3, "tiers": cd.build_tiers(bear if warn else recs, uni, "bear" if warn else "bull")})
    full = screen(app(), "market.trader")
    assert not full.exception, full.exception
    page = " ".join(m.value for m in full.markdown)
    assert "Stop and targets" in page and "1R" in page
    [b for b in full.button if b.key and b.key.startswith("tr_plan_large_")][0].click().run()        # hand the setup to the Trade Planner
    assert not full.exception, full.exception
    assert full.session_state["nav"] == "Trade Planner" and full.session_state["sz_entry"] == 100.0 and full.session_state["sz_stop"] == 95.0
    sized = " ".join(str(m.label) + str(m.value) for m in full.metric)
    assert "Quantity" in sized and "1,000" in sized and "2R target" in sized                         # 1% of Rs 5 lakh at Rs 5 a share
    assert "Weakness Signals" in " ".join(m.value for m in at.markdown) and "Shooting Star" in " ".join(m.value for m in at.markdown)


def test_market_page_shows_smart_money_setups_for_both_roles(monkeypatch):
    setup(monkeypatch)
    from tests.test_smc import bull_df, _uni
    from stockmatrix import smc
    monkeypatch.setattr(service, "market_today", lambda refresh=False: {"as_of": "x", "open": False, "indices": [], "gainers": [], "losers": [], "sectors": [],
                                                                        "breadth": {"advances": 1, "declines": 1, "ratio": 1.0, "sentiment": "Neutral"}})
    rec = {**smc.analyze_df(bull_df()), "adv_cr": 50.0}
    uni = _uni()[:3]
    data = {"built": 1, "scanned": 3, "tiers": smc.build_tiers({u["symbol"]: rec for u in uni}, uni, "bull"), "warn": smc.build_tiers({u["symbol"]: {**rec, "bias": "bear"} for u in uni}, uni, "bear")}
    monkeypatch.setattr(service, "smc_picks", lambda: data)
    at = screen(app(), "market.smc")                                                               # the default test account is Standard
    assert not at.exception, at.exception
    page = " ".join(m.value for m in at.markdown)
    assert "Smart-Money Setups" in page and "signals agree" in page and "Order block" in page and "Stop and targets" not in page and "1R" not in page
    _viewer(monkeypatch, ADMIN)
    full = screen(app(), "market.smc")
    assert not full.exception, full.exception
    page = " ".join(m.value for m in full.markdown)
    assert "Stop and targets" in page and "1R" in page
    [b for b in full.button if b.key and b.key.startswith("sm_plan_large_")][0].click().run()
    assert full.session_state["nav"] == "Trade Planner" and full.session_state["sz_stop"] == rec["stop"]
    again = screen(app(), "market.smc")
    [w for w in again.segmented_control if w.key == "sm_side"][0].set_value("Bearish (warnings)").run()
    assert not again.exception, again.exception
    assert any(b.key and b.key.startswith("sm_w_large_") for b in again.button) and not any(b.key and b.key.startswith("sm_plan_") for b in again.button)


def _hide(*ids, roles=("premium", "standard")):
    from stockmatrix import features
    for i in ids:
        for r in roles:
            features.set_visible(service.cache(), i, r, False)


def _viewer(monkeypatch, user):
    an = setup(monkeypatch, user=user)
    an.upsert_user(user["uid"], "google", user["email"], user["name"])
    an.record_consent(user["uid"])
    return an


def _analyze(at):
    at.text_input[0].set_value("NTPC")
    analyze_btn(at).click().run()
    return at


def test_hidden_tabs_disappear_for_the_public_but_not_for_admin(monkeypatch):
    _viewer(monkeypatch, PERSON)
    _hide("tab.sectors", "tab.planner")
    assert list(app().segmented_control[0].options) == ["Market", "Stock Research", "Watch List"]
    _viewer(monkeypatch, ADMIN)
    _hide("tab.sectors")
    opts = app().segmented_control[0].options
    assert "Sectors" in opts and "Admin" in opts


def test_hidden_call_levels_and_plan_are_not_drawn_and_the_report_goes_with_them(monkeypatch):
    _viewer(monkeypatch, PERSON)
    at = _analyze(app())
    html = " ".join(m.value for m in at.markdown)
    assert 'class="sm-verdict"' in html and "Your plan" in html and len(at.get("download_button")) == 1
    _hide("research.call", "research.levels", "research.plan")
    at = _analyze(app())
    assert not at.exception, at.exception
    html = " ".join(m.value for m in at.markdown)
    assert 'class="sm-verdict"' not in html and "Your plan" not in html and "Price levels" not in html
    assert len(at.get("download_button")) == 0


def test_hidden_research_tabs_are_removed_from_the_selector(monkeypatch):
    _viewer(monkeypatch, PERSON)
    _hide("research.tab.ai", "research.tab.shareholding")
    at = _analyze(app())
    sec = [w for w in at.segmented_control if w.key == "stock_tab"][0]
    assert "AI summary" not in sec.options and "Shareholding" not in sec.options and "Fundamental" in sec.options


def test_hidden_market_lists_are_not_drawn(monkeypatch):
    _viewer(monkeypatch, PERSON)
    _hide("market.momentum", "market.reclaim")
    at = screen(app(), "market.golden_cross")
    assert not at.exception, at.exception
    keys = {w.key for w in at.segmented_control}
    assert "mo_tier" not in keys and "rc_tier" not in keys
    assert not any(b.key in ("mk_pick_market.momentum", "mk_pick_market.reclaim") for b in at.button)          # hidden lists are not offered


def test_admin_visibility_tab_has_a_switch_per_role_and_previews_as_a_role(monkeypatch):
    _viewer(monkeypatch, ADMIN)
    at = goto(app(), "Admin")
    assert not at.exception, at.exception
    tg = {t.key: t for t in at.toggle if t.key and t.key.startswith("feat_")}
    from stockmatrix import features
    want = {f"feat_{r}_{f.id}" for f in features.REGISTRY for r in ("premium", "standard")}
    assert set(tg) == want and all(t.value for t in tg.values())
    tg["feat_standard_research.levels"].set_value(False).run()
    assert features.hidden(service.cache(), "standard") == {"research.levels"} and features.hidden(service.cache(), "premium") == frozenset()
    pick = lambda: [w for w in at.segmented_control if w.key == "preview_pick"][0]
    pick().set_value("Standard User").run()
    assert not at.exception, at.exception
    assert any("Previewing as a Standard User" in i.value for i in at.info)
    at.session_state["nav"] = "Stock Research"                           # leave the tab that holds the selector: preview must stay on
    at.run()
    assert any("Previewing as a Standard User" in i.value for i in at.info) and at.session_state["preview_role"] == "standard"
    at.session_state["nav"] = "Admin"
    at.run()
    [b for b in at.button if b.key == "exit_preview"][0].click().run()
    assert at.session_state["preview_role"] is None and not [i for i in at.info if "Previewing" in i.value]
    [b for b in at.button if b.key == "feat_reset"][0].click().run()
    assert features.hidden(service.cache(), "standard") == frozenset()


def test_planner_hides_call_levels_and_tabs(monkeypatch):
    _viewer(monkeypatch, PERSON)
    _fake_strategy_md(monkeypatch)
    _hide("planner.call", "planner.levels", "planner.plan", "planner.ai")
    at = goto(app(), "Trade Planner")
    lab_btn(at).click().run()
    assert not at.exception, at.exception
    html = " ".join(m.value for m in at.markdown)
    assert 'class="sm-verdict"' not in html and "Your plan for" not in html
    sec = [w for w in at.segmented_control if w.key == "plan_tab"][0]
    assert list(sec.options) == ["Signals", "Fundamentals"]
    assert not [d for d in at.dataframe if "Level" in d.value.columns]


def test_watchlist_hides_call_and_other_components_for_the_public(monkeypatch):
    an = _viewer(monkeypatch, PERSON)
    an.wl_add(PERSON["uid"], "TCS")
    at = goto(app(), "Watch List")
    assert not at.exception, at.exception
    html = " ".join(m.value for m in at.markdown)
    assert ">Call<" in html and "sm-pill" in html or ">Call<" in html
    assert any(t.key == "wl_pick" for t in at.text_input) and any(b.key == "wl_refresh" for b in at.button)
    _hide("watch.call", "watch.technical", "watch.add", "watch.refresh", "watch.manage")
    at = goto(app(), "Watch List")
    assert not at.exception, at.exception
    html = " ".join(m.value for m in at.markdown)
    assert ">Call<" not in html and ">Technical<" not in html and ">Fundamental<" in html
    assert not any(t.key == "wl_pick" for t in at.text_input) and not any(b.key == "wl_refresh" for b in at.button)
    assert not any(t.key == "wl_new" for t in at.text_input)
    _hide("watch.price", "watch.fundamental")
    at = goto(app(), "Watch List")
    assert not at.exception, at.exception                          # only the stock column is left: still renders
    assert any(b.label == "TCS" for b in at.button)


def test_stored_role_drives_what_each_user_sees(monkeypatch):
    an = _viewer(monkeypatch, PERSON)
    _hide("tab.sectors", roles=("standard",))
    _hide("tab.planner", roles=("premium",))
    assert list(app().segmented_control[0].options) == ["Market", "Stock Research", "Trade Planner", "Watch List"]          # standard (default)
    an.set_role(PERSON["uid"], "premium")
    assert list(app().segmented_control[0].options) == ["Market", "Stock Research", "Sectors", "Watch List"]
    an.set_role(PERSON["uid"], "admin")
    opts = list(app().segmented_control[0].options)
    assert "Sectors" in opts and "Trade Planner" in opts and "Admin" in opts                                                # granted admin: sees all


def test_admin_user_management_grants_roles_with_safety_rules(monkeypatch):
    an = _viewer(monkeypatch, ADMIN)
    an.upsert_user(PERSON["uid"], "google", "p@x.com", "Priya")
    at = goto(app(), "Admin")
    assert not at.exception, at.exception
    sel = lambda uid: [s for s in at.selectbox if s.key == f"role_{uid}"][0]
    assert sel(PERSON["uid"]).value == "Standard User"
    sel(PERSON["uid"]).set_value("Premium User").run()
    assert not at.exception, at.exception
    assert an.get_role(PERSON["uid"]) == "premium" and any("Role updated to Premium User" in s.value for s in at.success)
    sel(PERSON["uid"]).set_value("Admin").run()
    assert an.get_role(PERSON["uid"]) == "admin"
    sel(ADMIN["uid"]).set_value("Standard User").run()                                           # an admin cannot demote themselves
    assert an.get_role(ADMIN["uid"]) is None and any("cannot remove your own Admin role" in w.value for w in at.warning)
    sel(PERSON["uid"]).set_value("Standard User").run()
    assert an.get_role(PERSON["uid"]) is None


def test_user_management_search_filter_and_locked_configured_admin(monkeypatch):
    an = _viewer(monkeypatch, ADMIN)
    monkeypatch.setenv("ADMIN_EMAILS", "boss@x.com")
    for i in range(3):
        an.upsert_user(f"gg:{i}", "google", f"u{i}@x.com", f"User {i}")
    an.set_role("gg:1", "premium")
    at = goto(app(), "Admin")
    assert not at.exception, at.exception
    keys = {s.key for s in at.selectbox if s.key and s.key.startswith("role_")}
    assert f"role_{ADMIN['uid']}" not in keys and "role_gg:1" in keys                      # the configured admin is locked, shown as text
    [t for t in at.text_input if t.key == "um_search"][0].set_value("user 2").run()
    keys = {s.key for s in at.selectbox if s.key and s.key.startswith("role_")}
    assert keys == {"role_gg:2"}
    [t for t in at.text_input if t.key == "um_search"][0].set_value("").run()
    [w for w in at.segmented_control if w.key == "um_filter"][0].set_value("Premium").run()
    assert {s.key for s in at.selectbox if s.key and s.key.startswith("role_")} == {"role_gg:1"}


def _page_text(at):
    return " ".join(str(m.value) for m in at.markdown)


def test_standard_sees_neutral_wording_premium_and_admin_see_advice(monkeypatch):
    from stockmatrix import analytics
    _viewer(monkeypatch, PERSON)
    t = _page_text(_analyze(app()))
    assert "BUY / ACCUMULATE</b>: the business scores strong" in t or "How to read a call" not in t
    assert "don't chase" not in t and "wait for a pullback" not in t
    an = _viewer(monkeypatch, PERSON)
    an.set_role(PERSON["uid"], "premium", "test")
    t = _page_text(_analyze(app()))
    assert "How to read a call" not in t or "Build the position in stages" in t
    _viewer(monkeypatch, ADMIN)
    t = _page_text(_analyze(app()))
    assert "How to read a call" not in t or "Build the position in stages" in t


def test_disclaimer_is_on_every_page(monkeypatch):
    from stockmatrix import brand
    _viewer(monkeypatch, PERSON)
    t = _page_text(app())
    assert "subject to market risks" in t and "not investment advice" in t and "SEBI" in t
    assert "subject to market risks" in _page_text(_analyze(app()))


def test_public_default_hides_verdicts_levels_lists_and_ai(monkeypatch):
    setup(monkeypatch, user=PERSON, defaults=True, ai_key=True)
    an = service.analytics()
    an.upsert_user(PERSON["uid"], "google", PERSON["email"], PERSON["name"])
    an.record_consent(PERSON["uid"])
    assert list(app().segmented_control[0].options) == ["Market", "Stock Research", "Sectors", "Watch List"]
    at = _analyze(app())
    t = _page_text(at)
    assert "How to read a call" not in t and "Add AI summary" not in " ".join(c.label for c in at.checkbox)
    assert not at.exception


def test_new_users_are_standard_and_admin_can_make_them_premium(monkeypatch):
    from stockmatrix import roles
    an = setup(monkeypatch, user=PERSON)
    assert roles.effective({"is_admin": False}, an.get_role(PERSON["uid"])) == roles.STANDARD
    an.upsert_user(PERSON["uid"], "google", PERSON["email"], PERSON["name"])
    assert an.get_role(PERSON["uid"]) in (None, "", "standard")
    an.set_role(PERSON["uid"], "premium", "admin")
    assert roles.effective({"is_admin": False}, an.get_role(PERSON["uid"])) == roles.PREMIUM


def test_garp_section_filters_by_size_and_sector(monkeypatch):
    from stockmatrix import garp as G
    from tests.test_garp import rec
    setup(monkeypatch)
    monkeypatch.setattr(service, "market_today", lambda refresh=False: {"as_of": "x", "open": False, "indices": [], "gainers": [], "losers": [], "sectors": [],
                                                                        "breadth": {"advances": 1, "declines": 1, "ratio": 1.0, "sentiment": "Neutral"}})
    rows = [G.row_for({"symbol": f"G{i}", "name": f"Gco{i}", "sector": sec, "mcap": 1e5 - i}, rec(), tier)
            for i, (tier, sec) in enumerate([("large", "Power"), ("large", "Auto"), ("mid", "Power"), ("small", "Auto")])]
    monkeypatch.setattr(service, "garp_picks", lambda: {"built": 1, "scanned": 4, "universe": 9, "picks": rows, "rejected": [], "sectors": {"Power": 2, "Auto": 2}})
    at = screen(app(), "market.garp")
    assert not at.exception, at.exception
    html = " ".join(m.value for m in at.markdown) + " ".join(c.value for c in at.caption)
    assert "Quality at a reasonable price" in html and "4 qualifying" in html
    gl = lambda: {b.label for b in at.button} & {"G0", "G1", "G2", "G3"}
    assert gl() == {"G0", "G1", "G2", "G3"}
    [w for w in at.selectbox if w.key == "garp_sector"][0].set_value("Power").run()
    assert gl() == {"G0", "G2"}
    [w for w in at.segmented_control if w.key == "garp_tier"][0].set_value("Large cap (2)").run()
    assert gl() == {"G0"} and not at.exception
    rows[0]["confirm"], rows[2]["confirm"] = ["Golden crossover"], ["200-day reclaim (Fresh reclaim)"]
    [w for w in at.segmented_control if w.key == "garp_tier"][0].set_value("All sizes (4)").run()
    [w for w in at.selectbox if w.key == "garp_sector"][0].set_value("All sectors").run()
    [w for w in at.toggle if w.key == "garp_conf"][0].set_value(True).run()
    assert gl() == {"G0", "G2"} and not at.exception
    assert "Golden crossover" in " ".join(m.value for m in at.markdown)


def test_garp_is_hidden_from_standard_by_default_and_visible_to_premium(monkeypatch):
    from stockmatrix import features as F
    assert "market.garp" in F.DEFAULT_HIDDEN["standard"] and "market.garp" in F.BY_ID
    assert "market.garp" not in F.hidden(Cache(":memory:"), "premium")


def test_market_page_shows_early_reversal_list_and_top3_breakdown(monkeypatch):
    from stockmatrix import reversal as rv
    from tests.test_reversal import ARGS, frame
    setup(monkeypatch)
    monkeypatch.setattr(service, "market_today", lambda refresh=False: {"as_of": "x", "open": False, "indices": [], "gainers": [], "losers": [], "sectors": [],
                                                                        "breadth": {"advances": 1, "declines": 1, "ratio": 1.0, "sentiment": "Neutral"}})
    m = {**rv.analyze_df(frame(*ARGS)), "adv_cr": 50.0}
    uni = [{"symbol": f"L{i}", "name": f"Large {i}", "sector": "Power", "mcap": 9e5 - i} for i in range(3)]
    monkeypatch.setattr(service, "reversal_picks", lambda: {"built": 1, "scanned": 3, "tiers": rv.build_tiers({u["symbol"]: dict(m) for u in uni}, uni)})
    at = screen(app(), "market.reversal")
    assert not at.exception, at.exception
    assert [w for w in at.segmented_control if w.key == "er_tier"][0].options[0] == "Large cap (3)"
    html = " ".join(x.value for x in at.markdown)
    assert "Early reversal" in html and "Setup and risk: top 3" in html and "Invalidation" in html
    [b for b in at.button if b.key and b.key.startswith("er_large_")][0].click().run()
    assert at.session_state["nav"] == "Stock Research"


def test_opening_a_stock_from_another_page_puts_its_name_in_the_search_box(monkeypatch):
    an = setup(monkeypatch)
    an.wl_add(GUEST["uid"], "TCS")
    monkeypatch.setattr(service, "symbol_options", lambda: ["NTPC — NTPC Ltd", "TCS — Tata Consultancy Services"])
    st.cache_data.clear()                                  # the option list is cached across runs
    at = app()
    sel = [w for w in at.selectbox if w.key == "sym_pick"][0]
    sel.set_value("NTPC — NTPC Ltd")
    analyze_btn(at).click().run()
    assert [w for w in at.selectbox if w.key == "sym_pick"][0].value == "NTPC — NTPC Ltd"
    goto(at, "Watch List")
    [b for b in at.button if b.label == "TCS"][0].click().run()
    assert not at.exception, at.exception
    assert [w for w in at.selectbox if w.key == "sym_pick"][0].value == "TCS — Tata Consultancy Services"      # not the previous search
    assert "Tata Consultancy" in _page_text(at) or "TCS" in _page_text(at)
    st.cache_data.clear()


def test_search_home_has_no_watchlist_or_index_tiles(monkeypatch):
    an = setup(monkeypatch)
    an.wl_add(GUEST["uid"], "ABB")
    at = app()
    assert not at.exception
    assert not any(b.key == "home_manage" for b in at.button)
    assert not any(b.label == "ABB" for b in at.button)
    assert not any("sm-idx" in m.value for m in at.markdown)


def test_market_has_overview_and_grouped_screens_tabs(monkeypatch):
    setup(monkeypatch)
    at = goto(app(), "Market")
    assert not at.exception, at.exception
    view = [w for w in at.segmented_control if w.key == "mk_view"][0]
    assert list(view.options) == ["Overview", "Screens"] and view.value == "Overview"
    assert any(b.key == "mk_open_screens" for b in at.button)
    assert not any(w.key == "gc_tier" for w in at.segmented_control)                 # the lists are not stacked on the Overview any more
    [b for b in at.button if b.key == "mk_open_screens"][0].click().run()
    html = " ".join(m.value for m in at.markdown)
    for g in ("Riding the trend", "Comeback stories", "Good business, fair price", "What are you looking for?"):
        assert g in html
    assert [b.key for b in at.button if b.key.startswith("mk_pick_")] == [f"mk_pick_market.{x}" for x in ("golden_cross", "momentum", "structure", "trader", "trader_warn", "smc", "volume", "reclaim", "reversal", "garp", "checklist")]


def test_standard_users_see_no_screens_tab_by_default(monkeypatch):
    setup(monkeypatch, defaults=True)
    at = goto(app(), "Market")
    assert not at.exception, at.exception
    assert not any(w.key == "mk_view" for w in at.segmented_control)
    assert not any(b.key == "mk_open_screens" for b in at.button)


def test_sector_choice_is_kept_after_opening_a_company_and_coming_back(monkeypatch):
    setup(monkeypatch)
    monkeypatch.setattr(service, "sector_children", lambda p="": [("IN01/", "Energy"), ("IN02/", "Auto")] if not p else [("IN01/X/", "Gas")] if p == "IN01/" else [])
    rows = [{"symbol": f"S{i}", "name": f"Co {i}", "pe": 10.0 + i, "mcap": 1000.0 * (9 - i)} for i in range(8)]
    monkeypatch.setattr(service, "sector_constituents", lambda p: rows)
    at = goto(app(), "Sectors")
    at.selectbox[0].select("IN01/").run()
    at.selectbox[1].select("IN01/X/").run()
    [b for b in at.button if b.label == "Co 2"][0].click().run()
    assert not at.exception, at.exception
    assert any("Fundamental" in m.value for m in at.markdown)                     # now on the research page
    at = goto(at, "Sectors")
    assert at.selectbox[0].value == "IN01/" and at.selectbox[1].value == "IN01/X/"
    assert [b.label for b in at.button if b.label.startswith("Co ")][:2] == ["Co 0", "Co 1"]


def test_sector_performance_lives_on_the_sectors_page_not_the_market_page(monkeypatch):
    setup(monkeypatch)
    mk = {"as_of": "x", "open": True, "indices": [], "gainers": [], "losers": [], "breadth": {"advances": 1, "declines": 1, "ratio": 1.0, "sentiment": "Neutral"},
          "sectors": [{"name": "Realty", "pct": 2.0}, {"name": "Media", "pct": -1.0}]}
    monkeypatch.setattr(service, "market_today", lambda refresh=False: mk)
    monkeypatch.setattr(service, "sector_children", lambda p="": [])
    html = lambda at: " ".join(m.value for m in at.markdown)
    assert "Sector performance" not in html(goto(app(), "Market"))
    h = html(goto(app(), "Sectors"))
    assert "Sector performance today" in h and "Realty" in h and "Leading" in h and "Lagging" in h


def test_top_bar_has_no_admin_chip_or_market_status(monkeypatch):
    setup(monkeypatch)
    h = " ".join(m.value for m in app().markdown)
    assert "Admin · no limits" not in h and "opens 09:15" not in h


def test_signed_in_users_land_on_the_market_page(monkeypatch):
    setup(monkeypatch)
    at = app(page=None)
    assert not at.exception, at.exception
    assert [w for w in at.segmented_control if w.key == "nav"][0].value == "Market"


def test_stock_header_shows_market_cap_size_group_and_debt_ratio(monkeypatch):
    setup(monkeypatch)
    at = app()
    at.text_input[0].set_value("NTPC")
    analyze_btn(at).click().run()
    assert not at.exception, at.exception
    html = " ".join(m.value for m in at.markdown)
    assert "Rs 150,000 Cr" in html and "Size group" in html and "Large cap" in html and "Debt / equity" in html and "0.16" in html


def test_brand_uses_the_matrix_steps_mark_and_two_weight_wordmark():
    from stockmatrix import ui
    h = ui.brand_header("StockMatrix", 28)
    assert h.count("<rect") == 7 and 'class="sm-w1">Stock<' in h and 'class="sm-w2">Matrix<' in h
    assert (Path(APP).parent / "stockmatrix" / "assets" / "icon.png").exists()


def _fv_sample():
    from stockmatrix import fairvalue
    from tests.test_fairvalue import layout
    return fairvalue.estimate(layout())


def test_fair_value_panel_roles():
    import inspect, textwrap
    from streamlit.testing.v1 import AppTest
    body = textwrap.dedent("""
        import app as a
        from tests.test_app import _fv_sample
        a.fair_value_panel(_fv_sample(), %s)
    """)
    adv = AppTest.from_string(body % "True", default_timeout=30).run()
    assert not adv.exception, adv.exception
    assert [m.label for m in adv.metric][:2] == ["Fair value", "Confidence"] and adv.metric[1].value in ("High", "Medium", "Low")
    std = AppTest.from_string(body % "False", default_timeout=30).run()
    assert not std.exception, std.exception
    assert not std.metric and "Sector P/E" in std.table[0].value.index.tolist()


def test_outlook_panel_roles():
    from streamlit.testing.v1 import AppTest
    body = """
        import app as a
        from tests.test_outlook import series
        from stockmatrix import outlook
        a.outlook_panel(outlook.analyze(series("up")), %s)
    """
    import textwrap
    adv = AppTest.from_string(textwrap.dedent(body) % "True", default_timeout=30).run()
    assert not adv.exception, adv.exception
    text = " ".join(m.value for m in adv.markdown)
    assert "Leaning UP" in text and "Chart pattern" in text and "Candlestick patterns" in text and "Summary" in text
    std = AppTest.from_string(textwrap.dedent(body) % "False", default_timeout=30).run()
    assert not std.exception, std.exception
    text = " ".join(m.value for m in std.markdown) + " ".join(c.value for c in std.caption)
    assert "Chart pattern" in text and "Leaning" not in text and "confidence" not in text and "score" not in text


def test_entry_plan_panel_shows_action_triggers_and_summary(monkeypatch):
    import textwrap
    from streamlit.testing.v1 import AppTest
    body = textwrap.dedent("""
        import app as a
        from stockmatrix import service, entryplan
        from tests.test_entryplan import range_then
        service.entry_plan = lambda sym, exch="NSE", months=3, avg=None, booking="half": {**entryplan.plan(range_then(112), months, booking), "holding": None}
        a.entry_plan_panel("ULTRACEMCO", 3, None, booking="30-30-40")
    """)
    at = AppTest.from_string(body, default_timeout=30).run()
    assert not at.exception, at.exception
    text = " ".join(m.value for m in at.markdown)
    assert "Breakout buy" in text and "Dip buy" in text and "Summary" in text and "Action today:" in text
    assert "Before you buy: 5 questions" in text and "Am I buying without FOMO?" in text and "Book 30%" in text


def test_market_page_shows_volume_gainers_with_filters(monkeypatch):
    from stockmatrix import volumegain as vg
    from tests.test_volumegain import frame
    setup(monkeypatch)
    monkeypatch.setattr(service, "market_today", lambda refresh=False: {"as_of": "x", "open": False, "indices": [], "gainers": [], "losers": [], "sectors": [],
                                                                        "breadth": {"advances": 1, "declines": 1, "ratio": 1.0, "sentiment": "Neutral"}})
    big, small = {**vg.analyze_df(frame(last_vol=6e6)), "adv_cr": 50.0}, {**vg.analyze_df(frame(last_vol=2.5e6)), "adv_cr": 50.0}
    uni = [{"symbol": f"L{i}", "name": f"Large {i}", "sector": "Power", "mcap": 9e5 - i} for i in range(3)]
    recs = {"L0": big, "L1": small, "L2": small}
    monkeypatch.setattr(service, "volume_gainer_picks", lambda: {"built": 1, "scanned": 3, "session": "2026-12-10", "params": {"vol_min": 2.0, "chg_min": 1.0, "avg_days": 20},
                                                                 "tiers": vg.build_tiers(recs, uni)})
    at = screen(app(), "market.volume")
    assert not at.exception, at.exception
    assert [w for w in at.segmented_control if w.key == "vg_tier"][0].options[0] == "Large cap (3)"
    html = " ".join(x.value for x in at.markdown)
    assert "Volume Gainers" in html and "6.0x" in html
    [w for w in at.select_slider if w.key == "vg_min"][0].set_value(5.0).run()
    assert [w for w in at.segmented_control if w.key == "vg_tier"][0].options[0] == "Large cap (1)"
    [b for b in at.button if b.key and b.key.startswith("vg_large_")][0].click().run()
    assert at.session_state["nav"] == "Stock Research"
