import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { Card, ErrorNote, Notice } from "../components/ui";

export function Account() {
  const { me, signOut } = useAuth();
  const nav = useNavigate();
  const [sure, setSure] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  if (!me) return null;
  const erase = async () => {
    try { await api.del("/me"); signOut(); nav("/"); } catch (e) { setErr(e); }
  };
  return (
    <div className="stack" style={{ maxWidth: 640 }}>
      <h1 className="h1">My account</h1>
      <Card title={me.user.name} sub={`${me.user.email ?? "Guest"} · ${me.role_label}`}>
        <div className="sub">Signed in with {me.user.provider}. Today you have used {me.usage.analyses.used}{me.usage.analyses.limit !== null ? ` of ${me.usage.analyses.limit}` : ""} analyses{me.usage.ai.limit !== null ? ` and ${me.usage.ai.used} of ${me.usage.ai.limit} AI summaries` : ""}.</div>
      </Card>
      <Card title="Erase my data" sub="Removes your account and watchlists. Anonymous usage counts stay, without your name or email.">
        <label className="check"><input type="checkbox" checked={sure} onChange={(e) => setSure(e.target.checked)} /> I understand this cannot be undone</label>
        <div style={{ marginTop: 10 }}><button className="btn danger" disabled={!sure} onClick={erase}>Erase my data and sign out</button></div>
        {err != null && <div style={{ marginTop: 10 }}><ErrorNote error={err} /></div>}
      </Card>
      <Notice tone="info">Watchlists belong to your account only. The average buy price you type is used for that one analysis and is not stored.</Notice>
    </div>
  );
}
