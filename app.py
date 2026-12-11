"""StockMatrix: Streamlit front end.   Run:  streamlit run app.py

Reads settings from environment variables (see .env.example):
  UPSTOX_ANALYTICS_TOKEN   market-data token (see the README)
  ANTHROPIC_API_KEY        optional; enables the AI summary tab
  CACHE_DB_PATH            optional; where the shared cache lives
"""
from pathlib import Path
import os
import uuid
from datetime import datetime, timedelta, timezone

import pandas as pd
import streamlit as st

from stockmatrix import core, investor, fairvalue, outlook, admin_view, brand, landing, marketboard, auth, charts, provider, service, features, garp, goldencross, jobs, momentum, volumegain, reclaim, reversal, structure, roles, level_plan, report, strategy_engine, strategy_view, ui, wording
from stockmatrix import presenters
from stockmatrix.presenters import FACT_KEYS, facts_items, kpi_items, year_stats

st.set_page_config(page_title="StockMatrix", page_icon=str(Path(__file__).parent / "stockmatrix" / "assets" / "icon.png"), layout="wide", initial_sidebar_state="collapsed")

ICON = {"PASS": "✅", "PART": "🟡", "FAIL": "❌", "N/A": "➖"}
POPULAR = ["NTPC", "TCS", "RELIANCE", "HDFCBANK", "INFY", "ITC", "SBIN", "LT", "TITAN", "COALINDIA"]


def vis(fid):
    """Is this component shown to the current viewer?  Admin switches live in Admin > Visibility."""
    return features.visible(fid, st.session_state.get("_hidden", frozenset()))


@st.cache_resource(show_spinner=False)
def boot():
    info = service.init()
    if info["upstox"]:
        jobs.start(service.cache())              # nightly scans; switches and status live in Admin > Scheduled jobs
    return info


def checks_frame(checks, cols):
    rows = [{"": ICON.get(c.get("status"), ""), **{label: c.get(key, "") for label, key in cols}} for c in checks]
    return pd.DataFrame(rows)


RANGES = {"1M": 22, "3M": 64, "6M": 128, "1Y": 260}


def chart_data(sym, exch):
    try:
        return service.price_series(sym, exch), None
    except service.AnalysisError as e:
        return None, str(e)


def show_chart(data, err):
    if err or not data:
        st.caption(f"Price chart unavailable: {err or 'no data'}")
        return
    rng = st.radio("Chart range", list(RANGES), index=3, horizontal=True, key="chart_range", label_visibility="collapsed")
    st.altair_chart(charts.price_chart(data, show=RANGES[rng]), width="stretch")


def money(x):
    return "n/a" if x is None else f"Rs {x:,.2f}"


IST = timezone(timedelta(hours=5, minutes=30))


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def _options_cached(_tag):
    return service.symbol_options()


def symbol_options():
    return _options_cached(bool(boot().get("upstox")))


def _shift_quarters(delta, last_start):
    st.session_state["q_start"] = max(0, min(last_start, st.session_state.get("q_start", 0) + delta))


QCOLS = 6


def orderflow_panel(sym, rng, bar):
    """Volume profile, reading, signals, delta and the latest footprint bars (same data as the web app's Order flow tab)."""
    from stockmatrix import flowstore
    try:
        d = service.orderflow(sym, rng, bar)
    except service.AnalysisError as e:
        st.caption(f"Order flow is not available: {e}")
        return
    p = d["profile"]
    mode = {"live": "Live order flow recorded from the Upstox feed.", "mixed": f"Live from {str(d['live_from'])[11:]}; earlier bars are estimated.",
            "estimate": "Estimated from 1-minute candles: delta is approximate; imbalances, absorption and exhaustion need live data."}[d["mode"]]
    st.caption(mode)
    if not d["recording"]["listed"] and st.button("Record this stock live", key=f"ofrec_{sym}"):
        ok, n = flowstore.request(service.cache(), sym)
        st.info(f"{sym} is on today's recording list." if ok else f"Today's recording list is full ({n}).")
    a, b = st.columns(2)
    prof = pd.DataFrame(p["levels"]).set_index("price").sort_index(ascending=False)
    a.markdown(f"**Volume profile** · POC {p['poc']:,.2f} · value {p['val']:,.2f}–{p['vah']:,.2f}")
    a.bar_chart(prof["vol"], horizontal=True, height=420)
    a.caption("HVN: " + (", ".join(f"{n['price']:,.2f}" for n in p["hvn"]) or "none") + "  ·  LVN: " + (", ".join(f"{n['price']:,.2f}" for n in p["lvn"]) or "none"))
    b.markdown(f"**Reading** · price is {d['reading']['position']}")
    b.markdown("\n".join(f"- {x}" for x in d["reading"]["lines"] + d["summary"]))
    if d["signals"]:
        b.markdown("**Signals this session**\n" + "\n".join(f"- {'🟢' if s_['bias'] == 'bull' else '🔴'} **{s_['title']}** ({s_['t'][11:]}) {s_['text']}"
                                                         for s_ in reversed(d["signals"][-10:])))
    st.markdown("**Delta** (buying minus selling per bar) and cumulative delta")
    st.bar_chart(pd.DataFrame({"delta": [x["delta"] for x in d["bars"]], "cumulative": [x["cum_delta"] for x in d["bars"]]},
                              index=[x["t"][11:] for x in d["bars"]]), height=200)
    rec = d["bars"][-6:]
    prices = sorted({r["price"] for x in rec for r in x["rows"]}, reverse=True)
    cell = lambda x, px: next((f"{r['sell']:,}×{r['buy']:,}" + (" ▲" if r.get("buy_imb") else " ▼" if r.get("sell_imb") else "") for r in x["rows"] if r["price"] == px), "")
    st.markdown("**Footprint** · sold at bid × bought at ask (▲ buy imbalance, ▼ sell imbalance)")
    st.dataframe(pd.DataFrame({x["t"][11:]: [cell(x, px) for px in prices] for x in rec}, index=[f"{px:,.2f}" for px in prices]), use_container_width=True)


def ai_research_panel(res):
    """Claude's web research on what the scorecard does not cover (same as the web app's AI research card)."""
    from stockmatrix import ai_research as air
    st.markdown("#### AI research: what the scorecard does not see")
    st.caption("Claude searches the web (filings, results calls, the financial press) and sets out the bull and bear case, growth and price drivers, "
               "events and thesis breakers, with sources. It does not change the scores or the call.")
    sym, ex, basis = res["symbol"], res["technical"]["exchange"], (res.get("fundamental") or {}).get("basis") or "consolidated"
    key = f"airesearch:{sym}:{ex}:{basis}:{service.now_ist().date().isoformat()}:{air.model()}"
    out = st.session_state.get(f"air_{sym}") or ({"report": service.cache().get(key), "cached": True} if service.cache().get(key) else None)
    a, b, _ = st.columns([1, 1, 2])
    if os.environ.get("ANTHROPIC_API_KEY") and a.button("Run AI research" if not out else "Run again", type="primary", key=f"airun_{sym}"):
        with st.spinner("Researching (about a minute)…"):
            try:
                out = service.ai_research(sym, ex, basis, user=st.session_state.get("_user"), session=st.session_state.get("sid"))
            except service.QuotaExceeded as e:
                st.warning(str(e)); out = None
        st.session_state[f"air_{sym}"] = out
    if b.button("Show prompt for Claude", key=f"aiprompt_{sym}"):
        st.code(air.prompt_text(res), language="markdown")
        st.caption("Copy it into the Claude app with web search switched on, then paste Claude's reply below.")
    with st.expander("Import a reply from the Claude app"):
        pasted = st.text_area("Claude's whole reply (the JSON object)", key=f"airpaste_{sym}", height=150)
        if st.button("Show as report", key=f"airimp_{sym}", disabled=not pasted.strip()):
            rep_, err_ = air.from_pasted(pasted)
            if err_:
                st.warning(err_)
            else:
                out = {"report": rep_, "cached": False, "pasted": True}
                st.session_state[f"air_{sym}"] = out
    if out and out.get("error"):
        st.warning(f"AI research did not finish: {out['error']}")
    rep = (out or {}).get("report")
    if not rep:
        return
    cite = lambda ids: (" " + "".join(f"[{i}]" for i in ids)) if ids else ""
    unv = lambda it: " _(unverified)_" if it.get("unverified") else ""
    st.markdown(f"**{rep.get('one_line', '')}**")
    st.caption(rep.get("business_snapshot", ""))
    l, r = st.columns(2)
    l.markdown("##### Bull case\n" + "\n".join(f"- **{x.get('point')}** {x.get('evidence', '')}{cite(x.get('sources'))}{unv(x)}" for x in rep.get("bull_case", [])))
    r.markdown("##### Bear case\n" + "\n".join(f"- **{x.get('point')}** {x.get('evidence', '')}{cite(x.get('sources'))}{unv(x)}" for x in rep.get("bear_case", [])))
    for title, k, main, sub in (("Where growth comes from", "growth_drivers", "driver", "status"), ("What moves the stock", "price_drivers", "driver", "direction"),
                                ("Not covered by the scorecard", "not_covered", "area", "finding"), ("Upcoming events", "upcoming_events", "event", "date")):
        if rep.get(k):
            st.markdown(f"##### {title}\n" + "\n".join(f"- **{x.get(main)}** ({x.get(sub, '')}) {x.get('evidence') or x.get('why_it_matters') or ''}"
                                                       f"{cite(x.get('sources'))}{unv(x)}" for x in rep[k]))
    if rep.get("thesis_breakers"):
        st.markdown("##### Thesis breakers\n" + "\n".join(f"- {'Bull' if t.get('for') == 'bull' else 'Bear'} case breaks if {t.get('signal')} (watch: {t.get('watch')})"
                                                          for t in rep["thesis_breakers"]))
    if rep.get("scorecard_check"):
        st.markdown("##### Research vs the scorecard\n" + "\n".join(f"- **{k}**: {v.get('view')} — {v.get('why')}" for k, v in rep["scorecard_check"].items()))
    if rep.get("questions_to_verify"):
        st.markdown("##### Questions to answer before acting\n" + "\n".join(f"- {q}" for q in rep["questions_to_verify"]))
    if rep.get("sources"):
        st.markdown("##### Sources\n" + "\n".join(f"{s_['id']}. [{s_.get('title')}]({s_.get('url')}) · {s_.get('publisher', '')} {s_.get('date') or ''}" for s_ in rep["sources"]))
    st.caption(("Imported from the Claude app: StockMatrix did not run these searches, so the links are not checked. Open them before relying on a point."
                if rep.get("sources_checked") is False else
                f"Researched by {rep.get('model')} with {rep.get('searches', 0)} web searches. Only links Claude really opened are kept"
                + (f" ({rep['dropped_sources']} removed)" if rep.get("dropped_sources") else "") + ".")
               + " AI research can be wrong or out of date. Not investment advice.")


def quarterly_results_tab(sym, basis):
    """Fetched only when this tab is open.  Arrow buttons slide a window of quarters; the newest quarter is on the left."""
    if st.session_state.get("q_sym") != sym:
        st.session_state["q_sym"], st.session_state["q_start"] = sym, 0
    pick = st.segmented_control("Basis", ["Consolidated", "Standalone"], key="q_basis", label_visibility="collapsed", selection_mode="single",
                                default=(basis or "consolidated").title())
    want = (pick or "Consolidated").lower()
    try:
        with st.spinner("Loading quarterly results…"):
            qr = service.quarterly_results(sym, want)
    except service.AnalysisError as e:
        st.warning(str(e))
        return
    if qr["basis"] != want:
        st.caption(f"{want.title()} results are not reported for this company, so the {qr['basis']} figures are shown.")
    periods, last = qr["periods"], max(0, len(qr["periods"]) - QCOLS)
    start = min(st.session_state.get("q_start", 0), last)
    c = st.columns([1, 1, 8])
    c[0].button("‹ Newer", key="q_newer", disabled=start <= 0, on_click=_shift_quarters, args=(-3, last), help="Show more recent quarters")
    c[1].button("Older ›", key="q_older", disabled=start >= last, on_click=_shift_quarters, args=(3, last), help="Show older quarters")
    c[2].caption(f"Showing {periods[start]} to {periods[min(len(periods), start + QCOLS) - 1]} · {len(periods)} quarters loaded · newest on the left")
    st.markdown(ui.results_table(periods, qr["rows"], start, QCOLS), unsafe_allow_html=True)


def _goto_tab(name):
    st.session_state["stock_tab"] = name


def _toggle_watch(an, uid, sym):
    if an.wl_has(uid, sym):
        an.wl_remove(uid, sym)
    elif not an.wl_add(uid, sym, st.session_state.get("wl_active")):
        st.session_state["wl_msg"] = "Your watchlist is full."


