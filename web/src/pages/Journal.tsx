import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../api";
import { Card, ErrorNote, Loading, Notice, Table, Tiles } from "../components/ui";
import { money, signed } from "../format";
import { useLoad } from "../hooks";
import type { Any } from "../types";

const clean = (s: string) => s.replace(/[^0-9.]/g, "");
const today = () => new Date().toISOString().slice(0, 10);

function Summary({ s }: { s: Any }) {
  if (s.win_rate == null) return <Notice>{s.note ?? "Close a trade to see your results."}</Notice>;
  return (
    <div className="stack">
      <Tiles cols={5} items={[
        { label: "Closed trades", value: String(s.closed), sub: `${s.open} open` },
        { label: "Win rate", value: `${s.win_rate}%`, sub: null },
        { label: "Average R", value: `${s.avg_r > 0 ? "+" : ""}${s.avg_r}R`, sub: s.avg_win_r != null && s.avg_loss_r != null ? `wins ${s.avg_win_r}R · losses ${s.avg_loss_r}R` : null },
        { label: "Profit factor", value: s.profit_factor == null ? "n/a" : String(s.profit_factor), sub: "gross gains ÷ gross losses" },
        { label: "Total result", value: money(s.total_pnl), sub: `open risk ${money(s.open_risk)}` },
      ]} />
      {s.note && <Notice tone="warn">{s.note}</Notice>}
      {s.by_setup?.length > 0 && <Table head={[{ label: "Setup" }, { label: "Trades", num: true }, { label: "Win rate", num: true }, { label: "Average R", num: true }, { label: "Result", num: true }]}>
        {s.by_setup.map((b: Any) => <tr key={b.setup}><td>{b.setup}</td><td className="num">{b.trades}</td><td className="num">{b.win_rate}%</td><td className="num">{b.avg_r}</td><td className="num">{money(b.pnl)}</td></tr>)}
      </Table>}
    </div>
  );
}

function NewTrade({ init, onDone }: { init: Record<string, string>; onDone: (d: Any) => void }) {
  const [f, setF] = useState({ symbol: init.symbol ?? "", side: "long", entry: init.entry ?? "", stop: init.stop ?? "", target: "", qty: init.qty ?? "", opened: today(), setup: init.setup ?? "", thesis: "" });
  const [err, setErr] = useState<string | null>(null), [busy, setBusy] = useState(false);
  const set = (k: string) => (e: { target: { value: string } }) => setF({ ...f, [k]: ["entry", "stop", "target", "qty"].includes(k) ? clean(e.target.value) : e.target.value });
  const submit = async () => {
    setBusy(true); setErr(null);
    try {
      const d = await api.post<Any>("/journal", { symbol: f.symbol, side: f.side, entry: Number(f.entry), stop: Number(f.stop), target: f.target ? Number(f.target) : null, qty: Number(f.qty), opened: f.opened, setup: f.setup, thesis: f.thesis });
      onDone(d);
    } catch (e) { setErr(e instanceof Error ? e.message : "Could not save the trade."); } finally { setBusy(false); }
  };
  return (
    <Card title="Record a trade" sub="Write the plan before the result: entry, stop, target and why. The stop gives the risk, and the result is measured against it.">
      <div className="row" style={{ alignItems: "flex-end" }}>
        <label className="field">Symbol<input value={f.symbol} onChange={set("symbol")} style={{ maxWidth: 120 }} /></label>
        <label className="field">Side<select value={f.side} onChange={set("side")}><option value="long">Long (buy)</option><option value="short">Short (sell)</option></select></label>
        <label className="field">Entry (Rs)<input inputMode="decimal" value={f.entry} onChange={set("entry")} style={{ maxWidth: 110 }} /></label>
        <label className="field">Stop (Rs)<input inputMode="decimal" value={f.stop} onChange={set("stop")} style={{ maxWidth: 110 }} /></label>
        <label className="field">Target (Rs, optional)<input inputMode="decimal" value={f.target} onChange={set("target")} style={{ maxWidth: 110 }} /></label>
        <label className="field">Quantity<input inputMode="numeric" value={f.qty} onChange={set("qty")} style={{ maxWidth: 90 }} /></label>
        <label className="field">Opened<input type="date" value={f.opened} max={today()} onChange={set("opened")} /></label>
      </div>
      <div className="row" style={{ alignItems: "flex-end", marginTop: 8 }}>
        <label className="field">Setup<input value={f.setup} onChange={set("setup")} maxLength={40} placeholder="e.g. Breakout, Order block" /></label>
        <label className="field grow">Why this trade<input value={f.thesis} onChange={set("thesis")} maxLength={500} placeholder="The reason, in a line" style={{ width: "100%" }} /></label>
        <button className="btn" onClick={submit} disabled={busy}>Save trade</button>
      </div>
      {err && <div style={{ marginTop: 8 }}><Notice tone="bad">{err}</Notice></div>}
    </Card>
  );
}

