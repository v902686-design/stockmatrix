import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { Bars } from "../components/charts";
import { Card, ErrorNote, Loading, Notice, Pills, Ring, ScoreLegend, Segmented, Table } from "../components/ui";
import { ist, money, moveTone, signed } from "../format";
import { useLoad, useRemembered } from "../hooks";
import type { Any, Market } from "../types";

const TIERS = [{ id: "large", label: "Large cap" }, { id: "mid", label: "Mid cap" }, { id: "small", label: "Small cap" }] as const;
type Tier = (typeof TIERS)[number]["id"];
const SCREEN_NAME: Record<string, string> = { golden_cross: "Trend Setters", momentum: "Breakout Watch", structure: "Staircase Climbers", trader: "Chart Setups", trader_warn: "Weakness Signals", smc: "Smart-Money Setups", volume: "Volume Gainers", reclaim: "Comeback Trail", reversal: "First Light", garp: "Sweet Spot", checklist: "All 5 Yes" };
/** Each group of screens has its own colour and symbol so the three groups (and the list that is open) are easy to tell apart. */
const GROUP_LOOK: Record<string, { key: string; icon: string }> = { golden_cross: { key: "trend", icon: "↗" }, momentum: { key: "trend", icon: "↗" }, structure: { key: "trend", icon: "↗" }, trader: { key: "trend", icon: "⚡" }, trader_warn: { key: "back", icon: "⚠" }, smc: { key: "trend", icon: "◈" }, volume: { key: "trend", icon: "▲" }, reclaim: { key: "back", icon: "↺" }, reversal: { key: "back", icon: "↺" }, garp: { key: "value", icon: "◆" }, checklist: { key: "value", icon: "✓" } };

function IndexTiles({ m }: { m: Market }) {
  if (!m.indices.length) return null;
  return (
    <div className="grid g4">{m.indices.map((i) => {
      const t = moveTone(i.pct);
      return <div className="tile bar" key={i.name} style={{ ["--c" as string]: `var(--${t === "muted" ? "mu" : t})` }}>
        <div className="tl">{i.name}</div><div className="tv">{i.price.toLocaleString("en-IN", { maximumFractionDigits: 2 })}</div><div className={`ts ${t}`}>{i.pct >= 0 ? "▲" : "▼"} {signed(i.pct)}</div></div>;
    })}</div>
  );
}

