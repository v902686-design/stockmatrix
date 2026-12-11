import { Link } from "react-router-dom";
import { money } from "../format";
import type { Any } from "../types";
import { Card, Notice, Segmented } from "./ui";
import { resolveTrade, scorePct } from "../tradecall";

const TONE: Record<string, string> = { good: "good", warn: "warn", bad: "bad" };
const pct = (p: number, v: number) => `${v >= p ? "+" : ""}${(((v / p) - 1) * 100).toFixed(1)}%`;

/** The answer first: ONE trade call (tradecall.ts folds the chart plan and the set-up score together), the three numbers, and the reasons. */
export function DecisionCard({ plan, scoreCheck, advisory = true, period }: { plan: Any; scoreCheck?: { verdict: string; score: number | null; reason: string } | null; advisory?: boolean; period?: string }) {
  const h = plan.holding, d = plan.decision;
  const lv = plan.score_levels ?? {};
  const tc = advisory ? resolveTrade(d.action, scoreCheck?.verdict, scoreCheck?.score, lv, h?.action) : null;
  const call = tc ? tc.call : (h ? h.action : d.action), tone = tc ? tc.tone : (h ? h.tone : d.tone);
  const inv = advisory ? plan.investor : null;
  const months = Number(plan.months) || 3;
  return (
    <Card>
      <div className="stack">
        <div>
          <div className="sub" style={{ textTransform: "uppercase", letterSpacing: ".06em", fontSize: ".7rem", fontWeight: 600 }}>{h ? "For your position" : `Your ${period ? period.toLowerCase() : `${months}-month`} trade · today`}</div>
          <div className={TONE[tone]} style={{ fontSize: "1.9rem", fontWeight: 800, lineHeight: 1.15 }}>{call}</div>
          <div style={{ marginTop: 4 }}>{tc ? tc.headline : (h ? h.lines[0] : d.headline)}</div>
        </div>
        <div className="grid g3">
          <div className="tile"><div className="tl">Upside to resistance</div><div className="tv">{plan.up_pct == null ? "none" : `${plan.up_pct > 0 ? "+" : ""}${plan.up_pct}%`}</div><div className="ts">{plan.resistance == null ? "no swing high above" : money(plan.resistance)}</div></div>
          <div className="tile"><div className="tl">Downside to support</div><div className="tv">{plan.down_pct == null ? "none" : `-${plan.down_pct}%`}</div><div className="ts">{plan.support == null ? "no swing low below" : `${money(plan.support)}${plan.support2 ? ` · next ${money(plan.support2)}` : ""}`}</div></div>
          <div className="tile"><div className="tl">Upside per 1 of downside</div><div className="tv">{plan.rr == null ? "n/a" : `${plan.rr}x`}</div><div className="ts">Weekly {String(plan.lean.weekly).toLowerCase()} · daily {String(plan.lean.daily).toLowerCase()}</div></div>
        </div>
        {h && <div className="stack">{h.lines.map((l: string) => <div key={l}>{l}</div>)}
          <div className="grid g3">
            <div className="tile"><div className="tl">Stop</div><div className="tv">{h.stop == null ? "n/a" : money(h.stop)}</div><div className="ts">{h.stop_rule}</div></div>
            <div className="tile"><div className="tl">Trim near</div><div className="tv">{h.trim == null ? "none overhead" : money(h.trim)}</div><div className="ts">{h.trim_rule}</div></div>
            <div className="tile"><div className="tl">Add only on</div><div className="tv" style={{ fontSize: "1rem" }}>{h.add_rule && tc?.take_triggers !== false ? "A breakout retest" : "Do not add"}</div><div className="ts">{tc?.take_triggers === false ? "The set-up score does not support adding." : h.add_rule}</div></div>
          </div></div>}
        {tc && <div className="tc-why" aria-label="How this call was reached">
          <div><span className="tl">Chart today</span> <b>{h ? h.action : d.action}</b>{!h && <span className="sub"> · {d.headline}</span>}</div>
          <div><span className="tl">Set-up score</span> {scoreCheck ? <><b className={TONE[tc.band === "BUY" ? "good" : tc.band === "WATCH" ? "warn" : "bad"]}>{scorePct(scoreCheck.score)}</b>
            <span className="sub"> · {scoreCheck.verdict}{lv.watch_pct != null ? ` · watch from ${lv.watch_pct}%, buy from ${lv.buy_pct}% (${lv.risk})` : ""}</span></> : <span className="sub">not worked out yet</span>}</div>
          {tc.size_factor > 0 && tc.size_factor < 1 && <div><span className="tl">Size</span> <b>Half</b><span className="sub"> · the sizes below are already halved</span></div>}
        </div>}
        {(() => { const need = tc && tc.band === "AVOID" && lv.watch_pct != null ? [`The set-up score reaching ${lv.watch_pct}% (it is ${scorePct(scoreCheck?.score)}) would allow a half-size trade on the triggers.`] : tc && tc.band === "WATCH" && lv.buy_pct != null ? [`The set-up score reaching ${lv.buy_pct}% would allow full size.`] : [];
          const items = [...need, ...(h ? [] : plan.change ?? [])];
          return items.length ? <div className="sub"><b>What would change this:</b> {items.join(" ")}</div> : null; })()}
        {inv && <Notice tone="info">{investorNote(tc?.call ?? call, inv.call, months)}</Notice>}
      </div>
    </Card>
  );
}

