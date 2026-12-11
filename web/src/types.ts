// Shapes of the API responses the pages rely on. Analysis results are large and mostly passed through, so their inner parts stay loosely typed.
export type Any = Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any

export interface Config {
  brand: { name: string; tagline: string; headline: string; subline: string; url: string; support_email: string };
  disclaimer: { risk: string; edu: string; reg: string; full: string };
  nav: { research: string; market: string; watch: string; planner: string; sectors: string; admin: string };
  auth: { google_client_ids: string[]; dev: boolean };
}
export interface Usage { analyses: { used: number; limit: number | null }; ai: { used: number; limit: number | null } }
export interface Me {
  user: { uid: string; name: string; email: string | null; provider: string; guest: boolean };
  role: string; role_label: string; is_admin: boolean; serving_role: string; consent: boolean; advisory: boolean;
  hidden: string[]; nav: string[]; usage: Usage; watchlist_max: number; read_guide: string[] | null; popular: string[]; inbox_unread: number;
}
export interface Index { name: string; price: number; pct: number }
export interface Mover { symbol: string; name: string; price: number; pct: number }
export interface Market {
  as_of: string; open: boolean; indices: Index[]; gainers: Mover[]; losers: Mover[]; sectors: { name: string; pct: number }[];
  breadth: { advances: number; declines: number; unchanged: number; ratio: number | null; sentiment: string } | null;
}
export interface Check { key?: string; group?: string; pillar?: string; name: string; rule?: string; value: string | number | null; status: "PASS" | "PART" | "FAIL" | "N/A"; detail?: string; w?: number; got?: number }
export interface Tile { label: string; value: string; sub: string | null }
export interface PlanStep extends Array<string> {}
export interface Plan { title: string; basis: string; intro: string; steps: PlanStep[] }
export interface Chart { dates: string[]; close: number[]; sma50: (number | null)[]; sma200: (number | null)[]; low52: number | null; high52: number | null; day_change_pct: number | null }
export interface StockResponse {
  result: Any; view: { year: Any; facts: Tile[]; kpis: Tile[]; plan: Plan | null; report_allowed: boolean; history?: { level: "warn" | "info"; icon: string; title: string; body: string; candles: number } | null };
  chart: Chart | null; chart_error: string | null; watched: boolean; hidden: string[];
}
export interface WatchList { id: number; name: string; count: number }
