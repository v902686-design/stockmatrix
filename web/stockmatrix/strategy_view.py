"""Streamlit rendering of one strategy_engine result: verdict, price-level chart and tables, signals, SIP plan, AI summary."""
import altair as alt
import pandas as pd
import streamlit as st

from stockmatrix import level_plan, ui, wording

ICON = {"PASS": "✅", "PART": "🟡", "FAIL": "❌", "N/A": "➖"}
KIND_COLORS = {"Buy zone": "#2e7d32", "Trim": "#ef6c00", "Full exit": "#c62828"}
VERDICT_HELP = wording.HELP_ADVISORY


def money(x):
    return "n/a" if x is None else f"Rs {x:,.2f}"


def level_rows(res):
    z = res["zones"]
    rows = [(t["label"], "Trim", t["price"], t["pct_vs_price"], None, t["basis"]) for t in reversed(z["trims"])]
    rows.append(("Price now", "Price", z["price"], 0.0, None, ""))
    rows += [(e["label"], "Buy zone", e["price"], e["pct_vs_price"], e["allocation_pct"], e["basis"]) for e in z["entries"]]
    x = z["exit"]
    rows.append((x["label"], "Full exit", x["price"], x["pct_vs_price"], None, x["basis"]))
    return rows


def levels_chart(res):
    df = pd.DataFrame(res["chart"], columns=["time", "close"])
    df["time"] = pd.to_datetime(df["time"])
    lv = pd.DataFrame([{"label": f"{r[0]} {r[2]:,.2f}", "kind": r[1], "price": r[2]} for r in level_rows(res) if r[1] != "Price"])
    line = alt.Chart(df).mark_line(color="#4c78a8").encode(x=alt.X("time:T", title=None), y=alt.Y("close:Q", scale=alt.Scale(zero=False), title="Price (Rs)"))
    color = alt.Color("kind:N", scale=alt.Scale(domain=list(KIND_COLORS), range=list(KIND_COLORS.values())), legend=alt.Legend(title=None))
    rules = alt.Chart(lv).mark_rule(strokeDash=[5, 3]).encode(y="price:Q", color=color, tooltip=["label", "price"])
    text = alt.Chart(lv).mark_text(align="left", dx=4, dy=-4, fontSize=11).encode(y="price:Q", x=alt.value(2), text="label:N", color=color)
    return (line + rules + text).properties(height=380)


def stale_note(res, today=None):
    """Warn when the newest candle is older than the last weekday (a market holiday can also cause this)."""
    from datetime import date, timedelta
    if res["horizon"] in ("scalping", "intraday"):
        return None
    last = date.fromisoformat(res["as_of"][:10])
    d = (today or date.today()) - timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return (f"The newest daily candle is dated {last:%d %b %Y}, but the market has traded since ({d:%d %b %Y}). "
            "The data may be out of date, unless that was a market holiday.") if last < d else None


def header_html(res, show_call=True, neutral=False):
    z = res["zones"]
    score = "n/a" if res["score_pct"] is None else f"{res['score_pct']:.0f}%"
    facts = [("Set-up score", score, f"{res['coverage_pct']:.0f}% of checks had data"),
             ("Suggested max position", f"{res['suggested_max_position_pct']:.1f}% of capital" if res["suggested_max_position_pct"] else "none",
              "from risk profile x horizon" if res["suggested_max_position_pct"] else "no position suggested"),
             ("Loss if exit line hit", f"{z['max_loss_pct_of_position']:.1f}% of the position" if z["max_loss_pct_of_position"] else "n/a", "at the full exit level"),
             ("Reward : risk", f"{z['reward_risk'][0]} / {z['reward_risk'][1]}", "first / second trim")]
    return ('<div class="sm-card"><div class="sm-hero"><div><div class="sm-name">' + ui._e(res["symbol"]) + '</div>'
            f'<div class="sm-sub">{ui._e(res["horizon_label"])} · {ui._e(res["risk_profile"])} profile</div></div>'
            + ui.hero_price(res["price"], None) + (f'<div>{ui.hero_call(res["verdict"])}</div>' if show_call else "") + '</div>'
            + (f'<div class="sm-sub" style="margin-top:10px;font-size:.92rem;color:var(--sm-tx)">{ui._e((wording.HELP_NEUTRAL if neutral else VERDICT_HELP).get(res["verdict"], ""))} {ui._e(res["reason"])}</div>'
               if show_call else "")
            + ui.facts_html(facts) + '</div>')


