import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import { useAdvisory, useAuth } from "../auth";
import { PriceChart } from "../components/charts";
import { FairValueCard } from "../components/FairValue";
import { StockSearch } from "../components/StockSearch";
import { AiResearch } from "../components/AiResearch";
import { Card, CheckList, HistoryNote, ErrorNote, Facts, Loading, Notice, PlanCard, Pills, Ring, RangeBar, ScoreLegend, ScorePanel, Segmented, StatusLegend, Table, Tiles, CallPill } from "../components/ui";
import { band, money, num, signed } from "../format";
import { useDebounced, useLoad, useRemembered } from "../hooks";
import type { Any, Chart, StockResponse, WatchList } from "../types";

const GROUP_ORDER = ["Valuation", "Quality", "Growth", "Cash", "Ownership"];
function fundParts(checks: Any[]) {
  const g: Record<string, [number, number]> = {};
  for (const c of checks) if (["PASS", "PART", "FAIL"].includes(c.status)) { const t = (g[c.group ?? "Other"] ??= [0, 0]); t[0] += c.status === "PASS" ? 1 : 0; t[1] += 1; }
  const names = [...GROUP_ORDER.filter((n) => n in g), ...Object.keys(g).filter((n) => !GROUP_ORDER.includes(n))];
  return names.map((n) => ({ name: n, points: g[n][0], max: g[n][1] }));
}

/** Rows of the decision's levels, highest first: buy level, today, the trend trigger, the exit line.  The same rows the Decision card names. */
function decisionRows(d: Any): [string, number, string | null][] {
  const lv = d?.levels ?? {}, rows: [string, number, string | null][] = [], dip = d?.call === "BUY ON DIP";
  if (lv.buy_zone) { rows.push([dip ? "Buy zone (top)" : "Add zone (top)", lv.buy_zone[1], "good"]); rows.push([dip ? "Buy zone (bottom)" : "Add zone (bottom)", lv.buy_zone[0], "good"]); }
  else if (lv.buy_at != null) rows.push(["Buy at or below", lv.buy_at, "good"]);
  if (lv.trigger != null) rows.push(["Buy after a weekly close above", lv.trigger, "warn"]);
  if (lv.price != null) rows.push(["Today", lv.price, null]);
  if (lv.exit_line != null && lv.trigger == null) rows.push([`Exit line (weekly close below the ${lv.dma_label ?? 200}-DMA)`, lv.exit_line, "bad"]);
  return rows.sort((a, b) => b[1] - a[1]);
}

function Levels({ tech, decision }: { tech: Any; decision?: Any }) {
  if (decision) {                                   // the long-term call's own levels only: no trims or swing stops that could contradict it
    const rows = decisionRows(decision), price = decision.levels?.price as number;
    return (
      <Card title={`Price levels · ${decision.call}`} sub={`Valid until ${decision.valid_until ?? "the next quarterly result"}.`}>
        {rows.map(([l, px, t]) => <div className="row between" key={l} style={{ padding: "6px 0", borderTop: "1px solid var(--row)" }}><span className={t ?? ""} style={{ fontWeight: t ? 600 : 400 }}>{l}</span><span><b>{money(px)}</b> {t && price ? <small className={t}>{signed((px / price - 1) * 100, 1)}</small> : null}</span></div>)}
      </Card>);
  }
  const lv = tech.levels ?? {}, price = tech.price as number;
  const rows: [string, number, string | null][] = [];
  for (const [l, k] of [["Trim 2", "trim2"], ["Trim 1", "trim1"]] as const) if (lv[k]) rows.push([l, lv[k], "warn"]);
  rows.push(["Today", price, null]);
  (lv.entries ?? []).forEach((e: Any, i: number) => rows.push([`Buy zone ${i + 1}`, e.price, "good"]));
  for (const [l, k] of [["Trailing stop", "trail"], ["Full exit line", "full_exit"]] as const) if (lv[k]) rows.push([l, lv[k], "bad"]);
  return (
    <Card title="Price levels" sub={rows.length === 1 ? "Not enough price history to compute levels." : "Staged zones from the trend rules, as distance from today's price."}>
      {rows.length > 1 && rows.map(([l, px, t]) => <div className="row between" key={l} style={{ padding: "6px 0", borderTop: "1px solid var(--row)" }}><span className={t ?? ""} style={{ fontWeight: t ? 600 : 400 }}>{l}</span><span><b>{money(px)}</b> {t && <small className={t}>{signed((px / price - 1) * 100, 1)}</small>}</span></div>)}
    </Card>
  );
}