/** Mirror of tradecall.investor_note: how the 1-year investor call relates to this trade call, so a different answer does not read as a contradiction. */
export function investorNote(trade: string, investor: string, months: number) {
  const t = trade.toUpperCase(), i = investor.toUpperCase();
  const invYes = i.startsWith("BUY"), tradeYes = t.startsWith("BUY") || t.startsWith("WAIT");
  const base = `Investor view (1 year+, on Research): ${investor}. `;
  if (invYes && t === "NO TRADE") return base + `That is about owning the business for a year; this page judges a ${months}-month trade. A good business can be a poor trade this month: an investor follows the Research plan, a trader skips this set-up.`;
  if (!invYes && tradeYes) return base + `This is a ${months}-month trade on the chart, not an investment in the business: keep it small, keep the stop, and do not hold it past the time stop hoping it turns into one.`;
  return base + "Both views point the same way.";
}

/** The long-term horizon: the investor plan from Research (one 200-DMA exit, one buy level), not swing levels reused for a 1-year holding. */
export function LongTermPlan({ d, symbol }: { d: Any; symbol: string }) {
  const lv = d.levels ?? {}, tone = /^BUY/.test(d.call) ? "good" : /AVOID/.test(d.call) ? "bad" : "warn";
  const rs = (x: number | null | undefined) => (x == null ? "n/a" : money(x));
  const vs = (x: number | null | undefined) => (x == null || !lv.price ? "" : pct(lv.price, x));
  return (
    <Card>
      <div className="stack">
        <div>
          <div className="sub" style={{ textTransform: "uppercase", letterSpacing: ".06em", fontSize: ".7rem", fontWeight: 600 }}>Long-term (1 year+) · the same plan as Stock Research</div>
          <div className={TONE[tone]} style={{ fontSize: "1.9rem", fontWeight: 800, lineHeight: 1.15 }}>{d.call}</div>
          <div style={{ marginTop: 4 }}>{d.headline}</div>
          {d.summary && <div className="sub" style={{ marginTop: 4 }}>{d.summary}</div>}
        </div>
        <div className="grid g3">
          <div className="tile"><div className="tl">Business · decides if</div><div className="tv">{d.business ?? "n/a"}</div></div>
          <div className="tile"><div className="tl">Trend · decides when</div><div className="tv">{d.trend ?? "n/a"}</div></div>
          <div className="tile"><div className="tl">Entry today · decides how much</div><div className="tv">{d.entry ?? "n/a"}</div></div>
        </div>
        <div className="grid g3">
          <div className="tile"><div className="tl">{lv.buy_at ? "Buy at or below" : lv.trigger ? "Buy after a weekly close above" : "Today"}</div><div className="tv">{rs(lv.buy_at ?? lv.trigger ?? lv.price)}</div><div className="ts">{vs(lv.buy_at ?? lv.trigger)}</div></div>
          <div className="tile"><div className="tl">Exit line · weekly close below {lv.dma_label ?? 200}-DMA</div><div className="tv">{rs(lv.exit_line)}</div><div className="ts">{vs(lv.exit_line)}</div></div>
          <div className="tile"><div className="tl">Next review</div><div className="tv" style={{ fontSize: "1rem" }}>{d.valid_until ?? "next quarterly result"}</div><div className="ts">price moves in between do not change the plan unless a rule says so</div></div>
        </div>
        {(d.you?.new || d.you?.own) && <div className="tc-why">
          {d.you.new && <div><span className="tl">New buyer</span> {d.you.new}</div>}
          {d.you.own && <div><span className="tl">Already own it</span> {d.you.own}</div>}
        </div>}
        {(d.rules ?? []).length > 0 && <ol className="pb-steps">{d.rules.map((r: Any) => <li key={r.when + r.then}><b>{r.when}:</b> {r.then}</li>)}</ol>}
        {(d.change ?? []).length > 0 && <div className="sub"><b>What would change this:</b> {d.change.join(" ")}</div>}
        <div className="sub">A 1-year plan reads the weekly close against the {lv.dma_label ?? 200}-day average, not the short-term swing levels used for 1–6 month trades. <Link to={`/research/${encodeURIComponent(symbol)}`}>Open on Stock Research</Link></div>
      </div>
    </Card>
  );
}

