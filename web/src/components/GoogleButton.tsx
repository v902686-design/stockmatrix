import { useEffect, useRef, useState } from "react";
import { useAuth } from "../auth";

declare global { interface Window { google?: any } } // eslint-disable-line @typescript-eslint/no-explicit-any

let gsi: Promise<void> | null = null;
const loadGsi = () => (gsi ??= new Promise<void>((ok, bad) => {
  const s = document.createElement("script");
  s.src = "https://accounts.google.com/gsi/client"; s.async = true; s.onload = () => ok(); s.onerror = () => bad(new Error("Google sign-in could not be loaded."));
  document.head.appendChild(s);
}));

/** Google's own sign-in button. The ID token it returns is exchanged with our API for a session token. */
export function GoogleButton({ text = "signin_with" }: { text?: "signin_with" | "signup_with" }) {
  const { config, signInWithGoogle } = useAuth();
  const box = useRef<HTMLDivElement>(null);
  const [err, setErr] = useState<string | null>(null);
  const id = config?.auth.google_client_ids[0];
  useEffect(() => {
    if (!id) return;
    let live = true;
    loadGsi().then(() => {
      if (!live || !box.current) return;
      window.google.accounts.id.initialize({ client_id: id, callback: (r: { credential: string }) => signInWithGoogle(r.credential).catch((e) => setErr(e.message)) });
      window.google.accounts.id.renderButton(box.current, { theme: "outline", size: "large", text, shape: "pill", width: Math.min(300, Math.max(200, (box.current?.parentElement?.clientWidth ?? 300))) });
    }).catch((e) => setErr(e.message));
    return () => { live = false; };
  }, [id, text, signInWithGoogle]);
  if (!id) return config?.auth.dev
    ? <div className="note warn" style={{ fontSize: ".85rem" }}><b>Google sign-in is not switched on yet.</b> Set <code>GOOGLE_CLIENT_IDS</code> on the API server (see web/README.md, "Google sign-in"). Until then use the local guest button below.</div>
    : <div className="note">Sign-in is being set up. Please check back shortly.</div>;
  return <div><div ref={box} aria-label="Sign in with Google" />{err && <div className="note bad" role="alert" style={{ marginTop: 8 }}>{err}</div>}</div>;
}
