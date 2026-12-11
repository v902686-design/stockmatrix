import { api } from "../api";
import { money } from "../format";
import { useLoad } from "../hooks";
import type { Any } from "../types";
import { CandleChart, type Line } from "./CandleChart";
import { Card, ErrorNote, Loading, Notice } from "./ui";

const DIR: Record<string, { tone: string; arrow: string; word: string }> = {
  Up: { tone: "good", arrow: "▲", word: "Leaning UP" }, Down: { tone: "bad", arrow: "▼", word: "Leaning DOWN" }, Sideways: { tone: "mu", arrow: "►", word: "SIDEWAYS" },
};
const CONF: Record<string, string> = { High: "good", Medium: "warn", Low: "bad" };

const LEAN = 25;
/** -100..+100 on a centred bar.  The middle band (-25..+25) is the sideways zone: the fill is neutral there and only turns green or red beyond it. */
function ScoreBar({ score }: { score: number }) {
  const w = Math.min(50, Math.abs(score) / 2), lean = Math.abs(score) >= LEAN;
  const fill = !lean ? "var(--mu)" : score > 0 ? "var(--good)" : "var(--bad)";
  return (
    <div>
      <div role="img" aria-label={`Score ${score} on a scale of minus 100 to plus 100. Between minus ${LEAN} and plus ${LEAN} is sideways.`} style={{ position: "relative", height: 12, borderRadius: 6, background: "var(--bd)", margin: "8px 0 4px" }}>
        <div style={{ position: "absolute", top: 0, bottom: 0, left: `${50 - LEAN / 2}%`, width: `${LEAN}%`, background: "var(--row)", border: "1px dashed var(--mu)", boxSizing: "border-box", borderRadius: 4, opacity: 0.8 }} />
        <div style={{ position: "absolute", top: 2, bottom: 2, left: score >= 0 ? "50%" : `${50 - w}%`, width: `${w}%`, borderRadius: 4, background: fill }} />
        <div style={{ position: "absolute", left: "50%", top: -3, bottom: -3, borderLeft: "2px solid var(--tx)" }} />
      </div>
      <div className="row between sub" style={{ fontSize: ".74rem" }}><span>Down</span><span>Sideways zone</span><span>Up</span></div>
    </div>
  );
}

/** The lean as one plain line.  A sideways chart has no confidence to quote: it simply has no lean yet. */
function leanTitle(v: Any) {
  return v.direction === "Sideways" ? `Score ${v.score > 0 ? "+" : ""}${v.score}: no clear lean` : `${v.confidence} confidence · score ${v.score > 0 ? "+" : ""}${v.score}`;
}