/** Every level of the plan on one vertical ladder, highest price first, with the price now highlighted. */
export function Ladder({ plan }: { plan: Any }) {
  const rows: { price: number; label: string; kind: "target" | "stop" | "buy" | "level" | "now" }[] = [{ price: plan.price, label: "Price now", kind: "now" }];
  for (const t of plan.triggers ?? []) {
    const nm = t.id === "dip" ? "dip" : "breakout";
    rows.push({ price: t.stop, label: `Stop (${nm})`, kind: "stop" });
    rows.push({ price: t.entry[1], label: `Buy zone (${nm}), top`, kind: "buy" });
    rows.push({ price: t.entry[0], label: `Buy zone (${nm}), bottom`, kind: "buy" });
    const tg: Any[] = t.targets ?? [{ price: t.t1 }, { price: t.t2 }];
    tg.forEach((x, i) => x?.price && rows.push({ price: x.price, label: `Target ${i + 1} (${nm})${x.pct ? ` · book ${x.pct}%` : ""}`, kind: "target" }));
  }
  const sups: Any[] = plan.supports ?? [plan.support, plan.support2].filter(Boolean).map((level: number) => ({ level }));
  const ress: Any[] = plan.resistances ?? (plan.resistance ? [{ level: plan.resistance }] : []);
  ress.forEach((x, i) => rows.push({ price: x.level, label: `Resistance ${i + 1}`, kind: "level" }));
  sups.forEach((x, i) => rows.push({ price: x.level, label: `Support ${i + 1}${i === 1 ? " (stronger)" : i === 2 ? " (deep)" : ""}`, kind: "level" }));
  rows.sort((a, b) => b.price - a.price);
  const color = { target: "var(--good)", stop: "var(--bad)", buy: "var(--ac2)", level: "var(--mu)", now: "var(--tx)" } as const;
  return (
    <Card title="Price ladder" sub="Every level of the plan, highest first.">
      <ol className="ladder" aria-label="Price ladder">
        {rows.map((r, i) => (
          <li key={`${r.label}${i}`} className={r.kind === "now" ? "now" : ""}>
            <i style={{ background: color[r.kind] }} aria-hidden />
            <span className="lbl">{r.label}</span>
            <span className="px">{money(r.price)}</span>
            <span className="sub vs">{r.kind === "now" ? "" : pct(plan.price, r.price)}</span>
          </li>))}
      </ol>
    </Card>
  );
}

/** The two triggers, each with its position size and a way to record the trade. */
/** The five questions to answer before any buy, answered from the plan's own numbers. */
export function Checklist({ c }: { c: Any }) {
  if (!c?.items?.length) return null;
  return (
    <Card title="Before you buy: 5 questions" sub="If all five are yes, the checklist allows a buy. If any is no, wait.">
      <ol className="ck">{c.items.map((i: Any) => <li key={i.q} className={i.ok ? "good" : "bad"}><b>{i.ok ? "✓ Yes" : "✕ No"}</b> <span>{i.q}</span><div className="sub">{i.detail}</div></li>)}</ol>
      <div className={c.ok ? "good" : "warn"} style={{ fontWeight: 700, marginTop: 8 }}>{c.verdict}</div>
    </Card>
  );
}

export const BOOKING: Record<string, string> = { "Half and half": "half", "30 / 30 / 40": "30-30-40" };

