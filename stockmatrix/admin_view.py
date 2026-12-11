"""Admin dashboard: usage, popular stocks, users, traffic patterns, capacity and trend.  Admin only (checked by the caller)."""
import os
import time

import altair as alt
import streamlit as st

from . import auth, features, inbox, jobs, roles, service, ui
from .analytics import period

RANGES = {"Last 24 hours": 1, "Last 7 days": 7, "Last 30 days": 30, "Last 90 days": 90, "Last 12 months": 365}
GRAN = {"Last 24 hours": "hour", "Last 7 days": "day", "Last 30 days": "day", "Last 90 days": "week", "Last 12 months": "month"}


def _env_int(name, default):
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def settings():
    """Capacity assumptions; set them to match your hosting plan and Upstox limits."""
    return {"upstox_limit_30min": _env_int("UPSTOX_LIMIT_30MIN", 1000),
            "ai_daily_budget": _env_int("AI_DAILY_BUDGET", 500),
            "ai_cost_inr": float(os.environ.get("AI_COST_PER_CALL_INR", 0.63)),
            "capacity_per_day": _env_int("CAPACITY_ANALYSES_PER_DAY", 5000)}


def _bar(df, x, y, title=None, color=None):
    if df.empty:
        st.caption("No data in this period yet.")
        return
    enc = dict(x=alt.X(x, sort=None, title=None), y=alt.Y(y, title=title), tooltip=list(df.columns))
    st.altair_chart(alt.Chart(df).mark_bar(color=color or "#4c78a8").encode(**enc), width="stretch")


def _gauge(col, label, pct, detail):
    if pct is None:
        col.metric(label, "not set", detail, delta_color="off")
        return
    col.metric(label, f"{pct:.0f}%", detail, delta_color="off")
    col.progress(min(1.0, pct / 100))
    if pct >= 80:
        col.warning("Above 80%: plan more capacity or tighten quotas")


def _ist(ts):
    from datetime import datetime
    return "never" if not ts else datetime.fromtimestamp(ts, jobs.IST).strftime("%a %d %b, %H:%M IST")


def _dur(sec):
    sec = int(sec)
    return f"{sec // 3600}h {sec % 3600 // 60}m" if sec >= 3600 else f"{sec // 60}m {sec % 60}s" if sec >= 60 else f"{sec}s"


def _toggle(cache, job_id):
    jobs.set_enabled(cache, job_id, st.session_state[f"job_on_{job_id}"])


def _stop_clicked(cache, job_id):
    jobs.stop(cache, job_id)


def _run_clicked(cache, job_id):
    jobs.run_now(cache, job_id)


PREVIEW_OPTS = {"Off": None, "Premium User": "premium", "Standard User": "standard"}


def _set_preview():
    """The selector lives only on this tab, and Streamlit drops a widget's state when it is not drawn, so the real value is a plain session key."""
    st.session_state["preview_role"] = PREVIEW_OPTS.get(st.session_state.get("preview_pick"))


def _vis_toggle(cache, fid, role):
    features.set_visible(cache, fid, role, st.session_state[f"feat_{role}_{fid}"])


def _vis_all(cache):
    features.show_all(cache)
    for f in features.REGISTRY:
        for r in features.ROLES:
            st.session_state[f"feat_{r}_{f.id}"] = True


def _vis_defaults(cache):
    features.restore_defaults(cache)
    for f in features.REGISTRY:
        for r in features.ROLES:
            st.session_state[f"feat_{r}_{f.id}"] = features.visible(f.id, features.hidden(cache, r))


