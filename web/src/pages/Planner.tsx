import { useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { LevelsChart, type Level } from "../components/charts";
import { ChartPanel } from "../components/ChartsTab";
import { DecisionCard, LongTermPlan, Triggers } from "../components/PlanSection";
import { OrderFlow } from "../components/OrderFlow";
import { resolveTrade, scorePct } from "../tradecall";
import { SizeCard } from "../components/SizeCard";
import { StockSearch } from "../components/StockSearch";
import { CallPill, Card, ErrorNote, Facts, Loading, Notice, PlanCard, Pills, Ring, Segmented, StatusDot, StatusLegend, Table, Tiles } from "../components/ui";
import { band, money, signed } from "../format";
import { useDebounced, useLoad, useRemembered } from "../hooks";
import type { Any } from "../types";

interface Options { horizons: { id: string; label: string; timeframe: string; plan_months?: number }[]; risk_profiles: { id: string; about: string }[]; defaults: { horizon: string; risk: string }; verdict_help: Record<string, string> }
type Zone = Any;
const PERIOD: Record<string, { t: string; c: string }> = { swing: { t: "Swing", c: "Days to weeks" }, positional: { t: "1–3 months", c: "Daily and weekly charts" }, quarterly: { t: "3–6 months", c: "Results and events" }, longterm: { t: "Long-term", c: "1 year and beyond" } };

function levelRows(z: Any): [string, string, number, number, number | null, string][] {
  const rows: [string, string, number, number, number | null, string][] = [];
  [...(z.trims ?? [])].reverse().forEach((t: Zone) => rows.push([t.label, "Trim", t.price, t.pct_vs_price, null, t.basis]));
  rows.push(["Price now", "Price", z.price, 0, null, ""]);
  (z.entries ?? []).forEach((e: Zone) => rows.push([e.label, "Buy zone", e.price, e.pct_vs_price, e.allocation_pct, e.basis]));
  rows.push([z.exit.label, "Full exit", z.exit.price, z.exit.pct_vs_price, null, z.exit.basis]);
  return rows;
}

function PlanResult({ out, compact, view }: { out: { result: Any; plan: any; hidden: string[] }; compact: boolean; view: string }) { // eslint-disable-line @typescript-eslint/no-explicit-any
  const { vis } = useAuth();
  const { data: opt } = useLoad(() => api.get<Options>("/planner/options"), []);
  const r = out.result, z = r.zones as Any;
  const rows = levelRows(z);
  const levels: Level[] = rows.filter((x) => x[1] !== "Price").map((x) => ({ label: x[0], kind: x[1] as Level["kind"], price: x[2] }));
  const f = r.fundamentals ?? {}, fn = (k: string, sfx = "") => (f[k] == null ? "n/a" : `${f[k]}${sfx}`);
  const facts = [
    { label: "Set-up score", value: r.score_pct == null ? "n/a" : `${Math.round(r.score_pct)}%`, sub: `${Math.round(r.coverage_pct)}% of checks had data` },
    { label: "Suggested max position", value: r.suggested_max_position_pct ? `${r.suggested_max_position_pct.toFixed(1)}% of capital` : "none", sub: r.suggested_max_position_pct ? "from risk profile x horizon" : "no position suggested" },
    { label: "Loss if exit line hit", value: z.max_loss_pct_of_position ? `${z.max_loss_pct_of_position.toFixed(1)}% of the position` : "n/a", sub: "at the full exit level" },
    { label: "Reward : risk", value: z.reward_risk ? `${z.reward_risk[0]} / ${z.reward_risk[1]}` : "n/a", sub: "first / second trim" }];
  return (
    <div className="stack">
      {!compact && <Card>
        <div className="hero"><div><div className="name">{r.symbol}</div><div className="sub">{r.horizon_label} · {r.risk_profile} profile</div></div><div className="px">{money(r.price)}</div>{vis("planner.call") && <CallPill action={r.verdict} />}</div>
        {vis("planner.call") && <p style={{ margin: "10px 0 0" }}>{opt?.verdict_help[r.verdict] ?? ""} {r.reason}</p>}
        <Facts items={facts} />
      </Card>}
      {!compact && <div className="sub">{r.timeframe} · latest candle {String(r.as_of).slice(0, 16)}{r.computed_at ? ` · updated ${String(r.computed_at).slice(11, 16)} IST` : ""}</div>}
      {(r.warnings ?? []).map((w: string) => <Notice tone="warn" key={w}>{w}</Notice>)}

      {view === "Signals" && <><div className="stack">
        <Notice tone="info">These checks make up the <b>set-up score</b>: {r.score_pct == null ? "no score could be worked out for this horizon" : `${scorePct(r.score_pct)} overall`}{r.thresholds ? ` (watch from ${r.thresholds.watch_pct}%, buy from ${r.thresholds.buy_pct}%)` : ""}. Each strategy gets its own score (the ring) and counts for the share shown under it. A pass counts fully, a partial half, a fail zero. A rule that did not fire (no signal) and a check with no data are left out, so they cannot drag the score down.{r.score_math ? <><br /><span className="sub">How {scorePct(r.score_pct)} is reached: {r.score_math}</span></> : null}</Notice><div className="grid g2">{(r.strategies ?? []).map((s: Any) => {
        const rated = (s.signals ?? []).filter((g: Any) => ["PASS", "PART", "FAIL"].includes(g.status)), ok = rated.filter((g: Any) => g.status === "PASS").length;
        return <Card key={s.name}><div className="row" style={{ flexWrap: "nowrap" }}><Ring pct={s.score_pct} size={46} /><div><b>{s.name}</b><div className="sub">{rated.length ? `${ok} of ${rated.length} checks pass` : "not scored: no signal or no data"}{s.score_pct == null ? "" : ` · ${band(s.score_pct).word[0]}${band(s.score_pct).word.slice(1).toLowerCase()}`}{s.share_pct ? ` · counts for ${s.share_pct}% of the score` : ""}</div></div></div>
          {(s.signals ?? []).map((g: Any) => <div className="check-row" key={g.name}><StatusDot status={g.status} /><div><div className="n">{g.name}</div><div className="d">{g.detail}</div></div><span /></div>)}</Card>;
      })}</div><StatusLegend /></div></>}

      {view === "Fundamentals" && <>{(Object.values(f).every((v) => v == null) ? <div className="sub">{["scalping", "intraday"].includes(r.horizon) ? `${r.horizon_label} is judged on price and volume only, so fundamentals are not used here. Open Stock Research for the fundamental analysis of this company.` : "Fundamental data could not be fetched for this stock right now, so the quality gate was not applied."}</div> : (
        <div className="stack"><Card><div className="row"><Ring pct={f.fund_pct} size={64} stroke={7} /><div><div className="sub">Fundamental score</div><b className={band(f.fund_pct).tone} style={{ fontSize: "1.2rem" }}>{band(f.fund_pct).word}</b><div className="sub">business quality and value</div></div></div></Card>
          <Tiles cols={3} items={[["P/E", fn("pe"), "Price vs yearly profit. Lower is cheaper."], ["PEG", fn("peg"), "P/E relative to growth. Under 1 is cheap for its growth."], ["ROE", fn("roe", "%"), "Profit earned on shareholders' money."], ["ROCE", fn("roce", "%"), "Profit earned on all capital used."], ["Debt / equity", fn("debt_to_equity"), "Borrowings vs own money. Lower is safer."], ["Earnings growth", fn("growth_pct", "% a year"), "Rate used for this verdict."], ["EPS growth 3y", fn("eps_cagr_3y", "%"), "Profit per share, 3-year average."], ["EPS growth 5y", fn("eps_cagr_5y", "%"), "Profit per share, 5-year average."], ["Profit growth 3y", fn("profit_cagr_3y", "%"), "Total profit, 3-year average."]].map(([label, value, sub]) => ({ label, value, sub }))} />
          {r.sector && <div className="sub">Sector: {r.sector}</div>}</div>))}</>}

      {view === "SIP plan" && r.sip && <>
        <div className="stack"><div className="grid g3"><div className="tile"><div className="tl">Current zone</div><div className="tv">{r.sip.current}</div><div className="ts">{r.sip.multiplier}x your normal SIP</div></div>
          <div className="tile"><div className="tl">From 52-week high</div><div className="tv">{signed(r.sip.drawdown_from_high_pct, 1)}</div></div><div className="tile"><div className="tl">vs 200-day average</div><div className="tv">{r.sip.vs_200dma_pct == null ? "n/a" : signed(r.sip.vs_200dma_pct, 1)}</div></div></div>
          {r.sip.this_month_amount != null && <Notice tone="good">This month's SIP at your base amount: {money(r.sip.this_month_amount)}</Notice>}
          <Table head={["Now", "Zone", "Multiplier", "When", "Amount"].map((h) => ({ label: h }))}>{r.sip.table.map((z2: Any) => <tr key={z2.zone}><td>{z2.current ? "◀" : ""}</td><td>{z2.zone}</td><td>{z2.multiplier}x</td><td className="sub">{z2.rule}</td><td>{z2.amount != null ? money(z2.amount) : ""}</td></tr>)}</Table>
          <div className="sub">Buy more when the stock is cheap versus its own trend, less when stretched. Add your monthly SIP amount to see rupee figures.</div></div></>}

      {view === "AI summary" && <>{(r.ai?.text ? <Card><div style={{ whiteSpace: "pre-wrap" }}>{r.ai.text}</div><div className="sub" style={{ marginTop: 8 }}>Written by Claude from the numbers above, in the tone for your risk profile. It explains the result; it does not change it.{r.ai.cached ? " Shared summary, generated earlier today." : ""}</div></Card>
        : r.ai?.error ? <Notice tone="warn">AI summary not available: {r.ai.error}</Notice> : <div className="sub">Open Options above, tick “Add AI summary”.</div>)}</>}
      {view === "Levels" && <><>
        {vis("planner.levels") && <Card title="Levels">
          <LevelsChart series={r.chart} levels={levels} />
          <div style={{ marginTop: 10 }}><Table head={["Level", "Price", "vs now", "Capital in this zone", "Based on"].map((h, i) => ({ label: h, num: i === 1 || i === 2 || i === 3 }))}>
            {rows.map((x) => <tr key={x[0]}><td style={{ fontWeight: 600 }}>{x[0]}</td><td className="num">{money(x[2])}</td><td className="num">{signed(x[3], 1)}</td><td className="num">{x[4] == null ? "" : `${x[4]}%`}</td><td className="sub">{x[5]}</td></tr>)}</Table></div>
          <div className="sub" style={{ marginTop: 8 }}>Distances use the {z.atr_timeframe} ATR ({money(z.atr)}). Average entry if all three zones fill: {money(z.avg_entry)}. Staged accumulation: put the stated share of your planned position into each zone as price reaches it, and treat the exit line as final.</div>
          {(z.notes ?? []).map((n: string) => <div className="sub" key={n}>ℹ {n}</div>)}
        </Card>}
        {vis("planner.plan") && <PlanCard plan={out.plan} />}
      </></>}
      <div className="sub">Scores are rule-based heuristics, not forecasts; levels are mechanical and do not know about news, results or gaps.</div>
    </div>
  );
}

/** Every view of the stock on one strip: the 1-year investor call and each horizon's verdict and score, with one line on how they fit together. */
function AllViews({ d, current, pick }: { d: Any; current: string; pick(id: string): void }) {
  const word = (v: string | null) => (!v ? "n/a" : /BUY|ACCUMULATE/.test(v) ? "BUY" : /WATCH|WAIT/.test(v) ? "WATCH" : /INSUFFICIENT/.test(v) ? "NO DATA" : "AVOID");
  const tone = (w: string) => (w === "BUY" ? "good" : w === "WATCH" ? "warn" : w === "AVOID" ? "bad" : "muted");
  return (
    <div className="allviews" aria-label="Every view of this stock">
      <div className="av-chips">
        {d.investor && <Link className="av-chip" to={`/research/${encodeURIComponent(d.symbol)}`} title="Open Stock Research">
          <span className="tl">Own it? (1 year+)</span><b className={/^BUY/.test(d.investor.call) ? "good" : /AVOID/.test(d.investor.call) ? "bad" : "warn"}>{d.investor.call}</b>
          <span className="sub">business {d.investor.business ?? "n/a"} · trend {d.investor.trend ?? "n/a"}</span></Link>}
        {(d.horizons ?? []).map((x: Any) => { const w = word(x.verdict); return (
          <button key={x.id} className={`av-chip${x.id === current ? " on" : ""}`} onClick={() => pick(x.id)} aria-pressed={x.id === current}>
            <span className="tl">{PERIOD[x.id]?.t ?? x.label}</span><b className={tone(w)}>{w}</b>
            <span className="sub">{x.score_pct == null ? (x.error ? "not available" : "no score") : `${scorePct(x.score_pct)}${x.thresholds ? ` · watch ${x.thresholds.watch_pct}` : ""}`}</span></button>); })}
      </div>
      {d.summary && <div className="av-sum">{d.summary}</div>}
    </div>
  );
}

export function PlannerPage() {
  const { symbol } = useParams();
  const nav = useNavigate();
  const [sp] = useSearchParams();
  const setup = sp.get("setup"), entryQ = sp.get("entry"), stopQ = sp.get("stop");      // handed over from the Chart Setups list
  const { me, vis, refresh } = useAuth();
  const opt = useLoad(() => api.get<Options>("/planner/options"), []);
  const [horizon, setHorizon] = useState<string>(setup ? "swing" : ""), [risk, setRisk] = useState<string>(""), [sip, setSip] = useState(""), [ai, setAi] = useState(false), [fresh, setFresh] = useState(false);
  const [run, setRun] = useState(0), [holding, setHolding] = useState(false), [avg, setAvg] = useState("");
  const [capital, setCapital] = useRemembered("pl.capital", ""), [riskPct, setRiskPct] = useRemembered("pl.riskpct", "1");
  const [booking, setBooking] = useRemembered("pl.booking", "half");
  const o = opt.data;
  const h0 = horizon || o?.defaults.horizon || "positional";
  const h = o && !o.horizons.some((x) => x.id === h0) ? o.defaults.horizon : h0;
  const rk = risk || o?.defaults.risk || "Moderate";
  const sipN = Number(sip) > 0 ? Number(sip) : undefined;
  const months = o?.horizons.find((x) => x.id === h)?.plan_months ?? 3;
  const res = useLoad(() => api.post<{ result: Any; plan: any; hidden: string[] }>("/planner", { symbol, horizon: h, risk: rk, ai, sip_amount: sipN, refresh: fresh }), [symbol, h, rk, ai, sipN, run], !!symbol && !!o); // eslint-disable-line @typescript-eslint/no-explicit-any
  useEffect(() => { if (res.data) { void refresh(); setFresh(false); } }, [res.data]);   // eslint-disable-line react-hooks/exhaustive-deps
  const entryOn = vis("planner.entry"), canSize = vis("planner.plan");
  const avgD = useDebounced(avg), capD = useDebounced(capital), rpD = useDebounced(riskPct);
  const avgN = holding && Number(avgD) > 0 ? Number(avgD) : undefined;
  const ep = useLoad(() => api.get<Any>("/planner/entry-plan", { symbol: symbol!, months, risk: rk, booking, ...(avgN ? { avg_cost: avgN } : {}), ...(canSize && Number(capD) > 0 && Number(rpD) > 0 ? { capital: Number(capD), risk_pct: Number(rpD) } : {}) } as Any), [symbol, months, rk, booking, avgN, capD, rpD], !!symbol && entryOn && !!o);
  const lt = h === "longterm";
  const ov = useLoad(() => api.get<Any>("/planner/overview", { symbol: symbol!, risk: rk }), [symbol, rk, run], !!symbol && !!o && vis("planner.call"));
  const inv = useLoad(() => api.get<Any>("/planner/investor", { symbol: symbol!, risk: rk }), [symbol, rk, lt], !!symbol && lt && entryOn && !!o);
  const plan = ep.data && !ep.data.reason ? ep.data : null;
  const r = res.data?.result;
  const sipOn = !!r?.sip && vis("planner.sip");
  // the story in reading order: the business, the price signals, the chart, then the plan, the SIP plan and the plain-language summary
  const views = [...(vis("planner.fundamentals") ? ["Fundamentals"] : []), ...(vis("planner.signals") ? ["Signals"] : []), ...(vis("planner.charts") ? ["Chart"] : []), ...(entryOn ? ["Entry plan"] : []), ...(vis("planner.orderflow") ? ["Order flow"] : []), ...(!entryOn && (vis("planner.levels") || canSize) ? ["Levels"] : []), ...(sipOn ? ["SIP plan"] : []), ...(vis("planner.ai") ? ["AI summary"] : [])];
  const hint: Record<string, string> = { "Entry plan": "When to buy, where to stop, how many shares.", "Order flow": "Where volume traded (profile) and who was aggressive (footprint, delta).", Chart: "Weekly for the main direction, daily for the timing.", Levels: "Price levels and a staged plan.", Signals: "The rule checks behind the score.", Fundamentals: "Business quality and value.", "SIP plan": "How much extra to invest as the price moves.", "AI summary": "A plain-language reading of these numbers." };
  const [viewSel, setView] = useState("");
  const view = views.includes(viewSel) ? viewSel : (["Entry plan", "Levels"].find((x) => views.includes(x)) ?? views[0]);      // opens on the plan, whatever its place in the tab order
  const go = (s: string) => { setFresh(false); nav(`/planner/${s.toUpperCase()}`); setRun((n) => n + 1); };
  const check = r && vis("planner.call") ? { verdict: r.verdict as string, score: r.score_pct as number | null, reason: r.reason as string } : null;
  return (
    <div className="stack">
      <div>
        <h1 className="h1" style={{ marginBottom: 4 }}>Trade Planner</h1>
        <div className="sub">Pick a stock and a holding period. You get today's action, two entry triggers and a position size.</div>
      </div>
      <div className="pl-bar">
        <div className="pl-bar-top">
          <div className="grow"><StockSearch value={symbol} name={r?.name} onPick={go} autoFocus={!symbol} /></div>
          <button className="btn primary" disabled={!symbol} onClick={() => { setFresh(false); setRun((n) => n + 1); }}>Build plan</button>
        </div>
        {o && <>
          <div className="stack" style={{ gap: 6 }}>
            <div className="pl-lbl">Holding period</div>
            <div className="pl-periods" role="group" aria-label="Holding period">
              {o.horizons.map((x) => { const m = PERIOD[x.id] ?? { t: x.label, c: x.timeframe }; return (
                <button key={x.id} aria-pressed={x.id === h} onClick={() => setHorizon(x.id)}><b>{m.t}</b><span>{m.c}</span></button>); })}
            </div>
          </div>
          <div className="pl-opts">
            {entryOn && <div className="stack" style={{ gap: 6 }}><div className="pl-lbl">Do you own this stock?</div>
              <Pills label="Do you own this stock?" items={[{ id: "no", label: "No, I want to buy" }, { id: "yes", label: "Yes, I own it" }]} value={holding ? "yes" : "no"} onChange={(v) => setHolding(v === "yes")} /></div>}
            {entryOn && holding && <label className="field">What did you pay on average? (Rs)<input inputMode="decimal" value={avg} onChange={(e) => setAvg(e.target.value.replace(/[^0-9.]/g, ""))} style={{ maxWidth: 140 }} /></label>}
            <div className="stack" style={{ gap: 6 }}><div className="pl-lbl">Risk profile</div>
              <Pills label="Risk profile" items={o.risk_profiles.map((x) => ({ id: x.id, label: x.id }))} value={rk} onChange={setRisk} /></div>
            <details className="pl-moreopts"><summary>More options</summary>
              <div className="row" style={{ alignItems: "flex-end", marginTop: 8 }}>
                {h === "longterm" && <label className="field">Monthly SIP amount (optional)<input inputMode="decimal" value={sip} onChange={(e) => setSip(e.target.value.replace(/[^0-9.]/g, ""))} placeholder="Rs" /></label>}
                {vis("planner.ai") && <label className="check"><input type="checkbox" checked={ai} onChange={(e) => setAi(e.target.checked)} /> Add AI summary</label>}
                <label className="check"><input type="checkbox" checked={fresh} onChange={(e) => setFresh(e.target.checked)} /> Refresh data</label>
              </div></details>
          </div>
          <div className="sub">{o.risk_profiles.find((x) => x.id === rk)?.about}</div>
        </>}
      </div>
      {opt.error && <ErrorNote error={opt.error} retry={opt.reload} />}
      {setup && symbol && <Notice tone="info">From the Chart Setups list: {setup}. Entry and stop are filled in below; the planner runs the {h} horizon on the same stock.</Notice>}
      {!symbol ? (
        <div className="stack">
          {(me?.popular ?? []).length > 0 && <div className="row"><span className="sub">Try</span>{(me?.popular ?? []).slice(0, 8).map((x) => <button className="btn" key={x} onClick={() => go(x)}>{x}</button>)}</div>}
          <div className="grid g3">
            {[["1 · Today's action", "Buy now, wait for a better entry, or do not buy, with the upside and downside."], ["2 · Two entry triggers", "A breakout buy and a dip buy, each with a stop, targets and a time limit."], ["3 · Your position size", "Shares to buy from your capital and the loss you accept per trade."]].map(([t, x]) => (
              <div className="pl-ghost" key={t}><b>{t}</b><div className="sub">{x}</div></div>))}
          </div>
        </div>
      ) : (
        <>
          <div className="pl-name"><span className="nm">{r?.name ?? symbol}</span>{r && <span className="px">{money(r.price)}</span>}{r && <span className="sub">latest candle {String(r.as_of).slice(0, 10)}</span>}</div>
          {o && <div className="sub">{o.horizons.find((x) => x.id === h)?.timeframe}</div>}
          {ov.data && <AllViews d={ov.data} current={h} pick={setHorizon} />}
          {entryOn && lt && (inv.loading ? <Loading rows={4} /> : inv.error ? <ErrorNote error={inv.error} retry={inv.reload} /> : inv.data?.decision ? <LongTermPlan d={inv.data.decision} symbol={symbol} /> : null)}
          {entryOn && !lt && (ep.loading && !plan ? <Loading rows={4} /> : ep.error ? <ErrorNote error={ep.error} retry={ep.reload} /> : ep.data?.reason ? <Notice>{ep.data.reason}</Notice> : plan && <DecisionCard plan={plan} scoreCheck={check} advisory={vis("planner.call")} period={PERIOD[h]?.t} />)}
          {views.length > 0 && <Segmented label="Planner view" items={views as readonly string[]} value={view} onChange={setView} />}
          <div className="sub">{hint[view]}</div>
          {view === "Entry plan" && plan && !lt && <>
            <Triggers booking={booking} setBooking={setBooking} factor={vis("planner.call") && plan ? resolveTrade(plan.decision.action, check?.verdict, check?.score, plan.score_levels ?? {}, plan.holding?.action).size_factor : 1} plan={plan} symbol={symbol} period={PERIOD[h]?.t ?? h} journal={vis("tab.journal")} capital={capital} risk={riskPct} setCapital={setCapital} setRisk={setRiskPct} sizable={canSize} />
          </>}
          {view === "Chart" && <ChartPanel key={`${symbol}-${h}`} symbol={symbol} plan={plan} />}
          {canSize && (entryQ || stopQ) && view === "Entry plan" && <SizeCard shared={{ capital, risk: riskPct, setCapital, setRisk }} journal={vis("tab.journal")} key={`${symbol}-${entryQ ?? ""}-${stopQ ?? ""}`} symbol={symbol} entry={entryQ ?? undefined} stop={stopQ ?? undefined} />}
          {canSize && !entryOn && !entryQ && <SizeCard shared={{ capital, risk: riskPct, setCapital, setRisk }} journal={vis("tab.journal")} key={`${symbol}-${r?.price ?? ""}`} symbol={symbol} entry={r?.price != null ? String(r.price) : undefined} />}
          {view === "Order flow" && symbol && <OrderFlow symbol={symbol} />}
          {!["Entry plan", "Chart", "Order flow"].includes(view) && (res.loading && !res.data ? <Loading rows={5} /> : res.error ? <ErrorNote error={res.error} retry={res.reload} /> : res.data ? <PlanResult out={res.data} compact={entryOn && !!plan} view={view} /> : null)}
        </>)}
    </div>
  );
}