export function Triggers({ plan, symbol, period, journal, capital, risk, setCapital, setRisk, sizable, factor = 1, booking, setBooking }: {
  plan: Any; symbol: string; period: string; journal: boolean; capital: string; risk: string; setCapital(v: string): void; setRisk(v: string): void; sizable: boolean; factor?: number;
  booking?: string; setBooking?(v: string): void }) {
  if (!(plan.triggers ?? []).length) return <Notice tone="info">No entry trigger applies: both charts lean down. Check back when the trend turns.</Notice>;
  const num = (s: string) => s.replace(/[^0-9.]/g, "");
  return (
    <div className="stack">
      <div className="row between" style={{ alignItems: "flex-end" }}>
        <h2 className="h2" style={{ margin: 0 }}>Your {period.toLowerCase()} entry plan: two triggers only</h2>
        {sizable && <div className="row" style={{ alignItems: "flex-end" }}>
          <label className="field">Capital (Rs)<input inputMode="decimal" value={capital} onChange={(e) => setCapital(num(e.target.value))} style={{ maxWidth: 120 }} /></label>
          <label className="field">Risk per trade (%)<input inputMode="decimal" value={risk} onChange={(e) => setRisk(num(e.target.value))} style={{ maxWidth: 80 }} /></label>
        </div>}
      </div>
      <Checklist c={plan.checklist} />
      {setBooking && <div className="row" style={{ gap: 8, alignItems: "center" }}><span className="sub">Take profit:</span>
        <Segmented label="Profit booking" items={Object.keys(BOOKING)} value={Object.keys(BOOKING).find((k) => BOOKING[k] === booking) ?? "Half and half"} onChange={(k) => setBooking(BOOKING[k])} /></div>}
      {factor === 0 && <Notice tone="warn">No trade: the call above says skip this set-up. The two cases below show what would have to happen; they are for study, so no size is given.</Notice>}
      <Playbook plan={plan} symbol={symbol} journal={journal} factor={factor} />
      <div className="sub">Set price alerts at the buy levels in your broker's app. {(plan.assumptions ?? []).join(" ")}</div>
    </div>
  );
}

const f2 = (n: number | null | undefined) => (n == null ? "" : n.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 }));

/** The plan read as a story: case A and case B, each with what to do if it works and if it does not. */
/** Scale a server-side size by the trade call's factor (0.5 = half size), keeping the arithmetic consistent. */
export function scaleSize(sz: Any, factor: number) {
  if (!sz || sz.error || factor >= 1) return sz;
  const q = Math.floor(sz.quantity * factor), per = sz.quantity ? sz.position_value / sz.quantity : 0, loss = sz.quantity ? sz.max_loss / sz.quantity : 0;
  return { ...sz, quantity: q, position_value: Math.round(q * per * 100) / 100, position_pct: Math.round((q * per) / (sz.capital || 1) * 10000) / 100, max_loss: Math.round(q * loss * 100) / 100,
    notes: [...(sz.notes ?? []), `Half size: the set-up score reaches only the watch level. Full size would be ${sz.quantity} shares (${money(sz.position_value)}).`] };
}