def visibility_panel(cache):
    """One row per tab or component with a switch for each role: on = that role sees it.  Admins always see everything."""
    hid = {r: features.hidden(cache, r) for r in features.ROLES}
    st.markdown("**Visibility by role**")
    st.caption("Switch a tab or component off to hide it from Premium or Standard users. Admins always see everything. "
               "Changes apply on the user's next page load. This controls what is shown on screen; it is not a security boundary.")
    a, b, c = st.columns([3, 2, 1.4], vertical_alignment="center")
    cur = st.session_state.get("preview_role")
    a.segmented_control("Preview as", list(PREVIEW_OPTS), default=next((k for k, v in PREVIEW_OPTS.items() if v == cur), "Off"), key="preview_pick", on_change=_set_preview,
                        help="Shows you the app the way that role sees it. Admin stays available, and a banner lets you exit.")
    b.markdown('<span class="sm-sub" style="margin:0">' + " · ".join(f"{roles.LABEL[r]}: {len(hid[r])} hidden" for r in features.ROLES) + "</span>", unsafe_allow_html=True)
    c.button("Show everything", key="feat_reset", on_click=_vis_all, args=(cache,), disabled=not any(hid.values()), width="stretch")
    c.button("Restore defaults", key="feat_defaults", on_click=_vis_defaults, args=(cache,), width="stretch",
             help="Premium sees everything. Standard (public) users do not see verdicts, price levels, the Trade Planner, curated lists, AI summaries or live prices.")
    for g in features.GROUPS:
        with st.container(border=True, key=f"feat_group_{g.split()[0].lower()}"):
            h1, h2, h3 = st.columns([5, 1.1, 1.1], vertical_alignment="center")
            h1.markdown(f'<div class="sm-h2" style="margin:0">{ui._e(g)}</div>', unsafe_allow_html=True)
            h2.markdown('<span class="sm-th">Premium</span>', unsafe_allow_html=True)
            h3.markdown('<span class="sm-th">Standard</span>', unsafe_allow_html=True)
            if g == "Tabs":
                st.caption("The Admin tab is always available to admins.")
            for f in (x for x in features.REGISTRY if x.group == g):
                r1, r2, r3 = st.columns([5, 1.1, 1.1], vertical_alignment="center")
                r1.markdown(f'<div style="font-weight:600">{ui._e(f.title)}'
                            + (f'</div><div class="sm-sub" style="margin:0">{ui._e(f.about)}</div>' if f.about else "</div>"), unsafe_allow_html=True)
                for col, role in ((r2, "premium"), (r3, "standard")):
                    col.toggle(f"{f.title} for {roles.LABEL[role]}", value=f.id not in hid[role], key=f"feat_{role}_{f.id}", label_visibility="collapsed",
                               on_change=_vis_toggle, args=(cache, f.id, role))


# ---------------------------------------------------------------------------- user management
USER_PAGE = 20
ROLE_FILTERS = {"All": None, "Admin": roles.ADMIN, "Premium": roles.PREMIUM, "Standard": roles.STANDARD}


def _grant(an, uid, me):
    """Selectbox callback: apply the chosen role, with the safety rules."""
    label = st.session_state[f"role_{uid}"]
    role = next(r for r in roles.ROLES if roles.LABEL[r] == label)
    st.session_state["role_msg"] = None
    if uid == me and role != roles.ADMIN:
        st.session_state["role_msg"] = "You cannot remove your own Admin role. Ask another admin."
        return
    an.set_role(uid, None if role == roles.STANDARD else role, by=me)
    st.session_state["role_msg"] = f"Role updated to {label}."


def _more_users():
    st.session_state["um_rows"] = st.session_state.get("um_rows", USER_PAGE) + USER_PAGE