function Movers({ title, rows }: { title: string; rows: Market["gainers"] }) {
  const nav = useNavigate();
  return (
    <Card title={title}>
      {rows.length === 0 ? <div className="sub">Nothing to show.</div> : rows.map((r) => (
        <div className="row between" key={r.symbol} style={{ padding: "6px 0", borderTop: "1px solid var(--row)" }}>
          <div style={{ minWidth: 0 }}><button className="sym" onClick={() => nav(`/research/${r.symbol}`)} title={`Research ${r.symbol}`}>{r.symbol}</button><div className="sub" style={{ whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis", maxWidth: 190 }}>{r.name}</div></div>
          <div className="right"><div>{money(r.price)}</div><div className={`small ${moveTone(r.pct)}`}>{r.pct >= 0 ? "▲" : "▼"} {signed(r.pct)}</div></div>
        </div>))}
    </Card>
  );
}

function Health({ b }: { b: NonNullable<Market["breadth"]> }) {
  const tot = b.advances + b.declines + b.unchanged || 1;
  return (
    <Card title="Market health" sub={`Advances against declines · ${b.sentiment}`}>
      <div style={{ display: "flex", height: 12, borderRadius: 6, overflow: "hidden", background: "var(--row)" }} role="img" aria-label={`${b.advances} advancing, ${b.declines} declining`}>
        <i style={{ width: `${(b.advances / tot) * 100}%`, background: "var(--good)" }} /><i style={{ width: `${(b.unchanged / tot) * 100}%`, background: "var(--mu)" }} /><i style={{ width: `${(b.declines / tot) * 100}%`, background: "var(--bad)" }} />
      </div>
      <div className="row between small" style={{ marginTop: 6 }}><span className="good">▲ {b.advances} advancing</span><span className="mu">{b.unchanged} unchanged</span><span className="bad">▼ {b.declines} declining</span></div>
    </Card>
  );
}

// ---------------------------------------------------------------------------------------------------------------- screens
type Row = Any;
const sizeLabel = (t: string) => TIERS.find((x) => x.id === t)?.label ?? t;

function SymbolCell({ r }: { r: Row }) {
  const nav = useNavigate();
  return <td><button className="sym" onClick={() => nav(`/research/${r.symbol}`)} title={`Research ${r.symbol}`}>{r.symbol}</button><div className="sub">{r.sector}</div>{r.rs != null && <div className="small" title="Relative strength rating: how this stock's 3, 6 and 12 month returns rank against every scanned stock (99 is the strongest)"><b className={r.rs >= 80 ? "good" : r.rs >= 50 ? "" : "bad"}>RS {r.rs}</b></div>}</td>;
}
const Sub = ({ children }: { children: React.ReactNode }) => <div className="sub">{children}</div>;
const ScoreCell = ({ r }: { r: Row }) => <td><div className="row" style={{ gap: 8, flexWrap: "nowrap" }}><Ring pct={r.conviction} size={36} stroke={4} />{r.fund != null && <span className="sub nowrap">Fund. {Math.round(r.fund)}%</span>}</div></td>;
const Mom = ({ r }: { r: Row }) => <td>{r.rsi != null && r.adx != null ? <><div>RSI {Math.round(r.rsi)}</div><Sub>ADX {Math.round(r.adx)}</Sub></> : <Sub>n/a</Sub>}</td>;
const Vol = ({ r }: { r: Row }) => <td className="num">{r.vol_x == null ? "n/a" : `${r.vol_x.toFixed(1)}x`}</td>;
const Inv = ({ r }: { r: Row }) => <td><div>{money(r.invalidation)}</div>{r.risk_pct != null && <Sub>{r.risk_pct.toFixed(1)}% below price</Sub>}{r.atr_stop && <Sub>{r.atr_mult} x ATR: {money(r.atr_stop)}</Sub>}</td>;

/** One row of the short-term chart lists.  Standard users get rows without score, stop or targets, so every advisory part is conditional. */
const chartRow = (r: Row): React.ReactNode => <><SymbolCell r={r} />
  <td><b className={r.bias === "bull" ? "good" : "bad"}>{r.pattern}</b><Sub>{r.kind}</Sub><span className={r.status === "Confirmed" ? "good small" : "warn small"}>{r.status}</span>{r.others?.length ? <Sub>+ {r.others.map((o: Any) => o.pattern).join(", ")}</Sub> : null}</td>
  <td>{money(r.price)}<Sub>at the {r.level}</Sub><Sub>{r.date}{r.age === 0 ? " · today" : ` · ${r.age} session${r.age === 1 ? "" : "s"} ago`}</Sub></td>
  <td className="num">{r.vol_x == null ? "n/a" : `${r.vol_x.toFixed(1)}x`}<Sub>RSI {Math.round(r.rsi)}</Sub></td>
  {r.stop != null && <td>{money(r.stop)}<Sub>{r.risk_pct.toFixed(1)}% {r.bias === "bull" ? "below" : "above"} price</Sub>{r.t1 != null && <Sub>1R {money(r.t1)} · 2R {money(r.t2)}</Sub>}{r.flags?.[0] && <Sub>{r.flags[0]}</Sub>}{r.bias === "bull" && <Sub><Link to={`/planner/${r.symbol}?setup=${encodeURIComponent(r.pattern)}&entry=${r.price}&stop=${r.stop}`}>Plan this trade →</Link></Sub>}</td>}
  {r.conviction != null && <ScoreCell r={r} />}
</>;
const chartHead = (r0?: Row) => ["Stock", "Setup", "Where", "Volume", ...(r0 && r0.stop != null ? ["Stop and targets"] : []), ...(r0 && r0.conviction != null ? ["Score"] : [])];

/** Smart-money setups: the elements that agree, the zone to watch and (for Admin and Premium) stop and targets. */
const smcRow = (r: Row): React.ReactNode => <><SymbolCell r={r} />
  <td><b className={r.bias === "bull" ? "good" : "bad"}>{r.elements.length} signals agree</b><Sub>{r.elements.join(" · ")}</Sub><span className={r.stage === "In zone" ? "good small" : "warn small"}>{r.stage}</span></td>
  <td>{money(r.price)}<Sub>{r.zone_kind} {money(r.zone_lo)} – {money(r.zone_hi)}</Sub><Sub>{r.bias === "bull" ? "Broke above" : "Broke below"} {money(r.bos_level)}{r.bos_age === 0 ? " today" : ` ${r.bos_age} session${r.bos_age === 1 ? "" : "s"} ago`}</Sub>{r.sweep_level != null && <Sub>Swept {money(r.sweep_level)}</Sub>}</td>
  <td className="num">{r.vol_x == null ? "n/a" : `${r.vol_x.toFixed(1)}x`}<Sub>on the break</Sub></td>
  {r.stop != null && <td>{money(r.stop)}<Sub>{r.risk_pct.toFixed(1)}% {r.bias === "bull" ? "below" : "above"} price</Sub><Sub>1R {money(r.t1)} · 2R {money(r.t2)}</Sub>{r.target_swing != null && <Sub>Next swing {money(r.target_swing)}</Sub>}{r.flags?.[0] && <Sub>{r.flags[0]}</Sub>}{r.bias === "bull" && <Sub><Link to={`/planner/${r.symbol}?setup=${encodeURIComponent("Smart-money: " + r.elements.join(" + "))}&entry=${r.price}&stop=${r.stop}`}>Plan this trade →</Link></Sub>}</td>}
  {r.conviction != null && <ScoreCell r={r} />}
</>;
const smcHead = (r0?: Row) => ["Stock", "Setup", "Zone", "Volume", ...(r0 && r0.stop != null ? ["Stop and targets"] : []), ...(r0 && r0.conviction != null ? ["Score"] : [])];

const TIERED: Record<string, { head: string[]; row: (r: Row) => React.ReactNode; blurb: string; foot: string | ((d: Any) => string) }> = {
  golden_cross: {
    blurb: "The 50-day average has crossed above the 200-day, with the trend, volume and liquidity to back it up. Best 10 in each size group.",
    head: ["Stock", "Company", "Price", "Crossover", "Volume", "Momentum", "Invalidation", "Score"],
    row: (r) => <><SymbolCell r={r} /><td>{String(r.name).slice(0, 28)}</td><td>{money(r.price)}{r.mcap ? <Sub>Mcap Rs {Math.round(r.mcap).toLocaleString("en-IN")} Cr</Sub> : null}</td>
      <td><span className={r.fresh ? "good" : "warn"} style={{ fontWeight: 650 }}>{r.fresh ? "Fresh" : "Post-cross"}</span> <span className="sub">· {r.since} sessions ago</span>{r.flags?.[0] && <Sub>{r.flags[0]}</Sub>}</td>
      <Vol r={r} /><Mom r={r} /><Inv r={r} /><ScoreCell r={r} /></>,
    foot: "Crossover within the last 60 sessions (Fresh means the last 20), price above both averages, 200-day average rising, and a minimum daily traded value. Size groups follow market-cap rank: top 100 large, next 150 mid, the rest small. Invalidation is the 200-day average.",
  },
  momentum: {
    blurb: "Strong uptrends breaking out of a decoded base (VCP, cup and handle, bull flag or trendline) on rising volume. Best 10 in each size group.",
    head: ["Stock", "Pattern", "Breakout trigger and volume", "Key catalyst", "Invalidation", "Relative strength", "Score"],
    row: (r) => <><SymbolCell r={r} /><td><b>{r.pattern}</b><div className={r.status === "Breakout" ? "good small" : "warn small"}>{r.status}</div></td>
      <td>Above {money(r.pivot)}<Sub>{r.vol_x == null ? "n/a" : `${r.vol_x.toFixed(1)}x volume`}{r.status === "Setup" ? "" : r.since === 0 ? " · today" : ` · ${r.since} session${r.since === 1 ? "" : "s"} ago`}</Sub>{r.flags?.[0] && <Sub>{r.flags[0]}</Sub>}</td>
      <td className="sub" style={{ maxWidth: 220 }}>{r.catalyst || "No standout fundamental trigger"}</td><Inv r={r} />
      <td>{r.rs_pp == null ? "n/a" : `${r.rs_pp >= 0 ? "+" : ""}${Math.round(r.rs_pp)} pts`}<Sub>RSI {Math.round(r.rsi)} · ADX {Math.round(r.adx)}</Sub></td>
      <td><div className="row" style={{ gap: 8, flexWrap: "nowrap" }}><Ring pct={r.conviction} size={36} stroke={4} /><b>{r.score10?.toFixed(1)}/10</b></div></td></>,
    foot: "Needs the 20, 50 and 200 averages stacked up, price within 15% of its 52-week high, and a close above the prior 60-session high on at least 1.5x the 20-day average volume. Pattern names are rule-based reads of the price chart, not certainties. Relative strength is the six-month return above the Nifty 50.",
  },
  structure: {
    blurb: "Stocks whose swing highs and swing lows are both stepping up, with rising volume on the climbs, a stacked trend and a stop close below. Best 10 in each size group.",
    head: ["Stock", "Stage", "Swing highs and lows", "Volume", "Momentum", "Stop", "Score"],
    row: (r) => <><SymbolCell r={r} /><td><b className={r.stage === "Breakout" ? "good" : r.stage === "Pullback" ? "warn" : ""}>{r.stage}</b>
      <Sub>{r.stage === "Above H2" || r.stage === "Breakout" ? `${Math.abs(r.to_h2).toFixed(1)}% above H2` : `${r.to_h2.toFixed(1)}% to H2`}</Sub>{r.flags?.[0] && <Sub>{r.flags[0]}</Sub>}</td>
      <td>{money(r.price)}<Sub>Highs {money(r.h1)} → {money(r.h2)} (+{r.step_h}%)</Sub><Sub>Lows {money(r.l1)} → {money(r.l2)} (+{r.step_l}%)</Sub></td>
      <td>{r.vol_ratio.toFixed(1)}x<Sub>up legs vs pullbacks</Sub>{r.vol_x != null && <Sub>Breakout {r.vol_x.toFixed(1)}x</Sub>}</td><Mom r={r} /><Inv r={r} />
      <td><div className="row" style={{ gap: 8, flexWrap: "nowrap" }}><Ring pct={r.conviction} size={36} stroke={4} />{r.fund != null && <span className="sub nowrap">Fund. {Math.round(r.fund)}%</span>}</div></td></>,
    foot: "H1, H2 are the last two swing highs and L1, L2 the last two swing lows (5-bar pivots that moved at least 1.5 ATR); H2 > H1 and L2 > L1, the pullback low has not broken L2, and weekly bars show the same staircase. Price is above the 20-day EMA, 50-day and 200-day average (stacked and rising), ADX is 20 or more, RSI has held 45 or more for 20 sessions, volume on the last rise beat the pullback, and the stop (L2 less half an ATR) is within 10% of price. Breakout means a close above H2 on 1.5x volume within 10 sessions.",
  },
  trader: {
    blurb: "Bullish candlestick patterns, 20-day breakouts and pullbacks to a rising average, each at a meaningful level. Short-term (days to weeks). Best 10 in each size group.",
    head: [], row: chartRow,
    foot: "A reversal pattern counts only after a move of 6% or more into it and at the 200-day or 50-day average or the prior 60-day low. Breakouts need a close above the 20-day high on 1.5x average volume; pullbacks a rising 50-day with RSI cooled. Signals last 3 sessions: Confirmed once a later close clears the pattern's high. The stop is below the pattern's low less half an ATR; setups with a stop more than 10% away are left out. Short-term signals, not a long-term verdict.",
  },
  trader_warn: {
    blurb: "Bearish candlestick patterns forming at a meaningful level: weakness to be aware of in stocks you follow. Best 10 in each size group.",
    head: [], row: chartRow,
    foot: "The mirror of the chart setups: a reversal pattern after a rise of 6% or more, at the 200-day or 50-day average or the prior 60-day high, or a continuation pattern in an established downtrend. Confirmed once a later close goes below the pattern's low. These are warnings, not instructions.",
  },
  smc: {
    blurb: "A break of structure together with a liquidity sweep, an order block or a price gap, with price back at the zone. The more signals agree, the higher it ranks. Short-term (days to weeks). Best 10 in each size group.",
    head: [], row: smcRow,
    foot: "Swings are 3-bar pivots at least 1 ATR apart. Break of structure: the first close beyond the last swing high (low for bearish) in the last 10 sessions. Liquidity sweep: a wick through the last swing low by 0.1 ATR or more that closed back inside. Order block: the last down candle (up candle for bearish) before the push that made the break. Price gap: three candles where the first high is below the third low by 0.5 ATR or more, until price trades back through it. Listed when price is in the zone or at most 4 ATR above it; the stop is beyond the zone and the sweep less half an ATR, within 10% of price. These are rule-based reads of the chart, not predictions.",
  },
  volume: {
    blurb: "Stocks that closed higher on the last session with volume well above their recent average. Volume alone does not say who is buying or why, so check the news and the chart too. Best 15 in each size group.",
    head: ["Stock", "Volume", "Price", "Trend", "Momentum", "Score"],
    row: (r) => <><SymbolCell r={r} />
      <td><b>{r.vol_x == null ? "n/a" : `${r.vol_x.toFixed(1)}x average`}</b>{r.turnover_cr != null && <Sub>Rs {r.turnover_cr.toLocaleString("en-IN")} Cr traded</Sub>}{r.prior_up_days > 0 && <Sub>{r.prior_up_days} of the 5 days before above average</Sub>}</td>
      <td>{money(r.price)}<div className={`small ${moveTone(r.chg_pct)}`}>{signed(r.chg_pct, 1)} on the day</div></td>
      <td>{r.above50 ? "Above" : "Below"} 50-day<Sub>{r.above200 == null ? "200-day n/a" : r.above200 ? "Above 200-day" : "Below 200-day"}</Sub>{r.from_high != null && <Sub>{Math.abs(r.from_high).toFixed(1)}% below the 52-week high</Sub>}</td>
      <td>{r.rsi == null ? "n/a" : `RSI ${Math.round(r.rsi)}`}{r.flags?.[0] && <Sub>{r.flags[0]}</Sub>}</td><ScoreCell r={r} /></>,
    foot: (d) => `Needs the last session's volume at least ${d.params?.vol_min ?? 2}x the average of the ${d.params?.avg_days ?? 20} sessions before it, a close at least ${d.params?.chg_min ?? 1}% above the previous close, and the traded-value floor of the other lists. The score favours a bigger volume multiple, a close near the day's high, price above its 50-day and 200-day averages, nearness to the 52-week high and RSI that is not overheated.${d.session ? ` Session of ${d.session}.` : ""}`,
  },
  reclaim: {
    blurb: "Stocks that spent time below their 200-day average and have climbed back above it.",
    head: ["Stock", "Stage", "200-day and golden cross", "Volume", "Momentum", "Invalidation", "Score"],
    row: (r) => <><SymbolCell r={r} /><td><b>{r.stage}</b>{r.since != null && <Sub>{r.since} sessions ago</Sub>}</td>
      <td>{money(r.price)}<Sub>200-day {money(r.sma200)}{r.golden ? " · golden cross" : ""}</Sub>{r.flags?.[0] && <Sub>{r.flags[0]}</Sub>}</td><Vol r={r} /><Mom r={r} /><Inv r={r} /><ScoreCell r={r} /></>,
    foot: "Price has closed back above a rising or flattening 200-day average. Invalidation is a close back below it.",
  },
  reversal: {
    blurb: "Below the 200-day average but just back above the 50-day, with room to run to the 200-day.",
    head: ["Stock", "Crossed 50-day", "Price, 50-day and 200-day", "Volume", "Momentum", "Stop and reward", "Score"],
    row: (r) => <><SymbolCell r={r} /><td><b>{r.state50 ?? "Crossed"}</b>{r.since != null && <Sub>{r.since} sessions ago</Sub>}</td>
      <td>{money(r.price)}<Sub>50-day {money(r.sma50)} · 200-day {money(r.sma200)}</Sub>{r.flags?.[0] && <Sub>{r.flags[0]}</Sub>}</td><Vol r={r} /><Mom r={r} />
      <td>Stop {money(r.stop)}{r.risk_pct != null && <Sub>{r.risk_pct.toFixed(1)}% risk</Sub>}{r.rr != null && <Sub>Reward : risk {Number(r.rr).toFixed(1)}</Sub>}</td>
      <td><div className="row" style={{ gap: 8, flexWrap: "nowrap" }}><Ring pct={r.conviction} size={36} stroke={4} />{r.score10 != null && <b>{r.score10.toFixed(1)}/10</b>}</div></td></>,
    foot: "A crossover candle that closed in the upper half of its range on above-average volume, RSI rising, a flat or curling 50-day, and a fundamental score above the floor. The stop is the tighter of the 10-session swing low and the 50-day less half an ATR; reward is the distance to the 200-day.",
  },
};

export function TieredScreen({ id, data }: { id: string; data: Any }) {
  const spec = TIERED[id];
  const [side, setSide] = useRemembered<string>("smc_side", "bull");
  const tiers = (id === "smc" && side === "bear" ? data.warn : data.tiers) ?? {};
  const [tier, setTier] = useRemembered<Tier>(`tier_${id}`, "large");
  const rows: Row[] = tiers[tier] ?? [];
  if (!spec) return <Notice tone="info">This list is new and this page cannot show it yet. Reload the page, or choose another list above.</Notice>;      // the API can offer a list before the web app knows it
  return (
    <Card title={SCREEN_NAME[id]} sub={spec.blurb} look={GROUP_LOOK[id]?.key}>
      {id === "smc" && <div style={{ marginBottom: 10 }}><Pills label="Direction" value={side} onChange={setSide} items={[{ id: "bull", label: "Bullish" }, { id: "bear", label: "Bearish (warnings)" }]} /></div>}
      <Pills label="Size group" value={tier} onChange={setTier} items={TIERS.map((t) => ({ id: t.id, label: `${t.label} (${(tiers[t.id] ?? []).length})` }))} />
      <div style={{ marginTop: 12 }}>
        {rows.length === 0 ? <div className="sub">No stock in this group passes the screen right now.</div> : <Table head={(spec.head.length ? spec.head : id === "smc" ? smcHead(rows[0]) : chartHead(rows[0])).map((h) => ({ label: h }))}>{rows.map((r) => <tr key={r.symbol}>{spec.row(r)}</tr>)}</Table>}
      </div>
      {id === "momentum" && rows.some((r) => r.breakdown) && (
        <div style={{ marginTop: 16 }}><h3 className="h2">Setup breakdown: top 3</h3>
          {rows.filter((r) => r.breakdown).map((r) => (
            <div key={r.symbol} style={{ marginTop: 10 }}><div className="sub"><b>{r.symbol}</b> · {r.pattern} · {r.score10?.toFixed(1)}/10</div>
              <ul style={{ margin: "2px 0 0 18px", fontSize: ".88rem" }}><li><b>Base structure.</b> {r.breakdown.base}</li><li><b>Breakout.</b> {r.breakdown.valid}</li><li><b>Targets.</b> {r.breakdown.targets}</li><li><b>Risk.</b> {r.breakdown.risk}</li></ul></div>))}
        </div>)}
      <div className="sub" style={{ marginTop: 12 }}>{typeof spec.foot === "function" ? spec.foot(data) : spec.foot} Scanned {data.scanned} companies after the last close. Click a symbol to research it.</div>
      <ScoreLegend />
    </Card>
  );
}

function GarpScreen({ data }: { data: Any }) {
  const [tier, setTier] = useRemembered<string>("tier_garp", "all");
  const [sector, setSector] = useRemembered<string>("sector_garp", "All sectors");
  const [who, setWho] = useState<string | null>(null);
  const nav = useNavigate();
  const picks: Row[] = data.picks ?? [], rejected: Row[] = data.rejected ?? [];
  const sectors = Object.keys(data.sectors ?? {}).sort();
  const keep = (r: Row) => (tier === "all" || r.tier === tier) && (sector === "All sectors" || r.sector === sector);
  const rows = picks.filter(keep), shown = rows.slice(0, 10), rej = rejected.filter(keep);
  const sel = shown.find((r) => r.symbol === who) ?? shown[0];
  const fmt = (x: number | null | undefined, d = 1) => (x == null ? "n/a" : x.toFixed(d));
  return (
    <Card title="Sweet Spot" look="value" sub="Companies that pass every quality gate (returns, balance sheet, cash conversion, earnings record, dilution, promoter holding, growth) and still trade inside their sector valuation band.">
      <div className="row" style={{ marginBottom: 10 }}>
        <Pills label="Size group" value={tier} onChange={setTier} items={[{ id: "all", label: `All (${picks.length})` }, ...TIERS.map((t) => ({ id: t.id, label: `${t.label} (${picks.filter((r) => r.tier === t.id).length})` }))]} />
        <select aria-label="Sector" value={sector} onChange={(e) => setSector(e.target.value)}><option>All sectors</option>{sectors.map((s) => <option key={s}>{s}</option>)}</select>
      </div>
      <div className="sub" style={{ marginBottom: 8 }}>{rows.length} qualifying{rows.length > 10 ? ", showing the top 10" : ""} · {data.scanned} of {data.universe} companies checked.</div>
      {shown.length === 0 ? <div className="sub">No company in this selection passes every gate at a reasonable valuation right now.</div> : (
        <Table head={["Stock", "Valuation", "Quality", "What could close the gap", "Main risk", "Score"].map((h) => ({ label: h }))}>
          {shown.map((r) => <tr key={r.symbol}>
            <td><button className="sym" onClick={() => nav(`/research/${r.symbol}`)}>{r.symbol}</button><Sub>{sizeLabel(r.tier)} · {r.sector}</Sub>{r.confirm?.length ? <Sub>Also: {r.confirm.join(", ")}</Sub> : null}</td>
            <td>P/E {fmt(r.pe)}<Sub>PEG {fmt(r.peg, 2)} · P/B {fmt(r.pb, 2)}</Sub></td><td>ROE {fmt(r.roe)}% · ROCE {fmt(r.roce)}%<Sub>D/E {fmt(r.de, 2)} · cash {fmt(r.cfo, 2)}x profit</Sub></td>
            <td className="sub" style={{ maxWidth: 240 }}>{r.catalyst}</td><td className="sub" style={{ maxWidth: 220 }}>{r.risk}</td>
            <td><b className={r.score >= 8 ? "good" : r.score >= 6 ? "warn" : "muted"} style={{ fontSize: "1.1rem" }}>{r.score}</b><span className="sub">/10</span></td></tr>)}
        </Table>)}
      {sel && (
        <div style={{ marginTop: 16 }}>
          <label className="field" style={{ maxWidth: 360 }}>Research note<select value={sel.symbol} onChange={(e) => setWho(e.target.value)}>{shown.map((r) => <option key={r.symbol} value={r.symbol}>{r.symbol}: {r.name}</option>)}</select></label>
          <div className="grid g3" style={{ marginTop: 10 }}>
            {([["Why it is fundamentally sound", sel.sound], ["Why it looks cheap", sel.cheap], ["What could make it a value trap", (sel.breakers ?? []).slice(0, 6)]] as [string, string[]][]).map(([t, items]) => (
              <div className="card" key={t}><h3 className="h2">{t}</h3><ul style={{ margin: "6px 0 0 18px", fontSize: ".88rem" }}>{(items ?? []).map((x) => <li key={x}>{x}</li>)}</ul></div>))}
          </div>
          {sel.cyclical && <div className="sub" style={{ marginTop: 8 }}>Cyclical sector: P/E is lowest at peak earnings, so the score is capped when the operating margin is far above its 3-year average.</div>}
        </div>)}
      <details className="more" style={{ marginTop: 14 }}><summary>Rejected: cheap on valuation but failed a quality filter ({rej.length})</summary>
        {rej.length === 0 ? <div className="sub">Nothing in this selection.</div> : rej.map((r) => <p key={r.symbol} style={{ margin: "8px 0" }}><b>{r.symbol}</b> · {sizeLabel(r.tier)} · {r.sector} — P/E {fmt(r.pe)}. <span className="mu">{(r.reasons ?? []).slice(0, 3).join("; ")}.</span></p>)}</details>
      <div className="sub" style={{ marginTop: 12 }}>Score 1 to 10 is 55% quality and 45% valuation, from the same checks as the Fundamental tab. Technical confirmation is separate and does not change the score.</div>
    </Card>
  );
}

const PERIODS = [{ id: "1", label: "Swing (1 month)" }, { id: "3", label: "1–3 months" }, { id: "6", label: "3–6 months" }];

/** All 5 Yes: the entry plan's five pre-buy questions answered for every stock after the close; near misses show the one that failed. */
export function ChecklistScreen({ data }: { data: Any }) {
  const [period, setPeriod] = useRemembered<string>("ck_period", "3");
  const [tier, setTier] = useRemembered<Tier>("tier_checklist", "large");
  const nav = useNavigate();
  const g = data.periods?.[period] ?? { picks: {}, near: {} };
  const rows: Row[] = g.picks?.[tier] ?? [], near: Row[] = g.near?.[tier] ?? [];
  const f2 = (x?: number | null) => (x == null ? "n/a" : x.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 }));
  const open = (sym: string) => nav(`/planner/${encodeURIComponent(sym)}`);
  return (
    <Card title="All 5 Yes" look="value" sub="Every stock where the entry plan's checklist is all yes after the last close: in a buy zone, a clear stop, reward:risk 2 or more, RSI below 70 (below 30 only in an uptrend or at weekly support), and no FOMO run-up.">
      <div className="row" style={{ gap: 12, flexWrap: "wrap", marginBottom: 10 }}>
        <Pills label="Plan period" value={period} onChange={setPeriod} items={PERIODS.map((p) => ({ id: p.id, label: `${p.label} (${Object.values(data.periods?.[p.id]?.picks ?? {}).flat().length})` }))} />
        <Pills label="Size group" value={tier} onChange={setTier} items={TIERS.map((t) => ({ id: t.id, label: `${t.label} (${(g.picks?.[t.id] ?? []).length})` }))} />
      </div>
      {rows.length === 0 ? <div className="sub">No stock in this group passes all five today. The near misses below are one condition away.</div> : (
        <Table head={["Stock", "Price", "Buy zone", "Stop", "Target · reward:risk", "RSI", "5 days"].map((h) => ({ label: h }))}>
          {rows.map((r) => <tr key={r.symbol}>
            <td><button className="sym" onClick={() => open(r.symbol)}>{r.symbol}</button><Sub>{r.sector}</Sub></td>
            <td>{f2(r.price)}</td>
            <td>{r.zone ? <>{f2(r.zone.lo)}–{f2(r.zone.hi)}<Sub>{r.zone.case}</Sub></> : "n/a"}</td>
            <td>{f2(r.stop)}<Sub>-{r.stop_pct}%</Sub></td>
            <td>{f2(r.target)}<Sub><b className="good">{r.rr}x</b></Sub></td>
            <td>{r.rsi?.toFixed(0)}{r.rsi_dip && <Sub><span className="good">dip-buy (oversold in uptrend)</span></Sub>}</td>
            <td className={(r.gain_5d ?? 0) >= 0 ? "good" : "bad"}>{r.gain_5d == null ? "n/a" : `${r.gain_5d > 0 ? "+" : ""}${r.gain_5d}%`}</td></tr>)}
        </Table>)}
      <details className="more" style={{ marginTop: 14 }}><summary>Near misses: 4 of 5 yes ({near.length})</summary>
        {near.length === 0 ? <div className="sub">None in this group.</div> : (
          <Table head={["Stock", "Price", "What is missing", "Reward:risk", "RSI"].map((h) => ({ label: h }))}>
            {near.map((r) => <tr key={r.symbol}>
              <td><button className="sym" onClick={() => open(r.symbol)}>{r.symbol}</button><Sub>{r.sector}</Sub></td><td>{f2(r.price)}</td>
              <td className="sub" style={{ maxWidth: 360 }}><b className="bad">{(r.failed ?? [])[0]}</b> {r.failed_detail}</td>
              <td>{r.rr == null ? "n/a" : `${r.rr}x`}</td><td>{r.rsi?.toFixed(0)}</td></tr>)}
          </Table>)}
      </details>
      <div className="sub" style={{ marginTop: 12 }}>Built from the daily chart after the close ({data.scanned} companies, with the same liquidity floor as the other lists), so check the price is still in the zone before acting. Sorted by reward:risk. Click a symbol to open its Trade Planner, where the set-up score and the trade call add the rest of the picture. The checklist is a set of rules, not advice.</div>
    </Card>
  );
}

