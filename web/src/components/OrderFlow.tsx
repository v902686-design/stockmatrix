import { useState } from "react";
import { api } from "../api";
import { useLoad } from "../hooks";
import type { Any } from "../types";
import { Card, ErrorNote, Loading, Notice, Segmented } from "./ui";

const RANGES: Record<string, string> = { Today: "today", "5 days": "5d", "20 days": "20d" };
const BARS: Record<string, number> = { "5 min": 5, "15 min": 15, "1 min": 1 };
const f2 = (x: number | null | undefined) => (x == null ? "n/a" : x.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 }));
const k = (x: number) => (Math.abs(x) >= 1e5 ? `${(x / 1e5).toFixed(1)}L` : Math.abs(x) >= 1e3 ? `${(x / 1e3).toFixed(1)}k` : `${Math.round(x)}`);

/** Volume profile as horizontal bars: value area shaded, POC, VAH / VAL, HVN and LVN marks, today's price. */
function Profile({ p, price, prev }: { p: Any; price: number; prev?: Any }) {
  const lv: Any[] = p.levels, W = 300, H = Math.max(260, Math.min(560, lv.length * 5)), padL = 66;
  const lo = lv[0].price, hi = lv[lv.length - 1].price + p.step, max = Math.max(...lv.map((x) => x.vol)) || 1;
  const y = (px: number) => H - ((px - lo) / (hi - lo)) * H, rowH = Math.max(1, H / lv.length - 0.5);
  const line = (px: number, cls: string, label: string) => px >= lo && px <= hi && <g key={label}><line x1={padL} x2={padL + W} y1={y(px)} y2={y(px)} className={cls} /><text x={padL - 6} y={y(px) + 4} textAnchor="end" className={`vp-lbl ${cls}`}>{label}</text></g>;
  return (
    <svg viewBox={`0 0 ${padL + W + 70} ${H + 4}`} className="vp" role="img" aria-label={`Volume profile: POC ${f2(p.poc)}, value area ${f2(p.val)} to ${f2(p.vah)}`}>
      <rect x={padL} y={y(p.vah + p.step)} width={W} height={y(p.val) - y(p.vah + p.step)} className="vp-va" />
      {lv.map((r) => <rect key={r.price} x={padL} y={y(r.price + p.step)} width={(r.vol / max) * W} height={rowH}
        className={r.price === p.poc ? "vp-bar poc" : r.price >= p.val && r.price <= p.vah ? "vp-bar in" : "vp-bar"} />)}
      {line(p.vah + p.step, "vp-edge", `VAH ${f2(p.vah)}`)}{line(p.val, "vp-edge", `VAL ${f2(p.val)}`)}{line(p.poc + p.step / 2, "vp-poc", `POC ${f2(p.poc)}`)}
      {line(price, "vp-px", `${f2(price)}`)}
      {prev && line(prev.poc + p.step / 2, "vp-prev", `prev POC`)}
      {p.hvn.map((n: Any) => <text key={`h${n.price}`} x={padL + W + 6} y={y(n.price + p.step / 2) + 4} className="vp-node good">HVN {f2(n.price)}</text>)}
      {p.lvn.map((n: Any) => <text key={`l${n.price}`} x={padL + W + 6} y={y(n.price + p.step / 2) + 4} className="vp-node warn">LVN {f2(n.price)}</text>)}
    </svg>
  );
}

/** Bar delta (columns) and cumulative delta (line) for the session. */
function Delta({ bars }: { bars: Any[] }) {
  const W = 640, H = 120, n = bars.length, bw = W / Math.max(n, 1);
  const m = Math.max(...bars.map((b) => Math.abs(b.delta)), 1), cm = Math.max(...bars.map((b) => Math.abs(b.cum_delta)), 1);
  const cy = (v: number) => H / 2 - (v / cm) * (H / 2 - 4);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="vp" role="img" aria-label="Delta per bar and cumulative delta">
      <line x1={0} x2={W} y1={H / 2} y2={H / 2} className="vp-edge" />
      {bars.map((b, i) => <rect key={b.t} x={i * bw + 1} width={Math.max(1, bw - 2)} y={b.delta >= 0 ? H / 2 - (b.delta / m) * (H / 2 - 4) : H / 2} height={Math.abs(b.delta / m) * (H / 2 - 4)}
        className={`${b.delta >= 0 ? "dl-up" : "dl-dn"}${b.mode === "estimate" ? " est" : ""}`}><title>{`${b.t} delta ${k(b.delta)}`}</title></rect>)}
      <polyline fill="none" className="vp-cum" points={bars.map((b, i) => `${i * bw + bw / 2},${cy(b.cum_delta)}`).join(" ")} />
    </svg>
  );
}

