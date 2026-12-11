import { useMemo, useRef, useState, type PointerEvent as RPointerEvent } from "react";
import type { Chart } from "../types";

const W = 760, H = 300, PAD = { l: 52, r: 12, t: 12, b: 24 };

function scale(min: number, max: number) {
  const pad = (max - min) * 0.06 || 1;
  return { lo: min - pad, hi: max + pad };
}
const ticks = (lo: number, hi: number, n = 4) => Array.from({ length: n + 1 }, (_, i) => lo + ((hi - lo) * i) / n);
const path = (pts: (number | null)[], x: (i: number) => number, y: (v: number) => number) => {
  let d = "", pen = false;
  pts.forEach((v, i) => { if (v == null) { pen = false; return; } d += `${pen ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`; pen = true; });
  return d;
};

/** Hover and drag on a line chart: hover shows a tooltip, press-and-drag measures the % change between two points. Works with mouse, pen and touch. */
function useScrub(n: number, svg: React.RefObject<SVGSVGElement | null>, h: number) {
  const [hover, setHover] = useState<number | null>(null);
  const [from, setFrom] = useState<number | null>(null);
  const [to, setTo] = useState<number | null>(null);
  const [drag, setDrag] = useState(false);
  const at = (e: RPointerEvent) => {
    const r = svg.current!.getBoundingClientRect(), px = ((e.clientX - r.left) / r.width) * W;
    const i = Math.round(((px - PAD.l) / (W - PAD.l - PAD.r)) * (n - 1));
    return Number.isFinite(i) ? Math.max(0, Math.min(n - 1, i)) : 0;
  };
  const handlers = {
    onPointerMove: (e: RPointerEvent) => { const i = at(e); setHover(i); if (drag) setTo(i); },       // the % change follows the pointer only while the left button is held
    onPointerDown: (e: RPointerEvent) => {
      if (e.button !== 0) return;                                                                     // left button only
      const i = at(e); setFrom(i); setTo(i); setHover(i); setDrag(true); (e.currentTarget as Element).setPointerCapture?.(e.pointerId);
    },
    onPointerUp: () => setDrag(false),                                                                // releasing freezes point B: moving the mouse afterwards changes nothing
    onPointerCancel: () => { setDrag(false); setFrom(null); setTo(null); },
    onPointerLeave: () => { if (!drag) setHover(null); },
  };
  const span = from != null && to != null && from !== to ? ([Math.min(from, to), Math.max(from, to)] as const) : null;
  void h;
  return { hover, from, to, drag, span, handlers, clear: () => { setFrom(null); setTo(null); } };
}

const pctText = (a: number, b: number) => { const p = ((b - a) / a) * 100; return `${p >= 0 ? "+" : ""}${p.toFixed(1)}%`; };
const days = (d1: string, d2: string) => Math.round(Math.abs(+new Date(d2) - +new Date(d1)) / 86400000);

/** The result of a drag: the % change from point A to point B, kept on screen after the button is released. */
function Measure({ left, children, up }: { left: number; children: React.ReactNode; up: boolean }) {
  return <div className={`measure ${up ? "good" : "bad"}`} role="status" aria-live="polite" style={{ left: `${(Math.min(Math.max(left, 130), W - 130) / W) * 100}%` }}>{children}</div>;
}

function Tip({ left, top, children }: { left: number; top: number; children: React.ReactNode }) {
  return <div className="tip" role="status" style={{ left: `${(left / W) * 100}%`, top: `${(top / H) * 100}%`, transform: `translate(${left > W * 0.62 ? "calc(-100% - 12px)" : "12px"}, -10%)` }}>{children}</div>;
}

