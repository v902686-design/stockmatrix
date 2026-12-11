import { useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { GoogleButton } from "../components/GoogleButton";
import { Disclaimer } from "../components/Layout";
import { Notice, Wordmark } from "../components/ui";
import { moveTone, signed } from "../format";
import { useLoad } from "../hooks";
import type { Market } from "../types";

const FEATURES: [string, string, string][] = [
  ["⌕", "Stock Research", "Search any NSE-listed company by name or symbol. One page covers business quality and value, the price trend, who owns the company and the latest quarterly results."],
  ["↗", "Today's market", "Index levels, top gainers and losers, sector performance and market breadth, with direction shown by arrows as well as colour."],
  ["≡", "Screens", "Five rule-based lists rebuilt after every close: Trend Setters, Breakout Watch, Comeback Trail, First Light and Sweet Spot."],
  ["▦", "Sectors", "Start from a sector, open its industries, and compare the companies inside it on the same checks."],
  ["★", "Watch List", "Keep several named watchlists. Prices and scores refresh after the market closes, so each morning starts current."],
  ["▮", "Trade Planner", "For shorter horizons, from minutes to years, pick a risk profile and see the rule-based set-up, levels and position sizing the rules produce."],
];
const REPORT: [string, string][] = [
  ["Overview", "The company, its price, its 52-week range and the headline scores in one glance."],
  ["Fundamental", "Checks on valuation, profitability, growth, cash flow and balance sheet, each compared with the company's own sector."],
  ["Technical", "Moving averages, momentum and volume, with the price shown against its 50-day and 200-day averages."],
  ["Shareholding", "How promoter, institutional and public holdings have moved over recent quarters."],
  ["Quarterly results", "Sales, profit and margins quarter by quarter, so a trend is easy to see."],
];
const PRINCIPLES: [string, string][] = [
  ["The same rules for every stock", "Every company is tested against the same published rules, so two stocks can be compared fairly."],
  ["Always shows its reasons", "A score is never a black box. Each one opens into the individual checks, with the number and the line it was tested against."],
  ["Measured against the sector", "A bank and a steel maker are not judged on the same ratios. Valuation and quality are compared with the company's own sector."],
  ["No tips", "StockMatrix does not issue tips or recommendations to buy or sell. It shows what the rules find, and you decide."],
  ["Your holdings stay yours", "The average price you may type in is never stored or shared. You can erase your account data at any time."],
];
const FAQ: [string, string][] = [
  ["Is StockMatrix free?", "You can create a free account and start researching straight away. Daily analysis limits apply to keep the service running for everyone."],
  ["Is this investment advice?", "No. StockMatrix is an educational research tool. Scores come from fixed rules applied to public data and are not a recommendation to buy, hold or sell. StockMatrix is not registered with SEBI as an Investment Adviser or Research Analyst."],
  ["Which stocks are covered?", "NSE-listed Indian companies. Data for a very new or thinly traded company may be incomplete, and the page says so when it is."],
  ["How fresh is the data?", "Prices are delayed and refreshed through the day while the market is open. Screens and watchlist scores are rebuilt after the close. Every page shows when it was last updated."],
  ["Do you store my portfolio?", "No. The optional average buy price is used for that one analysis and is not stored."],
];

function Snapshot() {
  const { data } = useLoad(() => api.get<{ market: Market | null }>("/public/market"), []);
  const m = data?.market;
  if (!m || !m.indices.length) return null;
  return (
    <section aria-label="Market today" style={{ margin: "8px 0 28px" }}>
      <div className="sub" style={{ marginBottom: 6 }}>Market today · {m.as_of}</div>
      <div className="grid g4">{m.indices.slice(0, 4).map((i) => (
        <div className="tile bar" key={i.name} style={{ ["--c" as string]: `var(--${moveTone(i.pct) === "muted" ? "mu" : moveTone(i.pct)})` }}>
          <div className="tl">{i.name}</div><div className="tv">{i.price.toLocaleString("en-IN", { maximumFractionDigits: 2 })}</div>
          <div className={`ts ${moveTone(i.pct)}`}>{i.pct >= 0 ? "▲" : "▼"} {signed(i.pct)}</div>
        </div>))}</div>
    </section>
  );
}

function SignInCard({ mode, setMode }: { mode: "Sign up" | "Log in"; setMode: (m: "Sign up" | "Log in") => void }) {
  const { devSignIn, config } = useAuth();
  const [err, setErr] = useState<string | null>(null);
  const up = mode === "Sign up";
  return (
    <section className="card auth-card" id="join" aria-label={up ? "Create your account" : "Log in"}>
      <div className="seg" role="tablist" aria-label="Account">
        {(["Sign up", "Log in"] as const).map((m) => <button key={m} role="tab" aria-selected={mode === m} className={mode === m ? "on" : ""} onClick={() => setMode(m)}>{m}</button>)}
      </div>
      <h2 className="h1" style={{ margin: "14px 0 2px" }}>{up ? "Create your free account" : "Welcome back"}</h2>
      <p className="sub" style={{ margin: "0 0 14px" }}>{up ? "One tap with your Google account. No password to remember, and nothing to verify by email." : "Log in with the Google account you signed up with."}</p>
      <div className="stack" style={{ alignItems: "flex-start" }}>
        <GoogleButton text={up ? "signup_with" : "signin_with"} />
        {config?.auth.dev && <button className="btn" onClick={() => devSignIn().catch((e) => setErr(e.message))}>Continue as a local guest (development)</button>}
        {err && <Notice tone="bad">{err}</Notice>}
        <div className="sub">{up ? "Signing up creates your account the first time you use Google here. " : ""}We never see your Google password. By continuing you agree to the Terms and Privacy policy. You can delete your account and data at any time from the account menu.</div>
      </div>
    </section>
  );
}

export function Landing() {
  const { config } = useAuth();
  const [mode, setMode] = useState<"Sign up" | "Log in">("Sign up");
  const go = () => document.getElementById("join")?.scrollIntoView({ behavior: "smooth", block: "center" });
  return (
    <>
      <header className="wrap row between" style={{ padding: "14px 20px" }}>
        <Wordmark size={30} />
        <div className="row"><button className="btn" onClick={() => { setMode("Log in"); go(); }}>Log in</button><button className="btn primary" onClick={() => { setMode("Sign up"); go(); }}>Sign up</button></div>
      </header>
      <main className="wrap">
        <div className="hero-grid">
          <section className="hero-l">
            <h1>{config?.brand.headline}</h1>
            <p className="mu">{config?.brand.subline}</p>
            <div className="row" style={{ marginTop: 18 }}><button className="btn primary" onClick={() => { setMode("Sign up"); go(); }}>Start researching, free</button></div>
          </section>
          <SignInCard mode={mode} setMode={setMode} />
        </div>
        <Snapshot />
        <section className="stack" aria-labelledby="f">
          <h2 id="f" className="h1">Everything in one place</h2>
          <div className="grid g3">{FEATURES.map(([i, t, d]) => <div className="card feat" key={t}><span className="ico" aria-hidden="true">{i}</span><div><h3>{t}</h3><p className="sub" style={{ margin: "4px 0 0" }}>{d}</p></div></div>)}</div>
        </section>
        <section className="stack" style={{ marginTop: 36 }} aria-labelledby="r">
          <h2 id="r" className="h1">What a stock report holds</h2>
          <div className="grid g5">{REPORT.map(([t, d], n) => <div className="tile" key={t}><div className="tl">Tab {n + 1}</div><div className="tv" style={{ fontSize: "1.05rem" }}>{t}</div><div className="ts">{d}</div></div>)}</div>
        </section>
        <section className="stack" style={{ marginTop: 36 }} aria-labelledby="p">
          <h2 id="p" className="h1">How we work</h2>
          <div className="grid g3">{PRINCIPLES.map(([t, d]) => <div className="card" key={t}><h3>{t}</h3><p className="sub" style={{ margin: "6px 0 0" }}>{d}</p></div>)}</div>
        </section>
        <section style={{ marginTop: 36, maxWidth: 760 }} aria-labelledby="q">
          <h2 id="q" className="h1" style={{ marginBottom: 10 }}>Questions</h2>
          {FAQ.map(([q, a]) => <details className="faq" key={q}><summary>{q}</summary><p>{a}</p></details>)}
        </section>
      </main>
      <Disclaimer />
    </>
  );
}
