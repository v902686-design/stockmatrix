import { useState } from "react";
import { api } from "../api";
import { money } from "../format";
import { useDebounced, useLoad } from "../hooks";
import type { Any } from "../types";
import { Card, ErrorNote, Loading, Notice, Table, Tiles } from "./ui";

const clean = (s: string) => s.replace(/[^0-9.]/g, "");
const TONE: Record<string, string> = { High: "good", Medium: "warn", Low: "bad" };

/** One value on a line, with the cautious-to-optimistic spread as a faint band and the price as a dashed mark. */
function ValueBar({ cautious, value, optimistic, price }: { cautious: number; value: number; optimistic: number; price?: number | null }) {
  const lo = Math.min(cautious, price ?? cautious) * 0.9, hi = Math.max(optimistic, price ?? optimistic) * 1.1, at = (x: number) => `${((x - lo) / (hi - lo)) * 100}%`;
  return (
    <div role="img" aria-label={`Fair value ${money(value)}${price ? `, price ${money(price)}` : ""}`} style={{ position: "relative", height: 34, margin: "6px 0 2px" }}>
      <div style={{ position: "absolute", left: 0, right: 0, top: 15, height: 4, borderRadius: 2, background: "var(--bd)" }} />
      <div style={{ position: "absolute", left: at(cautious), width: `calc(${at(optimistic)} - ${at(cautious)})`, top: 11, height: 12, borderRadius: 6, background: "var(--ac)", opacity: 0.25 }} />
      <div style={{ position: "absolute", left: at(value), top: 8, width: 3, height: 18, marginLeft: -1, borderRadius: 2, background: "var(--ac)" }} title={`Fair value ${money(value)}`} />
      {price != null && <div style={{ position: "absolute", left: at(price), top: 2, width: 0, height: 30, borderLeft: "2px dashed var(--tx)" }} title={`Price ${money(price)}`}><span className="small" style={{ position: "absolute", top: -14, left: -22, whiteSpace: "nowrap" }}>Price</span></div>}
    </div>
  );
}

function Result({ fv, label }: { fv: Any; label?: string }) {
  const b = fv.base, gap = fv.price_vs_value_pct;
  const where = fv.position === "below" ? "below" : fv.position === "above" ? "above" : "near";
  return (
    <div className="stack">
      <div className="row between" style={{ alignItems: "baseline" }}>
        <div><div className="sub">{label ?? "Fair value per share"}</div><div style={{ fontSize: "1.7rem", fontWeight: 800 }}>{money(b.value)}</div>
          <div className="sub">If things go worse {money(b.cautious)} · if they go better {money(b.optimistic)}</div></div>
        <div className={`${TONE[b.confidence] ?? "mu"} nowrap`} style={{ fontWeight: 700 }}>{b.confidence} confidence</div>
      </div>
      {fv.price != null && <>
        <ValueBar cautious={b.cautious} value={b.value} optimistic={b.optimistic} price={fv.price} />
        <div>{gap != null && Math.abs(gap) >= 0.5 ? `Price ${money(fv.price)} is ${Math.abs(gap).toFixed(0)}% ${gap >= 0 ? "above" : "below"} fair value` : `Price ${money(fv.price)} is at fair value`}{where === "near" && Math.abs(gap ?? 0) >= 0.5 ? " (within the 10% band)" : ""}.</div>
      </>}
    </div>
  );
}