def render(res, vis=lambda fid: True, neutral=False):
    z, meta = res["zones"], res.get("meta", {})
    gen = f"updated {res['computed_at'][11:16]} IST" if res.get("computed_at") else ""
    st.markdown(header_html(res, vis("planner.call"), neutral), unsafe_allow_html=True)
    st.caption(f"{res['timeframe']}  ·  latest candle {res['as_of'][:16]}" + (f"  ·  {gen}" if gen else ""))
    stale = stale_note(res)
    if stale:
        st.warning(stale)
    for w in res["warnings"]:
        st.warning(w)

    names = ((["Levels & chart"] if vis("planner.levels") or vis("planner.plan") else []) + (["Signals"] if vis("planner.signals") else [])
             + (["Fundamentals"] if vis("planner.fundamentals") else []) + (["SIP plan"] if res.get("sip") and vis("planner.sip") else [])
             + (["AI summary"] if vis("planner.ai") else []))
    if not names:
        return
    if st.session_state.get("plan_tab") not in names:
        st.session_state["plan_tab"] = names[0]
    sel = st.segmented_control("Planner section", names, key="plan_tab", label_visibility="collapsed", selection_mode="single") or names[0]

    if sel == "Levels & chart":
        if vis("planner.levels"):
            st.altair_chart(levels_chart(res), width="stretch")
            rows = [{"Level": r[0], "Price": money(r[2]), "vs now": f"{r[3]:+.1f}%", "Capital in this zone": "" if r[4] is None else f"{r[4]}%", "Based on": r[5]} for r in level_rows(res)]
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
            st.caption(f"Distances use the {z['atr_timeframe']} ATR ({money(z['atr'])}). Average entry if all three zones fill: {money(z['avg_entry'])}. "
                       "Staged accumulation: put the stated share of your planned position into each zone as price reaches it, and treat the exit line as final.")
            for n in z["notes"]:
                st.caption(f"ℹ {n}")
        if vis("planner.plan"):
            st.markdown(ui.plan_card(level_plan.planner_plan(res)), unsafe_allow_html=True)

    if sel == "Signals":
        st.markdown(ui.signal_cards(res["strategies"]) + ui.status_legend(), unsafe_allow_html=True)

    if sel == "Fundamentals":
        f = res["fundamentals"]
        if all(v is None for v in f.values()):
            if res.get("horizon") in ("scalping", "intraday"):
                st.caption(f"{res.get('horizon_label', 'This horizon')} is judged on price and volume only, so fundamentals are not used here. "
                           "Open Stock Research for the fundamental analysis of this company.")
            else:
                st.caption("Fundamental data could not be fetched for this stock right now, so the quality gate was not applied.")
        else:
            st.markdown(ui.fundamentals_tiles(f), unsafe_allow_html=True)
        if res.get("sector"):
            st.caption(f"Sector: {res['sector']}")

    if sel == "SIP plan" and res.get("sip"):
        if sel == "SIP plan":
            sip = res["sip"]
            m = st.columns(3)
            m[0].metric("Current zone", sip["current"], f"{sip['multiplier']}x your normal SIP", delta_color="off")
            m[1].metric("From 52-week high", f"{sip['drawdown_from_high_pct']:+.1f}%")
            m[2].metric("vs 200-day average", "n/a" if sip["vs_200dma_pct"] is None else f"{sip['vs_200dma_pct']:+.1f}%")
            if sip["this_month_amount"] is not None:
                st.success(f"This month's SIP at your base amount: {money(sip['this_month_amount'])}")
            st.dataframe(pd.DataFrame([{"Now": "◀" if z_["current"] else "", "Zone": z_["zone"], "Multiplier": f"{z_['multiplier']}x", "When": z_["rule"],
                                        "Amount": money(z_["amount"]) if z_["amount"] is not None else ""} for z_ in sip["table"]]),
                         hide_index=True, width="stretch")
            st.caption("Buy more when the stock is cheap versus its own trend, less when stretched. Add your monthly SIP amount in the sidebar to see rupee figures.")

    if sel == "AI summary":
        ai = res.get("ai")
        if ai and ai.get("text"):
            st.markdown(ai["text"])
            st.caption("Written by Claude from the numbers above, in the tone for your risk profile. It explains the result; it does not change it."
                       + ("  Shared summary, generated earlier today." if ai.get("cached") else ""))
        elif ai and ai.get("error"):
            st.warning(f"AI summary not available: {ai['error']}")
        else:
            st.caption("Tick **Add AI summary** in the sidebar and run again.")
    st.divider()
    st.caption("Scores are rule-based heuristics, not forecasts; levels are mechanical and do not know about news, results or gaps.")
