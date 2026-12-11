import { useEffect, useState } from "react";
import { api } from "../api";
import { money } from "../format";
import { useLoad } from "../hooks";
import type { Any } from "../types";
import { Card, ErrorNote, Loading, Notice, Pills } from "./ui";

const TONE: Record<string, string> = { good: "good", warn: "warn", bad: "bad" };
const clean = (s: string) => s.replace(/[^0-9.]/g, "");

function Trigger({ t, n }: { t: Any; n: number }) {
  return (
    <div className="tile" style={{ textAlign: "left" }}>
      <div className="tl">Trigger {n}</div>
      <div className="tv" style={{ fontSize: "1.1rem" }}>{t.title}</div>
      <div className="stack" style={{ marginTop: 6 }}>
        <div><b>When:</b> {t.condition}</div>
        <div><b>Buy:</b> {t.entry_rule}</div>
        <div><b>Stop:</b> {t.stop_rule}</div>
        <div><b>Target:</b> {t.t1_rule}{t.t2_rule ? ` ${t.t2_rule}` : ""}</div>
        <div><b>Time stop:</b> {t.time_rule}</div>
        <div className="sub">Risk about {t.risk_pct}% · reward about {t.reward_pct}% to the first target{t.rr ? ` · ${t.rr}x` : ""}</div>
      </div>
    </div>
  );
}

function Holding({ h }: { h: Any }) {
  return (
    <div className="stack">
      <div className={`${TONE[h.tone]}`} style={{ fontSize: "1.4rem", fontWeight: 800 }}>{h.action}</div>
      {h.lines.map((l: string) => <div key={l}>{l}</div>)}
      <div className="grid g3">
        <div className="tile"><div className="tl">Stop</div><div className="tv">{h.stop == null ? "n/a" : money(h.stop)}</div><div className="ts">{h.stop_rule}</div></div>
        <div className="tile"><div className="tl">Trim near</div><div className="tv">{h.trim == null ? "none overhead" : money(h.trim)}</div><div className="ts">{h.trim_rule}</div></div>
        <div className="tile"><div className="tl">Add only on</div><div className="tv" style={{ fontSize: "1rem" }}>{h.add_rule ? "A breakout retest" : "n/a"}</div><div className="ts">{h.add_rule}</div></div>
      </div>
    </div>
  );
}

/** What to do today, and the two triggers to wait for, for a stock the person does or does not hold. */
export function EntryPlan({ symbol, exchange = "NSE", onPlan }: { symbol: string; exchange?: string; onPlan?: (d: Any | null) => void }) {
  const [mode, setMode] = useState<"none" | "hold">("none");
  const [months, setMonths] = useState<"1" | "3" | "6">("3");
  const [cost, setCost] = useState("");
  const avg = mode === "hold" && Number(cost) > 0 ? Number(cost) : undefined;
  const q = useLoad(() => api.get<Any>("/planner/entry-plan", { symbol, exchange, months, ...(avg ? { avg_cost: String(avg) } : {}) }), [symbol, exchange, months, avg]);
  const d = q.data;
  useEffect(() => { onPlan?.(d && !d.reason ? d : null); }, [d]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <Card title="Entry plan" sub="From the daily chart's support and resistance: what to do today and which two triggers to wait for.">
      <div className="stack">
        <div className="row" style={{ alignItems: "flex-end" }}>
          <Pills<"none" | "hold"> label="Position" value={mode} onChange={setMode} items={[{ id: "none", label: "Not holding" }, { id: "hold", label: "Holding" }]} />
          <Pills<"1" | "3" | "6"> label="Horizon" value={months} onChange={setMonths} items={[{ id: "1", label: "1 month" }, { id: "3", label: "3 months" }, { id: "6", label: "6 months" }]} />
          {mode === "hold" && <label className="field">Average cost (Rs)<input inputMode="decimal" value={cost} onChange={(e) => setCost(clean(e.target.value))} style={{ maxWidth: 120 }} /></label>}
        </div>
        {q.loading && !d && <Loading rows={4} />}
        {q.error && !d && <ErrorNote error={q.error} retry={q.reload} />}
        {d?.reason && <Notice>{d.reason}</Notice>}
        {d && !d.reason && (
          <div className="stack">
            {mode === "hold" && !d.holding && <Notice tone="info">Enter your average cost to see the hold / reduce view. The levels below are for a new entry.</Notice>}
            {mode === "hold" && d.holding && <Holding h={d.holding} />}
            {mode === "none" && <div>
              <div className={TONE[d.decision.tone]} style={{ fontSize: "1.6rem", fontWeight: 800 }}>{d.decision.action}</div>
              <div>{d.decision.headline}</div>
            </div>}
            <div className="grid g3">
              <div className="tile"><div className="tl">Resistance (above)</div><div className="tv">{d.resistance == null ? "none" : money(d.resistance)}</div><div className="ts">{d.up_pct == null ? "" : `${d.up_pct > 0 ? "+" : ""}${d.up_pct}% from ${money(d.price)}`}</div></div>
              <div className="tile"><div className="tl">Support (below)</div><div className="tv">{d.support == null ? "none" : money(d.support)}</div><div className="ts">{d.down_pct == null ? "" : `-${d.down_pct}%`}{d.support2 ? ` · next ${money(d.support2)} (-${d.down2_pct}%)` : ""}</div></div>
              <div className="tile"><div className="tl">Upside per 1 of downside</div><div className="tv">{d.rr == null ? "n/a" : `${d.rr}x`}</div><div className="ts">Weekly {String(d.lean.weekly).toLowerCase()} · daily {String(d.lean.daily).toLowerCase()}</div></div>
            </div>
            <ul style={{ margin: 0, paddingLeft: 18 }}>{d.decision.why.map((w: string) => <li key={w}>{w}</li>)}</ul>
            {d.triggers.length > 0 && <>
              <h3 className="h3" style={{ margin: "8px 0 0" }}>Your {months}-month entry plan: two triggers only</h3>
              <div className="grid g2">{d.triggers.map((t: Any, i: number) => <Trigger key={t.id} t={t} n={i + 1} />)}</div>
              <Notice tone="info">{d.skip_rule}</Notice>
            </>}
            <Card title="Summary">
              <div className="stack">{d.summary.map((l: string) => <div key={l}>{l}</div>)}</div>
              <div className="sub" style={{ marginTop: 8 }}>Price alerts to set: {d.alerts.map((a: Any) => `${a.label} at ${money(a.level)}`).join(" · ")}. (In-app alerts are not available yet, so set these in your broker's app.)</div>
            </Card>
            <div className="sub">{d.assumptions.join(" ")}</div>
          </div>
        )}
      </div>
    </Card>
  );
}