/** What-if: the same inputs with your own cost of equity, return on equity and terminal growth.  Admin and Premium only (the API refuses everyone else). */
function WhatIf({ symbol, exchange, basis, base }: { symbol: string; exchange: string; basis: string; base: Any }) {
  const [rate, setRate] = useState("12.5"), [roe, setRoe] = useState(""), [terminal, setTerminal] = useState("5");
  const q = useDebounced({ rate, roe, terminal }, 400);
  const dirty = q.rate !== "12.5" || q.roe !== "" || q.terminal !== "5";
  const res = useLoad(() => api.get<Any>(`/stocks/${encodeURIComponent(symbol)}/fair-value`, { exchange, basis, rate: Number(q.rate), terminal: Number(q.terminal), ...(q.roe !== "" ? { roe: Number(q.roe) } : {}) }),
    [symbol, q.rate, q.roe, q.terminal], dirty && Number(q.rate) > 0);
  const delta = res.data ? (res.data.base.value / base.value - 1) * 100 : null;
  return (
    <div className="stack">
      <div className="sub">What if? Change the assumptions and see the value move. The return on equity is blank by default: the value uses {base.roe_used != null ? `${base.roe_used}%` : "the company's"} (see the table above).</div>
      <div className="row" style={{ alignItems: "flex-end" }}>
        <label className="field">Cost of equity (%)<input inputMode="decimal" value={rate} onChange={(e) => setRate(clean(e.target.value))} style={{ maxWidth: 110 }} /></label>
        <label className="field">Return on equity (%)<input inputMode="decimal" value={roe} placeholder="auto" onChange={(e) => setRoe(clean(e.target.value))} style={{ maxWidth: 110 }} /></label>
        <label className="field">Terminal growth (%)<input inputMode="decimal" value={terminal} onChange={(e) => setTerminal(clean(e.target.value))} style={{ maxWidth: 110 }} /></label>
        {dirty && <button className="btn" onClick={() => { setRate("12.5"); setRoe(""); setTerminal("5"); }}>Reset</button>}
      </div>
      {dirty && (res.error ? <ErrorNote error={res.error} retry={res.reload} /> : res.data ? <>
        <Result fv={res.data} label="With your assumptions" />
        {delta != null && <div className="sub">{delta >= 0 ? "+" : ""}{delta.toFixed(0)}% against the value above.</div>}
      </> : <Loading rows={2} />)}
    </div>
  );
}

export function FairValueCard({ fv, symbol, exchange, basis, advisory }: { fv: Any; symbol: string; exchange: string; basis: string; advisory: boolean }) {
  if (!fv) return null;
  if (fv.facts) {                                                       // a Standard account an admin has switched this on for: the multiples, nothing more
    const f = fv.facts;
    return <Card title="Valuation multiples" sub="How the price compares with earnings, as reported."><Tiles cols={3} items={[
      ...(f.pe != null ? [{ label: "P/E now", value: f.pe.toFixed(1), sub: "" }] : []),
      ...(f.sector_pe != null ? [{ label: "Sector P/E", value: f.sector_pe.toFixed(1), sub: "" }] : []),
      ...(f.own_median_pe != null ? [{ label: `Own median P/E${f.own_years ? ` (${f.own_years}-yr)` : ""}`, value: f.own_median_pe.toFixed(1), sub: "" }] : [])]} /></Card>;
  }
  if (!fv.base) return <Card title="Fair value"><Notice tone="info">{fv.reason || "No estimate could be worked out for this company."}</Notice></Card>;
  const b = fv.base;
  return (
    <Card title="Fair value" sub={b.kind_label ?? "A model estimate, not a price target."}>
      <div className="stack">
        <Result fv={fv} />
        <details>
          <summary style={{ cursor: "pointer", fontWeight: 600 }}>How this value is worked out</summary>
          <div className="stack" style={{ marginTop: 10 }}>
            <Table head={[{ label: "Method" }, { label: "Weight", num: true }, { label: "Value", num: true }, { label: "Based on" }]}>
              {b.methods.map((m: Any) => <tr key={m.id}><td><b>{m.name}</b></td><td className="num">{Math.round(m.weight * 100)}%</td><td className="num">{money(m.value)}</td><td className="sub">{m.note}</td></tr>)}
            </Table>
            {b.notes.map((n: string) => <Notice key={n} tone="warn">{n}</Notice>)}
            <div className="sub">A model estimate from stated assumptions, not a price target. </div>
            {advisory && <WhatIf symbol={symbol} exchange={exchange} basis={basis} base={b} />}
          </div>
        </details>
      </div>
    </Card>
  );
}
