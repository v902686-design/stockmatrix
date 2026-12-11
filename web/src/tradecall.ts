/** One trade call for the Trade Planner: the chart plan and the set-up score folded into a single answer.
 *  Mirror of stockmatrix/tradecall.py (the table and the reasons are explained there); both are checked against tradecall_cases.json. */

export type Levels = { watch_pct?: number | null; buy_pct?: number | null; risk?: string | null };
export type TradeCall = { call: string; tone: "good" | "warn" | "bad"; headline: string; size_factor: number; take_triggers: boolean; band: string | null };

export function scoreBand(verdict?: string | null): string | null {
  const v = (verdict ?? "").toUpperCase();
  if (!v) return null;
  if (v.includes("BUY") || v.includes("ACCUMULATE")) return "BUY";
  if (v.includes("WATCH") || v.includes("WAIT")) return "WATCH";
  return "AVOID";
}

export function chartKind(action?: string | null): "buy" | "down" | "price" | "wait" {
  const a = (action ?? "").toLowerCase();
  if (a.startsWith("buy")) return "buy";
  if (a === "do not buy now") return "down";
  if (a.startsWith("do not buy")) return "price";
  return "wait";
}

/** 45 not 45.0, but 44.6 stays 44.6: a score just under a threshold must not print as the threshold itself. */
export const scorePct = (x?: number | null) => (x == null ? "n/a" : `${Math.round(x * 10) / 10}%`);

export function resolveTrade(chartAction: string, verdict?: string | null, score?: number | null, lv: Levels = {}, holding?: string | null): TradeCall {
  const band = scoreBand(verdict), kind = chartKind(chartAction);
  const sc = score != null ? `the set-up scores ${scorePct(score)}` : "the set-up score is not available";
  const needW = lv.watch_pct != null ? `${lv.watch_pct}%` : "the watch level", needB = lv.buy_pct != null ? `${lv.buy_pct}%` : "the buy level";
  const prof = lv.risk ? ` for a ${lv.risk} profile` : "";
  const r = (call: string, tone: TradeCall["tone"], size_factor: number, take_triggers: boolean, headline: string): TradeCall => ({ call, tone, size_factor, take_triggers, headline, band });
  if (holding) {
    const h = holding.toLowerCase();
    if (h.startsWith("reduce")) return r(holding.toUpperCase(), "bad", 0, false, "The chart has lost its floor or both trends point down. The score does not override a broken chart.");
    if ((band === "AVOID" || band === "WATCH") && h === "hold") return r("HOLD, DO NOT ADD", "warn", 0, false, `The chart still holds, but ${sc}, below the ${needB} needed to buy${prof}. Keep the stop; do not add.`);
    return r(holding.toUpperCase(), h === "hold" ? "good" : "warn", band === "BUY" ? 1 : 0, band === "BUY", band === "BUY" ? "The chart and the score agree." : "The chart is not asking for more money in at this price.");
  }
  if (kind === "down") return r("NO TRADE", "bad", 0, false, "Both charts lean down. Wait for the trend to turn rather than buying a fall.");
  if (band === null) return r(kind === "buy" ? "BUY NOW" : "WAIT FOR TRIGGER", kind === "buy" ? "good" : "warn", 1, true, "From the chart alone; the set-up score has not been worked out for this stock yet.");
  if (band === "AVOID") {
    const what = { buy: "The chart offers an entry", wait: "The chart has a trigger to wait for", price: "The chart is not buyable here either" }[kind];
    return r("NO TRADE", "bad", 0, false, `${what}, but ${sc}, below the ${needW} needed even to watch it${prof}. The triggers below are for study; do not take them until the score recovers.`);
  }
  if (band === "WATCH") {
    if (kind === "price") return r("NO TRADE", "bad", 0, false, `The price is a poor entry and ${sc}, short of the ${needB} needed to buy${prof}.`);
    if (kind === "buy") return r("BUY SMALL", "warn", 0.5, true, `The chart offers an entry, but ${sc}, short of the ${needB} needed for a full position${prof}. Take half size.`);
    return r("WAIT FOR TRIGGER", "warn", 0.5, true, `Wait for one of the two triggers below, and take half size when it comes: ${sc}, short of the ${needB} needed for a full position${prof}.`);
  }
  if (kind === "buy") return r("BUY NOW", "good", 1, true, `The chart offers an entry and ${sc}, above the ${needB} needed${prof}.`);
  return r("WAIT FOR TRIGGER", "warn", 1, true, `The set-up is good (${scorePct(score)}), but today's price is not the entry. Wait for one of the two triggers below.`);
}
