import { useMemo, useState } from "react";
import type { Any } from "../types";

const W = 900, H = 330, VH = 56, PAD = { l: 8, r: 104, t: 10, b: 20 };
const fmt = (x: number) => x.toLocaleString("en-IN", { maximumFractionDigits: 2, minimumFractionDigits: 2 });

/** Candlesticks with volume, two moving averages, swing points, support / resistance and pattern markers.  Plain SVG, no chart library. */
export type Line = { value: number; label: string; color: string };
export function CandleChart({ s, support, resistance, level, levelLabel, lines = [], unit }: { s: Any; support?: number | null; resistance?: number | null; level?: number | null; levelLabel?: string; lines?: Line[]; unit: string }) {
  const [hov, setHov] = useState<number | null>(null);
  const n: number = s.c.length;
  const g = useMemo(() => {
    const near = lines.map((l) => l.value).filter((v) => v > 0.8 * Math.min(...s.l) && v < 1.25 * Math.max(...s.h));            // plan lines extend the scale, within reason
    const lo0 = Math.min(...s.l, ...near), hi0 = Math.max(...s.h, ...near), pad = (hi0 - lo0) * 0.06 || 1;
    const lo = lo0 - pad, hi = hi0 + pad, ph = H - PAD.t - PAD.b - VH - 8, vmax = Math.max(...s.v, 1);
    const step = (W - PAD.l - PAD.r) / n;
    return { lo, hi, step, vmax, x: (i: number) => PAD.l + step * (i + 0.5), y: (v: number) => PAD.t + (1 - (v - lo) / (hi - lo)) * ph, ph,
             ticks: [0, 1, 2, 3, 4].map((k) => lo + ((hi - lo) * k) / 4) };
  }, [s, n, lines]);
  if (n < 5) return <div className="sub">Not enough candles to draw this chart.</div>;
  const { x, y, step } = g, bw = Math.max(1.5, step * 0.62), vTop = H - PAD.b - VH;
  const inRange = (v?: number | null) => v != null && v >= g.lo && v <= g.hi;
  const line = (vals: (number | null)[]) => vals.map((v, i) => (v == null || !inRange(v) ? null : `${x(i).toFixed(1)},${y(v).toFixed(1)}`)).reduce<string[]>((acc, p) => { if (p) acc.push((acc.length ? "L" : "M") + p); return acc; }, []).join(" ");
  const h = hov ?? n - 1;
  const move = (e: React.PointerEvent<SVGSVGElement>) => { const r = e.currentTarget.getBoundingClientRect(); setHov(Math.max(0, Math.min(n - 1, Math.floor(((e.clientX - r.left) / r.width * W - PAD.l) / step)))); };
  const hz = (v: number, label: string, color: string) => inRange(v) && <g key={label}><line x1={PAD.l} x2={W - PAD.r} y1={y(v)} y2={y(v)} stroke={color} strokeDasharray="5 4" /><text x={W - PAD.r + 4} y={y(v) + 4} fill={color} style={{ fontSize: 10 }}>{label} {Math.round(v).toLocaleString("en-IN")}</text></g>;
  const up = s.c[h] >= s.o[h];
  return (
    <div className="chart-wrap">
      <div className="small" style={{ minHeight: 20 }} aria-live="polite">
        <b>{s.dates[h]}</b> · O {fmt(s.o[h])} · H {fmt(s.h[h])} · L {fmt(s.l[h])} · <span className={up ? "good" : "bad"}>C {fmt(s.c[h])}</span> · Vol {s.v[h].toLocaleString("en-IN")}
      </div>
      <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Candlestick chart of ${n} ${unit}. Hover for each candle's values.`} onPointerMove={move} onPointerLeave={() => setHov(null)}>
        {g.ticks.map((t) => <g key={t}><line x1={PAD.l} x2={W - PAD.r} y1={y(t)} y2={y(t)} stroke="var(--row)" /><text x={W - PAD.r + 4} y={y(t) + 4} style={{ fontSize: 10 }} fill="var(--mu)">{Math.round(t).toLocaleString("en-IN")}</text></g>)}
        {hz(support as number, "Support", "var(--good)")}{hz(resistance as number, "Resistance", "var(--bad)")}{level != null && hz(level, levelLabel ?? "Level", "var(--ac2)")}
        {lines.map((l) => hz(l.value, l.label, l.color))}
        {(s.swings ?? []).length > 1 && <path d={(s.swings as Any[]).map((p, k) => `${k ? "L" : "M"}${x(p.i).toFixed(1)},${y(p.price).toFixed(1)}`).join(" ")} fill="none" stroke="var(--mu)" strokeWidth="1" strokeDasharray="2 3" opacity="0.8" />}
        {(s.ma as Any[]).map((m, k) => <path key={m.name} d={line(m.values)} fill="none" stroke={k ? "var(--ac2)" : "var(--warn)"} strokeWidth="1.5" />)}
        {s.c.map((c: number, i: number) => {
          const o = s.o[i], col = c >= o ? "var(--good)" : "var(--bad)";
          return <g key={i}><line x1={x(i)} x2={x(i)} y1={y(s.h[i])} y2={y(s.l[i])} stroke={col} /><rect x={x(i) - bw / 2} y={y(Math.max(o, c))} width={bw} height={Math.max(1, Math.abs(y(o) - y(c)))} fill={col} />
            <rect x={x(i) - bw / 2} y={vTop + VH - (s.v[i] / g.vmax) * VH} width={bw} height={(s.v[i] / g.vmax) * VH} fill={col} opacity="0.35" /></g>;
        })}
        {(s.markers as Any[]).map((m, k) => {
          const bull = m.bias === "bull", bear = m.bias === "bear", cx = x(m.i), cy = bear ? y(s.h[m.i]) - 9 : y(s.l[m.i]) + 9;
          return <g key={k}><title>{m.name}</title>{bear ? <path d={`M${cx - 5},${cy - 4} L${cx + 5},${cy - 4} L${cx},${cy + 5} Z`} fill="var(--bad)" /> : bull ? <path d={`M${cx - 5},${cy + 4} L${cx + 5},${cy + 4} L${cx},${cy - 5} Z`} fill="var(--good)" /> : <circle cx={cx} cy={cy} r="4" fill="var(--ac2)" />}</g>;
        })}
        <line x1={x(h)} x2={x(h)} y1={PAD.t} y2={H - PAD.b} stroke="var(--mu)" opacity="0.6" />
        <text x={PAD.l} y={H - 5} style={{ fontSize: 10 }} fill="var(--mu)">{s.dates[0]}</text><text x={W - PAD.r} y={H - 5} textAnchor="end" style={{ fontSize: 10 }} fill="var(--mu)">{s.dates[n - 1]}</text>
      </svg>
      <div className="legend" style={{ marginTop: 0 }}>
        {(s.ma as Any[]).map((m, k) => <span key={m.name}><i style={{ background: k ? "var(--ac2)" : "var(--warn)" }} />{m.name}</span>)}
        <span>▲ candlestick pattern</span><span>┄ swing highs and lows</span><span>Bars at the bottom: volume</span>
      </div>
    </div>
  );
}