function Quarterly({ symbol, basis }: { symbol: string; basis: string }) {
  const q = useLoad(() => api.get<{ basis: string; periods: string[]; rows: { label: string; values: (number | null)[] }[] }>(`/stocks/${symbol}/quarterly`, { basis }), [symbol, basis]);
  const [start, setStart] = useState(0), SHOW = 6;
  if (q.loading && !q.data) return <Loading rows={4} />;
  if (q.error) return <ErrorNote error={q.error} retry={q.reload} />;
  const d = q.data!, last = Math.max(0, d.periods.length - SHOW), s = Math.min(start, last), cols = d.periods.slice(s, s + SHOW);
  return (
    <div className="stack">
      <div className="row between"><div className="sub">{d.basis} · Rs crore unless a row is a percentage · newest first</div>
        <div className="row" style={{ gap: 6 }}><button className="btn icon" disabled={s === 0} onClick={() => setStart(Math.max(0, s - 1))} aria-label="Newer quarters">‹</button><button className="btn icon" disabled={s >= last} onClick={() => setStart(Math.min(last, s + 1))} aria-label="Older quarters">›</button></div></div>
      <Table head={[{ label: "" }, ...cols.map((c) => ({ label: c, num: true }))]}>{d.rows.map((r) => <tr key={r.label}><td style={{ fontWeight: 600 }}>{r.label}</td>{r.values.slice(s, s + SHOW).map((v, i) => <td className="num" key={i}>{v == null ? "–" : num(v, Math.abs(v) < 100 && !Number.isInteger(v) ? 2 : 0)}</td>)}</tr>)}</Table>
    </div>
  );
}

function RangedChart({ symbol, exchange, initial }: { symbol: string; exchange: string; initial: Chart }) {
  const RANGES = ["1M", "3M", "6M", "1Y"] as const;
  const [range, setRange] = useRemembered<(typeof RANGES)[number]>("chart_range", "1Y");
  const c = useLoad(() => api.get<Chart>(`/stocks/${symbol}/chart`, { exchange, range }), [symbol, exchange, range], range !== "1Y");
  const chart = range === "1Y" ? initial : c.data;
  return (
    <div>
      <Pills label="Chart range" value={range} onChange={setRange} items={RANGES.map((r) => ({ id: r, label: r }))} />
      <div style={{ marginTop: 8 }}>{chart ? <PriceChart chart={chart} /> : c.error ? <ErrorNote error={c.error} /> : <Loading rows={3} />}</div>
    </div>
  );
}

const RISKS = [{ id: "Conservative", label: "Conservative" }, { id: "Moderate", label: "Moderate" }, { id: "Aggressive", label: "Aggressive" }] as const;
const YEARS = [{ id: "1", label: "1 year" }, { id: "3", label: "3 years" }, { id: "5", label: "5 years or more" }] as const;

/** Your plan, rebuilt from the risk profile, the holding period (at least a year) and the average buy price. */
function YourPlan({ symbol, exchange, basis, avg, setAvg, fallback }: { symbol: string; exchange: string; basis: string; avg: string; setAvg(v: string): void; fallback: Any | null }) {
  const [risk, setRisk] = useRemembered<string>("rs.risk", "Moderate"), [years, setYears] = useRemembered<string>("rs.years", "3");
  const avgD = useDebounced(avg, 400);
  const avgN = Number(avgD) > 0 ? Number(avgD) : undefined;
  const q = useLoad(() => api.get<{ plan: Any }>(`/stocks/${encodeURIComponent(symbol)}/plan`, { exchange, basis, risk, years, avg_price: avgN } as Any), [symbol, exchange, basis, risk, years, avgN]);
  return (
    <div className="stack">
      <Card title="Build your plan" sub="Set how you invest. The plan below follows these three answers.">
        <div className="stack">
          <div className="field">Risk profile<Pills label="Risk profile" items={RISKS} value={risk as (typeof RISKS)[number]["id"]} onChange={setRisk} /></div>
          <div className="field">How long will you hold it? (at least one year)<Pills label="Holding period" items={YEARS} value={years as (typeof YEARS)[number]["id"]} onChange={setYears} /></div>
          <label className="field">What did you pay on average? (Rs, optional)<input inputMode="decimal" value={avg} onChange={(e) => setAvg(e.target.value.replace(/[^0-9.]/g, ""))} placeholder="Leave empty if not owned" style={{ maxWidth: 220 }} /></label>
        </div>
      </Card>
      <PlanCard plan={(q.data?.plan ?? fallback) as Parameters<typeof PlanCard>[0]["plan"]} />
    </div>
  );
}