/** Price with the 50- and 200-day averages. Hover for the values; drag between two points to see the % change. */
export function PriceChart({ chart }: { chart: Pick<Chart, "dates" | "close" | "sma50" | "sma200"> }) {
  const ref = useRef<SVGSVGElement>(null);
  const { x, y, yt, lo, hi } = useMemo(() => {
    const vals = [...chart.close, ...chart.sma50, ...chart.sma200].filter((v): v is number => v != null);
    const { lo, hi } = scale(Math.min(...vals), Math.max(...vals));
    const n = Math.max(1, chart.close.length - 1);
    return { lo, hi, yt: ticks(lo, hi), x: (i: number) => PAD.l + (i / n) * (W - PAD.l - PAD.r), y: (v: number) => PAD.t + (1 - (v - lo) / (hi - lo)) * (H - PAD.t - PAD.b) };
  }, [chart]);
  const s = useScrub(chart.close.length, ref, H);
  if (chart.close.length < 2) return <div className="sub">Not enough price history to draw a chart.</div>;
  const h = s.hover, sp = s.span;
  const up = sp ? chart.close[sp[1]] >= chart.close[sp[0]] : true;
  return (
    <div className="chart-wrap">
      <svg ref={ref} className="chart scrub" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Price with 50-day and 200-day averages. Hover for values, drag to measure the change between two points." {...s.handlers}>
        {yt.map((t) => <g key={t}><line x1={PAD.l} x2={W - PAD.r} y1={y(t)} y2={y(t)} stroke="var(--row)" /><text x={PAD.l - 6} y={y(t) + 4} textAnchor="end">{Math.round(t).toLocaleString("en-IN")}</text></g>)}
        <text x={PAD.l} y={H - 6}>{chart.dates[0]}</text><text x={W - PAD.r} y={H - 6} textAnchor="end">{chart.dates[chart.dates.length - 1]}</text>
        {sp && <rect x={x(sp[0])} y={PAD.t} width={x(sp[1]) - x(sp[0])} height={H - PAD.t - PAD.b} fill={up ? "var(--good)" : "var(--bad)"} opacity="0.12" />}
        <path d={path(chart.sma200, x, y)} fill="none" stroke="var(--ac2)" strokeWidth="1.6" />
        <path d={path(chart.sma50, x, y)} fill="none" stroke="var(--warn)" strokeWidth="1.6" />
        <path d={path(chart.close, x, y)} fill="none" stroke="var(--ac)" strokeWidth="2" />
        {sp && [s.from!, s.to!].map((p, k) => <g key={k}><line x1={x(p)} x2={x(p)} y1={PAD.t} y2={H - PAD.b} stroke="var(--tx)" strokeDasharray="3 3" /><circle cx={x(p)} cy={y(chart.close[p])} r="4.5" fill="var(--card)" stroke="var(--tx)" strokeWidth="2" /></g>)}
        {h != null && <g><line x1={x(h)} x2={x(h)} y1={PAD.t} y2={H - PAD.b} stroke="var(--mu)" /><circle cx={x(h)} cy={y(chart.close[h])} r="4" fill="var(--ac)" />
          {chart.sma50[h] != null && <circle cx={x(h)} cy={y(chart.sma50[h]!)} r="3" fill="var(--warn)" />}{chart.sma200[h] != null && <circle cx={x(h)} cy={y(chart.sma200[h]!)} r="3" fill="var(--ac2)" />}</g>}
      </svg>
      {h != null && !s.drag && (
        <Tip left={x(h)} top={y(chart.close[h])}>
          <div className="tip-d">{chart.dates[h]}</div>
          <div><i style={{ background: "var(--ac)" }} />Close <b>{chart.close[h].toFixed(2)}</b></div>
          {chart.sma50[h] != null && <div><i style={{ background: "var(--warn)" }} />50-day <b>{chart.sma50[h]!.toFixed(2)}</b></div>}
          {chart.sma200[h] != null && <div><i style={{ background: "var(--ac2)" }} />200-day <b>{chart.sma200[h]!.toFixed(2)}</b></div>}
        </Tip>)}
      {sp && <Measure up={up} left={(x(sp[0]) + x(sp[1])) / 2}>{pctText(chart.close[sp[0]], chart.close[sp[1]])}<span>{chart.dates[sp[0]]} → {chart.dates[sp[1]]} · {days(chart.dates[sp[0]], chart.dates[sp[1]])} days</span></Measure>}
      <div className="legend" style={{ marginTop: 0 }}>
        <span><i style={{ background: "var(--ac)" }} />Close</span><span><i style={{ background: "var(--warn)" }} />50-day average</span><span><i style={{ background: "var(--ac2)" }} />200-day average</span>
        <span className="grow sub" style={{ textAlign: "right" }}>{sp ? <button className="link" onClick={s.clear}>Clear measurement</button> : "Hold the left mouse button and drag from point A to point B to see the % change"}</span>
      </div>
      <span className="sr">Range {lo.toFixed(0)} to {hi.toFixed(0)}</span>
    </div>
  );
}