function CloseRow({ t, onDone }: { t: Any; onDone: (d: Any) => void }) {
  const [px, setPx] = useState(""), [note, setNote] = useState(""), [err, setErr] = useState<string | null>(null);
  const go = async () => { setErr(null); try { onDone(await api.post<Any>(`/journal/${t.id}/close`, { exit_price: Number(px), closed: today(), exit_note: note })); } catch (e) { setErr(e instanceof Error ? e.message : "Could not close."); } };
  return <div className="row" style={{ alignItems: "flex-end" }}>
    <label className="field">Exit price (Rs)<input aria-label={`Exit price for ${t.symbol}`} inputMode="decimal" value={px} onChange={(e) => setPx(clean(e.target.value))} style={{ maxWidth: 110 }} /></label>
    <label className="field grow">What happened<input value={note} onChange={(e) => setNote(e.target.value)} maxLength={500} placeholder="Optional: what you learned" style={{ width: "100%" }} /></label>
    <button className="btn" disabled={!(Number(px) > 0)} onClick={go}>Close trade</button>
    {err && <Notice tone="bad">{err}</Notice>}
  </div>;
}

export function JournalPage() {
  const [sp] = useSearchParams();
  const q = useLoad(() => api.get<Any>("/journal"), []);
  const [data, setData] = useState<Any | null>(null);
  const [closing, setClosing] = useState<number | null>(null);
  if (q.loading && !q.data) return <Loading rows={4} />;
  if (q.error && !q.data) return <ErrorNote error={q.error} retry={q.reload} />;
  const d = data ?? q.data!;
  const trades: Any[] = d.trades ?? [];
  const open = trades.filter((t) => t.status === "open"), closed = trades.filter((t) => t.status === "closed");
  const init = Object.fromEntries(["symbol", "entry", "stop", "qty", "setup"].map((k) => [k, sp.get(k) ?? ""]).filter(([, v]) => v));
  const remove = async (id: number) => setData(await api.del<Any>(`/journal/${id}`));
  return (
    <div className="stack">
      <h1 className="h1">Trade journal</h1>
      <Card title="Your results"><Summary s={d.summary} /></Card>
      <NewTrade key={JSON.stringify(init)} init={init} onDone={setData} />
      <Card title={`Open trades (${open.length})`}>
        {open.length === 0 ? <div className="sub">No open trades.</div> : <div className="stack">{open.map((t) => (
          <div key={t.id} className="stack" style={{ borderBottom: "1px solid var(--bd)", paddingBottom: 10 }}>
            <div className="row between"><div><b>{t.symbol}</b> <span className="chip">{t.side}</span> {t.setup && <span className="sub">{t.setup}</span>}</div>
              <div className="sub">opened {t.opened}</div></div>
            <div className="sub">Entry {money(t.entry)} · Stop {money(t.stop)}{t.target ? ` · Target ${money(t.target)}` : ""} · {t.qty} shares · risk {money(t.risk_amount)}{t.planned_rr ? ` · planned ${t.planned_rr}R` : ""}</div>
            {t.thesis && <div>{t.thesis}</div>}
            {closing === t.id ? <CloseRow t={t} onDone={(x) => { setData(x); setClosing(null); }} />
              : <div className="row"><button className="btn" onClick={() => setClosing(t.id)}>Close trade</button><button className="btn link" onClick={() => remove(t.id)}>Delete</button></div>}
          </div>))}</div>}
      </Card>
      <Card title={`Closed trades (${closed.length})`}>
        {closed.length === 0 ? <div className="sub">Nothing closed yet.</div> :
          <Table head={[{ label: "Stock" }, { label: "Side" }, { label: "Setup" }, { label: "Entry → exit", num: true }, { label: "R", num: true }, { label: "Result", num: true }, { label: "Closed" }, { label: "" }]}>
            {closed.map((t) => <tr key={t.id}><td><b>{t.symbol}</b></td><td>{t.side}</td><td>{t.setup || "—"}</td><td className="num">{money(t.entry)} → {money(t.exit_price)}</td>
              <td className={`num ${t.r >= 0 ? "good" : "bad"}`}>{signed(t.r, 2, "")}R</td><td className={`num ${t.pnl >= 0 ? "good" : "bad"}`}>{money(t.pnl)}</td><td>{t.closed}</td>
              <td><button className="btn link" onClick={() => remove(t.id)} aria-label={`Delete ${t.symbol} trade`}>Delete</button></td></tr>)}
          </Table>}
      </Card>
      <div className="sub">Your journal is private to your account. Results exclude brokerage, STT and other charges. A record for learning, not advice.</div>
    </div>
  );
}
