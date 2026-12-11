import { useId, type ReactNode } from "react";
import { ApiError } from "../api";
import { useAdvisory } from "../auth";
import { band, callTone, type Tone } from "../format";
import type { Check, Tile } from "../types";

export function Logo({ size = 30 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 48 48" role="img" aria-label="StockMatrix mark" style={{ flex: "none" }}>
      <rect width="48" height="48" rx="12" fill="var(--ac)" />
      <rect x="9" y="30" width="8" height="8" rx="2" fill="var(--on-ac)" />
      <rect x="20" y="30" width="8" height="8" rx="2" fill="var(--on-ac)" />
      <rect x="20" y="19" width="8" height="8" rx="2" fill="var(--on-ac)" />
      <rect x="31" y="30" width="8" height="8" rx="2" fill="var(--on-ac)" opacity=".62" />
      <rect x="31" y="19" width="8" height="8" rx="2" fill="var(--on-ac)" opacity=".62" />
      <rect x="31" y="8" width="8" height="8" rx="2" fill="var(--on-ac)" opacity=".62" />
    </svg>
  );
}
export const Wordmark = ({ size = 30 }: { size?: number }) => (
  <span className="brand" style={{ fontSize: size * 0.78 }}><Logo size={size} /><span><span className="w1">Stock</span><span className="w2">Matrix</span></span></span>
);

export const Spinner = ({ label = "Loading" }: { label?: string }) => <span className="spin" role="status" aria-label={label} />;

export function Loading({ rows = 3 }: { rows?: number }) {
  return <div className="stack" aria-busy="true" aria-label="Loading">{Array.from({ length: rows }, (_, i) => <div key={i} className="skeleton" style={{ height: i === 0 ? 28 : 18, width: `${100 - i * 12}%` }} />)}</div>;
}

export function Notice({ tone = "info", children }: { tone?: "info" | "warn" | "bad" | "good"; children: ReactNode }) {
  return <div className={`note ${tone}`} role={tone === "bad" ? "alert" : "status"}>{children}</div>;
}

export function ErrorNote({ error, retry }: { error: unknown; retry?: () => void }) {
  const msg = error instanceof ApiError || error instanceof Error ? error.message : "Something went wrong.";
  return <Notice tone="bad"><div className="row between"><span>{msg}</span>{retry && <button className="btn link" onClick={retry}>Try again</button>}</div></Notice>;
}

const LOOK_ICON: Record<string, string> = { trend: "↗", back: "↺", value: "◆" };
export const Card = ({ title, sub, right, children, className = "", look }: { title?: ReactNode; sub?: ReactNode; right?: ReactNode; children?: ReactNode; className?: string; look?: string }) => (
  <section className={`card ${look ? "grp grp-top" : ""} ${className}`} data-g={look}>
    {(title || right) && <div className="row between" style={{ marginBottom: 8 }}><div><h2 className={look ? "grp-h" : undefined}>{look && <span className="grp-ico" aria-hidden="true">{LOOK_ICON[look]}</span>}{title}</h2>{sub && <div className="sub">{sub}</div>}</div>{right}</div>}
    {children}
  </section>
);

export function Tiles({ items, cols = 4 }: { items: Tile[]; cols?: 2 | 3 | 4 | 5 }) {
  if (!items.length) return null;
  return <div className={`grid g${cols}`}>{items.map((t) => <div className="tile" key={t.label}><div className="tl">{t.label}</div><div className="tv">{t.value}</div>{t.sub && <div className="ts">{t.sub}</div>}</div>)}</div>;
}

export function Facts({ items }: { items: Tile[] }) {
  if (!items.length) return null;
  return <div className="facts">{items.map((t) => <div className="fact" key={t.label}><div className="fl">{t.label}</div><div className="fv">{t.value}</div>{t.sub && <div className="fs">{t.sub}</div>}</div>)}</div>;
}

export const CallPill = ({ action, small }: { action: string | null | undefined; small?: boolean }) => <span className={`call ${callTone(action)} ${small ? "sm" : ""}`}>{action || "N/A"}</span>;