/** Footprint: the last bars as columns, price rows high to low, "sold at bid × bought at ask" per cell, imbalances coloured, POC bold. */
function Footprint({ bars }: { bars: Any[] }) {
  const prices = Array.from(new Set(bars.flatMap((b) => b.rows.map((r: Any) => r.price)))).sort((a, b) => b - a);
  const cell = (b: Any, px: number) => b.rows.find((r: Any) => r.price === px);
  return (
    <div className="fp-wrap"><table className="fp">
      <thead><tr><th>Price</th>{bars.map((b) => <th key={b.t}>{b.t.slice(11)}<div className={`sub ${b.delta >= 0 ? "good" : "bad"}`}>Δ {k(b.delta)}</div>{b.mode === "estimate" && <div className="sub">est.</div>}</th>)}</tr></thead>
      <tbody>{prices.map((px) => <tr key={px}><td className="fp-px">{f2(px)}</td>{bars.map((b) => { const r = cell(b, px); return (
        <td key={b.t} className={!r ? "fp-empty" : `${r.price === b.poc ? "fp-poc " : ""}${r.buy_imb ? "fp-bi " : ""}${r.sell_imb ? "fp-si" : ""}`}>
          {r ? <><span className="bad">{k(r.sell)}</span> × <span className="good">{k(r.buy)}</span></> : ""}</td>); })}</tr>)}</tbody>
    </table></div>
  );
}

export function OrderFlow({ symbol, record = true }: { symbol: string; record?: boolean }) {
  const [rng, setRng] = useState("Today"), [bar, setBar] = useState("5 min");
  const l = useLoad(() => api.get<Any>("/planner/orderflow", { symbol, range: RANGES[rng], bar: BARS[bar] }), [symbol, rng, bar]);
  const [msg, setMsg] = useState(""), [err, setErr] = useState<unknown>(null);
  const rec = () => api.post<Any>("/planner/orderflow/record", { symbol }).then((r) => setMsg(r.message)).catch(setErr);
  if (l.loading && !l.data) return <Loading rows={6} />;
  if (l.error) return <ErrorNote error={l.error} retry={l.reload} />;
  const d = l.data!;
  if (!d?.profile) return <Notice tone="info">No intraday volume for this stock yet.</Notice>;
  const recent = d.bars.slice(-6), live = d.mode !== "estimate";
  return (
    <div className="stack">
      <div className="row between" style={{ flexWrap: "wrap", gap: 8 }}>
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}><Segmented label="Profile range" items={Object.keys(RANGES)} value={rng} onChange={setRng} />
          <Segmented label="Footprint bar" items={Object.keys(BARS)} value={bar} onChange={setBar} /></div>
        <button className="btn" onClick={l.reload}>Refresh</button>
      </div>
      <Notice tone={live ? "good" : "info"}>
        {d.mode === "live" ? `Live order flow, recorded from the Upstox feed: ${d.recording?.session?.prints?.toLocaleString("en-IN") ?? 0} prints this session.`
          : d.mode === "mixed" ? `Live from ${String(d.live_from).slice(11)}; earlier bars are estimated from 1-minute candles.`
          : "Estimated from 1-minute candles: delta is approximate, and imbalances, absorption and exhaustion need live data."}
        {!d.recording?.listed && record && <> <button className="btn primary" style={{ marginLeft: 8 }} onClick={rec}>Record this stock live</button></>}
        {d.recording?.listed && !live && " This stock is on the recording list: live data appears while the recorder runs (market hours)."}
        {msg && <div className="sub">{msg}</div>}{err ? <ErrorNote error={err} /> : null}
      </Notice>
      <div className="grid g2">
        <Card title={`Volume profile · ${rng.toLowerCase()}`} sub={`${d.profile.sessions} session${d.profile.sessions > 1 ? "s" : ""} · rows of Rs ${d.profile.step} · as of ${d.as_of}`}>
          <Profile p={d.profile} price={d.price} prev={d.prev} />
          <div className="sub">POC {f2(d.profile.poc)} · value area {f2(d.profile.val)}–{f2(d.profile.vah)} (70% of volume){d.prev ? ` · previous session POC ${f2(d.prev.poc)}, value ${f2(d.prev.val)}–${f2(d.prev.vah)}` : ""}</div>
        </Card>
        <Card title="Reading" sub={`Price is ${d.reading.position}`}>
          <ul className="air-list">{d.reading.lines.map((x: string) => <li key={x}>{x}</li>)}{d.summary.map((x: string) => <li key={x}>{x}</li>)}</ul>
          <div style={{ marginTop: 10 }}><b>Signals this session</b>
            {d.signals.length ? <ul className="air-list" style={{ marginTop: 6 }}>{[...d.signals].reverse().slice(0, 10).map((s: Any, i: number) =>
              <li key={i}><span className={s.bias === "bull" ? "good" : "bad"}>{s.title}</span> <span className="sub">{s.t.slice(11)}{s.mode === "estimate" ? " · estimate" : ""}</span><div className="sub">{s.text}</div></li>)}</ul>
              : <div className="sub">None yet{live ? "." : ": stacked imbalance, absorption and exhaustion need live data."}</div>}
          </div>
        </Card>
      </div>
      <Card title="Delta" sub="Columns: buying minus selling in each bar. Line: the running total (cumulative delta). Faded columns are estimates."><Delta bars={d.bars} /></Card>
      <Card title="Footprint · last bars" sub="Each cell: volume sold at the bid × bought at the ask. Green cell = buy imbalance (3x the selling one row lower), red = sell imbalance. Bold = the bar's POC.">
        <Footprint bars={recent} />
      </Card>
      <div className="sub">Built from Upstox data. Live prints are snapshots of the exchange feed classified by the quote rule; a snapshot can hold several trades. A reading of market activity, not a forecast or advice.</div>
    </div>
  );
}