def render(res, avg_price, wl=None):
    if not st.session_state.get("_advisory", True):             # Standard users read the neutral wording; Admin and Premium read the advisory wording
        res = wording.neutral(res)
    tech, fund, con, meta = res["technical"], res["fundamental"], res["conclusion"], res["meta"]
    data, chart_err = chart_data(res["symbol"], tech["exchange"])
    lo, hi, chg = year_stats(data)
    ok = fund.get("available")
    tabs = ["Overview"] + [name for fid, name in (("fundamental", "Fundamental"), ("technical", "Technical"), ("shareholding", "Shareholding"),
                                                  ("quarterly", "Quarterly results"), ("ai", "AI summary")) if vis(f"research.tab.{fid}")]
    tabs += ["My holding"] if con.get("holding") and vis("research.call") else []
    if st.session_state.get("stock_tab") not in tabs:
        st.session_state["stock_tab"] = "Overview"
    fpct = fund.get("pct") if ok else None
    in_wl = bool(wl and wl[0].wl_has(wl[1]["uid"], res["symbol"]))
    st.markdown(ui.verdict_header_css(con["action"], fpct, tech.get("pct"), st.session_state.get("stock_tab"), in_wl), unsafe_allow_html=True)
    chips = [f"Sector: {fund['industry']}" if ok and fund.get("industry") else None,
             f"{fund.get('basis', '').title()} financials" if ok and fund.get("basis") else None]
    with st.container(key="vcard"):
        c = st.columns([3, 2.4, 2.6, 0.5, 0.5, 0.7], vertical_alignment="center")
        c[0].markdown(ui.hero_name(res["name"] or res["symbol"], res["symbol"], tech["exchange"]), unsafe_allow_html=True)
        c[1].markdown(ui.hero_price(tech["price"], chg), unsafe_allow_html=True)
        if wl and vis("research.watch"):
            an_, user_ = wl
            inl = an_.wl_has(user_["uid"], res["symbol"])
            c[3].button("", key="wl_toggle", icon=":material/star:" if inl else ":material/star_border:", on_click=_toggle_watch,
                        args=(an_, user_["uid"], res["symbol"]), help="In your watchlist. Click to remove" if inl else "Add to your watchlist")
        if features.report_allowed(vis):
            c[4].download_button("", data=lambda: report.build_pdf(res, data, datetime.now(IST)), key="dl_report",
                                 file_name=f"StockMatrix_{res['symbol']}_{datetime.now(IST):%Y%m%d}.pdf", mime="application/pdf",
                                 icon=":material/description:", help="Download the full report (PDF)")
        b = st.columns([3, 3, 4])
        adv = st.session_state.get("_advisory", True)          # Standard accounts see no Strong / Mixed / Weak words
        fl = f"Fundamental · {ui.band(fpct)[1]}  ›" if adv else "Fundamental analysis  ›"
        tl = f"Technical · {ui.band(tech.get('pct'))[1]}  ›" if adv else "Technical analysis  ›"
        b[0].button(fl, key="vb_fund", on_click=_goto_tab, args=("Fundamental",), help="Fundamental = business quality and value. Click to open the analysis below.")
        b[1].button(tl, key="vb_tech", on_click=_goto_tab, args=("Technical",), help="Technical = price trend. Click to open the analysis below.")
        b[2].markdown(ui.tags_html(chips), unsafe_allow_html=True)
        if vis("research.facts"):
            st.markdown(ui.facts_html(facts_items(fund, tech, lo, hi, tech["price"])), unsafe_allow_html=True)
    if st.session_state.pop("wl_msg", None):
        st.warning("Your watchlist is full.")
    comp = f", computed {meta['computed_at'][11:16]} IST" if meta.get("computed_at") else ""
    st.caption(f"Data as of {tech['as_of']}  ·  {'served from cache' + comp if meta['cached'] else 'freshly computed'}"
               + ("  ·  results are reused for a short time; tick Refresh data under Options to fetch fresh prices." if meta["cached"] else ""))
    if meta.get("stale_age"):
        st.warning(f"Live data could not be refreshed, so this is the last good result from {int(meta['stale_age'] // 60)} minutes ago.")
    for w in con.get("warnings", []):
        if not presenters.is_history_flag(w):               # little-history flags are shown as the notice below
            st.warning(w)
    st.markdown(ui.history_card(presenters.history_notice(tech.get("flags"))), unsafe_allow_html=True)
    items = [i for i in kpi_items(fund, tech) if i[0] not in FACT_KEYS and i[0] != "12-month return"]
    if items and vis("research.facts"):
        st.markdown(ui.tiles(items), unsafe_allow_html=True)

    sel = st.segmented_control("Analysis section", tabs, key="stock_tab", label_visibility="collapsed", selection_mode="single") or "Overview"

    if sel == "Overview":
        fcol, tcol = st.columns(2)
        with fcol:
            if ok:
                st.markdown(ui.score_panel("Fundamental · business & value", fund.get("pct"), ui.fund_parts(fund["checks"]),
                                           "Each bar is how many checks in that group passed.", words=adv), unsafe_allow_html=True)
            else:
                st.markdown(ui.score_panel("Fundamental · business & value", None, [], fund.get("reason") or "Fundamental data is not available for this stock.", words=adv),
                            unsafe_allow_html=True)
            st.button("Open Fundamental analysis →", key="ov_fund", type="tertiary", on_click=_goto_tab, args=("Fundamental",))
        with tcol:
            pil = [(p["name"], p["points"], p["max"]) for p in tech.get("pillars", []) if p.get("max")]
            st.markdown(ui.score_panel("Technical · price trend", tech.get("pct"), pil, "Each bar is the points scored in that pillar.", words=adv), unsafe_allow_html=True)
            st.button("Open Technical analysis →", key="ov_tech", type="tertiary", on_click=_goto_tab, args=("Technical",))
        bc, mc = st.columns([1.4, 1])
        about = (fund.get("about") or "").strip() if ok else ""
        if about:
            short = about if len(about) <= 260 else about[:260].rsplit(" ", 1)[0] + "…"
            more = (f'<details class="sm-more"><summary>Read more</summary><div class="sm-sub" style="color:var(--sm-tx);margin-top:6px">{ui._e(about)}</div></details>'
                    if short != about else "")
            bc.markdown(f'<div class="sm-card"><div class="sm-h2">The business in brief</div><div style="font-size:.9rem;line-height:1.55">{ui._e(short)}</div>{more}</div>',
                        unsafe_allow_html=True)
        missed = (con.get("watch_fundamental") or [])[:8] + (con.get("watch_technical") or [])[:6]
        if missed:
            mc.markdown(f'<div class="sm-card"><div class="sm-h2">Checks that missed</div>{ui.missed_chips(missed)}'
                        '<div class="sm-sub" style="margin-top:6px">These did not meet their benchmark. Open Fundamental or Technical for the detail.</div></div>',
                        unsafe_allow_html=True)

    if sel == "Technical":
        dec = con.get("decision")
        t_adv = f"Timing answer in the Decision: {dec['timing']['answer']}. The call is {dec['call']}." if dec else tech.get("advice")
        st.markdown(ui.tech_head(tech.get("pct"), t_adv, tech.get("benchmark"), st.session_state.get("_advisory", True)), unsafe_allow_html=True)
        st.markdown(ui.return_cards(tech.get("returns")), unsafe_allow_html=True)
        if tech.get("entry"):
            st.markdown(ui.entry_card(tech["entry"], st.session_state.get("_advisory", True), (dec or {}).get("timing", {}).get("answer")), unsafe_allow_html=True)
        st.markdown(ui.pillar_cards(tech.get("pillars", []), tech["checks"]) + ui.status_legend(), unsafe_allow_html=True)
        k = tech.get("risk") or {}
        atr_pct = f"about {k['atr'] / tech['price'] * 100:.1f}% of the price" if k.get("atr") and tech.get("price") else None
        st.markdown(ui.tiles([("Daily range (ATR)", money(k.get("atr")), atr_pct),
                              ("Avg daily turnover", "n/a" if k.get("value_cr") is None else f"Rs {k['value_cr']:,.1f} Cr", None)]), unsafe_allow_html=True)
        for f in tech.get("flags", []):
            if not presenters.is_history_flag(f):
                st.caption(f"⚠ {f}")

    if sel == "Fundamental":
        if not fund.get("available"):
            st.warning(fund.get("reason") or "Fundamental data is not available for this stock.")
        else:
            st.caption(f"Scored against: {fund['profile']}  ·  {fund.get('basis', 'n/a').title()} financials  ·  latest quarter {fund.get('latest_quarter') or 'n/a'}")
            st.markdown(ui.check_cards(fund["checks"]) + ui.status_legend(), unsafe_allow_html=True)
            st.markdown(ui.compare_rows(fund.get("sector_compare") or []), unsafe_allow_html=True)
            fin = fund.get("financials") or {}
            if fin.get("years"):
                pick = st.radio("Financials", ["Yearly", "Quarterly"], horizontal=True, key="fin_view", label_visibility="collapsed")
                ch = (charts.financials_chart(fin["years"], fin["revenue"], fin["profit"]) if pick == "Yearly"
                      else charts.financials_chart(fin["quarters"], fin["q_revenue"], fin["q_profit"], "Quarterly revenue and net profit (Rs crore)"))
                if ch is not None:
                    st.altair_chart(ch, width="stretch")
            if vis("research.fairvalue") and fund.get("fair_value"):
                fair_value_panel(fund["fair_value"], st.session_state.get("_advisory", True))
            if fund.get("info"):
                st.markdown("**Context**")
                st.table(pd.DataFrame(list(fund["info"].items()), columns=["Item", "Value"]).set_index("Item"))
            for n in fund.get("notes", []):
                st.caption(f"ℹ {n}")

    if sel == "Shareholding":
        hold = (fund.get("holders") or {}) if fund.get("available") else {}
        if hold.get("rows") and hold.get("periods"):
            st.markdown("**Shareholding (% of company)**")
            st.dataframe(pd.DataFrame(hold["rows"], index=hold["periods"]).T.style.format("{:.2f}"), width="stretch")
        else:
            st.caption("Shareholding is not available for this stock.")

    if sel == "Quarterly results":
        quarterly_results_tab(res["symbol"], fund.get("basis") if ok else None)

    if sel == "AI summary":
        ai = res.get("ai")
        if ai and ai.get("text"):
            st.markdown(ai["text"])
            st.caption("Written by Claude from the numbers above. It explains the result; it does not change it."
                       + ("  Shared summary, generated earlier today." if ai.get("cached") else ""))
        elif ai and ai.get("error"):
            st.warning(f"AI summary not available: {ai['error']}")
        else:
            st.caption("Tick **Add AI summary** under Options and analyze again."
                       if os.environ.get("ANTHROPIC_API_KEY") else "AI summary is switched off (no ANTHROPIC_API_KEY configured on the server).")

    if sel == "AI summary" and vis("research.ai_research"):
        ai_research_panel(res)

    if sel == "My holding" and con.get("holding"):
        h = con["holding"]
        st.metric("Your average price", money(h["avg_price"]), f"{h['pnl_pct']:+.1f}% vs now")
        st.write(h["advice"])

    if vis("research.chart"):
        with st.container(border=True):
            st.markdown('<div class="sm-h2">Price, 50-day and 200-day averages</div>', unsafe_allow_html=True)
            show_chart(data, chart_err)
            st.markdown(ui.range_bar(lo, hi, tech["price"], "52-week range (closing prices)"), unsafe_allow_html=True)
    show_l, show_p = vis("research.levels"), vis("research.plan")
    dec = con.get("decision") if st.session_state.get("_advisory", True) and vis("research.call") else None
    if dec and (show_l or show_p):                                   # Verdict & plan: the one long-term call, at the bottom of the page
        st.markdown(ui.verdict_panel(dec, tech), unsafe_allow_html=True)
        if vis("tab.planner") and st.button(f"Trader? Open {brand.NAV_PLANNER} →", key="to_lab_v", type="primary"):
            st.session_state["nav_next"] = brand.NAV_PLANNER
            st.session_state["last_symbol"] = res["symbol"]
            st.rerun()
        if show_p:
            pc = st.columns([2, 2, 1.4])
            risk = pc[0].radio("Risk profile", list(level_plan.PACE), index=1, horizontal=True, key="v_risk")
            yrs = pc[1].radio("Holding period", [1, 3, 5], format_func=lambda y: level_plan.YEAR_LABEL[y], horizontal=True, key="v_years")
            avg_in = pc[2].number_input("Your average (Rs, optional)", min_value=0.0, value=float(avg_price or 0), key="v_avg")
            plan = level_plan.decision_plan(investor.decide(tech, fund, risk), years=yrs, avg_price=avg_in or None)
            st.markdown(ui.plan_card(plan), unsafe_allow_html=True)
    elif vis("research.call") and con.get("action"):                  # Standard accounts: the call in neutral words, at the bottom too
        st.markdown(f'<div class="sm-card">{ui.hero_call(con["action"])}<div class="sm-sub" style="margin-top:6px">{ui._e(str(con.get("detail") or ""))}</div></div>',
                    unsafe_allow_html=True)
    if not dec and (show_l or show_p):
        lcol, pcol = st.columns([1, 1.4]) if (show_l and show_p) else (st.container(), st.container())
        if show_l:
            with lcol:
                st.markdown(ui.decision_levels_card(con["decision"]) if con.get("decision") else ui.levels_card(tech, tech["price"]), unsafe_allow_html=True)
                if vis("tab.planner") and st.button(f"Plan this trade in {brand.NAV_PLANNER}", width="stretch", key="to_lab"):
                    st.session_state["nav_next"] = brand.NAV_PLANNER
                    st.session_state["last_symbol"] = res["symbol"]
                    st.rerun()
        if show_p:
            with pcol:
                st.markdown(ui.plan_card(level_plan.decision_plan(con["decision"]) if con.get("decision") else
                                         level_plan.investor_plan(con["action"], tech["price"], tech.get("levels"))), unsafe_allow_html=True)

    st.divider()


# ---------------------------------------------------------------------------- search form (Analyze)
def analyze_form(hero):
    """Search box + Options.  Returns (go, symbol, exchange, basis, avg, want_ai, refresh)."""
    with st.form("analyze", border=False):
        c = st.columns([5, 1]) if hero else st.columns([6, 1])
        opts = symbol_options()
        if opts:
            last = st.session_state.get("last_symbol", "")
            idx = next((i for i, o in enumerate(opts) if o.split(" — ")[0] == last.upper()), None)
            typed = (c[0].selectbox("Stock", opts, index=idx, accept_new_options=True, label_visibility="collapsed", key="sym_pick",
                                    placeholder="Search by company name or symbol, e.g. CG Power, BEML, TCS") or "").split(" — ")[0].strip()
        else:
            typed = c[0].text_input("NSE symbol", value=st.session_state.get("last_symbol", ""), label_visibility="collapsed",
                                    placeholder="Search by NSE symbol, e.g. BEML, NTPC, TCS").strip()
        go = c[1].form_submit_button("Analyze", type="primary", width="stretch")
        with st.expander("Options"):
            o = st.columns(5)
            exch = o[0].radio("Exchange", ["NSE", "BSE"], horizontal=True)
            basis = o[1].radio("Financials", ["Consolidated", "Standalone"], horizontal=True,
                               help="Consolidated includes subsidiaries. Standalone is the parent company only.")
            avg = o[2].number_input("Your average buy price (optional)", min_value=0.0, value=0.0, step=1.0, disabled=not vis("research.call"),
                                    help="Adds advice for a stock you already own. Never stored or shared.") if vis("research.call") else 0.0
            ai_ok = bool(os.environ.get("ANTHROPIC_API_KEY"))
            want_ai = bool(vis("research.tab.ai") and o[3].checkbox("Add AI summary", value=False, disabled=not ai_ok,
                                                                    help="Plain-English summary written by Claude." if ai_ok else "Not configured on this server."))
            refresh = o[4].checkbox("Refresh data (skip the cache)", value=False, key="a_refresh",
                                    help="Fetch fresh prices instead of reusing a recent result.")
    return go, typed, exch, basis, avg, want_ai, refresh


def popular_chips():
    cols = st.columns([1.2] + [1] * 6)
    cols[0].markdown('<div class="sm-sub" style="padding-top:8px">Popular</div>', unsafe_allow_html=True)
    for i, sym in enumerate(POPULAR[:6]):
        if cols[i + 1].button(sym, key=f"pop_{sym}", width="stretch"):
            st.session_state["quick"] = sym
            st.rerun()


WL_COLS = [("Stock", 2.2, None), ("Price", 1.3, "watch.price"), ("52-week range", 1.8, "watch.price"), ("Fundamental", 1.9, "watch.fundamental"),
           ("Technical", 1.5, "watch.technical"), ("Call", 2.6, "watch.call"), ("", 0.5, None)]


def open_stock(sym):
    """on_click callback (runs before the page redraws, so it may change widget state)."""
    st.session_state["quick"] = sym
    st.session_state["nav_next"] = brand.NAV_RESEARCH


def plan_setup(sym, entry, stop, pattern):
    """on_click from a Chart Setups row: open the Trade Planner on the swing horizon with the entry and stop filled into the sizing card."""
    st.session_state.update({"last_symbol": sym, "sz_entry": float(entry), "sz_stop": float(stop), "sz_from": pattern, "nav_next": brand.NAV_PLANNER})


