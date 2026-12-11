import { useEffect, useState } from "react";
import { api } from "../api";
import { BarGroup } from "../components/charts";
import { Card, ErrorNote, Loading, Notice, Segmented, Table, Tiles } from "../components/ui";
import { ist } from "../format";
import { useDebounced, useLoad } from "../hooks";
import type { Any } from "../types";
import { useAuth } from "../auth";
import { Inbox } from "./Inbox";

const RANGES: Record<string, [number, string]> = { "Last 24 hours": [1, "hour"], "Last 7 days": [7, "day"], "Last 30 days": [30, "day"], "Last 90 days": [90, "week"], "Last 12 months": [365, "month"] };
const TABS = ["Inbox", "Data sources", "Overview", "Stocks", "Users", "Traffic pattern", "Capacity & trend", "Export & privacy", "Scheduled jobs", "Visibility", "User management"] as const;
type Tab = (typeof TABS)[number];

const series = (rows: Any[] | undefined, k = "requests") => (rows ?? []).map((r) => ({ label: String(r.period ?? r.day ?? r.symbol ?? r.action ?? ""), value: Number(r[k] ?? 0) }));
function Grid({ rows, cols }: { rows: Any[] | undefined; cols?: string[] }) {
  if (!rows?.length) return <div className="sub">No data in this period yet.</div>;
  const keys = cols ?? Object.keys(rows[0]);
  return <Table head={keys.map((k) => ({ label: k.replace(/_/g, " ") }))}>{rows.map((r, i) => <tr key={i}>{keys.map((k) => <td key={k}>{String(r[k] ?? "")}</td>)}</tr>)}</Table>;
}
function Async<T>({ l, children }: { l: ReturnType<typeof useLoad<T>>; children(d: T): React.ReactNode }) {
  return l.loading && !l.data ? <Loading rows={4} /> : l.error ? <ErrorNote error={l.error} retry={l.reload} /> : l.data ? <>{children(l.data)}</> : null;
}