export interface Level { label: string; kind: "Buy zone" | "Trim" | "Full exit"; price: number }
const KIND = { "Buy zone": "var(--good)", Trim: "var(--warn)", "Full exit": "var(--bad)" } as const;

/** Planner chart: closing prices with the buy zones, trims and exit line as labelled dashed lines. Hover for the price and its distance to each line; drag to measure. */
export function LevelsChart({ series, levels }: { series: [string, number][]; levels: Level[] }) {
  const ref = useRef<SVGSVGElement>(null);
  const { x, y, yt } = useMemo(() => {
    const vals = [...series.map((s) => s[1]), ...levels.map((l) => l.price)];
    const { lo, hi } = scale(Math.min(...vals), Math.max(...vals)), n = Math.max(1, series.length - 1);
    return { yt: ticks(lo, hi), x: (i: number) => PAD.l + (i / n) * (W - PAD.l - PAD.r), y: (v: number) => PAD.t + (1 - (v - lo) / (hi - lo)) * (H - PAD.t - PAD.b) };
  }, [series, levels]);
  const s = useScrub(series.length, ref, H);
  if (series.length < 2) return <div className="sub">Not enough price history to draw a chart.</div>;
  const h = s.hover, sp = s.span, up = sp ? series[sp[1]][1] >= series[sp[0]][1] : true;
  const near = h == null ? [] : [...levels].sort((p, q) => Math.abs(p.price - series[h][1]) - Math.abs(q.price - series[h][1])).slice(0, 2);
  return (
    <div className="chart-wrap">
      <svg ref={ref} className="chart scrub" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Price with planned buy zones, trims and exit line. Hover for values, drag to measure the change between two points." {...s.handlers}>
        {yt.map((t) => <g key={t}><line x1={PAD.l} x2={W - PAD.r} y1={y(t)} y2={y(t)} stroke="var(--row)" /><text x={PAD.l - 6} y={y(t) + 4} textAnchor="end">{Math.round(t).toLocaleString("en-IN")}</text></g>)}
        <text x={PAD.l} y={H - 6}>{series[0][0].slice(0, 10)}</text><text x={W - PAD.r} y={H - 6} textAnchor="end">{series[series.length - 1][0].slice(0, 10)}</text>
        {sp && <rect x={x(sp[0])} y={PAD.t} width={x(sp[1]) - x(sp[0])} height={H - PAD.t - PAD.b} fill={up ? "var(--good)" : "var(--bad)"} opacity="0.12" />}
        <path d={path(series.map((q) => q[1]), x, y)} fill="none" stroke="var(--ac2)" strokeWidth="2" />
        {levels.map((l) => <g key={l.label + l.price}><line x1={PAD.l} x2={W - PAD.r} y1={y(l.price)} y2={y(l.price)} stroke={KIND[l.kind]} strokeDasharray="5 3" /><text x={W - PAD.r - 4} y={y(l.price) - 4} textAnchor="end" style={{ fill: KIND[l.kind], fontWeight: 600 }}>{l.label} {l.price.toLocaleString("en-IN", { maximumFractionDigits: 2 })}</text></g>)}
        {sp && [s.from!, s.to!].map((p, k) => <g key={k}><line x1={x(p)} x2={x(p)} y1={PAD.t} y2={H - PAD.b} stroke="var(--tx)" strokeDasharray="3 3" /><circle cx={x(p)} cy={y(series[p][1])} r="4.5" fill="var(--card)" stroke="var(--tx)" strokeWidth="2" /></g>)}
        {h != null && <g><line x1={x(h)} x2={x(h)} y1={PAD.t} y2={H - PAD.b} stroke="var(--mu)" /><circle cx={x(h)} cy={y(series[h][1])} r="4" fill="var(--ac2)" /></g>}
      </svg>
      {h != null && !s.drag && (
        <Tip left={x(h)} top={y(series[h][1])}>
          <div className="tip-d">{series[h][0].slice(0, 10)}</div>
          <div><i style={{ background: "var(--ac2)" }} />Close <b>{series[h][1].toFixed(2)}</b></div>
          {near.map((l) => <div key={l.label}><i style={{ background: KIND[l.kind] }} />{l.label} <b>{pctText(series[h][1], l.price)}</b> away</div>)}
        </Tip>)}
      {sp && <Measure up={up} left={(x(sp[0]) + x(sp[1])) / 2}>{pctText(series[sp[0]][1], series[sp[1]][1])}<span>{series[sp[0]][0].slice(0, 10)} → {series[sp[1]][0].slice(0, 10)} · {days(series[sp[0]][0], series[sp[1]][0])} days</span></Measure>}
      <div className="legend">{(Object.keys(KIND) as Level["kind"][]).map((k) => <span key={k}><i style={{ background: KIND[k] }} />{k}</span>)}
        <span className="grow sub" style={{ textAlign: "right" }}>{sp ? <button className="link" onClick={s.clear}>Clear measurement</button> : "Hold the left mouse button and drag from point A to point B to see the % change"}</span></div>
    </div>
  );
}