/** Circular score gauge: arc length is the score, the colour follows the one app-wide band rule. */
export function Ring({ pct, size = 44, stroke = 5 }: { pct: number | null | undefined; size?: number; stroke?: number }) {
  const { tone } = band(pct), r = (size - stroke) / 2, c = 2 * Math.PI * r, v = pct == null ? 0 : Math.max(0, Math.min(100, pct));
  return (
    <span className="ring" style={{ width: size, height: size, ["--c" as string]: `var(--${tone === "muted" ? "mu" : tone})` }} role="img" aria-label={pct == null ? "Not available" : `${Math.round(v)} percent`}>
      <svg width={size} height={size}>
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--row)" strokeWidth={stroke} />
        {pct != null && <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--c)" strokeWidth={stroke} strokeLinecap="round" strokeDasharray={`${(v / 100) * c} ${c}`} transform={`rotate(-90 ${size / 2} ${size / 2})`} />}
      </svg>
      <b style={{ fontSize: Math.round(size * 0.3) }}>{pct == null ? "–" : Math.round(v)}</b>
    </span>
  );
}

export function ScorePanel({ title, pct, parts, note, }: { title: string; pct: number | null | undefined; parts: { name: string; points: number; max: number }[]; note?: string }) {
  const b = band(pct), words = useAdvisory();
  return (
    <Card>
      <div className="row" style={{ flexWrap: "nowrap" }}><Ring pct={pct} size={64} stroke={7} /><div><h2>{title}</h2>{words && <div className={`small ${b.tone}`} style={{ fontWeight: 700 }}>{b.word}</div>}</div></div>
      <div style={{ marginTop: 10 }}>
        {parts.map((p) => {
          const v = p.max ? (p.points / p.max) * 100 : 0, t = band(v).tone;
          return <div className="meter-row" key={p.name}><span>{p.name}</span><div className="meter" style={{ ["--c" as string]: `var(--${t === "muted" ? "mu" : t})` }}><i style={{ width: `${v}%` }} /></div><span className="mu small nowrap">{Math.round(p.points * 10) / 10}/{Math.round(p.max * 10) / 10}</span></div>;
        })}
      </div>
      {note && <div className="sub" style={{ marginTop: 8 }}>{note}</div>}
    </Card>
  );
}

const SYM: Record<string, string> = { PASS: "✓", PART: "~", FAIL: "✕", "N/A": "–", NONE: "○" };
export const StatusDot = ({ status }: { status: string }) => <span className={`st ${status === "N/A" ? "NA" : status}`} title={status} aria-label={status}>{SYM[status] ?? "–"}</span>;
export const StatusLegend = () => (
  <div className="legend"><span><i style={{ background: "var(--good)" }} />passed</span><span><i style={{ background: "var(--warn)" }} />partly</span><span><i style={{ background: "var(--bad)" }} />failed</span><span><i style={{ background: "var(--mu)" }} />not enough data</span><span><i style={{ background: "transparent", border: "1px solid var(--mu)" }} />no signal (not scored)</span></div>
);
export function ScoreLegend() {
  const words = useAdvisory();
  return (
  <div className="legend">{words
    ? <><span><i style={{ background: "var(--good)" }} />Strong 66–100</span><span><i style={{ background: "var(--warn)" }} />Mixed 40–65</span><span><i style={{ background: "var(--bad)" }} />Weak 0–39</span></>
    : <><span><i style={{ background: "var(--good)" }} />Higher score</span><span><i style={{ background: "var(--bad)" }} />Lower score</span></>}
    <span><i style={{ background: "var(--mu)" }} />Not enough data</span><span>Fundamental = business quality and value · Technical = price trend</span></div>
  );
}


