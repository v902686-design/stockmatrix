import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { StockSearch } from "../components/StockSearch";
import { CallPill, Card, ErrorNote, Loading, Notice, Ring, ScoreLegend, Segmented, Table } from "../components/ui";
import { money } from "../format";
import { useLoad, useRemembered } from "../hooks";
import type { Any, WatchList } from "../types";

function MiniRange({ lo, hi, px }: { lo: number | null; hi: number | null; px: number | null }) {
  if (lo == null || hi == null || px == null || hi <= lo) return <span className="sub">n/a</span>;
  const p = Math.min(1, Math.max(0, (px - lo) / (hi - lo)));
  return <div style={{ minWidth: 110 }}><div className="range" style={{ margin: "8px 0 2px" }}><i style={{ left: `calc(${p * 100}% - 2px)` }} /></div><div className="row between small mu"><span>{Math.round(lo)}</span><span>{Math.round(hi)}</span></div></div>;
}

export function WatchlistPage() {
  const { vis, me } = useAuth();
  const nav = useNavigate();
  const lists = useLoad(() => api.get<{ lists: WatchList[]; stocks_max: number; lists_max: number }>("/watchlists"), []);
  const [active, setActive] = useRemembered<number>("wl_active", 0);
  const ls = lists.data?.lists ?? [];
  const cur = ls.find((l) => l.id === active) ?? ls[0];
  const [tick, setTick] = useState(0), [force, setForce] = useState(false);
  const stocks = useLoad(() => api.get<{ stocks: Any[]; updated: number | null }>(`/watchlists/${cur!.id}/stocks`, { refresh: force }), [cur?.id, tick], !!cur);
  const [msg, setMsg] = useState<string | null>(null), [name, setName] = useState(""), [ren, setRen] = useState(""), [sure, setSure] = useState(false), [manage, setManage] = useState(false);
  const act = async (fn: () => Promise<unknown>, after?: () => void) => { setMsg(null); try { await fn(); after?.(); } catch (e) { setMsg(e instanceof Error ? e.message : "Something went wrong."); } };
  if (lists.loading && !lists.data) return <Loading rows={4} />;
  if (lists.error) return <ErrorNote error={lists.error} retry={lists.reload} />;
  const upd = stocks.data?.updated;
  const cols = { price: vis("watch.price"), fund: vis("watch.fundamental"), tech: vis("watch.technical"), call: vis("watch.call") };
  return (
    <div className="stack">
      <div className="row between"><h1 className="h1">Watchlists</h1>{vis("watch.manage") && <button className="btn" onClick={() => { setManage(!manage); setRen(cur?.name ?? ""); }} aria-expanded={manage}>Manage watchlists</button>}</div>
      {ls.length > 0 && <Segmented label="Watchlist" items={ls.map((l) => `${l.name} (${l.count})`)} value={cur ? `${cur.name} (${cur.count})` : ""} onChange={(v) => setActive(ls[ls.map((l) => `${l.name} (${l.count})`).indexOf(v)].id)} />}
      {manage && cur && (
        <Card title="Manage watchlists">
          <div className="grid g3" style={{ alignItems: "end" }}>
            <div className="stack"><label className="field">New watchlist<input value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Defence stocks" maxLength={30} /></label>
              <button className="btn" onClick={() => act(async () => { const r = await api.post<{ id: number }>("/watchlists", { name }); setActive(r.id); setName(""); lists.reload(); })}>Create</button></div>
            <div className="stack"><label className="field">Rename this watchlist<input value={ren} onChange={(e) => setRen(e.target.value)} maxLength={30} /></label>
              <button className="btn" onClick={() => act(() => api.patch(`/watchlists/${cur.id}`, { name: ren }), lists.reload)}>Rename</button></div>
            <div className="stack"><label className="check"><input type="checkbox" checked={sure} onChange={(e) => setSure(e.target.checked)} /> Delete “{cur.name}” and its {cur.count} stocks</label>
              <button className="btn danger" disabled={!sure} onClick={() => act(() => api.del(`/watchlists/${cur.id}`), () => { setSure(false); setActive(0); lists.reload(); })}>Delete watchlist</button></div>
          </div>
        </Card>)}
      {vis("watch.add") && cur && <div className="row" style={{ alignItems: "stretch" }}><StockSearch placeholder="Search a stock to add, by company name or symbol" onPick={(s) => act(() => api.post(`/watchlists/${cur.id}/stocks`, { symbol: s }), () => { lists.reload(); setTick((t) => t + 1); })} /></div>}
      {msg && <Notice tone="warn">{msg}</Notice>}
      <Card>
        {!cur ? null : stocks.loading && !stocks.data ? <Loading rows={4} /> : stocks.error ? <ErrorNote error={stocks.error} retry={stocks.reload} /> : (stocks.data?.stocks.length ?? 0) === 0 ? <div className="sub">Nothing here yet. Search for a stock above, or analyze one and press the ☆ star.</div> : (
          <Table head={[{ label: "Stock" }, ...(cols.price ? [{ label: "Price", num: true }, { label: "52-week range" }] : []), ...(cols.fund ? [{ label: "Fundamental" }] : []), ...(cols.tech ? [{ label: "Technical" }] : []), ...(cols.call ? [{ label: "Call" }] : []), { label: "" }]}>
            {stocks.data!.stocks.map((s) => { const sn = s.snapshot; return (
              <tr key={s.symbol}>
                <td><button className="sym" onClick={() => nav(`/research/${s.symbol}`)} title={`Analyze ${s.symbol}`}>{s.symbol}</button>{sn?.name && <div className="sub">{sn.name}</div>}{s.rs != null && <div className="small" title="Relative strength rating: how this stock's 3, 6 and 12 month returns rank against every scanned stock (99 is the strongest)"><b className={s.rs >= 80 ? "good" : s.rs >= 50 ? "" : "bad"}>RS {s.rs}</b></div>}</td>
                {!sn ? <td colSpan={Number(cols.price) * 2 + Number(cols.fund) + Number(cols.tech) + Number(cols.call)} className="sub">Not available yet</td> : (<>
                  {cols.price && <><td className="num">{money(sn.price)}</td><td><MiniRange lo={sn.low52} hi={sn.high52} px={sn.price} /></td></>}
                  {cols.fund && <td><Ring pct={sn.fund_pct} size={38} stroke={4} /></td>}{cols.tech && <td><Ring pct={sn.tech_pct} size={38} stroke={4} /></td>}
                  {cols.call && <td>{sn.action ? <CallPill action={sn.action} small /> : null}</td>}</>)}
                <td className="right"><button className="btn link" aria-label={`Remove ${s.symbol} from this watchlist`} title="Remove" onClick={() => act(() => api.del(`/watchlists/${cur.id}/stocks/${s.symbol}`), () => { stocks.reload(); lists.reload(); })}>✕</button></td></tr>); })}
          </Table>)}
        <ScoreLegend />
        <div className="row between" style={{ marginTop: 8 }}>
          <span className="sub">Prices and scores are refreshed after the market closes (about 15:45 IST).{upd ? ` Last updated ${new Date(upd * 1000).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", hour12: false })} IST.` : ""}</span>
          {cur && cur.count > 0 && vis("watch.refresh") && <button className="btn" onClick={() => { setForce(true); setTick((t) => t + 1); }}>Refresh now</button>}
        </div>
      </Card>
      <div className="sub">Each list holds up to {me?.watchlist_max ?? 25} stocks, and you can keep up to {lists.data?.lists_max ?? 5} lists.</div>
    </div>
  );
}