function Result({ symbol, data, basis, exchange, avg, setAvg, onStar, onRefresh }: { symbol: string; data: StockResponse; basis: string; exchange: string; avg: string; setAvg(v: string): void; onStar(): void; onRefresh(): void }) {
  const { me, vis } = useAuth();
  const advisory = useAdvisory();
  const nav = useNavigate();
  const { result: res, view } = data;
  const tech = res.technical as Any, fund = res.fundamental as Any, con = res.conclusion as Any, meta = res.meta as Any;
  const ok = !!fund.available;
  const TABS = ["Overview", ...[["fundamental", "Fundamental"], ["technical", "Technical"], ["shareholding", "Shareholding"], ["quarterly", "Quarterly results"], ["ai", "AI summary"]].filter(([id]) => vis(`research.tab.${id}`)).map(([, n]) => n), ...(con.holding && vis("research.call") ? ["My holding"] : [])];
  const [tab, setTab] = useState("Overview");
  useEffect(() => { if (!TABS.includes(tab)) setTab("Overview"); }, [tab, TABS.join()]);          // eslint-disable-line react-hooks/exhaustive-deps
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const fpct = ok ? fund.pct : null, chg = view.year.day_change_pct as number | null;
  const missed = [...(con.watch_fundamental ?? []).slice(0, 8), ...(con.watch_technical ?? []).slice(0, 6)] as string[];
  const about = ok ? String(fund.about ?? "").trim() : "";
  const download = async () => { setBusy(true); try { await api.download(`/stocks/${symbol}/report.pdf`, { exchange: tech.exchange, basis }, `StockMatrix_${symbol}.pdf`); } catch (e) { setErr(e); } finally { setBusy(false); } };
  // Premium and Admin see the price chart under every section; Standard accounts see it in the Overview.
  const priceBlock = <>
    {vis("research.chart") && data.chart && <Card title="Price, 50-day and 200-day averages"><RangedChart symbol={res.symbol} exchange={tech.exchange} initial={data.chart} /><div style={{ marginTop: 10 }}><RangeBar low={data.chart.low52} high={data.chart.high52} price={tech.price} /></div></Card>}
    {vis("research.chart") && !data.chart && data.chart_error && <div className="sub">Price chart unavailable: {data.chart_error}</div>}
  </>;
  return (
    <div className="stack">
      <Card>
        <div className="hero">
          <div><div className="name">{res.name || res.symbol}</div><div className="sub">{res.symbol} · {tech.exchange}</div></div>
          <div><div className="px">{money(tech.price)}</div>{chg != null && <div className={chg >= 0 ? "good small" : "bad small"}>{chg >= 0 ? "▲" : "▼"} {signed(chg)}</div>}</div>
          <div className="row" style={{ gap: 6 }}>
            {vis("research.watch") && <button className="btn icon" onClick={onStar} aria-pressed={data.watched} title={data.watched ? "In your watchlist. Click to remove" : "Add to your watchlist"}>{data.watched ? "★" : "☆"}</button>}
            {view.report_allowed && <button className="btn icon" onClick={download} disabled={busy} title="Download the full report (PDF)">{busy ? "…" : "PDF"}</button>}
            <button className="btn icon" onClick={onRefresh} title="Fetch fresh prices">↻</button>
          </div>
        </div>
        <div className="row" style={{ marginTop: 12 }}>
          {advisory && <button className="btn vb" onClick={() => setTab("Fundamental")} disabled={!TABS.includes("Fundamental")}><Ring pct={fpct} size={34} stroke={4} /><span>Fundamental · {band(fpct).word} ›</span></button>}
          {advisory && <button className="btn vb" onClick={() => setTab("Technical")} disabled={!TABS.includes("Technical")}><Ring pct={tech.pct} size={34} stroke={4} /><span>Technical · {band(tech.pct).word} ›</span></button>}
          {ok && fund.industry && <span className="tag">Sector: {fund.industry}</span>}{ok && fund.basis && <span className="tag">{String(fund.basis)[0].toUpperCase() + String(fund.basis).slice(1)} financials</span>}
        </div>
        {vis("research.facts") && <Facts items={view.facts} />}
      </Card>
      {err != null && <ErrorNote error={err} />}
      <div className="sub">Data as of {tech.as_of} · {meta.cached ? `served from cache${meta.computed_at ? `, computed ${String(meta.computed_at).slice(11, 16)} IST` : ""}` : "freshly computed"}{meta.cached ? " · results are reused for a short time; press ↻ to fetch fresh prices." : ""}</div>
      {meta.stale_age ? <Notice tone="warn">Live data could not be refreshed, so this is the last good result from {Math.floor(meta.stale_age / 60)} minutes ago.</Notice> : null}
      {(con.warnings ?? []).filter((w: string) => !/short history \(/.test(w)).map((w: string) => <Notice tone="warn" key={w}>{w}</Notice>)}
      <HistoryNote note={view.history} />
      {vis("research.facts") && <Tiles items={view.kpis} cols={4} />}

      <Segmented label="Analysis section" items={TABS as readonly string[]} value={tab} onChange={setTab} />

      {tab === "Overview" && (<>
        <div className="grid g2">
          <div className="stack">{ok ? <ScorePanel title="Fundamental · business & value" pct={fund.pct} parts={fundParts(fund.checks)} note="Each bar is how many checks in that group passed." />
            : <ScorePanel title="Fundamental · business & value" pct={null} parts={[]} note={fund.reason || "Fundamental data is not available for this stock."} />}
            <button className="btn link" onClick={() => setTab("Fundamental")}>Open Fundamental analysis →</button></div>
          <div className="stack"><ScorePanel title="Technical · price trend" pct={tech.pct} parts={(tech.pillars ?? []).filter((p: Any) => p.max)} note="Each bar is the points scored in that pillar." />
            {tech.entry?.pct != null && <div className="sub">Entry quality today: <b className={band(tech.entry.pct).tone}>{Math.round(tech.entry.pct)}</b>{advisory && tech.entry.verdict ? ` · ${tech.entry.verdict}` : ""}</div>}
            <button className="btn link" onClick={() => setTab("Technical")}>Open Technical analysis →</button></div>
        </div>
        <div className="grid g2">
          {about && <Card title="The business in brief"><p style={{ margin: 0, fontSize: ".92rem" }}>{about.length > 260 ? about.slice(0, 260).replace(/\s\S*$/, "") + "…" : about}</p>{about.length > 260 && <details className="more"><summary>Read more</summary><p className="sub">{about}</p></details>}</Card>}
          {missed.length > 0 && <Card title="Checks that missed"><div className="pills">{missed.map((m) => <span className="chip" key={m}>{m}</span>)}</div><div className="sub" style={{ marginTop: 6 }}>These did not meet their benchmark. Open Fundamental or Technical for the detail.</div></Card>}
        </div>
      </>)}

      {tab === "Technical" && (
        <div className="stack">
          <Card><div className="row" style={{ flexWrap: "nowrap" }}><Ring pct={tech.pct} size={72} stroke={8} /><div className="grow"><div className="sub">Technical · price trend</div>
            {advisory ? <><div className={band(tech.pct).tone} style={{ fontSize: "1.25rem", fontWeight: 800 }}>{band(tech.pct).word}</div><div>{con.decision ? <>Timing answer in the Decision: <b>{con.decision.timing.answer}</b>. The call is <b>{con.decision.call}</b>.</> : tech.advice}</div></>
              : <div>Score for trend, momentum, relative strength, participation and position.</div>}</div>
            <div className="sub">Compared with: {tech.benchmark ?? "n/a"}</div></div></Card>
          <div className="grid g3">{([["3-month", "r3"], ["6-month", "r6"], ["12-month", "r12"]] as const).map(([l, k]) => { const v = tech.returns?.[k]; return <div className="tile" key={k}><div className="tl">{l} return</div><div className={`tv ${v == null ? "muted" : v >= 0 ? "good" : "bad"}`}>{v == null ? "n/a" : signed(v, 1)}</div></div>; })}</div>
          {tech.entry?.pct != null && <EntryCard entry={tech.entry} advisory={advisory} timing={con.decision?.timing?.answer} />}
          {(tech.pillars ?? []).map((p: Any) => <Card key={p.name} title={p.name} right={<b>{Math.round(p.points * 10) / 10}/{Math.round(p.max * 10) / 10}</b>}><CheckList checks={(tech.checks ?? []).filter((c: Any) => c.pillar === p.name)} /></Card>)}
          <StatusLegend />
          <Tiles cols={2} items={[{ label: "Daily range (ATR)", value: money(tech.risk?.atr), sub: tech.risk?.atr && tech.price ? `about ${(tech.risk.atr / tech.price * 100).toFixed(1)}% of the price` : null },
            { label: "Avg daily turnover", value: tech.risk?.value_cr == null ? "n/a" : `Rs ${num(tech.risk.value_cr, 1)} Cr`, sub: null },
            ...(tech.risk?.long ? [{ label: `Worst fall (${Math.round(tech.risk.long.years)}-yr)`, value: `-${tech.risk.long.max_drawdown_pct.toFixed(0)}%`, sub: "peak to trough on weekly closes" },
              { label: `Yearly swing (${Math.round(tech.risk.long.years)}-yr)`, value: tech.risk.long.volatility_pct == null ? "n/a" : `${tech.risk.long.volatility_pct.toFixed(0)}%`, sub: "annualised volatility" }] : [])]} />
          {(tech.flags ?? []).filter((f: string) => !/short history \(/.test(f)).map((f: string) => <div className="sub" key={f}>⚠ {f}</div>)}
        </div>)}

      {tab === "Fundamental" && (!ok ? <Notice tone="warn">{fund.reason || "Fundamental data is not available for this stock."}</Notice> : (() => {
        const checks = (fund.checks ?? []) as Any[], count = (st: string) => checks.filter((c) => c.status === st).length, parts = fundParts(checks);
        const rated = count("PASS") + count("PART") + count("FAIL");
        return (
        <div className="stack">
          <Card><div className="row" style={{ flexWrap: "nowrap" }}><Ring pct={fund.pct} size={72} stroke={8} /><div className="grow"><div className="sub">Fundamental · business & value</div>
            {advisory ? <><div className={band(fund.pct).tone} style={{ fontSize: "1.25rem", fontWeight: 800 }}>{band(fund.pct).word}</div><div>{fund.advice ?? "Overall score from the checks below."}</div></>
              : <div>Score for valuation, quality, growth, cash, ownership and balance sheet.</div>}</div>
            <div className="sub">Scored against: {fund.profile} · {String(fund.basis ?? "n/a")} financials · latest quarter {fund.latest_quarter || "n/a"}</div></div></Card>
          {vis("research.fairvalue") && fund.fair_value && <FairValueCard fv={fund.fair_value} symbol={res.symbol} exchange={tech.exchange} basis={String(fund.basis ?? basis)} advisory={advisory} />}
          <div className="grid g3">{([["Checks passed", count("PASS"), "good"], ["Partly met", count("PART"), "warn"], ["Not met", count("FAIL"), "bad"]] as const).map(([l, v, t]) =>
            <div className="tile" key={l}><div className="tl">{l}</div><div className={`tv ${v ? t : "muted"}`}>{v}<span className="mu small"> of {rated}</span></div></div>)}</div>
          {parts.map((p) => <Card key={p.name} title={p.name} right={<b>{p.points}/{p.max}</b>}><CheckList checks={checks.filter((c) => (c.group ?? "Other") === p.name && ["PASS", "PART", "FAIL"].includes(c.status)) as never} /></Card>)}
          {checks.some((c) => c.status === "N/A") && <Card title="Not enough data"><CheckList checks={checks.filter((c) => c.status === "N/A") as never} /></Card>}
          <StatusLegend />
          {(fund.sector_compare ?? []).length > 0 && <Card title="Company vs sector">{fund.sector_compare.map((r: Any) => {
            const better = r.company != null && r.sector ? (r.lower_is_better ? r.company <= r.sector : r.company >= r.sector) : null, sfx = ["ROE", "ROCE", "ROA"].includes(r.metric) ? "%" : "";
            return <div className="row between" key={r.metric} style={{ padding: "6px 0", borderTop: "1px solid var(--row)" }}><span>{r.metric}</span><span><b className={better == null ? "" : better ? "good" : "bad"}>{r.company}{sfx}</b> <span className="mu">vs sector {r.sector == null ? "n/a" : `${r.sector}${sfx}`}</span></span></div>;
          })}</Card>}
          {fund.financials?.years?.length > 0 && <Financials fin={fund.financials} />}
          {fund.info && Object.keys(fund.info).length > 0 && <Card title="Context">{Object.entries(fund.info).map(([k, v]) => <div className="row between" key={k} style={{ padding: "6px 0", borderTop: "1px solid var(--row)" }}><span className="mu">{k}</span><b>{String(v)}</b></div>)}</Card>}
          {(fund.notes ?? []).map((n: string) => <div className="sub" key={n}>ℹ {n}</div>)}
        </div>); })())}

      {tab === "Shareholding" && (() => { const h = ok ? fund.holders ?? {} : {}; return h.rows && h.periods ? (
        <Card title="Shareholding (% of company)"><Table head={[{ label: "" }, ...h.periods.map((p: string) => ({ label: p, num: true }))]}>{Object.entries(h.rows as Record<string, (number | null)[]>).map(([k, v]) => <tr key={k}><td style={{ fontWeight: 600 }}>{k}</td>{v.map((x, i) => <td className="num" key={i}>{x == null ? "–" : x.toFixed(2)}</td>)}</tr>)}</Table></Card>
      ) : <div className="sub">Shareholding is not available for this stock.</div>; })()}

      {tab === "Quarterly results" && <Quarterly symbol={symbol} basis={ok ? String(fund.basis ?? basis) : basis} />}

      {tab === "AI summary" && (res.ai?.text ? <Card><div style={{ whiteSpace: "pre-wrap" }}>{res.ai.text}</div><div className="sub" style={{ marginTop: 8 }}>Written by Claude from the numbers above. It explains the result; it does not change it.{res.ai.cached ? " Shared summary, generated earlier today." : ""}</div></Card>
        : res.ai?.error ? <Notice tone="warn">AI summary not available: {res.ai.error}</Notice> : <div className="sub">Tick “Add AI summary” in the options and analyze again.</div>)}
      {tab === "AI summary" && vis("research.ai_research") && <AiResearch symbol={res.symbol} exchange={res.technical.exchange} basis={res.fundamental?.basis} />}

      {tab === "My holding" && con.holding && <Card title="My holding"><div className="grid g2"><div className="tile"><div className="tl">Your average price</div><div className="tv">{money(con.holding.avg_price)}</div><div className="ts">{signed(con.holding.pnl_pct, 1)} vs now</div></div></div><p>{con.holding.advice}</p></Card>}

      {!advisory ? null : priceBlock}

      {advisory && vis("research.call") && con.decision && (vis("research.levels") || vis("research.plan")) ? (
        <VerdictPanel d={con.decision} tech={tech} symbol={symbol} exchange={exchange} basis={basis} avg={avg} setAvg={setAvg} fallback={view.plan}
          showPlan={vis("research.plan")} planner={vis("tab.planner") ? () => nav(`/planner/${res.symbol}`) : null} />
      ) : (vis("research.levels") || vis("research.plan") || vis("research.call")) && (<>
        {vis("research.call") && con.action && <Card><div className="row" style={{ gap: 12, flexWrap: "wrap" }}><CallPill action={con.action} /><span className="sub">{con.detail}</span></div></Card>}
        {(vis("research.levels") || vis("research.plan")) && <div className="grid g2" style={{ alignItems: "start" }}>
          {vis("research.levels") && <div className="stack"><Levels tech={tech} decision={advisory ? con.decision : undefined} />{vis("tab.planner") && me?.nav.includes("Trade Planner") && <button className="btn" style={{ width: "100%" }} onClick={() => nav(`/planner/${res.symbol}`)}>Plan this trade in Trade Planner</button>}</div>}
          {vis("research.plan") && <YourPlan symbol={symbol} exchange={exchange} basis={basis} avg={avg} setAvg={setAvg} fallback={view.plan} />}
        </div>}</>)}
      {!advisory && tab === "Overview" && priceBlock}
      <ScoreLegend />
    </div>
  );
}

const compact = (n: number) => (Math.abs(n) >= 10000 ? `${(n / 1000).toFixed(0)}k` : Math.abs(n) >= 1000 ? `${(n / 1000).toFixed(1)}k` : String(Math.round(n)));

/** Revenue and net profit as grouped bars, with the value above each bar; hover for the exact numbers and the net margin. */
function ResultsChart({ title, labels, rev, prof }: { title: string; labels: string[]; rev: (number | null)[]; prof: (number | null)[] }) {
  const [hov, setHov] = useState<number | null>(null);
  if (!labels?.length) return null;
  const W = 520, H = 230, top = 22, bottom = 34, n = labels.length, step = (W - 16) / n, bw = Math.max(8, Math.min(30, step / 2 - 3));
  const vals = [...rev, ...prof].map((x) => x ?? 0), hi = Math.max(1, ...vals), lo = Math.min(0, ...vals), span = hi - lo;
  const y = (v: number) => top + ((hi - v) / span) * (H - top - bottom), y0 = y(0);
  const bar = (i: number, v: number | null, off: number, fill: string, name: string) => {
    if (v == null) return null;
    const h = Math.max(1, Math.abs(y(v) - y0)), x = 8 + i * step + step / 2 + off, up = v >= 0;
    return <g key={name}><rect x={x} y={up ? y0 - h : y0} width={bw} height={h} rx="3" fill={fill} opacity={hov == null || hov === i ? 1 : 0.5} />
      {n <= 8 && <text x={x + bw / 2} y={up ? y0 - h - 4 : y0 + h + 11} textAnchor="middle" style={{ fontSize: 10 }}>{compact(v)}</text>}</g>;
  };
  return (
    <Card title={title} sub="Rs crore">
      <div className="chart-wrap">
        <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${title}: revenue and net profit`} onPointerLeave={() => setHov(null)}>
          <line x1="8" x2={W - 8} y1={y0} y2={y0} stroke="var(--bd)" />
          {labels.map((l, i) => <g key={l + i} onPointerEnter={() => setHov(i)}>
            <rect x={8 + i * step} y={top - 14} width={step} height={H - top - bottom + 14} fill="transparent" />
            {bar(i, rev[i], -bw - 1, "var(--ac2)", "rev")}{bar(i, prof[i], 1, "var(--ac)", "profit")}
            <text x={8 + i * step + step / 2} y={H - 14} textAnchor="middle">{l}</text></g>)}
        </svg>
        {hov != null && <div className="tip" role="status" style={{ left: `${((8 + hov * step + step / 2) / W) * 100}%`, top: 0, transform: `translate(${hov > n / 2 ? "calc(-100% - 8px)" : "8px"}, 0)` }}>
          <div className="tip-d">{labels[hov]}</div>
          <div><i style={{ background: "var(--ac2)" }} />Revenue <b>{rev[hov] == null ? "n/a" : Math.round(rev[hov]!).toLocaleString("en-IN")}</b></div>
          <div><i style={{ background: "var(--ac)" }} />Net profit <b>{prof[hov] == null ? "n/a" : Math.round(prof[hov]!).toLocaleString("en-IN")}</b></div>
          {rev[hov] && prof[hov] != null && <div className="sub">Net margin {((prof[hov]! / rev[hov]!) * 100).toFixed(1)}%</div>}
        </div>}
      </div>
      <div className="legend"><span><i style={{ background: "var(--ac2)" }} />Revenue</span><span><i style={{ background: "var(--ac)" }} />Net profit</span></div>
    </Card>
  );
}

/** Annual and quarterly results side by side: no toggle, nothing hidden. */
function Financials({ fin }: { fin: Any }) {
  return (
    <div className="grid g2" style={{ alignItems: "start" }}>
      <ResultsChart title="Annual results" labels={fin.years ?? []} rev={fin.revenue ?? []} prof={fin.profit ?? []} />
      <ResultsChart title="Quarterly results" labels={fin.quarters ?? []} rev={fin.q_revenue ?? []} prof={fin.q_profit ?? []} />
    </div>
  );
}

export function ResearchPage() {
  const { symbol } = useParams();
  const { me, vis, refresh } = useAuth();
  const nav = useNavigate();
  const [exchange, setExchange] = useState("NSE"), [basis, setBasis] = useState("consolidated"), [avg, setAvg] = useState(""), [ai, setAi] = useState(false), [fresh, setFresh] = useState(false);
  const [run, setRun] = useState(0);
  const avgNum = Number(avg) > 0 ? Number(avg) : undefined;
  const data = useLoad(() => api.get<StockResponse>(`/stocks/${encodeURIComponent(symbol!)}`, { exchange, basis, avg_price: avgNum, ai, refresh: fresh }), [symbol, exchange, basis, run], !!symbol);
  const [watchErr, setWatchErr] = useState<string | null>(null);
  useEffect(() => { if (data.data) void refresh(); }, [data.data]);                                                          // eslint-disable-line react-hooks/exhaustive-deps
  const shown = data.data?.result;
  const onPick = (s: string) => { setFresh(false); nav(`/research/${s.toUpperCase()}`); setRun((n) => n + 1); };
  const star = async () => {
    try { const r = await api.put<{ watched: boolean }>(`/watchlists/star/${shown!.symbol}`); data.setData({ ...data.data!, watched: r.watched }); setWatchErr(null); } catch (e) { setWatchErr(e instanceof Error ? e.message : "Could not update the watchlist."); }
  };
  return (
    <div className="stack">
      <div className="row" style={{ alignItems: "stretch" }}>
        <StockSearch value={shown?.symbol ?? symbol} name={shown?.name} onPick={onPick} autoFocus={!symbol} />
        <button className="btn primary" onClick={() => { setFresh(false); symbol ? setRun((n) => n + 1) : undefined; }} disabled={!symbol}>Analyze</button>
      </div>
      <details className="more"><summary>Options</summary>
        <div className="row" style={{ marginTop: 10, alignItems: "flex-end" }}>
          <label className="field">Exchange<select value={exchange} onChange={(e) => setExchange(e.target.value)}><option>NSE</option><option>BSE</option></select></label>
          <label className="field">Financials<select value={basis} onChange={(e) => setBasis(e.target.value)}><option value="consolidated">Consolidated</option><option value="standalone">Standalone</option></select></label>
          {vis("research.tab.ai") && <label className="check"><input type="checkbox" checked={ai} onChange={(e) => setAi(e.target.checked)} /> Add AI summary</label>}
          <label className="check"><input type="checkbox" checked={fresh} onChange={(e) => setFresh(e.target.checked)} /> Refresh data</label>
        </div>
      </details>
      {watchErr && <Notice tone="warn">{watchErr}</Notice>}
      {!symbol ? (
        <div className="stack">
          <div className="row"><span className="sub">Popular</span>{(me?.popular ?? []).map((s) => <button className="btn" key={s} onClick={() => onPick(s)}>{s}</button>)}</div>
          <HowToRead />
          {me?.nav.includes("Trade Planner") && <Card><span className="sub">Looking at a shorter horizon? </span><Link to="/planner">Open the Trade Planner</Link></Card>}
        </div>
      ) : data.loading && !data.data ? <Loading rows={5} /> : data.error ? <ErrorNote error={data.error} retry={data.reload} /> : data.data ? (
        <>
          <Result symbol={data.data.result.symbol} data={data.data} basis={basis} exchange={exchange} avg={avg} setAvg={setAvg} onStar={star} onRefresh={() => { setFresh(true); setRun((n) => n + 1); }} />
          <HowToRead />
        </>) : null}
    </div>
  );
}

export function HowToRead() {
  const { me } = useAuth();
  const t = me?.read_guide;
  if (!t) return null;
  return <Card title="How to read a call"><ul style={{ margin: 0, paddingLeft: 18 }}><li><b className="good">{t[0]}</b>: {t[1]}</li><li><b className="warn">{t[2]}</b>: {t[3]}</li><li><b className="bad">{t[4]}</b>: {t[5]}</li></ul></Card>;
}

export type { WatchList };

/** Entry quality: is today a good place to buy?  Scored apart from the trend, so a strong trend under a tested ceiling does not read as a buy signal. */
function EntryCard({ entry, advisory, timing }: { entry: Any; advisory: boolean; timing?: string }) {
  const pl = entry.plan ?? {}, bits: string[] = [];
  if (pl.exit_line != null) bits.push(`exit line Rs ${num(pl.exit_line, 0)} (weekly close below the ${pl.dma_label ?? 200}-DMA)`);
  if (pl.pullback_zone) bits.push(`pullback zone Rs ${num(pl.pullback_zone[0], 0)}-${num(pl.pullback_zone[1], 0)}`);
  return (
    <Card title="Entry quality · is now a good time to start? (1 year+)" right={<b>{Math.round(entry.points * 10) / 10}/{Math.round(entry.max * 10) / 10}</b>}>
      <div className="row" style={{ flexWrap: "nowrap", marginBottom: 8 }}><Ring pct={entry.pct} size={44} stroke={5} />
        <div className="grow">{advisory ? <><div className={band(entry.pct).tone} style={{ fontWeight: 800 }}>{entry.verdict}</div><div className="sub">{timing ? <>One input to the Decision's timing answer: <b>{timing}</b>.</> : entry.advice}</div></>
          : <div className="sub">Downside to the exit line, entry location, weekly trend, weekly RSI and earlier tests of the 52-week high.</div>}</div></div>
      <CheckList checks={entry.checks ?? []} />
      {bits.length > 0 && <div className="sub" style={{ marginTop: 6 }}>{bits.join(" · ")}</div>}
    </Card>
  );
}

/** Verdict & plan (Option A): the one long-term call, why, what each kind of reader can do, the levels and the steps.  Bottom of Stock Research. */
function VerdictPanel({ d, tech, symbol, exchange, basis, avg, setAvg, fallback, showPlan, planner }: { d: Any; tech: Any; symbol: string; exchange: string; basis: string; avg: string; setAvg(v: string): void; fallback: Any | null; showPlan: boolean; planner: (() => void) | null }) {
  const [risk, setRisk] = useRemembered<string>("rs.risk", "Moderate"), [years, setYears] = useRemembered<string>("rs.years", "1");
  const avgD = useDebounced(avg, 400), avgN = Number(avgD) > 0 ? Number(avgD) : undefined;
  const q = useLoad(() => api.get<{ plan: Any }>(`/stocks/${encodeURIComponent(symbol)}/plan`, { exchange, basis, risk, years, avg_price: avgN } as Any), [symbol, exchange, basis, risk, years, avgN]);
  const plan = (q.data?.plan ?? fallback) as Any, sc = d.scores ?? {}, lv = d.levels ?? {};
  const tile = (head: string, v: number | null, word: string | null, tone: string, text: string) => (
    <div className="tile" style={{ minWidth: 0 }}><div className="tl">{head}</div>
      <div className={`tv ${tone}`} style={{ fontSize: "1.3rem" }}>{v == null ? "n/a" : Math.round(v)}{word ? ` · ${word}` : ""}</div><div className="ts">{text}</div></div>);
  const trendTone = band(sc.trend).tone, entryTone = sc.entry == null ? "muted" : sc.entry >= 70 ? "good" : sc.entry >= 45 ? "warn" : "bad";
  const levels: [string, number | null, string][] = [["Today", lv.price, ""],
    ...(lv.buy_zone ? [[`Buy zone`, lv.buy_zone[1], "good"] as [string, number, string]] : lv.buy_at != null ? [["Buy at or below", lv.buy_at, "good"] as [string, number, string]] : []),
    // the trigger and the exit line are often the same 200-DMA: one tile then says both ways of crossing it, instead of two tiles with one number
    ...(lv.trigger != null && lv.trigger !== lv.exit_line ? [[lv.price != null && lv.price > lv.trigger ? "Buy if this week closes above" : "Buy after a weekly close above", lv.trigger, "warn"] as [string, number, string]] : []),
    ...(lv.exit_line != null ? [[lv.trigger != null && lv.trigger === lv.exit_line ? `${lv.dma_label ?? 200}-DMA · weekly close above buys, below sells` : `Exit line · weekly close below ${lv.dma_label ?? 200}-DMA`, lv.exit_line, lv.trigger === lv.exit_line ? "warn" : "bad"] as [string, number, string]] : [])];
  const who: [string, string, boolean][] = [["New investor (1 year+)", d.you?.new, false], ["Already own it", d.you?.own, false], ["Trader (days to months)", d.you?.trade, true]];
  return (
    <Card>
      <div className="stack" style={{ gap: 18 }}>
        <div className="row between" style={{ alignItems: "flex-start", gap: 12 }}>
          <div><div className="sub">Verdict &amp; plan · holding period 1 year · valid until {d.valid_until}</div>
            <h2 style={{ margin: "4px 0 0", fontSize: "1.45rem", lineHeight: 1.25 }}>{d.headline}</h2></div>
          <CallPill action={d.call} />
        </div>
        <div className="grid g3">
          {tile("Business · decides if", sc.business, d.own?.answer, d.own?.tone ?? "warn", (d.own?.why ?? []).slice(1, 3).join(" · ") || (d.own?.why ?? [""])[0])}
          {tile("Trend · decides when", sc.trend, sc.trend_word, trendTone, (d.timing?.why ?? [""])[0])}
          {tile(d.entry_tile?.head ?? "Entry today · decides how much", sc.entry, sc.entry_word, d.entry_tile && !d.entry_tile.active ? "muted" : entryTone, d.entry_tile?.note ?? tech.entry?.checks?.[0]?.value ?? "")}
        </div>
        <div className="tile" style={{ minWidth: 0 }}><div style={{ fontWeight: 700, marginBottom: 6 }}>{d.why?.title}</div><div style={{ lineHeight: 1.55 }}>{d.why?.text}</div></div>
        <div className="stack" style={{ gap: 8 }}>
          <b>What you can do now</b>
          {who.map(([label, text, trade]) => (
            <div className={`row between${trade && planner ? " trade-row" : ""}`} key={label} style={{ padding: "10px 0", borderTop: "1px solid var(--row)", gap: 12, flexWrap: "wrap" }}>
              <b style={{ minWidth: 190 }}>{label}</b><span className="grow" style={{ minWidth: 240 }}>{text}</span>
              {trade && planner && <button className="btn primary" onClick={planner}>Open Trade Planner →</button>}
            </div>))}
        </div>
        <div className="grid g3">
          {levels.map(([l, px, t]) => <div className="tile" key={l} style={{ minWidth: 0 }}><div className={`tl ${t}`}>{l}</div><div className="tv">{money(px)}{t && lv.price && px ? <small className={t}> {signed((px / lv.price - 1) * 100, 1)}</small> : null}</div></div>)}
          <div className="tile"><div className="tl">Next review</div><div className="tv" style={{ fontSize: "1rem" }}>{String(d.valid_until).replace(/^the next quarterly result ?/, "") || "next quarterly result"}</div></div>
        </div>
        {showPlan && <div className="stack" style={{ gap: 10, borderTop: "1px solid var(--row)", paddingTop: 14 }}>
          <div className="row" style={{ gap: 16, flexWrap: "wrap", alignItems: "center" }}>
            <b>Your plan</b>
            <Pills label="Risk profile" items={RISKS} value={risk as (typeof RISKS)[number]["id"]} onChange={setRisk} />
            <Pills label="Holding period" items={YEARS} value={years as (typeof YEARS)[number]["id"]} onChange={setYears} />
            <label className="row" style={{ gap: 8 }}><span className="sub">Your average (optional)</span><input inputMode="decimal" value={avg} onChange={(e) => setAvg(e.target.value.replace(/[^0-9.]/g, ""))} placeholder="Rs" style={{ maxWidth: 120 }} /></label>
          </div>
          {plan?.intro && <div className="sub">{plan.intro}</div>}
          <ol style={{ margin: 0, paddingLeft: 20, display: "flex", flexDirection: "column", gap: 6 }}>
            {(plan?.steps ?? []).map((st: [string, string, string]) => <li key={st[0]}><b className={st[2] === "info" ? "" : st[2]}>{st[0]}:</b> {st[1]}</li>)}
          </ol>
        </div>}
        {(d.change ?? []).length > 0 && <details className="more"><summary>What would change the answer</summary><ul style={{ margin: "6px 0 0", paddingLeft: 18 }}>{d.change.map((c: string) => <li key={c} className="small">{c}</li>)}</ul></details>}
        <div className="sub">A rule-based reading of the scores and levels, not personal advice.</div>
      </div>
    </Card>
  );
}