export function CheckList({ checks, groupBy }: { checks: Check[]; groupBy?: "group" | "pillar" }) {
  const groups: Record<string, Check[]> = {};
  for (const c of checks) (groups[(groupBy && c[groupBy]) || ""] ??= []).push(c);
  return (
    <div>
      {Object.entries(groups).map(([g, list]) => (
        <div key={g} style={{ marginBottom: 10 }}>
          {g && <h3 className="small mu" style={{ textTransform: "uppercase", letterSpacing: ".05em", margin: "10px 0 2px" }}>{g}</h3>}
          {list.map((c) => (
            <div className="check-row" key={c.name + (c.key ?? "")}>
              <StatusDot status={c.status} />
              <div><div className="n">{c.name}</div>{(c.rule || c.detail) && <div className="d">{c.rule ?? c.detail}</div>}</div>
              <div className="right nowrap" style={{ fontWeight: 600 }}>{c.value ?? "n/a"}</div>
            </div>
          ))}
        </div>
      ))}
    </div>
  );
}

export function Segmented<T extends string>({ items, value, onChange, label }: { items: readonly T[]; value: T; onChange(v: T): void; label: string }) {
  return <div className="seg" role="tablist" aria-label={label}>{items.map((i) => <button key={i} role="tab" aria-selected={i === value} onClick={() => onChange(i)}>{i}</button>)}</div>;
}
export function Pills<T extends string>({ items, value, onChange, label }: { items: readonly { id: T; label: string }[]; value: T; onChange(v: T): void; label: string }) {
  return <div className="pills" role="group" aria-label={label}>{items.map((i) => <button key={i.id} aria-pressed={i.id === value} onClick={() => onChange(i.id)}>{i.label}</button>)}</div>;
}

export function RangeBar({ low, high, price, title = "52-week range (closing prices)" }: { low: number | null; high: number | null; price: number | null; title?: string }) {
  if (low == null || high == null || price == null || high <= low) return null;
  const pos = Math.min(1, Math.max(0, (price - low) / (high - low)));
  return (
    <div>
      <div className="sub">{title}</div>
      <div className="range" role="img" aria-label={`${Math.round(pos * 100)} percent of the 52-week range`}><i style={{ left: `calc(${pos * 100}% - 2px)` }} /></div>
      <div className="row between small mu"><span>Rs {low.toLocaleString("en-IN", { maximumFractionDigits: 0 })}</span><span>{Math.round(pos * 100)}% of range</span><span>Rs {high.toLocaleString("en-IN", { maximumFractionDigits: 0 })}</span></div>
    </div>
  );
}

export function PlanCard({ plan }: { plan: { title: string; basis: string; intro: string; steps: string[][] } | null }) {
  if (!plan) return null;
  return (
    <Card title={plan.title} sub={plan.basis}>
      <p style={{ margin: "0 0 4px" }}>{plan.intro}</p>
      {plan.steps.map(([t, x, tone], i) => <div className={`step ${tone}`} key={i}><span className="dot" /><div><div style={{ fontWeight: 600 }}>{t}</div><div className="sx">{x}</div></div></div>)}
      <div className="sub" style={{ marginTop: 8 }}>A mechanical plan from the numbers above, not personal advice.</div>
    </Card>
  );
}

export function Table({ head, children }: { head: { label: string; num?: boolean }[]; children: ReactNode }) {
  return <div className="scroll"><table className="tbl"><thead><tr>{head.map((h) => <th key={h.label} className={h.num ? "num" : ""}>{h.label}</th>)}</tr></thead><tbody>{children}</tbody></table></div>;
}

export function Field({ label, children }: { label: string; children: (id: string) => ReactNode }) {
  const id = useId();
  return <label className="field" htmlFor={id}>{label}{children(id)}</label>;
}

export const toneVar = (t: Tone) => `var(--${t === "muted" ? "mu" : t})`;

/** Plain-language notice for a stock with little price history (the API words it). */
export function HistoryNote({ note }: { note?: { level: "warn" | "info"; title: string; body: string } | null }) {
  if (!note) return null;
  return (
    <div className={`hist ${note.level}`} role="note">
      <span className="hist-ic" aria-hidden="true">⏳</span>
      <div><b>{note.title}</b><span>{note.body}</span></div>
    </div>
  );
}
