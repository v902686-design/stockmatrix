import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { money } from "../format";
import { useDebounced, useLoad, useRemembered } from "../hooks";
import { Card, ErrorNote, Notice, Tiles } from "./ui";

interface Sized { quantity: number; position_value: number; position_pct: number; risk_amount: number; max_loss: number; per_share_risk: number; stop_pct: number;
  targets: { r: number; price: number; gain: number }[]; notes: string[] }

const clean = (s: string) => s.replace(/[^0-9.]/g, "");

/** Risk-first position sizing.  Entry and stop may arrive from a setup (the "Plan" link on the chart lists) or from the current price. */
export function SizeCard({ entry: entry0, stop: stop0, symbol, journal = false, shared }: { entry?: string; stop?: string; symbol?: string; journal?: boolean; shared?: { capital: string; risk: string; setCapital(v: string): void; setRisk(v: string): void } }) {
  const [capital0, setCapital0] = useRemembered<string>("size_capital", "500000");
  const [riskPct0, setRiskPct0] = useRemembered<string>("size_risk", "1");
  const capital = shared?.capital ?? capital0, riskPct = shared?.risk ?? riskPct0;
  const setCapital = shared?.setCapital ?? setCapital0, setRiskPct = shared?.setRisk ?? setRiskPct0;
  const [entry, setEntry] = useState(entry0 ?? ""), [stop, setStop] = useState(stop0 ?? "");
  const q = useDebounced({ capital, riskPct, entry, stop }, 350);
  const ready = [q.capital, q.riskPct, q.entry, q.stop].every((v) => Number(v) > 0);
  const res = useLoad(() => api.post<Sized>("/planner/size", { capital: Number(q.capital), risk_pct: Number(q.riskPct), entry: Number(q.entry), stop: Number(q.stop) }), [q.capital, q.riskPct, q.entry, q.stop], ready);
  const r = res.data;
  return (
    <Card title={shared ? "Position size for the chart setup you opened" : "Position size"} sub={shared ? `Entry and stop come from the Chart Setups list, so they can differ from the two triggers above. Capital and risk are the same as above.${symbol ? ` For ${symbol}.` : ""}` : `Decide what you can lose first; the quantity follows.${symbol ? ` For ${symbol}.` : ""}`}>
      <div className="row" style={{ alignItems: "flex-end" }}>
        <label className="field">Capital (Rs)<input inputMode="decimal" value={capital} onChange={(e) => setCapital(clean(e.target.value))} /></label>
        <label className="field">Risk per trade (%)<input inputMode="decimal" value={riskPct} onChange={(e) => setRiskPct(clean(e.target.value))} style={{ maxWidth: 110 }} /></label>
        <label className="field">Entry (Rs)<input inputMode="decimal" value={entry} onChange={(e) => setEntry(clean(e.target.value))} style={{ maxWidth: 140 }} /></label>
        <label className="field">Stop (Rs)<input inputMode="decimal" value={stop} onChange={(e) => setStop(clean(e.target.value))} style={{ maxWidth: 140 }} /></label>
      </div>
      <div style={{ marginTop: 12 }}>
        {!ready ? <div className="sub">Enter capital, risk, entry and stop to see the quantity.</div>
          : res.error && !r ? <ErrorNote error={res.error} retry={res.reload} />
          : r ? <div className="stack">
            <Tiles cols={5} items={[
              { label: "Quantity", value: r.quantity.toLocaleString("en-IN"), sub: `${money(r.position_value)} · ${r.position_pct.toFixed(0)}% of capital` },
              { label: "Loss if stopped", value: money(r.max_loss), sub: `${money(r.per_share_risk)} a share · stop ${r.stop_pct.toFixed(1)}% below` },
              ...r.targets.map((t) => ({ label: `${t.r}R target`, value: money(t.price), sub: `+${money(t.gain)}` })),
            ]} />
            {r.notes.map((n) => <Notice key={n} tone="warn">{n}</Notice>)}
            {journal && symbol && <Link className="btn" to={`/journal?symbol=${encodeURIComponent(symbol)}&entry=${q.entry}&stop=${q.stop}&qty=${r.quantity}`}>Record this trade in the journal</Link>}
          </div> : null}
      </div>
      <div className="sub" style={{ marginTop: 8 }}>Charges (brokerage, STT and others) are not included and lower every result a little. Reference arithmetic, not advice.</div>
    </Card>
  );
}