def users_panel(an, me):
    counts = an.role_counts()
    total = sum(counts.values())
    st.markdown("**User management**")
    st.caption("Grant a role to anyone who has signed in. Admin sees everything and the Admin dashboard. Premium and Standard users see what is switched on for "
               "them under Visibility. New sign-ins are Standard users. Admins listed in the server settings (ADMIN_EMAILS) are locked.")
    m = st.columns(4)
    for col, (lab, val) in zip(m, (("Users", total), ("Admins", counts.get("admin", 0)), ("Premium users", counts.get("premium", 0)), ("Standard users", counts.get("standard", 0)))):
        col.markdown(ui.metric_tile(lab, str(val)) if hasattr(ui, "metric_tile") else f"**{lab}**: {val}", unsafe_allow_html=True)
    st.markdown('<div style="height:10px"></div>', unsafe_allow_html=True)
    f1, f2 = st.columns([3, 3], vertical_alignment="center")
    q = f1.text_input("Search", placeholder="Search by name or email", key="um_search", label_visibility="collapsed")
    flt = f2.segmented_control("Role filter", list(ROLE_FILTERS), default="All", key="um_filter", label_visibility="collapsed") or "All"
    limit = st.session_state.get("um_rows", USER_PAGE)
    df, n = an.list_users(q, ROLE_FILTERS[flt], limit=limit)
    msg = st.session_state.get("role_msg")
    if msg:
        (st.warning if msg.startswith("You cannot") else st.success)(msg)
    if df.empty:
        st.caption("No users match.")
    else:
        h = st.columns([3, 2.4, 1.2, 1.6, 0.9])
        for col, t in zip(h, ("User", "Role", "Provider", "Last seen", "Visits")):
            col.markdown(f'<span class="sm-th">{t}</span>', unsafe_allow_html=True)
        admins = auth.admin_emails()
        for r in df.itertuples():
            c = st.columns([3, 2.4, 1.2, 1.6, 0.9], vertical_alignment="center")
            c[0].markdown(f'<div style="font-weight:600">{ui._e(r.name or "User")}</div><div class="sm-sub" style="margin:0">{ui._e(r.email or r.uid)}</div>', unsafe_allow_html=True)
            fixed = roles.locked(r.email, admins)
            if fixed:
                c[1].markdown(f'<span class="sm-px">{roles.LABEL[roles.ADMIN]}</span><br><span class="sm-sub" style="margin:0">set in server settings</span>', unsafe_allow_html=True)
            else:
                c[1].selectbox("Role", [roles.LABEL[x] for x in roles.ROLES], index=roles.ROLES.index(roles.ADMIN if r.uid == me else (r.role if r.role in roles.ROLES else roles.STANDARD)),
                               key=f"role_{r.uid}", label_visibility="collapsed", on_change=_grant, args=(an, r.uid, me))
            c[2].markdown(f'<span class="sm-sub" style="margin:0">{ui._e(r.provider or "")}</span>', unsafe_allow_html=True)
            c[3].markdown(f'<span class="sm-sub" style="margin:0">{ui._e(_ist(r.last_seen))}</span>', unsafe_allow_html=True)
            c[4].markdown(f'<span class="sm-sub" style="margin:0">{int(r.visits or 0)}</span>', unsafe_allow_html=True)
        st.caption(f"Showing {len(df)} of {n}")
        if n > len(df):
            st.button("Show more", key="um_more", on_click=_more_users)
    ch = an.role_changes(8)
    if not ch.empty:
        with st.expander("Recent role changes"):
            for r in ch.itertuples():
                st.caption(f"{_ist(r.ts)} · {r.target_name}: {roles.LABEL.get(r.old_role, r.old_role)} to {roles.LABEL.get(r.new_role, r.new_role)}")


def jobs_panel(cache):
    """Every scheduled job with its on/off switch (default on), live state, last result and log."""
    sts = jobs.status(cache)
    st.markdown("**Scheduled jobs**")
    st.caption("Jobs run inside the app on their schedule while the app is running. Switch one off to pause it; it stays off until you turn it on again.")
    if jobs.scheduler_alive(cache):
        st.caption("Scheduler: active in this app.")
    else:
        st.warning("The scheduler is not running (set SCHEDULER=1, or check the app started normally). Jobs will not start on their own until it is.")
    for s in sts:
        with st.container(border=True, key=f"job_{s['id']}"):
            a, b, c, d = st.columns([5, 1.2, 1.3, 1.1], vertical_alignment="center")
            if s["running"]:
                quiet = time.time() - (s.get("beat") or s["running"])
                chip, col = f"Running for {_dur(time.time() - s['running'])}" + (f" · last activity {_dur(quiet)} ago" if quiet > 90 else ""), ui.WARN
            elif not s["enabled"]:
                chip, col = "Off", ui.MUTED
            elif s["last"] and not s["last"]["ok"]:
                chip, col = "Last run failed", ui.BAD
            else:
                chip, col = "On, waiting for next run", ui.GOOD
            a.markdown(f'<div class="sm-h2" style="margin:0">{ui._e(s["title"])} <span style="color:{col};font-size:.8rem;font-weight:650;margin-left:8px">{chip}</span></div>'
                       f'<div class="sm-sub" style="margin:2px 0 0">{ui._e(s["about"])}</div>', unsafe_allow_html=True)
            b.toggle("On", value=s["enabled"], key=f"job_on_{s['id']}", on_change=_toggle, args=(cache, s["id"]))
            c.button("Run now", key=f"job_run_{s['id']}", disabled=bool(s["running"]), on_click=_run_clicked, args=(cache, s["id"]), width="stretch")
            d.button("Stop", key=f"job_stop_{s['id']}", disabled=not s["running"], on_click=_stop_clicked, args=(cache, s["id"]), width="stretch",
                     help="Stops this run and clears its Running state. Use it if a job looks stuck.")
            l = s["last"]
            last = "never run" if not l else (f"{_ist(l['finished'])}, took {_dur(l['finished'] - l['started'])}, "
                                              f"{'finished' if l['ok'] else 'failed'} ({l['source']})")
            nxt = _ist(s["next"]) if s["enabled"] and s["next"] else "paused" if not s["enabled"] else "n/a"
            st.markdown(f'<div class="sm-sub" style="margin:6px 0 0">Schedule: {ui._e(s["schedule"])} · Last run: {ui._e(last)} · Next run: {ui._e(nxt)}</div>', unsafe_allow_html=True)
            if l and l["message"]:
                (st.caption if l["ok"] else st.error)(l["message"])
            lines = jobs.log_lines(cache, s["id"])
            if lines:
                with st.expander("Latest log"):
                    st.code("\n".join(lines[-40:]), language=None)
    return any(s["running"] for s in sts)