def entry_plan_panel(sym, months, avg, adv=True, booking="half"):
    """Entry plan for one stock: today's action, the five-question checklist, the two triggers, the skip rule and a summary (Admin and Premium)."""
    try:
        pl = service.entry_plan(sym, "NSE", months, avg, booking)
    except service.AnalysisError as e:
        st.caption(f"Entry plan is not available: {e}")
        return
    if "reason" in pl:
        st.caption(pl["reason"])
        return
    d = pl["decision"]
    # one trade call: the chart plan folded together with the set-up score of the strategy run on this page (tradecall.py)
    from stockmatrix import tradecall
    lab = st.session_state.get("lab_result") or {}
    same = str(lab.get("symbol", "")).upper() == sym.upper()
    risk = lab.get("risk_profile") if same else None
    rp = strategy_engine.RISK_PROFILES.get(risk or "Moderate")
    lv = {"watch_pct": rp["watch_pct"], "buy_pct": rp["buy_pct"], "risk": risk or "Moderate"}
    tc = tradecall.resolve(d["action"], lab.get("verdict") if same else None, lab.get("score_pct") if same else None, lv,
                           (pl.get("holding") or {}).get("action")) if adv else None
    st.markdown(f"### {tc['call'] if tc else (pl['holding']['action'] if pl.get('holding') else d['action'])}")
    if tc:
        st.markdown(tc["headline"])
        st.caption(f"Chart today: {pl['holding']['action'] if pl.get('holding') else d['action']}  ·  Set-up score: "
                   + (f"{tradecall.pct(lab.get('score_pct'))} ({lab.get('verdict')}; watch from {lv['watch_pct']}%, buy from {lv['buy_pct']}%)" if same and lab.get("verdict")
                      else "run the strategy above for this stock to include it")
                   + ("  ·  Half size" if 0 < tc["size_factor"] < 1 else ""))
        inv = service.investor_peek(sym, "NSE", lv["risk"])
        if inv:
            st.info(tradecall.investor_note(tc["call"], inv["call"], months))
    if pl.get("holding"):
        h = pl["holding"]
        for line in h["lines"]:
            st.markdown(f"- {line}")
        st.markdown(f"- {h['stop_rule'] or ''}  \n- {h['trim_rule']}" + (f"  \n- Add only on: {h['add_rule']}" if h.get("add_rule") and (not tc or tc["take_triggers"]) else "  \n- Do not add."))
    elif not tc:
        st.caption(d["headline"])
    c = st.columns(3)
    c[0].metric("Resistance (above)", f"Rs {pl['resistance']:,.2f}" if pl["resistance"] else "none", f"{pl['up_pct']:+.1f}%" if pl["up_pct"] is not None else None)
    c[1].metric("Support (below)", f"Rs {pl['support']:,.2f}" if pl["support"] else "none", f"-{pl['down_pct']:.1f}%" if pl["down_pct"] is not None else None, delta_color="off")
    c[2].metric("Upside per 1 of downside", f"{pl['rr']}x" if pl["rr"] is not None else "n/a")
    for w in d["why"]:
        st.markdown(f"- {w}")
    ck = pl.get("checklist")
    if ck:
        st.markdown("##### Before you buy: 5 questions")
        st.markdown("\n".join(f"- {'✅ Yes' if i['ok'] else '❌ No'} · **{i['q']}** {i['detail']}" for i in ck["items"]))
        (st.success if ck["ok"] else st.warning)(ck["verdict"])
    lad = [("Resistance", x) for x in pl.get("resistances", [])] + [("Support", x) for x in pl.get("supports", [])]
    if lad:
        st.caption("Levels: " + "  ·  ".join(f"{k} {i + 1} {x['level']:,.2f} ({x['pct']:+.1f}%)"
                                              for k in ("Resistance", "Support") for i, x in enumerate(x_ for kk, x_ in lad if kk == k)))
    if pl["triggers"]:
        st.markdown(f"##### Your {months}-month entry plan: two triggers only")
        if tc and tc["size_factor"] == 0:
            st.warning("No trade: the call above says skip this set-up. The triggers below show what would have to happen; they are for study.")
        tc = st.columns(len(pl["triggers"]))
        for col, t in zip(tc, pl["triggers"]):
            with col:
                st.markdown(f"**{t['title']}**")
                st.markdown(f"- **When:** {t['condition']}\n- **Buy:** {t['entry_rule']}\n- **Stop:** {t['stop_rule']}\n- **Target:** {t['t1_rule']}" + (f" {t['t2_rule']}" if t.get("t2_rule") else "") + f"\n- **Time stop:** {t['time_rule']}"
                            + ("".join(f"\n- **Take profit:** {x['rule']}" for x in t.get("targets") or [])))
                st.caption(f"Risk about {t['risk_pct']}% · reward about {t['reward_pct']}% to the first target")
        st.info(pl["skip_rule"])
    st.markdown("##### Summary")
    for line in pl["summary"]:
        st.markdown(f"- {line}")
    st.caption(" ".join(pl["assumptions"]))


def size_panel():
    """Risk-first position size: what you can lose sets the quantity.  Shown on the Trade Planner to accounts that can see the plan."""
    from stockmatrix import sizing
    with st.expander("Position size", expanded=bool(st.session_state.get("sz_from"))):
        if st.session_state.get("sz_from"):
            st.caption(f"From the Chart Setups list: {st.session_state['sz_from']}. Entry and stop are filled in.")
        for k, v in (("sz_cap", 500000.0), ("sz_risk", 1.0), ("sz_entry", 0.0), ("sz_stop", 0.0)):
            st.session_state.setdefault(k, v)                 # defaults live in session state so a hand-off from a list can fill them
        c = st.columns(4)
        cap = c[0].number_input("Capital (Rs)", min_value=0.0, step=10000.0, key="sz_cap")
        rk = c[1].number_input("Risk per trade (%)", min_value=0.0, max_value=sizing.MAX_RISK_PCT, step=0.25, key="sz_risk")
        en = c[2].number_input("Entry (Rs)", min_value=0.0, step=1.0, key="sz_entry")
        sp = c[3].number_input("Stop (Rs)", min_value=0.0, step=1.0, key="sz_stop")
        if not (cap > 0 and rk > 0 and en > 0 and sp > 0):
            st.caption("Enter capital, risk, entry and stop to see the quantity.")
            return
        try:
            r = sizing.size(cap, rk, en, sp)
        except ValueError as e:
            st.warning(str(e))
            return
        t = st.columns(5)
        t[0].metric("Quantity", f"{r['quantity']:,}", f"{money(r['position_value'])} · {r['position_pct']:.0f}% of capital", delta_color="off")
        t[1].metric("Loss if stopped", money(r["max_loss"]), f"{money(r['per_share_risk'])} a share", delta_color="off")
        for col, tg in zip(t[2:], r["targets"]):
            col.metric(f"{tg['r']}R target", money(tg["price"]), f"+{money(tg['gain'])}", delta_color="off")
        for n in r["notes"]:
            st.warning(n)
        st.caption("Charges (brokerage, STT and others) are not included and lower every result a little. Reference arithmetic, not advice.")


def remove_stock(uid, sym, list_id):
    service.analytics().wl_remove(uid, sym, list_id)


def _ensure_snapshots(an, symbols, force=False):
    stale = [x for x in symbols if force or service.snapshot_is_stale(an.snap_get([x]).get(x))]
    if stale:
        with st.spinner("Updating watchlist prices and scores…"):
            service.refresh_snapshots(stale, force=force, only_stale=not force, limit=8)


def watchlist_table(user, an, list_id, manage=True):
    rows = an.wl_list(user["uid"], list_id)
    syms = [r["symbol"] for r in rows]
    if not rows:
        st.caption("Nothing here yet. Search for a stock above, or analyze one and press **Add to watchlist**." if manage
                   else "Nothing here yet. Analyze a stock and press **Add to watchlist**.")
        return
    _ensure_snapshots(an, syms)
    snaps = an.snap_get(syms)
    cols = [c for c in WL_COLS if c[2] is None or vis(c[2])]
    keep = {c[0] for c in cols}
    head = st.columns([c[1] for c in cols])
    for col, c_ in zip(head, cols):
        col.markdown(f'<div class="sm-th">{c_[0]}</div>', unsafe_allow_html=True)
    for r in rows:
        sym, sn = r["symbol"], snaps.get(r["symbol"])
        cc = dict(zip([c_[0] for c_ in cols], st.columns([c_[1] for c_ in cols], vertical_alignment="center")))
        cc["Stock"].button(sym, key=f"wo_{list_id}_{sym}", type="tertiary", help=f"Analyze {sym}", on_click=open_stock, args=(sym,))
        if sn and sn.get("name"):
            cc["Stock"].markdown(f'<div class="sm-sub" style="margin:-22px 0 0 0">{ui._e(str(sn["name"]))}</div>', unsafe_allow_html=True)
        first_data = next((c_[0] for c_ in cols[1:-1]), None)
        if not sn:
            if first_data:
                cc[first_data].caption("Not available yet")
        else:
            if "Price" in keep:
                cc["Price"].markdown(f'<span class="sm-px">{ui._e(money(sn["price"]))}</span>', unsafe_allow_html=True)
                cc["52-week range"].markdown(ui.mini_range(sn["low52"], sn["high52"], sn["price"]), unsafe_allow_html=True)
            if "Fundamental" in keep:
                cc["Fundamental"].markdown(ui.ring_gauge(sn["fund_pct"]), unsafe_allow_html=True)
            if "Technical" in keep:
                cc["Technical"].markdown(ui.ring_gauge(sn["tech_pct"]), unsafe_allow_html=True)
            if "Call" in keep:
                cc["Call"].markdown(ui.call_pill(sn["action"]) if sn.get("action") else "", unsafe_allow_html=True)
        if manage:
            cc[""].button("✕", key=f"wr_{list_id}_{sym}", type="tertiary", help=f"Remove {sym} from this watchlist",
                          on_click=remove_stock, args=(user["uid"], sym, list_id))
    st.markdown(ui.score_legend(st.session_state.get("_advisory", True)), unsafe_allow_html=True)
    ts = [v["updated"] for v in snaps.values() if v.get("updated")]
    if ts:
        from datetime import datetime as _dt
        st.caption("Prices and scores are refreshed after the market closes (about 15:45 IST). Last updated "
                   + _dt.fromtimestamp(min(ts), IST).strftime("%d %b %H:%M IST") + ".")


def watchlist_section(user, an):
    """Compact version for the home page: the first list, read-only."""
    lists = an.wl_lists(user["uid"])
    st.markdown(f'<div class="sm-h2">{ui._e(lists[0]["name"])}</div>', unsafe_allow_html=True)
    watchlist_table(user, an, lists[0]["id"], manage=False)


def watchlist_page(user, an):
    uid = user["uid"]
    lists = an.wl_lists(uid)
    ids = [l["id"] for l in lists]
    if "wl_next" in st.session_state:                       # a create/delete asked for another list: apply before the widget exists
        st.session_state["wl_active"] = st.session_state.pop("wl_next")
    if st.session_state.get("wl_active") not in ids:
        st.session_state["wl_active"] = ids[0]
    st.markdown('<div class="sm-h2" style="font-size:1.4rem">Watchlists</div>', unsafe_allow_html=True)
    top = st.columns([3, 1])
    active = top[0].segmented_control("Watchlist", ids, key="wl_active", format_func=lambda i: next(f"{l['name']} ({l['count']})" for l in lists if l["id"] == i),
                                      label_visibility="collapsed") or ids[0]
    cur = next(l for l in lists if l["id"] == active)
    if vis("watch.manage"):
        with top[1].popover("Manage watchlists", width="stretch"):
            new = st.text_input("New watchlist", placeholder="e.g. Defence stocks", key="wl_new")
            if st.button("Create", key="wl_create", width="stretch"):
                try:
                    st.session_state["wl_next"] = an.wl_create(uid, new)
                    st.rerun()
                except ValueError as e:
                    st.error(str(e))
            st.divider()
            ren = st.text_input("Rename this watchlist", value=cur["name"], key=f"wl_ren_{active}")
            if st.button("Rename", key="wl_rename", width="stretch"):
                try:
                    an.wl_rename(uid, active, ren)
                    st.rerun()
                except ValueError as e:
                    st.error(str(e))
            st.divider()
            sure = st.checkbox(f"Delete “{cur['name']}” and its {cur['count']} stocks", key=f"wl_sure_{active}")
            if st.button("Delete watchlist", key="wl_del", width="stretch", disabled=not sure):
                if an.wl_delete_list(uid, active):
                    st.session_state["wl_next"] = None
                    st.rerun()
                else:
                    st.error("You need at least one watchlist.")
    if vis("watch.add"):
        with st.form("wl_add", border=False):
            c = st.columns([5, 1])
            opts = symbol_options()
            if opts:
                pick = c[0].selectbox("Stock", opts, index=None, accept_new_options=True, label_visibility="collapsed", key="wl_pick",
                                      placeholder="Search a stock to add, by company name or symbol")
            else:
                pick = c[0].text_input("Stock", label_visibility="collapsed", placeholder="Add a stock by NSE symbol", key="wl_pick")
            add = c[1].form_submit_button("Add", type="primary", width="stretch")
        if add:
            try:
                sym = service.clean_symbol(pick or "")
                if not an.wl_add(uid, sym, active):
                    st.warning(f"A watchlist can hold {an.WATCHLIST_MAX} stocks. Remove one first.")
                else:
                    service.refresh_snapshots([sym], only_stale=True, limit=1)
                    st.rerun()
            except service.AnalysisError as e:
                st.error(str(e))
    with st.container(border=True):
        watchlist_table(user, an, active, manage=True)
        if cur["count"] and vis("watch.refresh") and st.button("Refresh now", key="wl_refresh"):
            _ensure_snapshots(an, [r["symbol"] for r in an.wl_list(uid, active)], force=True)
            st.rerun()


def usage_card(user, an):
    lim = service.limits()
    if user["is_admin"]:
        st.markdown('<div class="sm-card"><div class="sm-h2">Today\'s usage</div><div class="sm-sub">Admin accounts have no daily limits.</div></div>', unsafe_allow_html=True)
        return
    st.markdown('<div class="sm-card"><div class="sm-h2">Today\'s usage</div>'
                + ui.usage_bar("Analyses", an.count_today(user["uid"], "analysis"), lim["analyses"])
                + ui.usage_bar("AI summaries", an.count_today(user["uid"], "ai_summary"), lim["ai"])
                + '<div class="sm-sub">Limits reset at midnight IST.</div></div>', unsafe_allow_html=True)


def how_to_read():
    if not st.session_state.get("_advisory", True):        # Standard accounts get neutral wording and no reading guide
        return
    t = wording.READ_ADVISORY
    st.markdown('<div class="sm-card"><div class="sm-h2">How to read a call</div><ul class="sm-list">'
                f'<li><b style="color:var(--sm-good)">{t[0]}</b>: {t[1]}</li>'
                f'<li><b style="color:var(--sm-warn)">{t[2]}</b>: {t[3]}</li>'
                f'<li><b style="color:var(--sm-bad)">{t[4]}</b>: {t[5]}</li></ul></div>', unsafe_allow_html=True)


def mover_card(title, items, key):
    with st.container(border=True):
        st.markdown(f'<div class="sm-h2">{title}</div>', unsafe_allow_html=True)
        if not items:
            st.caption("Nothing to show yet.")
        for r in items:
            c = st.columns([1.6, 2.6, 1.6, 1.2], vertical_alignment="center")
            c[0].button(r["symbol"], key=f"{key}_{r['symbol']}", type="tertiary", help=f"Research {r['symbol']}", on_click=open_stock, args=(r["symbol"],))
            c[1].markdown(f'<span class="sm-sub" style="margin:0">{ui._e(str(r["name"]))[:28]}</span>', unsafe_allow_html=True)
            c[2].markdown(f'<span class="sm-px">{ui._e(money(r["price"]))}</span>', unsafe_allow_html=True)
            c[3].markdown(f'<span style="font-weight:650;font-variant-numeric:tabular-nums;color:{ui.GOOD if r["pct"] > 0 else ui.BAD if r["pct"] < 0 else ui.MUTED}">'
                          f'{ui._arrow(r["pct"])} {abs(r["pct"]):.2f}%</span>' if r.get("pct") is not None else '<span class="sm-sub">n/a</span>', unsafe_allow_html=True)


SECTOR_PAGE = 5


def _more_rows(key, step):
    st.session_state[key] = st.session_state.get(key, SECTOR_PAGE) + step


def _remember(name, widget_key):
    """Copy a widget's value into a plain session key, which survives while the widget itself is not drawn (another page is open)."""
    st.session_state[name] = st.session_state.get(widget_key)