/** When the swing structure points one way and the overall lean another, say why instead of leaving two labels that look like a clash. */
function structureNote(v: Any): string | null {
  const cp = v.chart_pattern;
  if (!cp || !cp.bias) return null;
  const lean = v.direction === "Up" ? "bull" : v.direction === "Down" ? "bear" : null;
  if (lean === cp.bias) return null;
  return `The swing structure shows ${/^[aeiou]/i.test(cp.name) ? "an" : "a"} ${cp.name.toLowerCase()}, but the lean also weighs buying pressure, candle signals and momentum. Those do not back it up yet, so the overall reading stays ${v.direction === "Sideways" ? "sideways" : v.direction.toLowerCase() === "up" ? "up" : "down"}.`;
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
          <div className={`${v.direction === "Sideways" ? "mu" : CONF[v.confidence] ?? "mu"} nowrap`} style={{ fontWeight: 700 }}>{leanTitle(v)}</div>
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

/** The entry plan's stops and first targets as lines on the charts. */
export function planLines(plan?: Any | null): Line[] {
  const out: Line[] = [];
  for (const t of plan?.triggers ?? []) {
    out.push({ value: t.stop, label: `Stop (${t.id === "dip" ? "dip" : "breakout"})`, color: "var(--bad)" });
    if (t.t1) out.push({ value: t.t1, label: `Target (${t.id === "dip" ? "dip" : "breakout"})`, color: "var(--good)" });
  }
  return out;
}

function Section({ v, tf, advisory, lines }: { v: Any; tf: "weekly" | "daily"; advisory: boolean; lines?: Line[] }) {
  const unit = tf === "daily" ? "sessions" : "weeks";
  const title = tf === "weekly" ? "Weekly chart · last 1 year (52 weeks)" : "Daily chart · last 6 months (about 126 sessions)";
  if (v.reason) return <Card title={title}><Notice>{v.reason}</Notice></Card>;
  const cp = v.chart_pattern;
  return (
    <Card title={title} sub={tf === "weekly" ? "Read this first: it shows the main direction." : "Read this second: it shows the timing inside the weekly picture."}>
      <div className="stack">
        {v.series ? <CandleChart s={v.series} support={v.support} resistance={v.resistance} lines={advisory && tf === "daily" ? lines : undefined} level={cp?.level} levelLabel={cp ? (cp.status === "Established" ? "Level" : "Trigger") : undefined} unit={unit} /> : <Notice>The chart data is not available for this stock yet.</Notice>}
        <Reading v={v} advisory={advisory} unit={unit} />
      </div>
    </Card>
  );
}

/** The Charts tab: weekly chart, daily chart, then a summary. */
export function ChartsTab({ symbol, exchange = "NSE", plan }: { symbol: string; exchange?: string; plan?: Any | null }) {
  const q = useLoad(() => api.get<Any>("/planner/charts", { symbol, exchange }), [symbol, exchange]);
  if (q.loading) return <Card title="Charts"><Loading rows={5} /></Card>;
  if (q.error) return <Card title="Charts"><ErrorNote error={q.error} retry={q.reload} /></Card>;
  const o = q.data;
  if (!o) return null;
  if (o.reason) return <Card title="Charts"><Notice>{o.reason}</Notice></Card>;
  const advisory = !!o.advisory;
  const lines = planLines(plan);
  return (
    <div className="stack">
      <Section v={o.weekly} tf="weekly" advisory={advisory} lines={lines} />
      <Section v={o.daily} tf="daily" advisory={advisory} lines={lines} />
      <Card title="Summary">
        <div className="stack">
          {advisory && o.alignment_text && <Notice tone={o.alignment === "Aligned" ? "good" : o.alignment === "Opposed" ? "warn" : "info"}>{o.alignment_text}</Notice>}
          {(o.summary ?? []).filter((l: string) => l !== o.alignment_text).map((l: string) => <p key={l} style={{ margin: 0 }}>{l}</p>)}
          <div className="sub">{o.note}</div>
        </div>
      </Card>
    </div>
  );
}

/** Candle signals as one plain sentence. */
function candleLine(v: Any, unit: string) {
  const rows: Any[] = v.patterns ?? [];
  if (!rows.length) return "No candlestick pattern in the last 10 candles.";
  return rows.map((p) => `${p.name} ${p.age === 0 ? "on the latest candle" : `${p.age} ${unit} ago`}`).join("; ") + ". One candle is a hint, not a signal.";
}

/** One score check as a compact row: name and points on top, a centred bar, the facts underneath. */
function CheckRow({ p }: { p: Any }) {
  const w = Math.min(50, (Math.abs(p.score) / (p.max || 30)) * 50), tone = p.score > 0 ? "good" : p.score < 0 ? "bad" : "mu";
  return (
    <div className="chk">
      <div className="row between" style={{ alignItems: "baseline" }}>
        <b>{p.name}</b>
        <span className={tone} style={{ fontWeight: 700 }}>{p.score > 0 ? "+" : ""}{p.score} <span className="mu" style={{ fontWeight: 500, fontSize: ".8rem" }}>of ±{p.max}</span></span>
      </div>
      <div aria-hidden style={{ position: "relative", height: 6, borderRadius: 3, background: "var(--bd)", margin: "6px 0" }}>
        <div style={{ position: "absolute", top: 0, bottom: 0, left: p.score >= 0 ? "50%" : `${50 - w}%`, width: `${w}%`, borderRadius: 3, background: p.score > 0 ? "var(--good)" : p.score < 0 ? "var(--bad)" : "var(--mu)" }} />
        <div style={{ position: "absolute", left: "50%", top: -2, bottom: -2, borderLeft: "1px solid var(--mu)" }} />
      </div>
      <div className="sub">{(p.facts ?? []).join(" · ")}</div>
    </div>
  );
}

/** What stands behind one chart's lean.  The pattern and candle lines are already shown above the fold, so this adds only the new information. */
function Evidence({ v, title }: { v: Any; unit: string; title: string }) {
  const d = DIR[v.direction], cp = v.chart_pattern;
  return (
    <div className="stack">
      <h3 className="h2" style={{ margin: 0 }}>{title}</h3>
      {d && <div>
        <div className="row between" style={{ alignItems: "baseline" }}>
          <div className={d.tone} style={{ fontSize: "1.2rem", fontWeight: 800 }}>{d.arrow} {d.word}</div>
          <div className={`${v.direction === "Sideways" ? "mu" : CONF[v.confidence] ?? "mu"} nowrap`} style={{ fontWeight: 700 }}>{leanTitle(v)}</div>
        </div>
        <ScoreBar score={v.score} />
      </div>}
      <div className="card chk-list">
        <div className="sub" style={{ textTransform: "uppercase", letterSpacing: ".06em", fontSize: ".7rem", fontWeight: 600 }}>How the score is made</div>
        {(v.parts ?? []).map((p: Any) => <CheckRow key={p.id} p={p} />)}
        <div className="row between chk-total"><b>Total</b><b>{v.score > 0 ? "+" : ""}{v.score}</b></div>
      </div>
      {cp?.implication && <div><b>What the {String(cp.name).toLowerCase()} usually means.</b> <span className="mu">{cp.implication}{cp.target ? ` Measured-move target about ${money(cp.target)}.` : ""}</span></div>}
      <div className="row between sub" style={{ flexWrap: "wrap", gap: 8 }}><span>{v.change_view ?? ""}</span><span>As of {v.as_of}</span></div>
    </div>
  );
}

/** The Trade Planner chart view: the weekly chart sets the direction, the daily chart times the entry.  One column. */
export function ChartPanel({ symbol, exchange = "NSE", plan }: { symbol: string; exchange?: string; plan?: Any | null }) {
  const q = useLoad(() => api.get<Any>("/planner/charts", { symbol, exchange }), [symbol, exchange]);
  if (q.loading) return <Card title="Charts"><Loading rows={5} /></Card>;
  if (q.error) return <Card title="Charts"><ErrorNote error={q.error} retry={q.reload} /></Card>;
  const o = q.data;
  if (!o) return null;
  if (o.reason) return <Card title="Charts"><Notice>{o.reason}</Notice></Card>;
  const advisory = !!o.advisory, lines = planLines(plan);
  const TF = { weekly: { kick: "The big picture", title: "Weekly chart, last 1 year", unit: "weeks" }, daily: { kick: "The entry timing", title: "Daily chart, last 6 months", unit: "sessions" } } as const;
  return (
    <div className="stack">
      <div className="card ch-intro">
        <div className="pl-lbl">How to read this tab</div>
        <div className="ch-lead">The weekly chart sets the direction. The daily chart times the entry.</div>
        <div>{advisory && o.alignment_text ? o.alignment_text : "Read the weekly chart first for the bigger picture, then the daily chart for the recent moves and the levels."}</div>
      </div>
      {(["weekly", "daily"] as const).map((tf, n) => {
        const v: Any = o[tf], t = TF[tf], cp = v.chart_pattern, d = DIR[v.direction];
        return (
          <section className="stack" key={tf} style={n ? { borderTop: "1px solid var(--bd)", paddingTop: 20 } : undefined}>
            <div><div className="ch-kick">{t.kick}</div><h2 className="h2" style={{ margin: 0 }}>{t.title}</h2></div>
            {v.reason ? <Notice>{v.reason}</Notice> : <>
              {v.series ? <CandleChart s={v.series} support={v.support} resistance={v.resistance} lines={advisory && tf === "daily" ? lines : undefined} level={cp?.level} levelLabel={cp ? (cp.status === "Established" ? "Level" : "Trigger") : undefined} unit={t.unit} /> : <Notice>The chart data is not available for this stock yet.</Notice>}
              <ul className="ch-pts">
                {advisory && d && <li><b className={d.tone}>{d.arrow}</b> {v.summary}</li>}
                {advisory && structureNote(v) && <li className="mu">{structureNote(v)}</li>}
                <li>{v.resistance == null ? "No resistance above." : <>Resistance above at <b>{money(v.resistance)}</b>.</>} {v.support == null ? "No support below." : <>Support below at <b>{money(v.support)}</b>.</>} Price is <b>{money(v.price)}</b>.</li>
                <li>{cp ? <><b>{cp.name}</b> ({cp.status}). {cp.text}</> : "No clear chart pattern."}</li>
                <li>{candleLine(v, t.unit)}</li>
                {!advisory && (v.facts ?? []).map((f: string) => <li key={f}>{f}</li>)}
              </ul>
            </>}
          </section>);
      })}
      {advisory && <details className="fold"><summary>All the evidence: pattern detail and the score checks for both charts</summary>
        <div className="stack" style={{ marginTop: 12 }}>
          {(["weekly", "daily"] as const).filter((tf) => !o[tf].reason).map((tf, i) => <div key={tf} style={i ? { borderTop: "1px solid var(--bd)", paddingTop: 20 } : undefined}><Evidence v={o[tf]} unit={TF[tf].unit} title={TF[tf].title} /></div>)}
        </div></details>}
      <div className="sub">{o.note}</div>
    </div>
  );
}