def sources_panel(cache):
    """Health of each outside data source and where alerts go. Same data as the web app's Data sources tab."""
    from . import notify, sourcehealth
    a = notify.describe()
    st.caption("A daily check at 06:30 IST loads known-good companies from each source. A failure raises an Inbox ticket, copied to "
               + (", ".join(a["channels"]) if a["channels"] else "no outside channel yet (set ALERT_EMAIL_TO + ALERT_SMTP_*, ALERT_TELEGRAM_*, or ALERT_WEBHOOK_URL)") + ".")
    kinds = {"layout": "layout changed", "blocked": "refused", "network": "unreachable", "empty": "empty replies"}
    for s in sourcehealth.status():
        state = f"🔴 Failing: {kinds.get(s['last_kind'], s['last_kind'])}" if s["status"] == "failing" else ("🟢 Working" if s["last_ok"] else "⚪ Not used yet")
        st.markdown(f"**{s['label']}** · {state}")
        st.caption(f"Used for {s['affects']}.  Last worked: {_ist(s['last_ok']) if s['last_ok'] else '-'}  ·  Daily check: "
                   f"{(_ist(s['checked']) + ' ' + s['check_note']) if s['checked'] else 'not run yet'}"
                   + (f"  ·  Last error: {s['last_detail']}" if s["status"] == "failing" else ""))
    x, y, _ = st.columns([1, 1, 3])
    if x.button("Check sources now"):
        jobs.run_now(cache, "source_check", "manual"); st.info("Check started; see Scheduled jobs for the log.")
    if y.button("Send test alert"):
        res = notify.send("Test alert", "If you can read this, StockMatrix data-source alerts reach you.", sync=True)
        st.info(", ".join(f"{k}: {v}" for k, v in res.items()) or "No alert channel is set up.")


def inbox_panel(cache):
    """Error tickets from the server, scheduled jobs and browsers. Same data as the web app's Inbox tab."""
    box = inbox.of(cache)
    c = box.counts()
    st.markdown(ui.tiles([("Open", str(c["open"]), None), ("New since you last looked", str(c["unread"]), None), ("Resolved", str(c["resolved"]), None)]), unsafe_allow_html=True)
    a, b = st.columns(2)
    status = a.radio("Status", ["open", "resolved", "all"], horizontal=True, key="inbox_status")
    src = b.selectbox("Source", ["all", "server", "job", "browser", "data"], key="inbox_src")
    rows, total = box.list(status, None if src == "all" else src, limit=50)
    if not rows:
        st.success("Inbox zero. No open problems." if status == "open" else "No tickets match.")
    for t in rows:
        with st.container(border=True):
            st.markdown(f"{'🔴 ' if t['unread'] else ''}**{t['title']}**")
            st.caption(f"{t['summary']}  ·  {t['source']}  ·  first {_ist(t['first_seen'])}  ·  last {_ist(t['last_seen'])}")
            with st.expander("Details"):
                st.code(box.get(t["id"])["detail"] or "No technical detail was recorded.", language=None)
            x, y, _ = st.columns([1, 1, 4])
            if t["status"] == "open":
                if x.button("Resolve", key=f"tk_res_{t['id']}"):
                    box.set_status(t["id"], "resolved"); st.rerun()
            elif x.button("Reopen", key=f"tk_open_{t['id']}"):
                box.set_status(t["id"], "open"); st.rerun()
            if y.button("Delete", key=f"tk_del_{t['id']}"):
                box.delete(t["id"]); st.rerun()
    if total > len(rows):
        st.caption(f"Showing {len(rows)} of {total}. Use the web app's Inbox for the full list.")
    if c["resolved"] and st.button("Clear resolved tickets"):
        box.clear_resolved(); st.rerun()