function Screens() {
  const list = useLoad(() => api.get<{ groups: Any[]; scanned: number | null }>("/screens"), []);
  const [pick, setPick] = useRemembered<string>("screen", "");
  const flat = useMemo(() => (list.data?.groups ?? []).flatMap((g) => g.screens as Any[]), [list.data]);
  const id = flat.find((s) => s.id === pick)?.id ?? flat[0]?.id;
  const one = useLoad(() => api.get<{ id: string; data: Any }>(`/screens/${id}`), [id], !!id);
  if (list.loading && !list.data) return <Loading rows={4} />;
  if (list.error) return <ErrorNote error={list.error} retry={list.reload} />;
  if (!flat.length) return <Notice tone="info">No lists are available for your account.</Notice>;
  return (
    <div className="stack">
      {list.data?.scanned && <div className="sub"><b>Scanned {ist(list.data.scanned)}</b> · lists are rebuilt after the market closes</div>}
      <h2 className="h2">What are you looking for?</h2>
      <div className="grid g3">{list.data!.groups.map((g: Any) => {
        const look = GROUP_LOOK[g.screens[0]?.id] ?? { key: "trend", icon: "●" };
        return (
          <div className="card grp" data-g={look.key} key={g.title}>
            <h3 className="h2 grp-h"><span className="grp-ico" aria-hidden="true">{look.icon}</span>{g.title}</h3><div className="sub" style={{ marginBottom: 6 }}>{g.about}</div>
            {g.screens.map((s: Any) => <button key={s.id} className="pick" aria-pressed={s.id === id} onClick={() => setPick(s.id)}>
              <span className="pick-t"><b>{s.title}</b><span className="mu small">{s.count == null ? "not built yet" : `${s.count} stock${s.count === 1 ? "" : "s"}`}</span></span>
              <span className="sub">{s.about}</span>{s.id === id && <span className="pick-on">✓ Showing below</span>}</button>)}
          </div>);
      })}</div>
      {one.loading || (one.data && one.data.id !== id) ? <Loading rows={5} /> : one.error ? <ErrorNote error={one.error} retry={one.reload} /> : one.data && (id === "garp" ? <GarpScreen data={one.data.data} /> : id === "checklist" ? <ChecklistScreen data={one.data.data} /> : <TieredScreen id={id} data={one.data.data} />)}
    </div>
  );
}

