import { useState } from "react";
import { api } from "../api";
import { money } from "../format";
import { useLoad } from "../hooks";
import type { Any } from "../types";
import { Card, ErrorNote, Loading, Notice, Pills } from "./ui";

const DIR: Record<string, { tone: string; arrow: string; word: string }> = {
  Up: { tone: "good", arrow: "▲", word: "Leaning UP" }, Down: { tone: "bad", arrow: "▼", word: "Leaning DOWN" }, Sideways: { tone: "mu", arrow: "►", word: "SIDEWAYS" },
};
const CONF: Record<string, string> = { High: "good", Medium: "warn", Low: "bad" };

/** -100..+100 on a centred bar, so a lean up and a lean down read at a glance. */
function ScoreBar({ score }: { score: number }) {
  const w = Math.min(50, Math.abs(score) / 2);
  return (
    <div role="img" aria-label={`Score ${score} on a scale of minus 100 to plus 100`} style={{ position: "relative", height: 12, borderRadius: 6, background: "var(--bd)", margin: "8px 0 2px" }}>
      <div style={{ position: "absolute", top: 0, bottom: 0, left: score >= 0 ? "50%" : `${50 - w}%`, width: `${w}%`, borderRadius: 6, background: score >= 0 ? "var(--gd, #1a9d5c)" : "var(--bad, #d64545)" }} />
      <div style={{ position: "absolute", left: "50%", top: -3, bottom: -3, borderLeft: "2px solid var(--tx)" }} />
    </div>
  );
}

function Levels({ v }: { v: Any }) {
  return (
    <div className="grid g3">
      <div className="tile"><div className="tl">Support (below)</div><div className="tv">{v.support == null ? "n/a" : money(v.support)}</div></div>
      <div className="tile"><div className="tl">Price</div><div className="tv">{money(v.price)}</div><div className="ts">{v.change_pct >= 0 ? "+" : ""}{v.change_pct}% over {v.candles} candles</div></div>
      <div className="tile"><div className="tl">Resistance (above)</div><div className="tv">{v.resistance == null ? "n/a" : money(v.resistance)}</div></div>
    </div>
  );
}

function Patterns({ v, unit }: { v: Any; unit: string }) {
  const rows: Any[] = v.patterns ?? [];
  if (!rows.length) return <div className="sub">No candlestick pattern in the last 10 candles.</div>;
  return <ul className="stack" style={{ margin: 0, paddingLeft: 18 }}>{rows.map((p) => (
    <li key={`${p.name}${p.date}`}>{p.bias ? <b className={p.bias === "bull" ? "good" : "bad"}>{p.name}</b> : <b>{p.name}</b>} <span className="sub">{p.age === 0 ? "on the latest candle" : `${p.age} ${unit} ago`} ({p.date})</span></li>))}</ul>;
}

function ChartPattern({ cp, advisory }: { cp: Any | null; advisory: boolean }) {
  if (!cp) return <div className="sub">No clear chart pattern: the swings do not form a recognised shape.</div>;
  const tone = advisory ? (cp.bias === "bull" ? "good" : cp.bias === "bear" ? "bad" : "mu") : "";
  return (
    <div className="stack">
      <div><b className={tone} style={{ fontSize: "1.1rem" }}>{cp.name}</b> <span className="chip">{cp.status}</span></div>
      <div>{cp.text}</div>
      {advisory && cp.implication && <div className="sub">{cp.implication}{cp.target ? ` Measured-move target about ${money(cp.target)}.` : ""}</div>}
    </div>
  );
}

function Reading({ v, advisory, unit }: { v: Any; advisory: boolean; unit: string }) {
  if (v.reason) return <Notice>{v.reason}</Notice>;
  const d = DIR[v.direction];
  return (
    <div className="stack">
      {advisory && d && <div>
        <div className="row between" style={{ alignItems: "baseline" }}>
          <div className={d.tone} style={{ fontSize: "1.45rem", fontWeight: 800 }}>{d.arrow} {d.word}</div>
          <div className={`${CONF[v.confidence] ?? "mu"} nowrap`} style={{ fontWeight: 700 }}>{v.confidence} confidence · score {v.score > 0 ? "+" : ""}{v.score}</div>
        </div>
        <ScoreBar score={v.score} />
        <div>{v.summary}</div>
      </div>}
      <Card title="Chart pattern"><ChartPattern cp={v.chart_pattern} advisory={advisory} /></Card>
      <Card title="Candlestick patterns"><Patterns v={v} unit={unit} /></Card>
      <Levels v={v} />
      {advisory && <>
        <div className="grid g2">{(v.parts ?? []).map((p: Any) => (
          <div className="tile" key={p.id}><div className="tl">{p.name}</div><div className={`tv ${p.score > 0 ? "good" : p.score < 0 ? "bad" : "mu"}`}>{p.score > 0 ? "+" : ""}{p.score} <span className="sub">/ ±{p.max}</span></div>
            <div className="ts">{(p.facts ?? []).join(" · ")}</div></div>))}</div>
        {v.change_view && <div className="sub">What would change this: {v.change_view}</div>}
      </>}
      {!advisory && (v.facts ?? []).length > 0 && <ul style={{ margin: 0, paddingLeft: 18 }}>{v.facts.map((f: string) => <li key={f}>{f}</li>)}</ul>}
      <div className="sub">As of {v.as_of}</div>
    </div>
  );
}

export function CandleOutlook({ symbol, exchange }: { symbol: string; exchange: string }) {
  const q = useLoad(() => api.get<Any>(`/stocks/${encodeURIComponent(symbol)}/outlook`, { exchange }), [symbol, exchange]);
  const [tf, setTf] = useState<"daily" | "weekly">("weekly");
  if (q.loading) return <Card title="Candle outlook"><Loading /></Card>;
  if (q.error) return <Card title="Candle outlook"><ErrorNote error={q.error} retry={q.reload} /></Card>;
  const o = q.data;
  if (!o) return null;
  if (o.reason) return <Card title="Candle outlook"><Notice>{o.reason}</Notice></Card>;
  const advisory = !!o.advisory;
  return (
    <Card title="Candle outlook" sub="Daily chart: last 6 months. Weekly chart: last 1 year. Read the weekly chart first for the main direction." right={<Pills<"daily" | "weekly"> label="Chart" value={tf} onChange={setTf} items={[{ id: "weekly", label: "Weekly" }, { id: "daily", label: "Daily" }]} />}>
      <div className="stack">
        {advisory && o.alignment_text && <Notice tone={o.alignment === "Aligned" ? "good" : o.alignment === "Opposed" ? "warn" : "info"}>{o.alignment_text}</Notice>}
        <Reading v={o[tf]} advisory={advisory} unit={tf === "daily" ? "sessions" : "weeks"} />
        <div className="sub">{o.note}</div>
      </div>
    </Card>
  );
}
