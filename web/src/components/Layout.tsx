import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, NavLink, useNavigate } from "react-router-dom";
import { useAuth } from "../auth";
import { useTheme } from "../hooks";
import { Wordmark } from "./ui";

export const ROUTE_OF: Record<string, string> = { Market: "/market", "Stock Research": "/research", Sectors: "/sectors", "Trade Planner": "/planner", "Trade Journal": "/journal", "Watch List": "/watchlist", Admin: "/admin" };

export function Disclaimer() {
  const { config } = useAuth();
  return <footer className="disc wrap"><b>Disclaimer:</b> {config?.disclaimer.full}</footer>;
}

function AccountMenu() {
  const { me, signOut, previewAs, config } = useAuth();
  const [open, setOpen] = useState(false);
  const [theme, setTheme] = useTheme();
  const ref = useRef<HTMLDivElement>(null);
  const nav = useNavigate();
  useEffect(() => {
    const close = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", close); document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, []);
  if (!me) return null;
  const initial = (me.user.name || "U").trim()[0]?.toUpperCase();
  return (
    <div className="menu" ref={ref}>
      <button className="menu-btn" aria-haspopup="menu" aria-expanded={open} aria-label="Account menu" onClick={() => setOpen(!open)}>{initial}</button>
      {open && (
        <div className="menu-pop" role="menu">
          <div style={{ fontWeight: 700 }}>{me.user.name}</div>
          <div className="sub">{me.user.email ?? "Guest"} · {me.role_label}</div>
          <hr />
          <div className="sub" style={{ marginBottom: 4 }}>Theme</div>
          <div className="pills" role="group" aria-label="Theme">{["system", "light", "dark"].map((t) => <button key={t} aria-pressed={theme === t} onClick={() => setTheme(t)}>{t[0].toUpperCase() + t.slice(1)}</button>)}</div>
          {me.is_admin && (<><hr /><label className="field">Preview the app as<select value={me.serving_role === "admin" ? "" : me.serving_role} onChange={(e) => previewAs(e.target.value || null)}><option value="">Admin (off)</option><option value="premium">Premium user</option><option value="standard">Standard user</option></select></label></>)}
          <hr />
          {config && <a className="menu-item" href={`${config.brand.url}/terms`} target="_blank" rel="noreferrer">Terms</a>}
          {config && <a className="menu-item" href={`${config.brand.url}/privacy`} target="_blank" rel="noreferrer">Privacy policy</a>}
          <button className="menu-item" onClick={() => { setOpen(false); nav("/account"); }}>My account and data</button>
          <button className="menu-item" onClick={() => { signOut(); nav("/"); }}>Sign out</button>
        </div>
      )}
    </div>
  );
}

export function Shell({ children }: { children: ReactNode }) {
  const { me, refresh } = useAuth();
  const admin = !!me?.is_admin;
  useEffect(() => { if (!admin) return; const t = setInterval(() => { void refresh(); }, 60000); return () => clearInterval(t); }, [admin, refresh]);       // keeps the inbox count fresh
  const u = me?.usage.analyses;
  return (
    <>
      <header className="top">
        <div className="wrap">
          <div className="bar">
            <Link to="/market" aria-label="StockMatrix home" style={{ textDecoration: "none" }}><Wordmark size={30} /></Link>
            <div className="row" style={{ gap: 10 }}>
              {u && u.limit !== null && <span className="usage">{u.used} of {u.limit} analyses today</span>}
              <AccountMenu />
            </div>
          </div>
          <nav className="tabs" aria-label="Sections">
            {me?.nav.map((n) => <NavLink key={n} to={ROUTE_OF[n] ?? "/"} className="tab" aria-current={undefined}>{n}{n === "Admin" && (me?.inbox_unread ?? 0) > 0 && <span className="nav-badge" aria-label={`${me?.inbox_unread} new tickets in the inbox`}>{me?.inbox_unread}</span>}</NavLink>)}
          </nav>
        </div>
      </header>
      <main className="wrap main">{children}</main>
      <Disclaimer />
    </>
  );
}
