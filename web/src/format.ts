export const money = (x: number | null | undefined) => (x === null || x === undefined ? "n/a" : "Rs " + x.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 }));
export const num = (x: number | null | undefined, d = 1) => (x === null || x === undefined ? "n/a" : x.toLocaleString("en-IN", { minimumFractionDigits: d, maximumFractionDigits: d }));
export const signed = (x: number | null | undefined, d = 2, suffix = "%") => (x === null || x === undefined ? "n/a" : `${x >= 0 ? "+" : ""}${x.toFixed(d)}${suffix}`);
export const crore = (x: number | null | undefined) => (x === null || x === undefined ? "n/a" : "Rs " + Math.round(x).toLocaleString("en-IN") + " Cr");

export type Tone = "good" | "warn" | "bad" | "muted";

/** One rule for every 0-100 score in the app: 66+ strong, 40-65 mixed, below 40 weak. */
export function band(pct: number | null | undefined): { tone: Tone; word: string } {
  if (pct === null || pct === undefined) return { tone: "muted", word: "N/A" };
  return pct >= 66 ? { tone: "good", word: "STRONG" } : pct >= 40 ? { tone: "warn", word: "MIXED" } : { tone: "bad", word: "WEAK" };
}

/** Colour of the overall call: buy-ish green, wait/hold amber, avoid red, no data grey. */
export function callTone(action: string | null | undefined): Tone {
  const a = (action ?? "").toUpperCase();
  if (!a || a.includes("INSUFFICIENT") || a.includes("NO CALL")) return "muted";
  if (a.includes("AVOID")) return "bad";
  if (a.includes("ON DIP")) return "warn";
  if (a.includes("BUY") || a.includes("ACCUMULATE")) return "good";
  return "warn";
}

export const moveTone = (pct: number | null | undefined): Tone => (pct === null || pct === undefined ? "muted" : pct > 0 ? "good" : pct < 0 ? "bad" : "muted");

export function ist(ts: number | null | undefined) {
  if (!ts) return "never";
  return new Date(ts * 1000).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", weekday: "short", day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", hour12: false }) + " IST";
}

export function median(xs: number[]) {
  if (!xs.length) return null;
  const s = [...xs].sort((a, b) => a - b), m = s.length >> 1;
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
}