export function MarketPage() {
  const { vis } = useAuth();
  const [view, setView] = useRemembered<"Overview" | "Screens">("mk_view", "Overview");
  const hasScreens = ["golden_cross", "momentum", "structure", "trader", "trader_warn", "smc", "volume", "reclaim", "reversal", "garp", "checklist"].some((s) => vis(`market.${s}`));
  const mk = useLoad(() => api.get<{ market: Market | null; message: string | null }>("/market"), []);
  const m = mk.data?.market;
  const [refreshing, setRefreshing] = useState(false);
  const refresh = async () => {
    setRefreshing(true);
    try { mk.setData(await api.get("/market", { refresh: true })); } finally { setRefreshing(false); }
  };
  return (
    <div className="stack">
      <div className="row between"><h1 className="h1">Market</h1>
        {view === "Overview" && <button className="btn" onClick={refresh} disabled={refreshing}>{refreshing ? "Refreshing…" : "Refresh"}</button>}</div>
      {hasScreens && <Segmented label="Market view" items={["Overview", "Screens"] as const} value={view} onChange={setView} />}
      {view === "Screens" && hasScreens ? <Screens /> : (
        mk.loading && !mk.data ? <Loading rows={4} /> : mk.error ? <ErrorNote error={mk.error} retry={mk.reload} /> : !m ? <Notice tone="info">{mk.data?.message ?? "The market snapshot is not available right now."}</Notice> : (
          <div className="stack">
            <div className="sub">{m.open ? <span className="good">● Market open</span> : "Market closed · opens 09:15 IST"} · {m.as_of}</div>
            <IndexTiles m={m} />
            {(m.gainers.length > 0 || m.losers.length > 0) && <div className="grid g2"><Movers title="Top gainers" rows={m.gainers} /><Movers title="Top losers" rows={m.losers} /></div>}
            {m.breadth && <Health b={m.breadth} />}
            {m.sectors.length > 0 && <Card title="Sector performance today" sub={m.as_of}><Bars rows={m.sectors} /></Card>}
            {hasScreens && <Card title="Screens" sub="Rule-based lists rebuilt after the close."><button className="btn primary" onClick={() => setView("Screens")}>Open screens</button></Card>}
          </div>))}
    </div>
  );
}