export function Bars({ rows }: { rows: { name: string; pct: number }[] }) {
  const max = Math.max(0.01, ...rows.map((r) => Math.abs(r.pct)));
  return (
    <div>{rows.map((r) => (
      <div className="meter-row hov" key={r.name} title={`${r.name}: ${r.pct >= 0 ? "+" : ""}${r.pct.toFixed(2)}% today`}><span>{r.name}</span><div className="meter" style={{ ["--c" as string]: r.pct >= 0 ? "var(--good)" : "var(--bad)" }}><i style={{ width: `${(Math.abs(r.pct) / max) * 100}%` }} /></div><span className={r.pct >= 0 ? "good small nowrap" : "bad small nowrap"}>{r.pct >= 0 ? "+" : ""}{r.pct.toFixed(2)}%</span></div>
    ))}</div>
  );
}

export function BarGroup({ rows, color = "var(--ac)" }: { rows: { label: string; value: number }[]; color?: string }) {
  const [hov, setHov] = useState<number | null>(null);
  if (!rows.length) return <div className="sub">No data in this period yet.</div>;
  const W = 700, max = Math.max(1, ...rows.map((r) => r.value)), step = (W - 20) / rows.length, bw = Math.max(4, Math.min(36, step - 4));
  const few = rows.length <= 8, cx = (i: number) => 10 + i * step + step / 2;
  return (
    <div className="chart-wrap scroll">
      <svg className="chart" viewBox={`0 0 ${W} 140`} style={{ minWidth: 320, maxHeight: 200 }} role="img" aria-label="Bar chart. Hover a bar for its value." onPointerLeave={() => setHov(null)}>
        {rows.map((r, i) => <g key={r.label + i} onPointerEnter={() => setHov(i)}><rect x={10 + i * step} y="0" width={step} height="115" fill="transparent" />
          <rect x={cx(i) - bw / 2} y={110 - (r.value / max) * 100} width={bw} height={(r.value / max) * 100} rx="3" fill={color} opacity={hov == null || hov === i ? 1 : 0.55} />
          {few && <text x={cx(i)} y="130" textAnchor="middle">{r.label.slice(5)}</text>}</g>)}
        {!few && <><text x="10" y="132">{rows[0].label}</text><text x={W - 10} y="132" textAnchor="end">{rows[rows.length - 1].label}</text></>}
      </svg>
      {hov != null && <div className="tip" role="status" style={{ left: `${(cx(hov) / W) * 100}%`, top: 0, transform: `translate(${cx(hov) > W * 0.62 ? "calc(-100% - 10px)" : "10px"}, 0)` }}><div className="tip-d">{rows[hov].label}</div><div><b>{rows[hov].value.toLocaleString("en-IN")}</b></div></div>}
    </div>
  );
}