function Overview({ days, gran }: { days: number; gran: string }) {
  const l = useLoad(() => api.get<Any>("/admin/overview", { days, gran }), [days, gran]);
  return <Async l={l}>{(d) => { const k = d.kpis; return (
    <div className="stack">
      <Tiles cols={5} items={[{ label: "Analyses", value: k.analyses.toLocaleString(), sub: null }, { label: "Active users (period)", value: String(k.active_users), sub: null }, { label: "Daily / weekly / monthly active", value: `${k.dau} / ${k.wau} / ${k.mau}`, sub: null }, { label: "New sign-ups", value: String(k.new_users), sub: `${k.total_users} total` }, { label: "Analyses per active user", value: String(k.analyses_per_active_user), sub: null }]} />
      <Tiles cols={5} items={[{ label: "Served from cache", value: `${k.cache_hit_pct}%`, sub: null }, { label: "Error rate", value: `${k.error_pct}%`, sub: null }, { label: "Response time p50 / p95", value: `${k.latency_p50_ms ?? 0} / ${k.latency_p95_ms ?? 0} ms`, sub: null }, { label: "AI summaries (new / total)", value: `${k.ai_generated} / ${k.ai_summaries}`, sub: null }, { label: "Data calls", value: k.upstox_calls.toLocaleString(), sub: null }]} />
      <Card title={`Analyses per ${gran}`}><BarGroup rows={series(d.analyses)} /></Card>
      <Card title={`Distinct users per ${gran}`}><BarGroup rows={series(d.analyses, "users")} color="var(--good)" /></Card>
      <Card title={`Visits (sessions) per ${gran}`}><BarGroup rows={series(d.visits)} color="var(--warn)" /></Card>
    </div>); }}</Async>;
}
function Stocks({ days }: { days: number }) {
  const l = useLoad(() => api.get<Any>("/admin/stocks", { days }), [days]);
  return <Async l={l}>{(d) => <div className="stack"><Card title="Most analysed stocks"><BarGroup rows={series(d.top, "analyses")} /><Grid rows={d.top} /></Card>
    <div className="grid g2"><Card title="Trending up" sub="vs the previous equal period"><Grid rows={d.trending} /></Card><Card title="What verdicts users are seeing"><Grid rows={d.verdicts} /></Card></div>
    <Card title="Where the data came from"><Grid rows={d.sources} /></Card><Card title="Strategy lab: horizon and risk profile mix"><Grid rows={d.horizons} /></Card></div>}</Async>;
}
function People({ days, gran }: { days: number; gran: string }) {
  const l = useLoad(() => api.get<Any>("/admin/people", { days, gran }), [days, gran]);
  return <Async l={l}>{(d) => <div className="stack"><div className="grid g2"><Card title={`New sign-ups per ${gran}`}><BarGroup rows={series(d.signups, "signups")} color="var(--good)" /></Card><Card title="Sign-in provider mix"><Grid rows={d.providers} /></Card></div>
    <Card title="New vs returning users"><Grid rows={d.new_vs_returning} /></Card><Card title="Most active users"><Grid rows={d.top_users} /></Card><Card title="Weekly retention" sub="% of each sign-up week that returned N weeks later">{d.retention?.length ? <Grid rows={d.retention} /> : <div className="sub">Needs a few weeks of data.</div>}</Card></div>}</Async>;
}
function Traffic({ days }: { days: number }) {
  const l = useLoad(() => api.get<Any>("/admin/traffic", { days }), [days]);
  return <Async l={l}>{(d) => { const hm: Any[] = d.heatmap ?? []; if (!hm.length) return <div className="sub">No analyses in this period yet.</div>;
    const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], max = Math.max(1, ...hm.map((r) => r.requests)), byH: Record<number, number> = {};
    hm.forEach((r) => { byH[r.hour] = (byH[r.hour] ?? 0) + r.requests; });
    const busiest = Object.entries(byH).sort((a, b) => b[1] - a[1]).slice(0, 3).map(([h, n]) => `${String(h).padStart(2, "0")}:00 (${n})`).join(", ");
    return <Card title="When is the app busy?" sub="requests by weekday and hour, India time"><div className="scroll"><table className="tbl" style={{ minWidth: 640 }}><thead><tr><th />{Array.from({ length: 24 }, (_, h) => <th key={h} className="num" style={{ padding: "4px 2px" }}>{h}</th>)}</tr></thead><tbody>{DAYS.map((wd) => <tr key={wd}><td style={{ fontWeight: 600, padding: 4 }}>{wd}</td>{Array.from({ length: 24 }, (_, h) => { const v = hm.find((r) => r.weekday === wd && r.hour === h)?.requests ?? 0; return <td key={h} title={`${wd} ${h}:00 · ${v}`} style={{ padding: 0, height: 22, background: v ? `color-mix(in srgb, var(--ac) ${Math.max(12, (v / max) * 100)}%, transparent)` : "var(--row)", border: "1px solid var(--bg)" }} />; })}</tr>)}</tbody></table></div><div className="sub" style={{ marginTop: 8 }}>Busiest hours: {busiest}</div></Card>; }}</Async>;
}
function Capacity({ days }: { days: number }) {
  const l = useLoad(() => api.get<Any>("/admin/capacity", { days: Math.max(7, days) }), [days]);
  return <Async l={l}>{(d) => { const c = d.capacity; if (!c?.analyses) return <div className="sub">No analyses recorded yet.</div>; const a = d.assumptions;
    const g = (label: string, pct: number | null, detail: string) => ({ label, value: pct == null ? "not set" : `${Math.round(pct)}%`, sub: detail });
    return <div className="stack"><Tiles items={[g("Data feed", c.upstox_util_pct, `peak ${c.upstox_peak_30min} calls / 30 min of ${a.upstox_limit_30min}`), g("AI summaries", c.ai_util_pct, `peak ${c.ai_peak_day} new/day of ${a.ai_daily_budget} budget`), g("Server throughput", c.capacity_util_pct, `of ${a.capacity_per_day}/day`), { label: "Estimated peak concurrent requests", value: String(c.est_peak_concurrency), sub: `${c.peak_requests_per_min}/min peak, p95 ${c.latency_p95_s}s` }]} />
      {[c.upstox_util_pct, c.ai_util_pct, c.capacity_util_pct].some((p: number | null) => p != null && p >= 80) && <Notice tone="warn">Above 80%: plan more capacity or tighten quotas.</Notice>}
      <Card title="Daily analyses with 7-day average"><Grid rows={c.daily} /></Card>
      {c.projection ? <Notice tone="info">Usage is {c.projection.slope_per_day > 0 ? "growing" : "flat or shrinking"} by about {c.projection.slope_per_day.toFixed(1)} analyses/day. In 30 days ≈ {Math.round(c.projection.in_30_days).toLocaleString()}/day.{c.projection.days_to_capacity != null ? ` The ${a.capacity_per_day.toLocaleString()}/day capacity is reached in about ${c.projection.days_to_capacity} days.` : ""}</Notice> : <div className="sub">Projection needs at least 5 days of data.</div>}
      <div className="sub">Estimated AI spend in this window: Rs {c.ai_cost_inr.toFixed(2)} · cache hit rate {c.cache_hit_pct}%</div></div>; }}</Async>;
}
function Export({ days }: { days: number }) {
  const [purge, setPurge] = useState(395), [done, setDone] = useState<string | null>(null), [err, setErr] = useState<unknown>(null);
  return <div className="stack"><Card title="Download"><div className="row"><button className="btn" onClick={() => api.download("/admin/export/events.csv", { days }, "events.csv").catch(setErr)}>Events (CSV)</button><button className="btn" onClick={() => api.download("/admin/export/users.csv", undefined, "users.csv").catch(setErr)}>Users (CSV, contains emails)</button></div></Card>
    <Card title="Retention policy"><div className="row" style={{ alignItems: "flex-end" }}><label className="field">Delete event records older than (days)<input type="number" min={30} step={30} value={purge} onChange={(e) => setPurge(Number(e.target.value))} /></label><button className="btn danger" onClick={() => api.post<{ deleted: number }>("/admin/purge", {}, { days: purge }).then((r) => setDone(`Deleted ${r.deleted.toLocaleString()} event records.`)).catch(setErr)}>Purge old events</button></div>{done && <Notice tone="good">{done}</Notice>}</Card>
    {err != null && <ErrorNote error={err} />}<div className="sub">Users can erase their own data from the account menu. Events are keyed by an internal ID, not the email.</div></div>;
}
const span = (sec: number) => { const m = Math.max(0, Math.round(sec / 60)); return m < 1 ? "under a minute" : m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${m % 60} min`; };

function Jobs() {
  const l = useLoad(() => api.get<Any>("/admin/jobs"), []);
  const [err, setErr] = useState<unknown>(null);
  const anyRunning = !!l.data?.jobs?.some((j: Any) => j.running);
  useEffect(() => { if (!anyRunning) return; const t = setInterval(l.reload, 5000); return () => clearInterval(t); }, [anyRunning, l.reload]);
  return <Async l={l}>{(d) => <div className="stack">
    <div className="sub">Jobs run inside the app on their schedule while it is running. Switch one off to pause it.</div>
    {d.scheduler_alive ? <div className="sub">Scheduler: active.</div> : <Notice tone="warn">The scheduler is not running (set SCHEDULER=1 and check the server started normally). Jobs will not start on their own until it is.</Notice>}
    {err != null && <ErrorNote error={err} />}
    {d.jobs.map((s: Any) => { const last = s.last; return (
      <Card key={s.id} title={<>{s.title} <span className={`small ${s.running ? "warn" : !s.enabled ? "muted" : last && !last.ok ? "bad" : "good"}`}>{s.running ? `Running for ${span(d.now - s.running)}${d.now - (s.beat ?? s.running) > 90 ? ` · last activity ${span(d.now - (s.beat ?? s.running))} ago` : ""}` : !s.enabled ? "Off" : last && !last.ok ? "Last run failed" : "On, waiting for next run"}</span></>} sub={s.about}
        right={<div className="row"><label className="check"><input type="checkbox" checked={s.enabled} onChange={(e) => api.put(`/admin/jobs/${s.id}`, { enabled: e.target.checked }).then(l.reload).catch(setErr)} /> On</label><button className="btn" disabled={!!s.running} onClick={() => api.post(`/admin/jobs/${s.id}/run`).then(() => setTimeout(l.reload, 800)).catch(setErr)}>Run now</button><button className="btn danger" disabled={!s.running} title="Stops this run and clears its Running state. Use it if a job looks stuck." onClick={() => api.post(`/admin/jobs/${s.id}/stop`).then(l.reload).catch(setErr)}>Stop</button></div>}>
        <div className="sub">Schedule: {s.schedule} · Last run: {last ? `${ist(last.finished)}, ${last.ok ? "finished" : "failed"} (${last.source})` : "never run"} · Next run: {s.enabled && s.next ? ist(s.next) : s.enabled ? "n/a" : "paused"}</div>
        {last?.message && <Notice tone={last.ok ? "info" : "bad"}>{last.message}</Notice>}
        {s.log?.length > 0 && <details className="more"><summary>Latest log</summary><pre className="small" style={{ overflow: "auto", margin: 0 }}>{s.log.join("\n")}</pre></details>}</Card>); })}
    <button className="btn" onClick={l.reload}>Refresh</button></div>}</Async>;
}
const KIND: Record<string, string> = { layout: "layout changed", blocked: "refused", network: "unreachable", empty: "empty replies" };
function Sources() {
  const l = useLoad(() => api.get<Any>("/admin/sources"), []);
  const [err, setErr] = useState<unknown>(null), [msg, setMsg] = useState("");
  return <Async l={l}>{(d) => { const a = d.alerts; return <div className="stack">
    <div className="sub">StockMatrix keeps running when an outside source fails, so a breakage is silent to users. This screen, the Inbox and your alert channels make it visible to you. A daily check at 06:30 IST loads known-good companies from each source.</div>
    <Card title="Where alerts go" sub={a.channels.length ? `Inbox + ${a.channels.join(", ")}` : "Inbox only"}
      right={<div className="row"><button className="btn primary" onClick={() => api.post<Any>("/admin/sources/check").then(() => { setMsg("Check started. Results appear here and in Scheduled jobs in about a minute."); setTimeout(l.reload, 30000); }).catch(setErr)}>Check sources now</button>
        <button className="btn" onClick={() => api.post<Any>("/admin/sources/test-alert").then((r) => setMsg(r.message)).catch(setErr)}>Send test alert</button></div>}>
      {!a.channels.length && <Notice tone="warn">No outside channel is set up, so alerts only reach this Inbox. Set ALERT_EMAIL_TO with ALERT_SMTP_HOST / USER / PASSWORD, or ALERT_TELEGRAM_BOT_TOKEN + ALERT_TELEGRAM_CHAT_ID, or ALERT_WEBHOOK_URL (Slack, Discord, or an ntfy.sh topic for phone push), then restart.</Notice>}
      {a.email_to?.length > 0 && <div className="sub">Email to {a.email_to.join(", ")}</div>}{a.webhook_host && <div className="sub">Webhook: {a.webhook_host}</div>}
      {msg && <div className="sub">{msg}</div>}{err ? <ErrorNote error={err} /> : null}</Card>
    <Table head={["Source", "Status", "Recent failures (6 h)", "Last worked", "Daily check", "Used for"].map((h) => ({ label: h }))}>{d.sources.map((s: Any) => <tr key={s.id}>
      <td><b>{s.label}</b></td>
      <td><span className={`small ${s.status === "failing" ? "bad" : s.last_ok ? "good" : "muted"}`}>{s.status === "failing" ? `Failing: ${KIND[s.last_kind] ?? s.last_kind}` : s.last_ok ? "Working" : "Not used yet"}</span>{s.status === "failing" && s.last_detail && <div className="sub">{s.last_detail}</div>}</td>
      <td>{Object.keys(s.failures).length ? Object.entries(s.failures).map(([k, n]) => `${KIND[k] ?? k}: ${n}`).join(", ") : "none"}</td>
      <td>{s.last_ok ? ist(s.last_ok) : "-"}</td><td>{s.checked ? <>{ist(s.checked)}<div className="sub">{s.check_note}</div></> : "not run yet"}</td><td className="sub">{s.affects}</td></tr>)}</Table>
    <button className="btn" onClick={l.reload}>Refresh</button></div>; }}</Async>;
}
function CacheControl() {
  const l = useLoad(() => api.get<Any>("/admin/system"), []);
  const [err, setErr] = useState<unknown>(null), [msg, setMsg] = useState("");
  return <Async l={l}>{(d) => { const c = d.cache; return <Card title="Data cache"
    right={<div className="row"><label className="check"><input type="checkbox" checked={c.enabled} onChange={(e) => api.put("/admin/cache", { enabled: e.target.checked }).then(l.reload).catch(setErr)} /> {c.enabled ? "On" : "Off"}</label>
      <button className="btn" onClick={() => api.post<Any>("/admin/cache/clear").then((r) => { setMsg(`Cleared ${r.cleared} entries.`); l.reload(); }).catch(setErr)}>Clear cached data</button></div>}>
    <div className="sub">{c.entries} entries · {c.hits} hits · {c.misses} misses</div>
    {!c.enabled && <Notice tone="warn">Cache is off: every analysis is fetched and computed fresh, so pages are slower and use more data-feed calls. Turn it on again when you finish testing.</Notice>}
    {msg && <div className="sub">{msg}</div>}{err ? <ErrorNote error={err} /> : null}</Card>; }}</Async>;
}
function Visibility() {
  const l = useLoad(() => api.get<Any>("/admin/features"), []);
  const [err, setErr] = useState<unknown>(null);
  const set = async (id: string, role: string, visible: boolean) => { try { await api.put("/admin/features", { id, role, visible }); l.reload(); } catch (e) { setErr(e); } };
  return <Async l={l}>{(d) => <div className="stack">
    <div className="sub">Choose what Premium and Standard users see. Admins always see everything. This hides what is shown on screen; it is not a security boundary for the numbers themselves.</div>
    <div className="row"><button className="btn" onClick={() => api.post("/admin/features/show-all").then(l.reload).catch(setErr)}>Show everything</button><button className="btn" onClick={() => api.post("/admin/features/restore-defaults").then(l.reload).catch(setErr)}>Restore defaults</button></div>
    {err != null && <ErrorNote error={err} />}
    {d.groups.map((g: string) => <Card key={g} title={g}><Table head={[{ label: "Component" }, { label: "Premium" }, { label: "Standard" }]}>{d.features.filter((f: Any) => f.group === g).map((f: Any) => <tr key={f.id}><td><b>{f.title}</b>{f.about && <div className="sub">{f.about}</div>}</td>
      {d.roles.map((r: string) => <td key={r}><label className="check"><input type="checkbox" checked={f.visible[r]} onChange={(e) => set(f.id, r, e.target.checked)} aria-label={`${f.title} for ${r}`} /> {f.visible[r] ? "shown" : "hidden"}</label></td>)}</tr>)}</Table></Card>)}</div>}</Async>;
}
function UserMgmt() {
  const [q, setQ] = useState(""), [role, setRole] = useState("All"), [rows, setRows] = useState(25), [msg, setMsg] = useState<string | null>(null);
  const dq = useDebounced(q);
  const l = useLoad(() => api.get<Any>("/admin/users", { q: dq, role: role === "All" ? undefined : role.toLowerCase(), limit: rows }), [dq, role, rows]);
  const grant = async (uid: string, r: string) => { setMsg(null); try { await api.put(`/admin/users/${encodeURIComponent(uid)}/role`, { role: r }); setMsg("Role updated."); l.reload(); } catch (e) { setMsg(e instanceof Error ? e.message : "Could not change the role."); l.reload(); } };
  return <Async l={l}>{(d) => <div className="stack">
    <Tiles items={[{ label: "Users", value: String(Object.values(d.counts as Record<string, number>).reduce((a, b) => a + b, 0)), sub: null }, { label: "Admins", value: String(d.counts.admin ?? 0), sub: null }, { label: "Premium users", value: String(d.counts.premium ?? 0), sub: null }, { label: "Standard users", value: String(d.counts.standard ?? 0), sub: null }]} />
    <div className="row"><input className="grow" placeholder="Search by name or email" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search users" /><Segmented<string> label="Role filter" items={["All", "Admin", "Premium", "Standard"]} value={role} onChange={setRole} /></div>
    {msg && <Notice tone={msg === "Role updated." ? "good" : "warn"}>{msg}</Notice>}
    <Table head={["User", "Role", "Provider", "Last seen", "Visits"].map((h) => ({ label: h }))}>{d.users.map((u: Any) => <tr key={u.uid}><td><b>{u.name || "User"}</b><div className="sub">{u.email || u.uid}</div></td>
      <td>{u.locked ? <><span className="chip">Admin</span><div className="sub">set in server settings</div></> : <select value={u.role} aria-label={`Role for ${u.name}`} onChange={(e) => grant(u.uid, e.target.value)}><option value="admin">Admin</option><option value="premium">Premium User</option><option value="standard">Standard User</option></select>}</td>
      <td className="sub">{u.provider}</td><td className="sub">{ist(u.last_seen)}</td><td className="sub">{u.visits}</td></tr>)}</Table>
    <div className="row between"><span className="sub">Showing {d.users.length} of {d.total}</span>{d.total > d.users.length && <button className="btn" onClick={() => setRows(rows + 25)}>Show more</button>}</div>
    {d.recent_changes?.length > 0 && <details className="more"><summary>Recent role changes</summary>{d.recent_changes.map((c: Any, i: number) => <div className="sub" key={i}>{ist(c.ts)} · {c.target_name}: {c.old_role} to {c.new_role}</div>)}</details>}</div>}</Async>;
}

export function AdminPage() {
  const { me } = useAuth();
  const unread = me?.inbox_unread ?? 0;
  const [tab, setTab] = useState<Tab>(unread > 0 ? "Inbox" : "Overview"), [range, setRange] = useState("Last 7 days");
  const [days, gran] = RANGES[range];
  return (
    <div className="stack">
      <div className="row between"><h1 className="h1">Admin dashboard</h1>{unread > 0 && tab !== "Inbox" && <button className="btn" onClick={() => setTab("Inbox")}><span className="dot-new" aria-hidden /> Inbox · {unread} new</button>}</div>
      {["Overview", "Stocks", "Users", "Traffic pattern", "Capacity & trend", "Export & privacy"].includes(tab) && <label className="field" style={{ maxWidth: 220 }}>Period<select value={range} onChange={(e) => setRange(e.target.value)}>{Object.keys(RANGES).map((r) => <option key={r}>{r}</option>)}</select></label>}
      <Segmented<Tab> label="Admin section" items={TABS} value={tab} onChange={setTab} />
      {tab === "Inbox" && <Inbox />}{tab === "Data sources" && <Sources />}{tab === "Overview" && <><CacheControl /><Overview days={days} gran={gran} /></>}{tab === "Stocks" && <Stocks days={days} />}{tab === "Users" && <People days={days} gran={gran} />}
      {tab === "Traffic pattern" && <Traffic days={days} />}{tab === "Capacity & trend" && <Capacity days={days} />}{tab === "Export & privacy" && <Export days={days} />}
      {tab === "Scheduled jobs" && <Jobs />}{tab === "Visibility" && <Visibility />}{tab === "User management" && <UserMgmt />}
    </div>
  );
}