def render(an):
    cfg = settings()
    st.header("Admin dashboard")
    c1, c2 = st.columns([2, 1])
    label = c1.selectbox("Period", list(RANGES), index=1)
    gran = c2.selectbox("Group by", ["hour", "day", "week", "month"], index=["hour", "day", "week", "month"].index(GRAN[label]))
    start, end = period(RANGES[label])
    k = an.kpis(start, end)

    tabs = st.tabs(["Overview", "Stocks", "Users", "Traffic pattern", "Capacity & trend", "Export & privacy", "Scheduled jobs", "Visibility", "User management", "Inbox"])

    with tabs[0]:
        st.markdown(ui.tiles([
            ("Analyses", f"{k['analyses']:,}", None),
            ("Active users (period)", f"{k['active_users']:,}", None),
            ("Daily / weekly / monthly active", f"{k['dau']} / {k['wau']} / {k['mau']}", None),
            ("New sign-ups", f"{k['new_users']:,}", f"{k['total_users']:,} total"),
            ("Analyses per active user", k["analyses_per_active_user"], None)]), unsafe_allow_html=True)
        st.markdown(ui.tiles([
            ("Served from cache", f"{k['cache_hit_pct']}%", None),
            ("Error rate", f"{k['error_pct']}%", None),
            ("Response time p50 / p95", f"{k['latency_p50_ms'] or 0} / {k['latency_p95_ms'] or 0} ms", None),
            ("AI summaries (new / total)", f"{k['ai_generated']} / {k['ai_summaries']}", None),
            ("Data calls", f"{k['upstox_calls']:,}", None)]), unsafe_allow_html=True)
        st.markdown(f"**Analyses per {gran}**")
        _bar(an.volume(start, end, gran), "period", "requests")
        st.markdown(f"**Distinct users per {gran}**")
        _bar(an.volume(start, end, gran), "period", "users", color="#59a14f")
        st.markdown(f"**Visits (sessions) per {gran}**")
        _bar(an.volume(start, end, gran, "visit"), "period", "requests", color="#f28e2b")

    with tabs[1]:
        ts = an.top_stocks(start, end, 25)
        st.markdown("**Most analysed stocks**")
        if ts.empty:
            st.caption("No analyses in this period yet.")
        else:
            _bar(ts.head(15), "symbol", "analyses")
            st.dataframe(ts, hide_index=True, width="stretch")
        a, b = st.columns(2)
        with a:
            st.markdown("**Trending up** (vs the previous equal period)")
            days = max(1, min(RANGES[label], 30))
            st.dataframe(an.trending_stocks(days), hide_index=True, width="stretch")
        with b:
            st.markdown("**What verdicts users are seeing**")
            _bar(an.verdict_mix(start, end), "action", "requests", color="#e15759")
        st.markdown("**Where the data came from**")
        st.dataframe(an.source_mix(start, end), hide_index=True)
        st.markdown("**Strategy lab: horizon and risk profile mix**")
        hm_ = an.horizon_mix(start, end)
        st.dataframe(hm_, hide_index=True, width="stretch") if not hm_.empty else st.caption("No strategy-lab runs in this period yet.")

    with tabs[2]:
        a, b = st.columns(2)
        with a:
            st.markdown(f"**New sign-ups per {gran}**")
            _bar(an.signups(start, end, gran), "period", "signups", color="#59a14f")
        with b:
            st.markdown("**Sign-in provider mix (all users)**")
            _bar(an.provider_mix(), "provider", "users", color="#b07aa1")
        st.markdown("**New vs returning users**")
        nr = an.new_vs_returning(start, end, gran)
        if nr.empty:
            st.caption("No activity in this period yet.")
        else:
            st.bar_chart(nr.set_index("period"))
        st.markdown("**Most active users**")
        st.dataframe(an.top_users(start, end, 20).drop(columns=["last_ts"], errors="ignore"), hide_index=True, width="stretch")
        st.markdown("**Weekly retention** (% of each sign-up week that returned N weeks later)")
        ret = an.retention()
        if ret.empty:
            st.caption("Needs a few weeks of data.")
        else:
            st.dataframe(ret.rename(columns=lambda c: f"+{c} wk" if isinstance(c, int) else str(c)), width="stretch")

    with tabs[3]:
        hm = an.heatmap(start, end)
        st.markdown("**When is the app busy?** (requests by weekday and hour, India time)")
        if hm.empty:
            st.caption("No analyses in this period yet.")
        else:
            chart = alt.Chart(hm).mark_rect().encode(
                x=alt.X("hour:O", title="Hour of day (IST)"),
                y=alt.Y("weekday:O", sort=["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], title=None),
                color=alt.Color("requests:Q", scale=alt.Scale(scheme="oranges")), tooltip=["weekday", "hour", "requests"])
            st.altair_chart(chart, width="stretch")
            hr = hm.groupby("hour")["requests"].sum().sort_values(ascending=False)
            st.caption("Busiest hours: " + ", ".join(f"{h:02d}:00 ({n})" for h, n in hr.head(3).items()))

    with tabs[4]:
        cap_days = max(RANGES[label], 7)
        cs, ce = period(cap_days)
        cap = an.capacity(cs, ce, cfg["upstox_limit_30min"], cfg["ai_daily_budget"], cfg["ai_cost_inr"], cfg["capacity_per_day"])
        if not cap.get("analyses"):
            st.caption("No analyses recorded yet.")
        else:
            st.markdown("**How full are we?** (worst moment in the period)")
            g = st.columns(4)
            _gauge(g[0], "Data feed", cap["upstox_util_pct"], f"peak {cap['upstox_peak_30min']} calls / 30 min of {cfg['upstox_limit_30min']}")
            _gauge(g[1], "AI summaries", cap["ai_util_pct"], f"peak {cap['ai_peak_day']} new/day of {cfg['ai_daily_budget']} budget")
            _gauge(g[2], "Server throughput", cap["capacity_util_pct"], f"peak day {int(cap['daily']['analyses'].max())} of {cfg['capacity_per_day']}/day")
            g[3].metric("Estimated peak concurrent requests", cap["est_peak_concurrency"],
                        f"{cap['peak_requests_per_min']}/min peak, p95 {cap['latency_p95_s']}s", delta_color="off")
            st.caption(f"Estimated AI spend in this window: Rs {cap['ai_cost_inr']:,.2f}  ·  cache hit rate {cap['cache_hit_pct']}%  "
                       "(a higher hit rate means less data-feed and AI usage per user)")
            st.markdown("**Daily analyses with 7-day average**")
            d = cap["daily"].melt("day", var_name="series", value_name="requests")
            st.altair_chart(alt.Chart(d).mark_line(point=True).encode(x=alt.X("day:O", title=None), y="requests:Q", color="series:N",
                                                                       tooltip=["day", "series", "requests"]), width="stretch")
            pr = cap["projection"]
            if pr:
                direction = "growing" if pr["slope_per_day"] > 0 else "flat or shrinking"
                msg = (f"Trend: usage is {direction} by about {pr['slope_per_day']:+.1f} analyses/day. "
                       f"Today's trend level ≈ {pr['now_level']:,.0f}/day; in 30 days ≈ {pr['in_30_days']:,.0f}/day.")
                if pr["days_to_capacity"] is not None:
                    msg += f" At this rate the {cfg['capacity_per_day']:,}/day capacity is reached in about {pr['days_to_capacity']} days."
                st.info(msg)
            else:
                st.caption("Projection needs at least 5 days of data.")
        st.caption("Capacity assumptions come from environment settings (see the README, capacity section).")

    with tabs[8]:
        users_panel(an, st.session_state.get("_me"))

    with tabs[9]:
        sources_panel(service.cache())
        st.divider()
        inbox_panel(service.cache())

    with tabs[7]:
        visibility_panel(service.cache())

    with tabs[6]:
        frag = st.fragment(run_every=5 if any(jobs.running_since(service.cache(), j.id) for j in jobs.JOBS) else None)(jobs_panel)
        frag(service.cache())

    with tabs[5]:
        st.markdown("**Download**")
        a, b = st.columns(2)
        a.download_button("Events (CSV)", an.export_events(start, end).to_csv(index=False), "events.csv", "text/csv")
        b.download_button("Users (CSV, contains emails)", an.export_users().to_csv(index=False), "users.csv", "text/csv")
        st.markdown("**Retention policy**")
        days = st.number_input("Delete event records older than (days)", min_value=30, value=395, step=30)
        if st.button("Purge old events"):
            st.success(f"Deleted {an.purge_events_older_than(days):,} event records.")
        st.caption("Users can erase their own data from the sidebar. Events are keyed by an internal ID, not the email.")
