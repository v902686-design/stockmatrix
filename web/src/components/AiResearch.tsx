import { useState } from "react";
import { api } from "../api";
import { useLoad } from "../hooks";
import type { Any } from "../types";
import { Card, ErrorNote, Loading, Notice } from "./ui";

const DIR: Record<string, string> = { positive: "good", supports: "good", up: "good", "on track": "good", negative: "bad", weakens: "bad", down: "bad", "at risk": "bad" };
const tone = (w?: string) => DIR[(w ?? "").toLowerCase()] ?? "warn";

/** Claude's web research on what the scorecard does not cover.  Sources are checked server-side: only links Claude really opened are kept. */
export function AiResearch({ symbol, exchange, basis }: { symbol: string; exchange: string; basis?: string }) {
  const q = { exchange, basis: basis ?? "consolidated" };
  const today = useLoad(() => api.get<Any>(`/stocks/${encodeURIComponent(symbol)}/ai-research`, q), [symbol, exchange, basis]);
  const [run, setRun] = useState<Any | null>(null), [busy, setBusy] = useState(false), [err, setErr] = useState<unknown>(null);
  const [copied, setCopied] = useState(""), [paste, setPaste] = useState<string | null>(null);
  const importReply = () => api.post<Any>(`/stocks/${encodeURIComponent(symbol)}/ai-research/import`, { text: paste ?? "" }).then((r) => { setRun(r); setPaste(null); setErr(null); }).catch(setErr);
  const data = run ?? today.data, rep = data?.report;
  const start = () => { setBusy(true); setErr(null); api.get<Any>(`/stocks/${encodeURIComponent(symbol)}/ai-research`, { ...q, run: true }).then(setRun).catch(setErr).finally(() => setBusy(false)); };
  const copy = () => api.get<Any>(`/stocks/${encodeURIComponent(symbol)}/ai-research/prompt`, q)
    .then((r) => navigator.clipboard.writeText(r.prompt).then(() => setCopied("Prompt copied. Paste it into Claude with web search on, then paste Claude's reply back here with Import reply.")))
    .catch(setErr);
  const src = (ids?: number[]) => (ids?.length ? <span className="sub"> {ids.map((i) => `[${i}]`).join("")}</span> : null);
  const flag = (it: Any) => (it.unverified ? <span className="sub warn"> · unverified</span> : null);
  const List = ({ title, items, main, sub }: { title: string; items?: Any[]; main: string; sub?: string }) => !items?.length ? null : (
    <div className="stack" style={{ gap: 6 }}><b>{title}</b>
      <ul className="air-list">{items.map((it, i) => <li key={i}><span className={tone(it.direction ?? it.status)}>{it[main]}</span>{sub && it[sub] ? <> — {it[sub]}</> : null}
        {it.evidence ? <div className="sub">{it.evidence}{src(it.sources)}{flag(it)}</div> : <>{src(it.sources)}{flag(it)}</>}</li>)}</ul></div>);
  return (
    <Card title="AI research: what the scorecard does not see" sub="Claude searches the web (filings, results calls, the financial press) for growth drivers, risks, events and news, and sets out the bull and bear case with sources. It does not change the scores or the call.">
      <div className="stack">
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          {data?.available !== false && <button className="btn primary" disabled={busy} onClick={start}>{busy ? "Researching… (about a minute)" : rep ? "Run again" : "Run AI research"}</button>}
          <button className="btn" onClick={copy}>Copy prompt for Claude</button>
          <button className="btn" onClick={() => setPaste(paste == null ? "" : null)}>{paste == null ? "Import reply" : "Cancel import"}</button>
          {copied && <span className="sub">{copied}</span>}
        </div>
        {paste != null && <div className="stack" style={{ gap: 6 }}>
          <textarea style={{ width: "100%" }} rows={6} placeholder="Paste Claude's whole reply (the JSON object) here" value={paste} onChange={(e) => setPaste(e.target.value)} />
          <div><button className="btn primary" disabled={!paste.trim()} onClick={importReply}>Show as report</button></div></div>}
        {data?.available === false && <Notice tone="info">AI research needs an Anthropic API key on the server. You can still copy the prompt and paste it into the Claude app with web search on.</Notice>}
        {err ? <ErrorNote error={err} /> : null}
        {today.loading && !run && <Loading rows={2} />}
        {busy && <Loading rows={4} />}
        {data?.error && <Notice tone="warn">AI research did not finish: {data.error}</Notice>}
        {rep && !busy && <div className="stack air">
          <div><div style={{ fontWeight: 700, fontSize: "1.05rem" }}>{rep.one_line}</div><div className="sub" style={{ marginTop: 4 }}>{rep.business_snapshot}</div></div>
          <div className="grid g2">
            <div className="tile air-bull"><List title="Bull case" items={rep.bull_case} main="point" /></div>
            <div className="tile air-bear"><List title="Bear case" items={rep.bear_case} main="point" /></div>
          </div>
          <div className="grid g2">
            <List title="Where growth comes from" items={rep.growth_drivers} main="driver" sub="status" />
            <List title="What moves the stock" items={rep.price_drivers} main="driver" sub="direction" />
          </div>
          <List title="Not covered by the scorecard" items={rep.not_covered} main="area" sub="finding" />
          <List title="Upcoming events" items={rep.upcoming_events} main="event" sub="date" />
          {rep.thesis_breakers?.length > 0 && <div className="stack" style={{ gap: 6 }}><b>Thesis breakers</b>
            <ul className="air-list">{rep.thesis_breakers.map((t: Any, i: number) => <li key={i}><span className={t.for === "bull" ? "good" : "bad"}>{t.for === "bull" ? "Bull case breaks if" : "Bear case breaks if"}</span> {t.signal}<span className="sub"> · watch: {t.watch}</span></li>)}</ul></div>}
          {rep.scorecard_check && <div className="grid g3">{Object.entries(rep.scorecard_check as Record<string, Any>).map(([k, v]) =>
            <div key={k} className="tile"><div className="tl">{k} · research {v?.view}</div><div className={`tv ${tone(v?.view)}`} style={{ fontSize: "1rem" }}>{v?.view}</div><div className="ts">{v?.why}</div></div>)}</div>}
          {rep.questions_to_verify?.length > 0 && <div className="stack" style={{ gap: 6 }}><b>Questions to answer before acting</b><ul className="air-list">{rep.questions_to_verify.map((x: string) => <li key={x}>{x}</li>)}</ul></div>}
          {rep.sources?.length > 0 && <div className="stack" style={{ gap: 4 }}><b>Sources</b>
            <ol className="air-src">{rep.sources.map((s: Any) => <li key={s.id} value={s.id}><a href={s.url} target="_blank" rel="noreferrer noopener">{s.title}</a><span className="sub"> · {s.publisher ?? new URL(s.url).hostname}{s.date ? ` · ${s.date}` : ""}</span></li>)}</ol></div>}
          <div className="sub">{rep.sources_checked === false ? `Imported reply (${rep.model})` : `Researched by ${rep.model} with ${rep.searches ?? 0} web searches`}{rep.generated ? ` at ${rep.generated.replace("T", " ")}` : ""}{data.cached ? " · shared report from earlier today" : ""}.
            {rep.sources_checked === false ? " Pasted from the Claude app: StockMatrix did not run these searches, so the links are not checked. Open them before relying on a point."
              : rep.dropped_sources ? ` ${rep.dropped_sources} link(s) Claude cited but had not opened were removed.` : ""} Points marked unverified have no source. AI research can be wrong or out of date: check the sources before acting. Not investment advice.</div>
        </div>}
      </div>
    </Card>
  );
}