def _sector_performance():
    """Leading and lagging sectors today (from the market snapshot); silent when it is unavailable."""
    if not vis("market.sectors"):
        return
    try:
        mk = service.market_today()
    except service.AnalysisError:
        return
    sec = mk.get("sectors") or []
    if not sec:
        return
    half = max(1, len(sec) // 2)
    st.markdown(f'<div class="sm-h2" style="margin:4px 0 8px">Sector performance today <span class="sm-sub" style="font-weight:400">· {ui._e(mk["as_of"])}</span></div>', unsafe_allow_html=True)
    a, b = st.columns(2)
    a.markdown(f'<div class="sm-card"><div class="sm-h2" style="font-size:1rem;margin-bottom:4px">Leading</div>{ui.sector_bars(sec[:half])}</div>', unsafe_allow_html=True)
    b.markdown(f'<div class="sm-card"><div class="sm-h2" style="font-size:1rem;margin-bottom:4px">Lagging</div>{ui.sector_bars(sec[half:][::-1])}</div>', unsafe_allow_html=True)


def _median(xs):
    xs = sorted(x for x in xs if x is not None)
    return None if not xs else (xs[len(xs) // 2] if len(xs) % 2 else (xs[len(xs) // 2 - 1] + xs[len(xs) // 2]) / 2)


SORTS = {"Market cap": lambda r: -(r["mcap"] or 0), "P/E (low to high)": lambda r: (r["pe"] is None, r["pe"] or 0), "Name (A to Z)": lambda r: r["name"].lower()}


def sectors_page(user=None):
    st.markdown('<div class="sm-h2" style="font-size:1.4rem">Sectors</div>', unsafe_allow_html=True)
    _sector_performance()
    st.markdown('<div class="sm-h2" style="margin:10px 0 8px">Explore a sector</div>', unsafe_allow_html=True)
    try:
        sectors = service.sector_children("")
    except service.AnalysisError as e:
        st.warning(str(e))
        if user and user.get("is_admin") and service.LAST_SECTOR_ERROR.get("msg"):
            st.caption("Admin detail: " + service.LAST_SECTOR_ERROR["msg"])
        return
    names = dict(sectors)
    paths = [p for p, _ in sectors]
    saved = st.session_state.get("_sec_sector")                       # the choice survives a visit to another page
    c = st.columns(2)
    sp = c[0].selectbox("Sector", paths, format_func=lambda p: names[p], index=paths.index(saved) if saved in paths else None,
                        placeholder="Choose a sector", key="sec_sector", on_change=_remember, args=("_sec_sector", "sec_sector"))
    st.session_state["_sec_sector"] = sp
    if not sp:
        st.caption("Pick a sector to see the companies in it, with P/E and market cap.")
        return
    path, title = sp, names[sp]
    try:
        inds = service.sector_children(sp)
    except service.AnalysisError:
        inds = []
    if inds:
        inames = dict(inds)
        ipaths = [p for p, _ in inds]
        isaved = (st.session_state.get("_sec_ind") or {}).get(sp)
        ip = c[1].selectbox("Industry", ipaths, format_func=lambda p: inames[p], index=ipaths.index(isaved) if isaved in ipaths else None,
                            placeholder="All industries", key=f"sec_ind_{sp}")
        st.session_state.setdefault("_sec_ind", {})[sp] = ip
        if ip:
            path, title = ip, inames[ip]
    try:
        rows = service.sector_constituents(path)
    except service.AnalysisError as e:
        st.warning(str(e))
        if user and user.get("is_admin") and service.LAST_SECTOR_ERROR.get("msg"):
            st.caption("Admin detail: " + service.LAST_SECTOR_ERROR["msg"])
        return
    med = _median([r["pe"] for r in rows])
    total = sum(r["mcap"] or 0 for r in rows)
    tiles = [("Companies", f"{len(rows):,}"), ("Median P/E", "-" if med is None else f"{med:,.1f}"), ("Combined market cap", f"Rs {total:,.0f} Cr")]
    st.markdown('<div class="sm-tiles">' + "".join(f'<div class="sm-tile"><div class="sm-tl">{l}</div><div class="sm-tv">{v}</div></div>' for l, v in tiles) + "</div>", unsafe_allow_html=True)
    sort = st.segmented_control("Sort by", list(SORTS), key="sec_sort", default="Market cap") or "Market cap"
    rows = sorted(rows, key=SORTS[sort])
    key = f"sec_rows_{path}_{sort}"
    shown = min(st.session_state.get(key, SECTOR_PAGE), len(rows))
    top_mcap = max((r["mcap"] or 0 for r in rows), default=0) or 1
    with st.container(key="sec_table", border=True):
        st.markdown(f'<div class="sm-h2" style="font-size:1.1rem">{ui._e(title)} <span class="sm-sub" style="font-weight:400">· {len(rows)} companies</span></div>', unsafe_allow_html=True)
        h = st.columns([4, 1.4, 2.6])
        for col, t in zip(h, ("Company name", "PE", "Market cap (Cr.)")):
            col.markdown(f'<span class="sm-th">{t}</span>', unsafe_allow_html=True)
        for r in rows[:shown]:
            k = st.columns([4, 1.4, 2.6], vertical_alignment="center")
            k[0].button(r["name"], key=f"sec_{path}_{r['symbol']}", type="tertiary", help=f"Research {r['symbol']}", on_click=open_stock, args=(r["symbol"],))
            k[1].markdown(f'<span class="sm-px">{"-" if r["pe"] is None else f"{r['pe']:,.1f}"}</span>', unsafe_allow_html=True)
            mc = r["mcap"]
            k[2].markdown(f'<span class="sm-px">{"-" if mc is None else f"{mc:,.0f}"}</span>'
                          + ('' if mc is None else f'<div class="mk-st" style="margin-top:4px"><i style="width:{mc / top_mcap * 100:.0f}%;background:var(--sm-ac)"></i></div>'), unsafe_allow_html=True)
        f = st.columns([3, 1], vertical_alignment="center")
        f[0].caption(f"Showing {shown} of {len(rows)}")
        if shown < len(rows):
            f[1].button("Show more", key=f"sec_more_{path}", on_click=_more_rows, args=(key, SECTOR_PAGE), width="stretch")


SCREEN_GROUPS = [
    ("Riding the trend", "Stocks whose price trend has turned up and is gathering pace.",
     [("market.golden_cross", "Trend Setters", "Golden crossover: 50-day crossed above the 200-day"), ("market.momentum", "Breakout Watch", "Momentum breakout: price breaking out on higher volume"),
      ("market.structure", "Staircase Climbers", "Higher top, higher bottom: swing highs and lows stepping up, with volume behind the climb")]),
    ("Short-term charts", "Candlestick patterns, breakouts and pullbacks on the daily chart: days to weeks, not years.",
     [("market.trader", "Chart Setups", "Bullish candlestick patterns, 20-day breakouts and pullbacks at a meaningful level"),
      ("market.trader_warn", "Weakness Signals", "Bearish candlestick patterns forming at a meaningful level"),
      ("market.smc", "Smart-Money Setups", "Break of structure with a liquidity sweep, order block or price gap")]),
    ("Unusual activity", "Stocks drawing far more trading than usual on an up day.",
     [("market.volume", "Volume Gainers", "Volume well above its 20-day average on a day the price closed higher")]),
    ("Comeback stories", "Stocks recovering after a long weak stretch.",
     [("market.reclaim", "Comeback Trail", "200-day reclaim: price back above the 200-day"), ("market.reversal", "First Light", "Early reversal: price back above the 50-day")]),
    ("Good business, fair price", "Business-quality checks together with a valuation check.",
     [("market.garp", "Sweet Spot", "GARP: quality and valuation checks together")]),
    ("Ready by the checklist", "Stocks where all five pre-buy questions are yes today.",
     [("market.checklist", "All 5 Yes", "In a buy zone, a clear stop, reward:risk 2 or more, RSI below 70, no FOMO")]),
]
SCREEN_FN = {"market.golden_cross": lambda: golden_cross_section(), "market.momentum": lambda: momentum_section(),
             "market.reclaim": lambda: reclaim_section(), "market.reversal": lambda: reversal_section(), "market.volume": lambda: volume_section(), "market.structure": lambda: structure_section(), "market.trader": lambda: chart_section(False),
             "market.trader_warn": lambda: chart_section(True), "market.smc": lambda: smc_section(), "market.garp": lambda: garp_section(),
             "market.checklist": lambda: checklist_section()}


def _screen_info(fid):
    """(count, built_timestamp) of one Market list from its stored scan; (None, None) when it has not run."""
    try:
        if fid == "market.golden_cross":
            g = service.golden_cross()
        elif fid == "market.momentum":
            g = service.momentum_picks()
        elif fid == "market.reclaim":
            g = service.reclaim_picks()
        elif fid == "market.reversal":
            g = service.reversal_picks()
        elif fid == "market.volume":
            g = service.volume_gainer_picks()
        elif fid == "market.structure":
            g = service.structure_picks()
        elif fid == "market.smc":
            g = service.smc_picks()
        elif fid in ("market.trader", "market.trader_warn"):
            g = service.trader_picks(warn=fid.endswith("warn"))
        elif fid == "market.checklist":
            g = service.checklist_picks()
            return sum(len(v) for v in (((g.get("periods") or {}).get("3") or {}).get("picks") or {}).values()), g.get("built")
        else:
            g = service.garp_picks()
    except service.AnalysisError:
        return None, None
    n = len(g.get("picks") or []) if fid == "market.garp" else sum(len(v) for v in (g.get("tiers") or {}).values())
    return n, g.get("built")


def screens_view():
    """Screens sub-tab: pick what you are looking for, then one list at a time."""
    shown = [(grp, about, [i for i in items if vis(i[0])]) for grp, about, items in SCREEN_GROUPS]
    shown = [g for g in shown if g[2]]
    ids = [i[0] for g in shown for i in g[2]]
    info = {fid: _screen_info(fid) for fid in ids}
    built = [b for _, b in info.values() if b]
    if built:
        st.markdown(f'<div class="sm-sub" style="margin:0 0 6px"><b>Scanned {datetime.fromtimestamp(max(built), IST):%d %b %Y, %H:%M} IST</b> · lists are rebuilt after the market closes</div>',
                    unsafe_allow_html=True)
    if st.session_state.get("mk_screen") not in ids:
        st.session_state["mk_screen"] = ids[0]
    st.markdown('<div class="sm-h2" style="margin-top:6px">What are you looking for?</div>', unsafe_allow_html=True)
    cols = st.columns(len(shown))
    for col, (grp, about, items) in zip(cols, shown):
        with col.container(border=True):
            st.markdown(f'<div class="sm-h2" style="margin:0;font-size:1.05rem">{ui._e(grp)}</div><div class="sm-sub" style="margin-bottom:8px">{ui._e(about)}</div>',
                        unsafe_allow_html=True)
            for fid, name, hint in items:
                n = info[fid][0]
                st.button(f"{name} · {'–' if n is None else n}", key=f"mk_pick_{fid}", width="stretch", help=hint,
                          type="primary" if st.session_state["mk_screen"] == fid else "secondary",
                          on_click=lambda f=fid: st.session_state.update(mk_screen=f))
    SCREEN_FN[st.session_state["mk_screen"]]()


def _screens_pointer(has_screens):
    if has_screens:
        with st.container(border=True):
            x, y = st.columns([4, 1], vertical_alignment="center")
            x.markdown('<div class="sm-h2" style="margin:0">Screens: research lists</div><div class="sm-sub">Trend Setters, Breakout Watch, Comeback Trail, '
                       'First Light and Sweet Spot.</div>', unsafe_allow_html=True)
            y.button("Open Screens", key="mk_open_screens", width="stretch", on_click=lambda: st.session_state.update(mk_view="Screens"))


def market_page():
    top = st.columns([4, 1], vertical_alignment="center")
    top[0].markdown('<div class="sm-h2" style="font-size:1.4rem">Today\'s market</div>', unsafe_allow_html=True)
    force = top[1].button("Refresh", key="mk_refresh", width="stretch")
    has_screens = any(vis(i[0]) for _, _, items in SCREEN_GROUPS for i in items)
    view = "Overview"
    if has_screens:
        view = st.segmented_control("Market view", ["Overview", "Screens"], key="mk_view", default="Overview", label_visibility="collapsed") or "Overview"
    if view == "Screens":
        screens_view()
        return
    try:
        mk = service.market_today(refresh=force)
    except service.AnalysisError as e:
        st.warning(str(e))
        _screens_pointer(has_screens)
        return
    dot = ui.GOOD if mk["open"] else ui.MUTED
    st.markdown(f'<div class="mk-status"><i style="background:{dot}"></i><b>{"Market open" if mk["open"] else "Market closed · opens 09:15 IST"}</b> · updated {ui._e(mk["as_of"])} · refreshed every 15 minutes while the market is open</div>',
                unsafe_allow_html=True)
    if vis("market.indices"):
        st.markdown(ui.index_tiles(mk["indices"]), unsafe_allow_html=True)
    if vis("market.movers"):
        a, b = st.columns(2)
        with a:
            mover_card("Top gainers", mk["gainers"], "mg")
        with b:
            mover_card("Top losers", mk["losers"], "ml")
        st.caption(f"Movers are stocks that traded at least Rs {marketboard.MIN_TURNOVER_CR:g} crore today. Click a symbol to research it.")
    if vis("market.breadth"):
        st.markdown(ui.breadth_card(mk["breadth"]), unsafe_allow_html=True)
    _screens_pointer(has_screens)


GC_COLS = [1.4, 2.2, 1.7, 2.0, 0.8, 1.4, 2.0, 1.6]


def golden_cross_section():
    with st.container(border=True, key="gc_card"):
        st.markdown('<div class="sm-h2">Trend Setters: Golden crossover</div><div class="sm-sub">The 50-day average has crossed above the 200-day, '
                    'with the trend, volume and liquidity to back it up. Best 10 in each size group.</div>', unsafe_allow_html=True)
        try:
            g = service.golden_cross()
        except service.AnalysisError as e:
            st.caption(str(e))
            return
        tiers = g["tiers"]
        labels = {t: f"{goldencross.TIER_LABEL[t]} ({len(tiers.get(t, []))})" for t in goldencross.TIERS}
        pick = st.segmented_control("Size group", list(labels.values()), key="gc_tier", label_visibility="collapsed", default=labels["large"])
        tier = next((t for t, lab in labels.items() if lab == pick), "large")
        rows = tiers.get(tier, [])
        if not rows:
            st.caption("No stock in this group passes the screen right now.")
        else:
            h = st.columns(GC_COLS)
            for col, t in zip(h, ("Stock", "Company", "Price", "Crossover", "Volume", "Momentum", "Invalidation", "Score")):
                col.markdown(f'<span class="sm-th">{t}</span>', unsafe_allow_html=True)
            for r in rows:
                c = st.columns(GC_COLS, vertical_alignment="center")
                c[0].button(r["symbol"], key=f"gc_{tier}_{r['symbol']}", type="tertiary", help=f"Research {r['symbol']}", on_click=open_stock, args=(r["symbol"],))
                c[1].markdown(f'<span class="sm-px" style="font-weight:500">{ui._e(str(r["name"]))[:26]}</span><br><span class="sm-sub" style="margin:0">'
                              f'{ui._e(r["sector"])}</span>', unsafe_allow_html=True)
                mc = "" if not r.get("mcap") else f'<br><span class="sm-sub" style="margin:0">Mcap Rs {r["mcap"]:,.0f} Cr</span>'
                c[2].markdown(f'<span class="sm-px">{ui._e(money(r["price"]))}</span>{mc}', unsafe_allow_html=True)
                col = ui.GOOD if r["fresh"] else ui.WARN
                word = "Fresh" if r["fresh"] else "Post-cross"
                fl = f'<br><span class="sm-sub" style="margin:0">{ui._e(r["flags"][0])}</span>' if r["flags"] else ""
                c[3].markdown(f'<span style="color:{col};font-weight:650">{word}</span> <span class="sm-sub" style="margin:0">· {r["since"]} sessions ago</span>{fl}',
                              unsafe_allow_html=True)
                c[4].markdown(f'<span class="sm-px">{"n/a" if r["vol_x"] is None else f"{r['vol_x']:.1f}x"}</span>', unsafe_allow_html=True)
                c[5].markdown(f'<span class="sm-px">RSI {r["rsi"]:.0f}</span><br><span class="sm-sub" style="margin:0">ADX {r["adx"]:.0f}</span>'
                              if r["rsi"] is not None and r["adx"] is not None else '<span class="sm-sub">n/a</span>', unsafe_allow_html=True)
                stop = "" if not r.get("atr_stop") else f'<br><span class="sm-sub" style="margin:0">{r["atr_mult"]:g} x ATR: {money(r["atr_stop"])}</span>'
                c[6].markdown(f'<span class="sm-px">{ui._e(money(r["invalidation"]))}</span>{stop}', unsafe_allow_html=True)
                fu = "" if r["fund"] is None else f'<span class="sm-sub" style="margin:0;white-space:nowrap">Fund. {r["fund"]:.0f}%</span>'
                c[7].markdown(f'<div style="display:flex;align-items:center;gap:8px">{ui.ring_svg(r["conviction"], 34, 4, 11)}{fu}</div>', unsafe_allow_html=True)
        p = g.get("params", {})
        st.caption(f"Crossover within the last {p.get('post_max', 60)} sessions (Fresh means the last {p.get('window', 20)}), price above both averages, 200-day "
                   f"average rising, and minimum daily traded value of Rs 10 / 3 / 1 crore for large / mid / small caps. Size groups follow market-cap rank: "
                   f"top 100 large, next 150 mid, the rest small. Invalidation is the 200-day average; the ATR line is a volatility-based risk distance "
                   f"(wider for smaller companies). Score blends the crossover, volume, RSI and ADX, and the fundamental score when available. "
                   f"Scanned {g['scanned']} companies after the last close. Click a symbol to research it.")


MO_COLS = [1.3, 1.6, 2.4, 2.2, 1.8, 1.4, 1.2]


def momentum_section():
    with st.container(border=True, key="mo_card"):
        st.markdown('<div class="sm-h2">Breakout Watch: Momentum breakouts</div><div class="sm-sub">Strong uptrends breaking out of a decoded base (VCP, cup and handle, '
                    'bull flag or trendline) on rising volume. Best 10 in each size group.</div>', unsafe_allow_html=True)
        try:
            g = service.momentum_picks()
        except service.AnalysisError as e:
            st.caption(str(e))
            return
        tiers = g["tiers"]
        labels = {t: f"{goldencross.TIER_LABEL[t]} ({len(tiers.get(t, []))})" for t in goldencross.TIERS}
        pick = st.segmented_control("Size group", list(labels.values()), key="mo_tier", label_visibility="collapsed", default=labels["large"])
        tier = next((t for t, lab in labels.items() if lab == pick), "large")
        rows = tiers.get(tier, [])
        if not rows:
            st.caption("No stock in this group passes the screen right now.")
        else:
            h = st.columns(MO_COLS)
            for col, t in zip(h, ("Stock", "Pattern", "Breakout trigger and volume", "Key catalyst", "Invalidation", "Relative strength", "Score")):
                col.markdown(f'<span class="sm-th">{t}</span>', unsafe_allow_html=True)
            for r in rows:
                c = st.columns(MO_COLS, vertical_alignment="center")
                c[0].button(r["symbol"], key=f"mo_{tier}_{r['symbol']}", type="tertiary", help=f"Research {r['symbol']}", on_click=open_stock, args=(r["symbol"],))
                c[0].markdown(f'<span class="sm-sub" style="margin:0">{ui._e(r["sector"])}</span>', unsafe_allow_html=True)
                col = ui.GOOD if r["status"] == "Breakout" else ui.WARN
                c[1].markdown(f'<span style="font-weight:650">{ui._e(r["pattern"])}</span><br><span style="color:{col}" class="sm-sub">{r["status"]}</span>', unsafe_allow_html=True)
                vx = "n/a" if r["vol_x"] is None else f'{r["vol_x"]:.1f}x volume'
                when = "" if r["status"] == "Setup" else (" · today" if r["since"] == 0 else f' · {r["since"]} session{"s" if r["since"] != 1 else ""} ago')
                fl = f'<br><span class="sm-sub" style="margin:0">{ui._e(r["flags"][0])}</span>' if r["flags"] else ""
                c[2].markdown(f'<span class="sm-px">Above {ui._e(money(r["pivot"]))}</span><br><span class="sm-sub" style="margin:0">{vx}{when}</span>{fl}', unsafe_allow_html=True)
                c[3].markdown(f'<span class="sm-sub" style="margin:0">{ui._e(r["catalyst"]) if r.get("catalyst") else "No standout fundamental trigger"}</span>', unsafe_allow_html=True)
                c[4].markdown(f'<span class="sm-px">{ui._e(money(r["invalidation"]))}</span><br><span class="sm-sub" style="margin:0">{r["risk_pct"]:.1f}% below price</span>', unsafe_allow_html=True)
                rs = "n/a" if r["rs_pp"] is None else f'{r["rs_pp"]:+.0f} pts'
                c[5].markdown(f'<span class="sm-px">{rs}</span><br><span class="sm-sub" style="margin:0">RSI {r["rsi"]:.0f} · ADX {r["adx"]:.0f}</span>', unsafe_allow_html=True)
                c[6].markdown(f'<div style="display:flex;align-items:center;gap:8px">{ui.ring_svg(r["conviction"], 34, 4, 11)}<span class="sm-px">{r["score10"]:.1f}/10</span></div>', unsafe_allow_html=True)
            st.markdown('<div class="sm-h2" style="margin-top:18px">Setup breakdown: top 3</div>', unsafe_allow_html=True)
            for r in rows[:3]:
                b = momentum.breakdown(r)
                st.markdown(f'<div class="sm-sub" style="margin:10px 0 2px"><b>{ui._e(r["symbol"])}</b> · {ui._e(r["pattern"])} · {r["score10"]:.1f}/10</div>'
                            f'<ul style="margin:0 0 6px 18px;font-size:.88rem"><li><b>Base structure.</b> {ui._e(b["base"])}</li><li><b>Breakout.</b> {ui._e(b["valid"])}</li>'
                            f'<li><b>Targets.</b> {ui._e(b["targets"])}</li><li><b>Risk.</b> {ui._e(b["risk"])}</li></ul>', unsafe_allow_html=True)
        st.caption("Needs the 20, 50 and 200 averages stacked up, price within 15% of its 52-week high, a close above the prior 60-session high on at least 1.5x the "
                   "20-day average volume, and the daily traded value floor used for the golden crossover list. Pattern names are rule-based reads of the price chart, not "
                   "certainties. Invalidation is the tighter of the breakout level less an ATR buffer and a volatility-based stop. Relative strength is the six-month return "
                   "above the Nifty 50. Score blends technicals and the fundamental score when available.")


RC_COLS = [1.3, 1.9, 2.6, 1.0, 1.3, 1.6, 1.6]


def reclaim_section():
    with st.container(border=True, key="rc_card"):
        st.markdown('<div class="sm-h2">Comeback Trail: 200-day reclaim</div><div class="sm-sub">Stocks that have just closed back above their 200-day average after trading below it, '
                    'with the average flattening or rising and volume behind the move. The golden crossover may or may not have happened yet. Best 10 in each size group.</div>',
                    unsafe_allow_html=True)
        try:
            g = service.reclaim_picks()
        except service.AnalysisError as e:
            st.caption(str(e))
            return
        ok = g.get("market_ok")
        if ok is not None:
            st.markdown(f'<div class="sm-sub" style="margin:0 0 8px"><span style="color:{ui.GOOD if ok else ui.WARN};font-weight:650">'
                        f'Nifty 50 is {"above" if ok else "below"} its own 200-day average.</span> '
                        f'{"A supportive backdrop for reclaims." if ok else "Reclaims fail more often when the broad market is below its 200-day, so be selective."}</div>',
                        unsafe_allow_html=True)
        tiers = g["tiers"]
        labels = {t: f"{goldencross.TIER_LABEL[t]} ({len(tiers.get(t, []))})" for t in goldencross.TIERS}
        pick = st.segmented_control("Size group", list(labels.values()), key="rc_tier", label_visibility="collapsed", default=labels["large"])
        tier = next((t for t, lab in labels.items() if lab == pick), "large")
        rows = tiers.get(tier, [])
        if not rows:
            st.caption("No stock in this group passes the screen right now.")
        else:
            h = st.columns(RC_COLS)
            for col, t in zip(h, ("Stock", "Stage", "200-day and golden cross", "Volume", "Momentum", "Invalidation", "Score")):
                col.markdown(f'<span class="sm-th">{t}</span>', unsafe_allow_html=True)
            for r in rows:
                c = st.columns(RC_COLS, vertical_alignment="center")
                c[0].button(r["symbol"], key=f"rc_{tier}_{r['symbol']}", type="tertiary", help=f"Research {r['symbol']}", on_click=open_stock, args=(r["symbol"],))
                c[0].markdown(f'<span class="sm-sub" style="margin:0">{ui._e(r["sector"])}</span>', unsafe_allow_html=True)
                col = ui.GOOD if r["stage"] == "Fresh reclaim" else ui.WARN if r["stage"] == "Retest" else ui.MUTED
                when = "today" if r["since"] == 0 else f'{r["since"]} session{"s" if r["since"] != 1 else ""} ago'
                fl = f'<br><span class="sm-sub" style="margin:0">{ui._e(r["flags"][0])}</span>' if r["flags"] else ""
                c[1].markdown(f'<span style="color:{col};font-weight:650">{r["stage"]}</span><br><span class="sm-sub" style="margin:0">{when} · {ui._e(money(r["price"]))}</span>{fl}', unsafe_allow_html=True)
                gold = ("Golden cross done" if r["golden"] else f'Golden cross pending: 50-day {abs(r["gap50"]):.1f}% below')
                c[2].markdown(f'<span class="sm-px">200-day {ui._e(money(r["sma200"]))} ({r["slope200"]:+.1f}%)</span><br>'
                              f'<span class="sm-sub" style="margin:0">{gold}</span>', unsafe_allow_html=True)
                c[3].markdown(f'<span class="sm-px">{"n/a" if r["vol_x"] is None else f"{r['vol_x']:.1f}x"}</span>', unsafe_allow_html=True)
                c[4].markdown(f'<span class="sm-px">RSI {r["rsi"]:.0f}</span><br><span class="sm-sub" style="margin:0">ADX {r["adx"]:.0f}</span>'
                              if r["rsi"] is not None and r["adx"] is not None else '<span class="sm-sub">n/a</span>', unsafe_allow_html=True)
                c[5].markdown(f'<span class="sm-px">{ui._e(money(r["invalidation"]))}</span><br><span class="sm-sub" style="margin:0">{r["risk_pct"]:.1f}% below price</span>', unsafe_allow_html=True)
                fu = "" if r["fund"] is None else f'<span class="sm-sub" style="margin:0;white-space:nowrap">Fund. {r["fund"]:.0f}%</span>'
                c[6].markdown(f'<div style="display:flex;align-items:center;gap:8px">{ui.ring_svg(r["conviction"], 34, 4, 11)}{fu}</div>', unsafe_allow_html=True)
        st.caption(f"Price closed back above the 200-day within the last {reclaim.POST_MAX} sessions after spending at least {reclaim.MIN_BELOW} of the 30 sessions before it below; "
                   f"the 200-day has not fallen more than {abs(reclaim.MIN_SLOPE):g}% over 15 sessions; price is no more than {reclaim.MAX_EXT:g}% above it; and the daily traded-value floor "
                   "matches the other lists. Fresh means the last 5 sessions; Retest means price is back near the 200-day after a few sessions and holding. Volume is the best of the "
                   "reclaim day and the two after it, against the prior 20-day average. Invalidation is the tighter of the 200-day average and a volatility-based stop.")


HH_COLS = [1.3, 1.6, 2.6, 1.2, 1.3, 1.6, 1.5]


def structure_section():
    with st.container(border=True, key="hh_card"):
        st.markdown('<div class="sm-h2">Staircase Climbers: higher top, higher bottom</div><div class="sm-sub">Stocks whose swing highs and swing lows are both stepping up, with '
                    'rising volume on the climbs, a stacked trend and a stop close below the last higher bottom. Best 10 in each size group.</div>', unsafe_allow_html=True)
        try:
            g = service.structure_picks()
        except service.AnalysisError as e:
            st.caption(str(e))
            return
        tiers = g["tiers"]
        labels = {t: f"{goldencross.TIER_LABEL[t]} ({len(tiers.get(t, []))})" for t in goldencross.TIERS}
        pick = st.segmented_control("Size group", list(labels.values()), key="hh_tier", label_visibility="collapsed", default=labels["large"])
        tier = next((t for t, lab in labels.items() if lab == pick), "large")
        rows = tiers.get(tier, [])
        if not rows:
            st.caption("No stock in this group passes the screen right now.")
        else:
            h = st.columns(HH_COLS)
            for col, t in zip(h, ("Stock", "Stage", "Swing highs and lows", "Volume", "Momentum", "Stop", "Score")):
                col.markdown(f'<span class="sm-th">{t}</span>', unsafe_allow_html=True)
            for r in rows:
                c = st.columns(HH_COLS, vertical_alignment="center")
                c[0].button(r["symbol"], key=f"hh_{tier}_{r['symbol']}", type="tertiary", help=f"Research {r['symbol']}", on_click=open_stock, args=(r["symbol"],))
                c[0].markdown(f'<span class="sm-sub" style="margin:0">{ui._e(r["sector"])}</span>', unsafe_allow_html=True)
                col = ui.GOOD if r["stage"] == "Breakout" else ui.WARN if r["stage"] == "Pullback" else ui.MUTED
                gap = f'{abs(r["to_h2"]):.1f}% above H2' if r["to_h2"] < 0 else f'{r["to_h2"]:.1f}% to H2'
                fl = f'<br><span class="sm-sub" style="margin:0">{ui._e(r["flags"][0])}</span>' if r["flags"] else ""
                c[1].markdown(f'<span style="color:{col};font-weight:650">{r["stage"]}</span><br><span class="sm-sub" style="margin:0">{gap}</span>{fl}', unsafe_allow_html=True)
                c[2].markdown(f'<span class="sm-px">{ui._e(money(r["price"]))}</span><br><span class="sm-sub" style="margin:0">Highs {ui._e(money(r["h1"]))} to {ui._e(money(r["h2"]))} (+{r["step_h"]}%)<br>'
                              f'Lows {ui._e(money(r["l1"]))} to {ui._e(money(r["l2"]))} (+{r["step_l"]}%)</span>', unsafe_allow_html=True)
                brk = f'<br><span class="sm-sub" style="margin:0">Breakout {r["vol_x"]:.1f}x</span>' if r["vol_x"] is not None else ""
                c[3].markdown(f'<span class="sm-px">{r["vol_ratio"]:.1f}x</span><br><span class="sm-sub" style="margin:0">up legs vs pullbacks</span>{brk}', unsafe_allow_html=True)
                c[4].markdown(f'<span class="sm-px">RSI {r["rsi"]:.0f}</span><br><span class="sm-sub" style="margin:0">ADX {r["adx"]:.0f}</span>', unsafe_allow_html=True)
                c[5].markdown(f'<span class="sm-px">{ui._e(money(r["invalidation"]))}</span><br><span class="sm-sub" style="margin:0">{r["risk_pct"]:.1f}% below price</span>', unsafe_allow_html=True)
                fu = "" if r["fund"] is None else f'<span class="sm-sub" style="margin:0;white-space:nowrap">Fund. {r["fund"]:.0f}%</span>'
                c[6].markdown(f'<div style="display:flex;align-items:center;gap:8px">{ui.ring_svg(r["conviction"], 34, 4, 11)}{fu}</div>', unsafe_allow_html=True)
        st.caption("H1, H2 are the last two swing highs and L1, L2 the last two swing lows (5-bar pivots that moved at least 1.5 ATR). H2 above H1, L2 above L1, the pullback low has not broken L2, "
                   "and weekly bars show the same staircase. Price is above the 20-day EMA, 50-day and 200-day average, ADX is 20 or more, RSI has held 45 or more for 20 sessions, volume on the last rise "
                   "beat the pullback, and the stop (L2 less half an ATR) is within 10% of price. Breakout means a close above H2 on 1.5x volume within 10 sessions.")


CH_COLS = [1.3, 2.0, 2.2, 1.2, 1.9, 1.4]


def outlook_panel(o, adv):
    """Candle outlook: weekly (1 year) and daily (6 months).  Admin/Premium see the lean; Standard sees patterns and levels only."""
    if not o or "reason" in o:
        st.caption((o or {}).get("reason") or "Not enough price history to read the chart.")
        return
    o = o if adv else outlook.plain(o)
    if adv and o.get("alignment_text"):
        st.info(o["alignment_text"])
    for tf, title in (("weekly", "Weekly chart (last 1 year)"), ("daily", "Daily chart (last 6 months)")):
        v = o[tf]
        st.markdown(f"##### {title}")
        if "reason" in v:
            st.caption(v["reason"])
            continue
        st.altair_chart(charts.candle_chart(v["series"], v.get("support"), v.get("resistance")), width="stretch")
        if adv:
            arrow = {"Up": "▲ Leaning UP", "Down": "▼ Leaning DOWN", "Sideways": "► SIDEWAYS"}[v["direction"]]
            st.markdown(f"### {arrow}")
            st.caption(f"{v['confidence']} confidence · score {v['score']:+d} (from -100 to +100).  {v['summary']}")
        cp = v.get("chart_pattern")
        if cp:
            st.markdown(f"**Chart pattern:** {cp['name']} ({cp['status'].lower()}).  {cp['text']}")
            if adv and cp.get("implication"):
                st.caption(cp["implication"] + (f"  Measured-move target about Rs {cp['target']:,.2f}." if cp.get("target") else ""))
        else:
            st.markdown("**Chart pattern:** none clear.")
        pats = v.get("patterns") or []
        st.markdown("**Candlestick patterns:** " + (", ".join(f"{p['name']} ({'latest candle' if p['age'] == 0 else str(p['age']) + ' ago'})" for p in pats) if pats else "none in the last 10 candles"))
        st.caption(f"Support {v['support'] if v['support'] is not None else 'n/a'}  ·  Price {v['price']}  ·  Resistance {v['resistance'] if v['resistance'] is not None else 'n/a'}")
        if adv and v.get("change_view"):
            st.caption(v["change_view"])
    st.markdown("##### Summary")
    for line in o.get("summary") or []:
        st.markdown(f"- {line}")
    st.caption(o.get("note", ""))


def fair_value_panel(fv, adv):
    """Fair value: one value from three weighted methods for Admin/Premium; only the reported multiples for Standard."""
    st.markdown("**Fair value estimate**")
    if not adv:
        f = fairvalue.facts(fv)
        if f:
            names = {"pe": "P/E now", "sector_pe": "Sector P/E", "own_median_pe": "Own median P/E", "own_years": "Years of P/E history"}
            st.table(pd.DataFrame([(names[k], v) for k, v in f["facts"].items()], columns=["Item", "Value"]).set_index("Item"))
        return
    if "base" not in fv:
        st.caption(fv.get("reason") or "Not enough data for a fair-value estimate.")
        return
    b = fv["base"]
    st.caption(b.get("kind_label") or "")
    c = st.columns(3)
    c[0].metric("Fair value", f"Rs {b['value']:,.0f}")
    c[1].metric("Confidence", b["confidence"])
    if fv.get("price"):
        c[2].metric("Price vs fair value", f"{fv['price_vs_value_pct']:+.0f}%")
        st.caption(f"Price Rs {fv['price']:,.2f} is {fv['position']} fair value.")
    st.dataframe(pd.DataFrame([{"Method": m["name"], "Weight": f"{m['weight'] * 100:.0f}%", "Value": m["value"], "Basis": m["note"]} for m in b["methods"]]),
                 hide_index=True, width="stretch")
    st.caption(f"If things go worse Rs {b['cautious']:,.0f}; if they go better Rs {b['optimistic']:,.0f}.  Cost of equity {b['rate'] * 100:.1f}%, terminal growth {b['terminal'] * 100:.0f}%.")
    for n in b.get("notes", []):
        st.caption(f"ℹ {n}")
    st.caption("An estimate from stated assumptions, not a price target.")


def chart_section(warn=False):
    """Chart Setups (bullish) or Weakness Signals (bearish).  Standard accounts see the pattern only: no stop, targets or score."""
    adv = st.session_state.get("_advisory", True)
    key = "tw" if warn else "tr"
    with st.container(border=True, key=f"{key}_card"):
        st.markdown(f'<div class="sm-h2">{"Weakness Signals" if warn else "Chart Setups"}</div><div class="sm-sub">'
                    + ("Bearish candlestick patterns forming at a meaningful level: weakness to be aware of in stocks you follow."
                       if warn else "Bullish candlestick patterns, 20-day breakouts and pullbacks to a rising average, each at a meaningful level. Short-term: days to weeks.")
                    + " Best 10 in each size group.</div>", unsafe_allow_html=True)
        try:
            g = service.trader_picks(warn=warn)
        except service.AnalysisError as e:
            st.caption(str(e))
            return
        tiers = g["tiers"]
        labels = {t: f"{goldencross.TIER_LABEL[t]} ({len(tiers.get(t, []))})" for t in goldencross.TIERS}
        pick = st.segmented_control("Size group", list(labels.values()), key=f"{key}_tier", label_visibility="collapsed", default=labels["large"])
        tier = next((t for t, lab in labels.items() if lab == pick), "large")
        rows = tiers.get(tier, [])
        if not rows:
            st.caption("No stock in this group passes the screen right now.")
        else:
            heads = ("Stock", "Setup", "Where", "Volume") + (("Stop and targets", "Score") if adv else ())
            cols = CH_COLS if adv else CH_COLS[:4]
            for col, t in zip(st.columns(cols), heads):
                col.markdown(f'<span class="sm-th">{t}</span>', unsafe_allow_html=True)
            for r in rows:
                c = st.columns(cols, vertical_alignment="center")
                c[0].button(r["symbol"], key=f"{key}_{tier}_{r['symbol']}", type="tertiary", help=f"Research {r['symbol']}", on_click=open_stock, args=(r["symbol"],))
                c[0].markdown(f'<span class="sm-sub" style="margin:0">{ui._e(r["sector"])}</span>', unsafe_allow_html=True)
                col = ui.GOOD if r["bias"] == "bull" else ui.BAD
                st_col = ui.GOOD if r["status"] == "Confirmed" else ui.WARN
                c[1].markdown(f'<span style="color:{col};font-weight:650">{ui._e(r["pattern"])}</span><br><span class="sm-sub" style="margin:0">{ui._e(r["kind"])} · </span>'
                              f'<span style="color:{st_col};font-size:.82rem">{r["status"]}</span>', unsafe_allow_html=True)
                when = "today" if r["age"] == 0 else f'{r["age"]} session{"" if r["age"] == 1 else "s"} ago'
                c[2].markdown(f'<span class="sm-px">{ui._e(money(r["price"]))}</span><br><span class="sm-sub" style="margin:0">at the {ui._e(r["level"])}<br>{r["date"]} · {when}</span>', unsafe_allow_html=True)
                c[3].markdown(f'<span class="sm-px">{r["vol_x"]:.1f}x</span><br><span class="sm-sub" style="margin:0">RSI {r["rsi"]:.0f}</span>', unsafe_allow_html=True)
                if adv:
                    tg = f'<br><span class="sm-sub" style="margin:0">1R {ui._e(money(r["t1"]))} · 2R {ui._e(money(r["t2"]))}</span>' if r.get("t1") else ""
                    c[4].markdown(f'<span class="sm-px">{ui._e(money(r["stop"]))}</span><br><span class="sm-sub" style="margin:0">{r["risk_pct"]:.1f}% '
                                  f'{"above" if warn else "below"} price</span>{tg}', unsafe_allow_html=True)
                    if not warn:
                        c[4].button("Plan this trade", key=f"{key}_plan_{tier}_{r['symbol']}", type="tertiary", on_click=plan_setup, args=(r["symbol"], r["price"], r["stop"], r["pattern"]))
                    fu = "" if r["fund"] is None else f'<span class="sm-sub" style="margin:0;white-space:nowrap">Fund. {r["fund"]:.0f}%</span>'
                    c[5].markdown(f'<div style="display:flex;align-items:center;gap:8px">{ui.ring_svg(r["conviction"], 34, 4, 11)}{fu}</div>', unsafe_allow_html=True)
        st.caption("A reversal pattern counts only after a move of 6% or more into it, and at the 200-day or 50-day average or the prior 60-day "
                   + ("high" if warn else "low") + ". Signals last 3 sessions and are Confirmed once a later close goes "
                   + ("below the pattern's low." if warn else "above the pattern's high; the stop sits below the pattern's low less half an ATR.")
                   + " Short-term signals, not a long-term verdict.")


SM_COLS = [1.3, 2.4, 2.4, 1.1, 1.9, 1.4]


def smc_section():
    """Smart-Money Setups: break of structure with a sweep, order block or price gap.  Standard accounts see the signals only, with no stop, targets or score."""
    adv = st.session_state.get("_advisory", True)
    with st.container(border=True, key="sm_card"):
        st.markdown('<div class="sm-h2">Smart-Money Setups</div><div class="sm-sub">A break of structure together with a liquidity sweep, an order block or a price gap, with price back at the '
                    'zone. The more signals agree, the higher it ranks. Short-term: days to weeks. Best 10 in each size group.</div>', unsafe_allow_html=True)
        try:
            g = service.smc_picks()
        except service.AnalysisError as e:
            st.caption(str(e))
            return
        side = st.segmented_control("Direction", ["Bullish", "Bearish (warnings)"], key="sm_side", label_visibility="collapsed", default="Bullish")
        warn = side == "Bearish (warnings)"
        tiers = (g.get("warn") if warn else g.get("tiers")) or {}
        labels = {t: f"{goldencross.TIER_LABEL[t]} ({len(tiers.get(t, []))})" for t in goldencross.TIERS}
        pick = st.segmented_control("Size group", list(labels.values()), key="sm_tier", label_visibility="collapsed", default=labels["large"])
        tier = next((t for t, lab in labels.items() if lab == pick), "large")
        rows = tiers.get(tier, [])
        if not rows:
            st.caption("No stock in this group passes the screen right now.")
        else:
            heads = ("Stock", "Setup", "Zone", "Volume") + (("Stop and targets", "Score") if adv else ())
            cols = SM_COLS if adv else SM_COLS[:4]
            for col, t in zip(st.columns(cols), heads):
                col.markdown(f'<span class="sm-th">{t}</span>', unsafe_allow_html=True)
            for r in rows:
                c = st.columns(cols, vertical_alignment="center")
                c[0].button(r["symbol"], key=f"sm_{'w' if warn else 'b'}_{tier}_{r['symbol']}", type="tertiary", help=f"Research {r['symbol']}", on_click=open_stock, args=(r["symbol"],))
                c[0].markdown(f'<span class="sm-sub" style="margin:0">{ui._e(r["sector"])}</span>', unsafe_allow_html=True)
                col = ui.GOOD if r["bias"] == "bull" else ui.BAD
                sc = ui.GOOD if r["stage"] == "In zone" else ui.WARN
                c[1].markdown(f'<span style="color:{col};font-weight:650">{len(r["elements"])} signals agree</span><br><span class="sm-sub" style="margin:0">{ui._e(" · ".join(r["elements"]))}</span><br>'
                              f'<span style="color:{sc};font-size:.82rem">{r["stage"]}</span>', unsafe_allow_html=True)
                when = "today" if r["bos_age"] == 0 else f'{r["bos_age"]} session{"" if r["bos_age"] == 1 else "s"} ago'
                sw = f'<br>Swept {ui._e(money(r["sweep_level"]))}' if r.get("sweep_level") is not None else ""
                c[2].markdown(f'<span class="sm-px">{ui._e(money(r["price"]))}</span><br><span class="sm-sub" style="margin:0">{ui._e(r["zone_kind"])} {ui._e(money(r["zone_lo"]))} to {ui._e(money(r["zone_hi"]))}<br>'
                              f'{"Broke above" if r["bias"] == "bull" else "Broke below"} {ui._e(money(r["bos_level"]))}, {when}{sw}</span>', unsafe_allow_html=True)
                c[3].markdown(f'<span class="sm-px">{r["vol_x"]:.1f}x</span><br><span class="sm-sub" style="margin:0">on the break</span>', unsafe_allow_html=True)
                if adv:
                    ns = f'<br>Next swing {ui._e(money(r["target_swing"]))}' if r.get("target_swing") is not None else ""
                    c[4].markdown(f'<span class="sm-px">{ui._e(money(r["stop"]))}</span><br><span class="sm-sub" style="margin:0">{r["risk_pct"]:.1f}% {"above" if warn else "below"} price<br>'
                                  f'1R {ui._e(money(r["t1"]))} · 2R {ui._e(money(r["t2"]))}{ns}</span>', unsafe_allow_html=True)
                    if not warn:
                        c[4].button("Plan this trade", key=f"sm_plan_{tier}_{r['symbol']}", type="tertiary", on_click=plan_setup, args=(r["symbol"], r["price"], r["stop"], "Smart-money: " + " + ".join(r["elements"])))
                    fu = "" if r["fund"] is None else f'<span class="sm-sub" style="margin:0;white-space:nowrap">Fund. {r["fund"]:.0f}%</span>'
                    c[5].markdown(f'<div style="display:flex;align-items:center;gap:8px">{ui.ring_svg(r["conviction"], 34, 4, 11)}{fu}</div>', unsafe_allow_html=True)
        st.caption("Swings are 3-bar pivots at least 1 ATR apart. Break of structure: the first close beyond the last swing high (low for bearish) in the last 10 sessions. Liquidity sweep: a wick through the last "
                   "swing low by 0.1 ATR or more that closed back inside. Order block: the last down candle (up candle for bearish) before the push that made the break. Price gap: three candles where the first "
                   "high is below the third low by 0.5 ATR or more, until price trades back through it. Listed when price is in the zone or within 4 ATR above it. Rule-based reads of the chart, not predictions.")


ER_COLS = [1.3, 1.7, 2.4, 1.0, 1.3, 1.7, 1.6]


def reversal_section():
    with st.container(border=True, key="er_card"):
        st.markdown('<div class="sm-h2">First Light: Early reversal (50-day reclaim)</div><div class="sm-sub">Stocks still below their 200-day average that have just closed back above '
                    'their 50-day on strong volume, with room left before the 200-day. The long-term trend is still recovering, so these are earlier and riskier than a golden crossover. '
                    'Best 10 in each size group.</div>', unsafe_allow_html=True)
        try:
            g = service.reversal_picks()
        except service.AnalysisError as e:
            st.caption(str(e))
            return
        tiers = g["tiers"]
        labels = {t: f"{goldencross.TIER_LABEL[t]} ({len(tiers.get(t, []))})" for t in goldencross.TIERS}
        pick = st.segmented_control("Size group", list(labels.values()), key="er_tier", label_visibility="collapsed", default=labels["large"])
        tier = next((t for t, lab in labels.items() if lab == pick), "large")
        rows = tiers.get(tier, [])
        if not rows:
            st.caption("No stock in this group passes the screen right now.")
        else:
            h = st.columns(ER_COLS)
            for col, t in zip(h, ("Stock", "Crossed 50-day", "Price, 50-day and 200-day", "Volume", "Momentum", "Stop and reward", "Score")):
                col.markdown(f'<span class="sm-th">{t}</span>', unsafe_allow_html=True)
            for r in rows:
                c = st.columns(ER_COLS, vertical_alignment="center")
                c[0].button(r["symbol"], key=f"er_{tier}_{r['symbol']}", type="tertiary", help=f"Research {r['symbol']}", on_click=open_stock, args=(r["symbol"],))
                c[0].markdown(f'<span class="sm-sub" style="margin:0">{ui._e(r["sector"])}</span>', unsafe_allow_html=True)
                when = "today" if r["since"] == 0 else f'{r["since"]} session{"s" if r["since"] != 1 else ""} ago'
                fl = f'<br><span class="sm-sub" style="margin:0">{ui._e(r["flags"][0])}</span>' if r["flags"] else ""
                c[1].markdown(f'<span class="sm-px">{when}</span><br><span class="sm-sub" style="margin:0">{ui._e(r["state50"])} 50-day</span>{fl}', unsafe_allow_html=True)
                c[2].markdown(f'<span class="sm-px">{ui._e(money(r["price"]))}</span><br><span class="sm-sub" style="margin:0">50-day {ui._e(money(r["sma50"]))} · 200-day '
                              f'{ui._e(money(r["sma200"]))} ({r["headroom"]:.1f}% above price)</span>', unsafe_allow_html=True)
                c[3].markdown(f'<span class="sm-px">{r["vol_x"]:.1f}x</span>', unsafe_allow_html=True)
                c[4].markdown(f'<span class="sm-px">RSI {r["rsi"]:.0f}</span><br><span class="sm-sub" style="margin:0">ADX {r["adx"]:.0f}</span>' if r["adx"] is not None
                              else f'<span class="sm-px">RSI {r["rsi"]:.0f}</span>', unsafe_allow_html=True)
                rr = "" if r["rr"] is None else f' · {r["rr"]:.1f}x reward'
                c[5].markdown(f'<span class="sm-px">{ui._e(money(r["stop"]))}</span><br><span class="sm-sub" style="margin:0">{r["risk_pct"]:.1f}% below price{rr}</span>', unsafe_allow_html=True)
                fu = "" if r["fund"] is None else f'<span class="sm-sub" style="margin:0;white-space:nowrap">Fund. {r["fund"]:.0f}%</span>'
                c[6].markdown(f'<div style="display:flex;align-items:center;gap:8px">{ui.ring_svg(r["conviction"], 34, 4, 11)}<span class="sm-px">{r["score10"]:.1f}/10</span>{fu}</div>', unsafe_allow_html=True)
                if r.get("catalyst"):
                    st.markdown(f'<div class="sm-sub" style="margin:-4px 0 6px 6px">Catalyst: {ui._e(r["catalyst"])}</div>', unsafe_allow_html=True)
            st.markdown('<div class="sm-h2" style="margin-top:18px">Setup and risk: top 3</div>', unsafe_allow_html=True)
            for r in rows[:3]:
                b = reversal.breakdown(r)
                st.markdown(f'<div class="sm-sub" style="margin:10px 0 2px"><b>{ui._e(r["symbol"])}</b> · {r["score10"]:.1f}/10</div>'
                            f'<ul style="margin:0 0 6px 18px;font-size:.88rem"><li><b>Base.</b> {ui._e(b["base"])}</li><li><b>Entry.</b> {ui._e(b["entry"])}</li>'
                            f'<li><b>Risk.</b> {ui._e(b["risk"])}</li><li><b>200-day.</b> {ui._e(b["wall"])}</li></ul>', unsafe_allow_html=True)
        st.caption(f"Needs the 50-day below the 200-day, a close above the 50-day within the last {reversal.CROSS_MAX} sessions, price {reversal.HEAD_MIN:g}% to {reversal.HEAD_MAX:g}% under the 200-day, "
                   f"a crossover candle that closed in the upper half of its range on at least {reversal.VOL_OK:g}x the 20-day average volume, RSI between {reversal.RSI_LO:g} and {reversal.RSI_HI:g} and rising, "
                   f"a 50-day that is flat or curling up (not falling more than {abs(reversal.FALL_5D):g}% in 5 sessions), and the traded-value floor of the other lists. Companies whose fundamental score is below "
                   f"{reversal.FUND_FLOOR:g}% are left out. The stop is the tighter of the 10-session swing low and the 50-day less half an ATR; reward is the distance to the 200-day.")


VG_COLS = [1.4, 1.5, 1.5, 1.9, 1.3, 1.4]
VG_MULTS = [2.0, 3.0, 5.0, 10.0]


def volume_section():
    with st.container(border=True, key="vg_card"):
        st.markdown('<div class="sm-h2">Volume Gainers: unusual volume on an up day</div><div class="sm-sub">Stocks that closed higher on the last session with volume well above '
                    'their recent average, a sign of fresh buying interest. Volume alone does not say who is buying or why, so check the news and the chart before acting.</div>',
                    unsafe_allow_html=True)
        try:
            g = service.volume_gainer_picks()
        except service.AnalysisError as e:
            st.caption(str(e))
            return
        p = g.get("params") or {}
        base = float(p.get("vol_min", volumegain.VOL_MIN))
        days = int(p.get("avg_days", volumegain.AVG_DAYS))
        f = st.columns([2.2, 1.6, 1.6], vertical_alignment="center")
        opts = [m for m in VG_MULTS if m >= base] or [base]
        if opts[0] != base:
            opts = [base] + opts
        vmin = f[0].select_slider("Minimum volume", opts, key="vg_min", format_func=lambda x: f"{x:g}x average")
        trend = f[1].toggle("Above the 200-day only", key="vg_trend", help="Hide stocks still trading below their 200-day average.")
        order = f[2].selectbox("Sort by", ["Score", "Volume multiple", "Day's gain"], key="vg_sort", label_visibility="collapsed")
        keep = lambda r: (r["vol_x"] or 0) >= vmin and (not trend or r.get("above200"))
        tiers = {t: [r for r in rows if keep(r)] for t, rows in (g.get("tiers") or {}).items()}
        labels = {t: f"{goldencross.TIER_LABEL[t]} ({len(tiers.get(t, []))})" for t in goldencross.TIERS}
        pick = st.segmented_control("Size group", list(labels.values()), key="vg_tier", label_visibility="collapsed", default=labels["large"])
        tier = next((t for t, lab in labels.items() if lab == pick), "large")
        sort = {"Volume multiple": lambda r: -(r["vol_x"] or 0), "Day's gain": lambda r: -(r["chg_pct"] or 0)}.get(order, lambda r: -r["conviction"])
        rows = sorted(tiers.get(tier, []), key=sort)
        if not rows:
            st.caption("No stock in this group passes the screen right now.")
        else:
            h = st.columns(VG_COLS)
            for col, t in zip(h, ("Stock", "Volume", "Price", "Trend", "Momentum", "Score")):
                col.markdown(f'<span class="sm-th">{t}</span>', unsafe_allow_html=True)
            for r in rows:
                c = st.columns(VG_COLS, vertical_alignment="center")
                c[0].button(r["symbol"], key=f"vg_{tier}_{r['symbol']}", type="tertiary", help=f"Research {r['symbol']}", on_click=open_stock, args=(r["symbol"],))
                c[0].markdown(f'<span class="sm-sub" style="margin:0">{ui._e(r["sector"])}</span>', unsafe_allow_html=True)
                streak = f' · {r["prior_up_days"]} of the 5 days before above average' if r.get("prior_up_days") else ""
                c[1].markdown(f'<span class="sm-px">{r["vol_x"]:.1f}x</span><br><span class="sm-sub" style="margin:0">Rs {r["turnover_cr"]:,.1f} Cr traded{streak}</span>',
                              unsafe_allow_html=True)
                col = ui.GOOD if (r["chg_pct"] or 0) > 0 else ui.MUTED
                c[2].markdown(f'<span class="sm-px">{ui._e(money(r["price"]))}</span><br><span class="sm-sub" style="margin:0;color:{col}">{r["chg_pct"]:+.1f}% on the day</span>',
                              unsafe_allow_html=True)
                t200 = "200-day n/a" if r.get("above200") is None else ("above 200-day" if r["above200"] else "below 200-day")
                hi = "" if r.get("from_high") is None else f'<br><span class="sm-sub" style="margin:0">{abs(r["from_high"]):.1f}% below the 52-week high</span>'
                c[3].markdown(f'<span class="sm-px">{"Above" if r["above50"] else "Below"} 50-day</span><br><span class="sm-sub" style="margin:0">{t200}</span>{hi}', unsafe_allow_html=True)
                fl = f'<br><span class="sm-sub" style="margin:0">{ui._e(r["flags"][0])}</span>' if r["flags"] else ""
                c[4].markdown((f'<span class="sm-px">RSI {r["rsi"]:.0f}</span>' if r.get("rsi") is not None else '<span class="sm-px">-</span>') + fl, unsafe_allow_html=True)
                c[5].markdown(f'<div style="display:flex;align-items:center;gap:8px">{ui.ring_svg(r["conviction"], 34, 4, 11)}<span class="sm-px">{r["score10"]:.1f}/10</span></div>',
                              unsafe_allow_html=True)
        sess = f" Session of {g['session']}." if g.get("session") else ""
        st.caption(f"Needs the last session's volume at least {base:g}x the average of the {days} sessions before it, a close at least {float(p.get('chg_min', volumegain.CHG_MIN)):g}% above "
                   f"the previous close, and the traded-value floor of the other lists. The score favours a bigger volume multiple, a close near the day's high, price above its "
                   f"50-day and 200-day averages, nearness to the 52-week high and RSI that is not overheated.{sess}")


GARP_COLS = [1.5, 2.1, 2.3, 2.6, 2.0, 0.9]


def checklist_section():
    """All 5 Yes: the entry plan's five pre-buy questions are all yes after the last close (checklistscan.py)."""
    try:
        g = service.checklist_picks()
    except service.AnalysisError as e:
        st.info(str(e))
        return
    st.markdown("#### All 5 Yes")
    st.caption("In a buy zone, a clear stop, reward:risk 2 or more, RSI below 70 (below 30 only in an uptrend or at weekly support), and no FOMO run-up.")
    a, b = st.columns(2)
    per = a.radio("Plan period", ["1", "3", "6"], index=1, horizontal=True, key="ck_per", format_func={"1": "Swing (1 month)", "3": "1–3 months", "6": "3–6 months"}.get)
    tier = b.radio("Size group", ["large", "mid", "small"], horizontal=True, key="ck_tier", format_func=str.title)
    grp = (g.get("periods") or {}).get(per) or {}
    rows = (grp.get("picks") or {}).get(tier) or []
    if rows:
        st.dataframe(pd.DataFrame([{"Stock": r["symbol"], "Sector": r.get("sector"), "Price": r["price"],
                                    "Buy zone": f"{r['zone']['lo']:,.2f}-{r['zone']['hi']:,.2f} ({r['zone']['case']})" if r.get("zone") else "",
                                    "Stop": f"{r['stop']:,.2f} (-{r['stop_pct']}%)", "Target": r.get("target"), "Reward:risk": r.get("rr"),
                                    "RSI": round(r["rsi"]) if r.get("rsi") is not None else None, "Dip-buy": "yes" if r.get("rsi_dip") else "",
                                    "5 days %": r.get("gain_5d")} for r in rows]), hide_index=True, use_container_width=True)
    else:
        st.caption("No stock in this group passes all five today.")
    near = (grp.get("near") or {}).get(tier) or []
    with st.expander(f"Near misses: 4 of 5 yes ({len(near)})"):
        for r in near:
            st.markdown(f"- **{r['symbol']}** {r['price']:,.2f} · missing: **{(r.get('failed') or [''])[0]}** {r.get('failed_detail') or ''}")
    st.caption(f"Built from the daily chart after the close ({g.get('scanned', 0)} companies). Check the price is still in the zone before acting. "
               "A set of rules, not advice.")


def garp_section():
    with st.container(border=True, key="garp_card"):
        st.markdown('<div class="sm-h2">Sweet Spot: Quality at a reasonable price (GARP)</div><div class="sm-sub">Companies that pass every quality gate (returns, balance sheet, '
                    'cash conversion, earnings record, dilution, promoter holding, growth) and still trade inside their sector valuation band. Filter by size group and sector.</div>',
                    unsafe_allow_html=True)
        try:
            g = service.garp_picks()
        except service.AnalysisError as e:
            st.caption(str(e))
            return
        picks, rejected = g["picks"], g["rejected"]
        f1, f2, f3 = st.columns([3, 2, 2], vertical_alignment="center")
        tcount = {t: sum(1 for r in picks if r["tier"] == t) for t in goldencross.TIERS}
        labels = {"all": f"All sizes ({len(picks)})", **{t: f"{goldencross.TIER_LABEL[t]} ({tcount[t]})" for t in goldencross.TIERS}}
        pick = f1.segmented_control("Size group", list(labels.values()), key="garp_tier", default=labels["all"], label_visibility="collapsed")
        tier = next((t for t, lab in labels.items() if lab == pick), "all")
        sectors = sorted(g["sectors"])
        sector = f2.selectbox("Sector", ["All sectors"] + sectors, key="garp_sector", label_visibility="collapsed",
                              format_func=lambda s: s if s == "All sectors" else f"{s} ({g['sectors'][s]})")
        n_conf = sum(1 for r in picks if r.get("confirm"))
        only = f3.toggle(f"Technical confirmation only ({n_conf})", key="garp_conf", help="Also on the golden crossover, momentum breakout or 200-day reclaim scan right now.")
        keep = lambda r: ((tier == "all" or r["tier"] == tier) and (sector == "All sectors" or r["sector"] == sector)
                          and (not only or r.get("confirm")))
        rows, rej = [r for r in picks if keep(r)], [r for r in rejected if keep(r)]
        fmt = lambda v, f="{:.1f}": "n/a" if v is None else f.format(v)
        st.caption(f"{len(rows)} qualifying" + (f", showing the top {garp.TOP_N}" if len(rows) > garp.TOP_N else "") + f" · {g['scanned']} of {g['universe']} companies checked.")
        if not rows:
            st.caption("No company in this selection passes every gate at a reasonable valuation right now.")
        else:
            h = st.columns(GARP_COLS)
            for col, t in zip(h, ("Stock", "Valuation", "Quality", "What could close the gap", "Main risk", "Score")):
                col.markdown(f'<span class="sm-th">{t}</span>', unsafe_allow_html=True)
            for r in rows[:garp.TOP_N]:
                c = st.columns(GARP_COLS, vertical_alignment="center")
                c[0].button(r["symbol"], key=f"garp_{r['symbol']}", type="tertiary", help=f"Research {r['symbol']}", on_click=open_stock, args=(r["symbol"],))
                conf = "".join(f'<span class="sm-tag">{ui._e(x)}</span>' for x in r.get("confirm") or [])
                c[0].markdown(f'<span class="sm-sub" style="margin:0">{ui._e(goldencross.TIER_LABEL[r["tier"]])} · {ui._e(r["sector"])}</span>'
                              + (f'<div class="sm-chips" style="margin-top:4px">{conf}</div>' if conf else ""), unsafe_allow_html=True)
                c[1].markdown(f'<span class="sm-px">P/E {fmt(r["pe"])}</span><br><span class="sm-sub" style="margin:0">PEG {fmt(r["peg"], "{:.2f}")} · P/B {fmt(r["pb"], "{:.2f}")}</span>', unsafe_allow_html=True)
                c[2].markdown(f'<span class="sm-px">ROE {fmt(r["roe"])}% · ROCE {fmt(r["roce"])}%</span><br><span class="sm-sub" style="margin:0">'
                              f'D/E {fmt(r["de"], "{:.2f}")} · cash {fmt(r["cfo"], "{:.2f}")}x profit</span>', unsafe_allow_html=True)
                c[3].markdown(f'<span class="sm-sub" style="margin:0;color:var(--sm-tx)">{ui._e(r["catalyst"])}</span>', unsafe_allow_html=True)
                c[4].markdown(f'<span class="sm-sub" style="margin:0;color:var(--sm-tx)">{ui._e(r["risk"])}</span>', unsafe_allow_html=True)
                col = ui.GOOD if r["score"] >= 8 else ui.WARN if r["score"] >= 6 else ui.MUTED
                c[5].markdown(f'<span style="color:{col};font-weight:700;font-size:1.15rem">{r["score"]}</span><span class="sm-sub" style="margin:0">/10</span>', unsafe_allow_html=True)
            shown = [r["symbol"] for r in rows[:garp.TOP_N]]
            who = st.selectbox("Research note", shown, key="garp_note", format_func=lambda s: f"{s}: {next(r['name'] for r in rows if r['symbol'] == s)}")
            r = next(x for x in rows if x["symbol"] == who)
            n1, n2, n3 = st.columns(3)
            for box, title, items in ((n1, "Why it is fundamentally sound", r["sound"]), (n2, "Why it looks cheap", r["cheap"]), (n3, "What could make it a value trap", r["breakers"][:6])):
                box.markdown(f'<div class="sm-card"><div class="sm-h2" style="font-size:1rem">{title}</div>'
                             + "".join(f'<div class="sm-sub" style="color:var(--sm-tx);margin:0 0 6px">• {ui._e(x)}</div>' for x in items) + "</div>", unsafe_allow_html=True)
            if r["cyclical"]:
                st.caption("Cyclical sector: P/E is lowest at peak earnings, so the score is capped when the operating margin is far above its 3-year average.")
        with st.expander(f"Rejected: cheap on valuation but failed a quality filter ({len(rej)})"):
            if not rej:
                st.caption("Nothing in this selection.")
            for r in rej[:20]:
                st.markdown(f'**{r["symbol"]}** · {goldencross.TIER_LABEL[r["tier"]]} · {ui._e(r["sector"])} — P/E {fmt(r["pe"])}. '
                            + "; ".join(ui._e(x) for x in r["reasons"][:3]) + ".")
        st.caption(f"Score 1 to 10 is 55% quality and 45% valuation, from the same checks as the Fundamental tab. Technical confirmation is separate and does not change the score: it marks stocks that are also on the golden crossover, momentum or 200-day reclaim scan. A company needs at least {int(garp.MIN_QUALITY * 100)}% of the quality "
                   f"weight and {int(garp.MIN_VALUATION * 100)}% of the valuation weight, and must pass every gate. Not covered: DCF or sum-of-the-parts value, the company's own historical P/E, "
                   "pledged shares and related-party transactions.")


def info_row(user, an):
    """Usage, how to read a call, and the Trade Planner pointer: shown under the search on the home page and under every result."""
    a, b = st.columns(2)
    with a:
        usage_card(user, an)
    with b:
        if vis("research.call"):
            how_to_read()
    if vis("tab.planner"):
        with st.container(border=True):
            x, y = st.columns([4, 1], vertical_alignment="center")
            x.markdown(f'<div class="sm-h2">Planning a trade rather than a long-term hold?</div><div class="sm-sub">The {brand.NAV_PLANNER} takes a time horizon '
                       'and a risk profile and gives you staged buy zones, two trim levels and a hard exit line.</div>', unsafe_allow_html=True)
            if y.button(f"Open {brand.NAV_PLANNER}", width="stretch", key="home_lab"):
                st.session_state["nav_next"] = brand.NAV_PLANNER
                st.rerun()


def home(user, an):
    st.markdown(f'<div class="sm-h1">{brand.HEADLINE}</div><div class="sm-lead">{brand.SUBLINE}</div>', unsafe_allow_html=True)
    form = analyze_form(hero=True)
    popular_chips()
    st.write("")
    info_row(user, an)
    return form


CONSENT = """**Before you start.** To run StockMatrix we keep your sign-in name and email, and a record of what you do here:
when you visit, which stocks you analyze, and whether you request an AI summary. We use it to keep the service running,
plan capacity and see which stocks people look at. We do **not** store the average buy price you type, and we never see your
password. You can erase your data any time from the account menu. *(Draft wording: have it reviewed against India's Digital Personal
Data Protection Act before launch.)*"""


def gate(an):
    """Sign-in + consent.  Returns the user dict, or stops the script."""
    user = auth.current_user(st)
    if user is None:
        try:
            mk = service.market_today()
        except service.AnalysisError:
            mk = None
        landing.render(st, mk)
        st.stop()
    an.upsert_user(user["uid"], user["provider"], user["email"], user["name"])
    if not user["guest"] and not an.has_consent(user["uid"]):
        _, mid, _ = st.columns([1, 1.6, 1])
        with mid:
            with st.container(border=True):
                st.markdown(ui.brand_header(brand.NAME, 34), unsafe_allow_html=True)
                st.markdown(CONSENT)
                st.caption(brand.DISCLAIMER)
                st.caption(f"Read the [Terms]({brand.URL}/terms) and [Privacy policy]({brand.URL}/privacy).")
                c1, c2 = st.columns(2)
                if c1.button("I agree, continue", type="primary", width="stretch"):
                    an.record_consent(user["uid"])
                    st.rerun()
                if c2.button("Sign out", width="stretch"):
                    st.logout()
        st.stop()
    role = roles.effective(user, an.get_role(user["uid"]))
    user = {**user, "role": role, "is_admin": role == roles.ADMIN, "configured_admin": bool(user["is_admin"])}
    if "sid" not in st.session_state:                       # one 'visit' per browser session
        st.session_state["sid"] = uuid.uuid4().hex[:12]
        an.log("visit", user["uid"], st.session_state["sid"], source=user["provider"])
    return user


def account_menu(user, an):
    initial = (user["name"] or "U")[:1].upper()
    with st.popover(initial, key="acct"):
        st.markdown(f"**{user['name']}**  · {roles.LABEL.get(user.get('role'), 'Standard User')}")
        if user["email"]:
            st.caption(user["email"])
        st.caption("Theme")
        st.markdown(ui.theme_switch(ui.active_theme(st.query_params.get_all("embed_options"))), unsafe_allow_html=True)
        if not user["guest"]:
            if st.button("Sign out", width="stretch"):
                st.logout()
            with st.expander("Delete my data"):
                st.caption("Removes your name and email and detaches your activity history. This cannot be undone.")
                if st.button("Erase my data and sign out", type="secondary"):
                    an.delete_user(user["uid"])
                    st.logout()


def top_bar(user, an):
    nav_items = [n for fid, n in (("tab.market", brand.NAV_MARKET), ("tab.research", brand.NAV_RESEARCH), ("tab.sectors", brand.NAV_SECTORS),
                                  ("tab.planner", brand.NAV_PLANNER), ("tab.watch", brand.NAV_WATCH)) if vis(fid)]
    nav_items += [brand.NAV_ADMIN] if user["is_admin"] else []
    if "nav_next" in st.session_state:                       # buttons ask for a page change here, before the nav widget exists
        st.session_state["nav"] = st.session_state.pop("nav_next")
    if st.session_state.get("nav") not in nav_items:
        st.session_state["nav"] = brand.NAV_MARKET if brand.NAV_MARKET in nav_items else (nav_items[0] if nav_items else brand.NAV_MARKET)
    with st.container(key="topbar"):
        c = st.columns([3, 3.2, 0.7], vertical_alignment="center")                 # row 1: brand, usage (signed-in users with limits), account
        c[0].markdown(ui.brand_header(brand.NAME, 28), unsafe_allow_html=True)
        if not user["is_admin"]:
            lim = service.limits()
            c[1].markdown(f'<div style="text-align:right"><span class="sm-usage">{an.count_today(user["uid"], "analysis")} of {lim["analyses"]} analyses today</span></div>',
                          unsafe_allow_html=True)
        with c[2]:
            account_menu(user, an)
        st.segmented_control("Section", nav_items, key="nav", label_visibility="collapsed", selection_mode="single")      # row 2: tabs on their own full-width row
    return st.session_state.get("nav") or brand.NAV_RESEARCH


def strategy_page(user, sid):
    st.markdown('<div class="sm-h2" style="font-size:1.4rem">Trade Planner</div>'
                '<div class="sm-sub" style="margin-bottom:10px">For traders and tactical investors: pick a time horizon and a risk profile.</div>', unsafe_allow_html=True)
    with st.form("strategy", border=False):
        c = st.columns([5, 1])
        opts = symbol_options()
        last = st.session_state.get("last_symbol", "")
        if opts:
            idx = next((i for i, o in enumerate(opts) if o.split(" — ")[0] == last.upper()), None)
            s_sym = (c[0].selectbox("Stock", opts, index=idx, accept_new_options=True, label_visibility="collapsed", key="s_pick",
                                    placeholder="Search by company name or symbol, e.g. CG Power, BEML, TCS") or "").split(" — ")[0].strip()
        else:
            s_sym = c[0].text_input("NSE symbol", value=last or "NTPC", label_visibility="collapsed", key="s_sym",
                                    placeholder="Search by NSE symbol, e.g. BEML, NTPC, TCS").strip()
        s_go = c[1].form_submit_button("Run strategy", type="primary", width="stretch")
        r1 = st.columns(2)
        hz_all = service.available_horizons()                      
        hz_label = r1[0].selectbox("Investment horizon", [h["label"] for h in hz_all.values()], index=list(hz_all).index("positional") if "positional" in hz_all else 0)
        s_risk = r1[1].selectbox("Risk profile", list(strategy_engine.RISK_PROFILES), index=1,
                                 help="Sets the score needed to buy, the quality gate, position size, stop distance and zone depth.")
        with st.expander("Options"):
            o = st.columns(3)
            s_sip = o[0].number_input("Monthly SIP in Rs (long-term only, optional)", min_value=0.0, value=0.0, step=500.0)
            s_ai_ok = bool(os.environ.get("ANTHROPIC_API_KEY"))
            s_ai = bool(vis("planner.ai") and o[1].checkbox("Add AI summary", value=False, disabled=not s_ai_ok, key="s_ai",
                                                            help="Plain-English summary written by Claude." if s_ai_ok else "Not configured on this server."))
            s_refresh = o[2].checkbox("Refresh data (skip the cache)", value=False, key="s_refresh",
                                      help="Fetch fresh candles instead of reusing a recent result.")
    st.caption(strategy_engine.RISK_PROFILES[s_risk]["about"])
    if vis("planner.entry"):
        with st.expander("Entry plan: what to do today and which triggers to wait for"):
            e = st.columns([2, 1, 1, 1])
            e_sym = e[0].text_input("Stock symbol", value="", key="ep_sym").strip().upper()
            e_months = e[1].selectbox("Horizon", [1, 3, 6], index=1, format_func=lambda m: f"{m} month{'s' if m > 1 else ''}", key="ep_months")
            e_hold = e[2].checkbox("I hold it", key="ep_hold")
            e_avg = e[3].number_input("Average cost (Rs)", min_value=0.0, value=0.0, step=10.0, key="ep_avg", disabled=not e_hold)
            e_book = st.radio("Take profit", ["half", "30-30-40"], horizontal=True, key="ep_book",
                              format_func={"half": "Half and half", "30-30-40": "30 / 30 / 40"}.get)
            if e_sym:
                entry_plan_panel(e_sym, e_months, e_avg if e_hold and e_avg > 0 else None, booking=e_book)
                if vis("planner.charts"):
                    st.markdown("---")
                    st.markdown("#### Charts")
                    try:
                        outlook_panel(service.candle_outlook(e_sym, "NSE"), st.session_state.get("_advisory", True))
                    except service.AnalysisError as e:
                        st.caption(f"Charts are not available: {e}")
    if vis("planner.orderflow"):
        with st.expander("Order flow: volume profile, footprint and delta"):
            o_ = st.columns([2, 1, 1])
            o_sym = o_[0].text_input("Stock symbol", value="", key="of_sym").strip().upper()
            o_rng = o_[1].selectbox("Profile range", ["today", "5d", "20d"], format_func={"today": "Today", "5d": "5 days", "20d": "20 days"}.get, key="of_rng")
            o_bar = o_[2].selectbox("Footprint bar", [5, 15, 1], format_func=lambda m: f"{m} min", key="of_bar")
            if o_sym:
                orderflow_panel(o_sym, o_rng, o_bar)
    if vis("planner.plan"):
        size_panel()
    horizon = next(k for k, h in hz_all.items() if h["label"] == hz_label)
    if s_go:
        st.session_state["last_symbol"] = s_sym
        try:
            with st.spinner(f"Running {hz_label} strategies for {s_sym.upper()}…"):
                st.session_state["lab_result"] = service.analyze_horizon(s_sym, horizon, s_risk, with_ai=s_ai, user=user, session=sid, sip_amount=s_sip or None, refresh=s_refresh)
                st.session_state["lab_error"] = None
        except service.AnalysisError as e:
            st.session_state["lab_result"], st.session_state["lab_error"] = None, str(e)
    if st.session_state.get("lab_error"):
        st.error(st.session_state["lab_error"])
    elif st.session_state.get("lab_result"):
        _adv = st.session_state.get("_advisory", True)
        strategy_view.render(st.session_state["lab_result"] if _adv else wording.neutral(st.session_state["lab_result"]), vis, not _adv)
    else:
        st.write("Pick a horizon and risk profile, then press **Run strategy**.")
        st.caption("Horizons from swing trades to multi-year investing (minute-based ones appear when minute data is available), each with its own rules, staged buy zones, two trim levels and a hard exit line.")


def _sync_search_box(sym):
    """Make the search box show the stock being opened (company name and symbol), not whatever was searched before."""
    sym = (sym or "").strip().upper()
    st.session_state["last_symbol"] = sym
    opt = next((o for o in symbol_options() or [] if o.split(" — ")[0] == sym), None)
    if opt:
        st.session_state["sym_pick"] = opt
    else:
        st.session_state.pop("sym_pick", None)


def analyze_page(user, an, sid):
    quick = st.session_state.pop("quick", None)
    if quick:
        _sync_search_box(quick)                  # before the search box is drawn, so it never shows the previous search
    has_result = bool(st.session_state.get("result") or st.session_state.get("error"))
    form = analyze_form(hero=False) if (has_result or quick) else home(user, an)
    go, typed, exch, basis, avg, want_ai, refresh = form
    if quick:
        typed, exch, basis, avg, want_ai, refresh, go = quick, "NSE", "Consolidated", 0.0, False, False, True
    if go and typed:
        st.session_state["last_symbol"] = typed
        try:
            with st.spinner(f"Analyzing {typed.upper()}…"):
                st.session_state["result"] = service.analyze(typed, exch, avg or None, with_ai=want_ai, user=user, session=sid, refresh=refresh, basis=basis.lower())
                st.session_state["error"] = None
                st.session_state["last_symbol"] = st.session_state["result"]["symbol"]
        except service.AnalysisError as e:
            st.session_state["result"], st.session_state["error"] = None, str(e)
        if not has_result:                       # leave the home layout: re-run so the compact search bar and result show
            st.rerun()
    if st.session_state.get("error"):
        st.error(st.session_state["error"])
    elif st.session_state.get("result"):
        res = st.session_state["result"]
        render(res, None, (an, user))
        info_row(user, an)


def admin_page(an, info):
    admin_view.render(an)
    with st.expander("System status"):
        st.write(f"Live market data: {'on' if info['upstox'] else 'off'}")
        st.json({"cache": service.cache().stats(), "provider": provider.stats})


def main():
    info = boot()
    st.markdown(ui.CSS, unsafe_allow_html=True)
    an = service.analytics()
    user = gate(an)
    sid = st.session_state["sid"]
    st.session_state["_user"] = user                    # for panels that start a counted action of their own (AI research)
    st.session_state["_me"] = user["uid"]
    preview = st.session_state.get("preview_role") if user["is_admin"] else None
    st.session_state["_advisory"] = wording.advisory(preview or user["role"])          # Standard users get the neutral wording
    st.session_state["_hidden"] = features.hidden(service.cache(), preview or user["role"])     # one read per run; Admin > Visibility writes it
    if preview in roles.VIEW_ROLES:
        pc = st.columns([5, 1.2], vertical_alignment="center")
        pc[0].info(f"Previewing as a {roles.LABEL[preview]}: components switched off for this role are not shown. Admin stays available.")
        pc[1].button("Exit preview", key="exit_preview", on_click=lambda: st.session_state.update(preview_role=None, preview_pick="Off"), width="stretch")
    view = top_bar(user, an)
    if view == brand.NAV_ADMIN and user["is_admin"]:
        admin_page(an, info)
    elif view == brand.NAV_PLANNER:
        strategy_page(user, sid)
    elif view == brand.NAV_MARKET:
        market_page()
    elif view == brand.NAV_SECTORS:
        sectors_page(user)
    elif view == brand.NAV_WATCH:
        watchlist_page(user, an)
    else:
        analyze_page(user, an, sid)
    st.markdown(f'<div class="sm-disc"><b>Disclaimer:</b> {ui._e(brand.DISCLAIMER)}</div>', unsafe_allow_html=True)       # every page, every role


main()
