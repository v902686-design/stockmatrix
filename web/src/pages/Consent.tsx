import { useState } from "react";
import { useAuth } from "../auth";
import { Card, Notice, Wordmark } from "../components/ui";

export function Consent() {
  const { config, acceptTerms, signOut } = useAuth();
  const [err, setErr] = useState<string | null>(null);
  return (
    <div className="center-page"><div style={{ maxWidth: 560, width: "100%" }} className="stack">
      <Wordmark size={34} />
      <Card title="Before you start">
        <p>To run StockMatrix we keep your sign-in name and email, and a record of what you do here: when you visit, which stocks you analyze, and whether you request an AI summary. We use it to keep the service running, plan capacity and see which stocks people look at.</p>
        <p>We do <b>not</b> store the average buy price you type, and we never see your password. You can erase your data any time from the account menu.</p>
        <p className="sub">{config?.disclaimer.full}</p>
        <p className="sub">Read the <a href={`${config?.brand.url}/terms`} target="_blank" rel="noreferrer">Terms</a> and <a href={`${config?.brand.url}/privacy`} target="_blank" rel="noreferrer">Privacy policy</a>.</p>
        {err && <Notice tone="bad">{err}</Notice>}
        <div className="row"><button className="btn primary" onClick={() => acceptTerms().catch((e) => setErr(e.message))}>I agree, continue</button><button className="btn" onClick={signOut}>Sign out</button></div>
      </Card>
    </div></div>
  );
}