export function Playbook({ plan, symbol, journal = false, factor = 1 }: { plan: Any; symbol?: string; journal?: boolean; factor?: number }) {
  const trig: Any[] = plan.triggers ?? [];
  if (!trig.length) return null;
  const br = trig.find((t) => t.id === "breakout"), dip = trig.find((t) => t.id === "dip");
  const bar = plan.bar === "weekly" ? "weekly" : "daily", Bar = bar[0].toUpperCase() + bar.slice(1);
  const book = (t: Any) => { const q = factor === 0 ? 0 : (scaleSize(t.sizing, factor)?.quantity ?? 0);
    const out = (t.targets as Any[]).map((x) => (q > 1 && x.pct ? `${x.rule.replace(/\.$/, "")} (about ${Math.max(1, Math.round((q * x.pct) / 100))} of your ${q} shares).` : x.rule));
    return plan.booking === "30-30-40" ? out : [...out.slice(0, 1), "Move your stop up to your buy price, so the rest cannot lose money.", ...out.slice(1)]; };
  const half = (t: Any) => { const q = factor === 0 ? 0 : (scaleSize(t.sizing, factor)?.quantity ?? 0); return q > 1 ? ` (about ${Math.floor(q / 2)} of your ${q} shares)` : ""; };
  const Case = ({ t, tag, title, idea, steps, works, fails }: { t: Any; tag: string; title: string; idea: string; steps: string[]; works: string[]; fails: string[] }) => { const sz = factor === 0 ? null : scaleSize(t.sizing, factor); return (
    <div className="tile" style={{ textAlign: "left" }}>
      <div className="tl">{tag}</div>
      <div className="tv" style={{ fontSize: "1.15rem" }}>{title}</div>
      <div className="sub" style={{ marginTop: 4 }}>{idea}</div>
      <ol className="pb-steps">{steps.map((x) => <li key={x}>{x}</li>)}</ol>
      <div className="pb-out good"><b>If it works</b><ul>{works.map((x) => <li key={x}>{x}</li>)}</ul></div>
      <div className="pb-out bad"><b>If it does not work</b><ul>{fails.map((x) => <li key={x}>{x}</li>)}</ul></div>
      <div className="sub" style={{ marginTop: 10 }}>Risk about {t.risk_pct}% · reward about {t.reward_pct}% to the first target{t.rr ? ` · ${t.rr}x` : ""}</div>
      {t.rr != null && t.rr < 1 && <Notice tone="warn">The reward is smaller than the risk here. Skip this case unless the price gives a better entry.</Notice>}
      {sz && !sz.error && <div style={{ borderTop: "1px solid var(--row)", paddingTop: 8, marginTop: 8 }}>
        <b>Size:</b> {sz.quantity} shares ({money(sz.position_value)}, {sz.position_pct}% of capital) risking {money(sz.max_loss)}
        {(sz.notes ?? []).map((n: string) => <div className="sub" key={n}>ℹ {n}</div>)}
      </div>}
      {sz?.error && <div className="sub">{sz.error}</div>}
      {journal && symbol && sz && !sz.error && sz.quantity > 0 && <Link className="btn" to={`/journal?symbol=${encodeURIComponent(symbol)}&entry=${t.entry_mid}&stop=${t.stop}&qty=${sz.quantity}&setup=${encodeURIComponent(t.title)}`}>Record this trade in the journal</Link>}
    </div>); };
  return (
    <div className="stack">
      <Notice tone="info">New to this? Three words matter. <b>{plan.bar === "weekly" ? "Weekly close" : "Daily close"}</b> is the price when the market shuts {plan.bar === "weekly" ? "on the last day of the week" : ""}, not a dip during the {plan.bar === "weekly" ? "week" : "day"}. <b>Stop</b> is the price where you accept the idea was wrong and sell, so one bad trade stays small. <b>Target</b> is where you take profit.</Notice>
      <div className="grid g2">
        {br && <Case t={br} tag="Case A" title="Breakout: buy when it proves it is strong"
          idea="A close above the recent high shows buyers have taken control, so you join them, but only on a calm pullback."
          steps={[`Wait. ${br.condition}`, `Then do not chase. Buy when it comes back to ${f2(br.entry[0])} to ${f2(br.entry[1])}.`, `Place your stop at ${f2(br.stop)} (a ${bar} close below it).`]}
          works={br.targets ? book(br) : [`At ${f2(br.t1)}${plan.resistance && br.t1 === plan.resistance ? ", the next resistance," : ""} sell half${half(br)} and keep the rest.`, `Move your stop up to your buy price, so the rest cannot lose money.`, `Sell the rest at ${f2(br.t2)} or when a ${bar} close breaks the stop.`]}
          fails={[`A ${Bar} close below ${f2(br.stop)}: sell everything. Do not wait for a bounce.`, `Not at ${f2(br.t1)} within ${br.time_stop_weeks ?? ""} weeks: sell anyway. A breakout that stalls is usually a failed one.`]} />}
        {dip && <Case t={dip} tag={br ? "Case B" : "Case A"} title="Dip: buy when it bounces from support"
          idea={`${f2(plan.support)} is where buyers stepped in before. If they do again, you buy near it with a small, clear risk.`}
          steps={[plan.price <= (plan.support ?? 0) + (plan.atr ?? 0) ? `The price is already near ${f2(plan.support)}. Wait for one green ${bar} candle that closes above ${f2(plan.support)}.` : `Wait for the price to fall to ${f2(plan.support)}. Then wait for one green ${bar} candle that closes above it.`, `Buy between ${f2(dip.entry[0])} and ${f2(dip.entry[1])}.`, `Place your stop at ${f2(dip.stop)} (a ${bar} close below it).`]}
          works={dip.targets ? book(dip) : [`Sell at ${f2(dip.t1)}${plan.resistance && dip.t1 === plan.resistance ? ", the resistance above" : ""}.`, `If it closes above that level, you may hold a part. Then it becomes a Case A style trade.`]}
          fails={[`A ${Bar} close below ${f2(dip.stop)}: sell everything. Support has broken.`, `No bounce toward ${f2(dip.t1)} within ${dip.time_stop_weeks ?? ""} weeks: sell and move on.`]} />}
      </div>
      <div className="tile" style={{ textAlign: "left" }}>
        <div className="tl">{trig.length > 1 ? "Case C" : "Case B"}</div>
        <div className="tv" style={{ fontSize: "1.05rem" }}>Neither happens</div>
        <div className="sub" style={{ marginTop: 4 }}>{plan.skip_rule} Waiting is a position too: no trade is better than a forced one.</div>
      </div>
      <details className="fold"><summary>See every price level in one list</summary><Ladder plan={plan} /></details>
    </div>);
}
