import { useEffect, useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { Card, ErrorNote, Loading, Notice, Segmented, Tiles } from "../components/ui";
import { ist } from "../format";
import { useDebounced, useLoad } from "../hooks";
import type { Any } from "../types";

const STATUS = { Open: "open", Resolved: "resolved", All: "all" } as const;
const SOURCES = { "All sources": "", "Server": "server", "Scheduled jobs": "job", "Browser": "browser", "Data sources": "data" } as const;
const SOURCE_NAME: Record<string, string> = { server: "Server", job: "Scheduled job", browser: "Browser", data: "Data source" };

function Ticket({ t, onChange }: { t: Any; onChange(): void }) {
  const [open, setOpen] = useState(false);
  const [full, setFull] = useState<Any | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const act = async (fn: () => Promise<unknown>) => { try { await fn(); onChange(); } catch (e) { setErr(e); } };
  const toggle = async () => {
    const next = !open;
    setOpen(next);
    if (next && !full) { try { const r = await api.get<Any>(`/admin/inbox/${t.id}`); setFull(r.ticket); onChange(); } catch (e) { setErr(e); } }
  };
  const resolved = t.status === "resolved";
  return (
    <div className={`ticket${t.unread ? " unread" : ""}`}>
      <div className="row between" style={{ alignItems: "flex-start", flexWrap: "nowrap" }}>
        <div style={{ minWidth: 0 }}>
          <div className="row" style={{ gap: 8 }}>
            {t.unread && <span className="dot-new" role="img" aria-label="Unread" />}
            <b className="ticket-title">{t.title}</b>
          </div>
          <div className="sub">{t.summary}</div>
          <div className="row" style={{ gap: 6, marginTop: 6 }}>
            <span className="chip">{SOURCE_NAME[t.source] ?? t.source}</span>
            {t.where && <span className="chip mono">{t.where}</span>}
            <span className="chip">{t.count}×</span>
            <span className={`chip ${resolved ? "good" : "bad"}`}>{resolved ? "Resolved" : "Open"}</span>
          </div>
          <div className="sub" style={{ marginTop: 4 }}>First seen {ist(t.first_seen)} · Last seen {ist(t.last_seen)}</div>
        </div>
        <div className="row" style={{ gap: 6, flexWrap: "nowrap" }}>
          <button className="btn" onClick={toggle} aria-expanded={open}>{open ? "Hide" : "Details"}</button>
          <button className="btn" onClick={() => act(() => api.put(`/admin/inbox/${t.id}/status`, { status: resolved ? "open" : "resolved" }))}>{resolved ? "Reopen" : "Resolve"}</button>
        </div>
      </div>
      {open && (
        <div className="stack" style={{ marginTop: 10 }}>
          {full ? <pre className="small ticket-detail">{full.detail || "No technical detail was recorded."}</pre> : <Loading rows={2} />}
          <div className="row"><button className="btn danger" onClick={() => act(() => api.del(`/admin/inbox/${t.id}`))}>Delete ticket</button></div>
        </div>)}
      {err != null && <ErrorNote error={err} />}
    </div>
  );
}

export function Inbox() {
  const { refresh } = useAuth();
  const [status, setStatus] = useState<keyof typeof STATUS>("Open"), [source, setSource] = useState<keyof typeof SOURCES>("All sources"), [q, setQ] = useState(""), [rows, setRows] = useState(25);
  const dq = useDebounced(q);
  const l = useLoad(() => api.get<Any>("/admin/inbox", { status: STATUS[status], source: SOURCES[source], q: dq, limit: rows }), [status, source, dq, rows]);
  const [err, setErr] = useState<unknown>(null);
  useEffect(() => { const t = setInterval(l.reload, 30000); return () => clearInterval(t); }, [l.reload]);
  const changed = () => { l.reload(); void refresh(); };          // refresh the unread count in the header too
  const c = l.data?.counts;
  return (
    <div className="stack">
      <div className="sub">Errors from the server, scheduled jobs and visitors' browsers, and alerts when a data source stops working or changes its layout, arrive here as tickets. The same problem is one ticket with a count. Emails and sign-in tokens are removed before anything is saved.</div>
      {c && <Tiles cols={3} items={[{ label: "Open", value: String(c.open), sub: null }, { label: "New since you last looked", value: String(c.unread), sub: null }, { label: "Resolved", value: String(c.resolved), sub: null }]} />}
      <div className="row" style={{ alignItems: "flex-end" }}>
        <Segmented<keyof typeof STATUS> label="Ticket status" items={Object.keys(STATUS) as (keyof typeof STATUS)[]} value={status} onChange={setStatus} />
        <label className="field">Source<select value={source} onChange={(e) => setSource(e.target.value as keyof typeof SOURCES)}>{Object.keys(SOURCES).map((s) => <option key={s}>{s}</option>)}</select></label>
        <input className="grow" placeholder="Search tickets" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search tickets" />
      </div>
      <div className="row">
        <button className="btn" disabled={!c?.unread} onClick={() => api.post("/admin/inbox/read-all").then(changed).catch(setErr)}>Mark all as read</button>
        <button className="btn" disabled={!c?.resolved} onClick={() => { if (window.confirm(`Delete all ${c.resolved} resolved tickets?`)) api.post("/admin/inbox/clear-resolved").then(changed).catch(setErr); }}>Clear resolved</button>
        <button className="btn" onClick={l.reload}>Refresh</button>
      </div>
      {err != null && <ErrorNote error={err} />}
      {l.loading && !l.data ? <Loading rows={4} /> : l.error ? <ErrorNote error={l.error} retry={l.reload} /> : l.data && (l.data.tickets.length === 0
        ? <Notice tone="good">{status === "Open" && !dq ? "Inbox zero. No open problems." : "No tickets match."}</Notice>
        : <Card>{l.data.tickets.map((t: Any) => <Ticket key={t.id} t={t} onChange={changed} />)}
          {l.data.total > l.data.tickets.length && <div className="row between" style={{ marginTop: 10 }}><span className="sub">Showing {l.data.tickets.length} of {l.data.total}</span><button className="btn" onClick={() => setRows(rows + 25)}>Show more</button></div>}</Card>)}
    </div>
  );
}
