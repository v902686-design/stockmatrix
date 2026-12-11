// Sends errors from the browser console to the admin inbox: uncaught errors, unhandled promise rejections, console.error calls and
// React render crashes. Each distinct problem is sent once per 30 seconds and at most 20 times per page load, so a loop cannot flood the server.
import { BASE } from "./api";

type Kind = "error" | "rejection" | "console" | "render";
const IGNORE = [/ResizeObserver loop/i, /^Script error\.?$/i, /Failed to fetch|NetworkError|Load failed/i, /AbortError|The user aborted/i, /^Warning: /];
const seen = new Map<string, number>();
let sent = 0;
let sending = false;                                   // while we are reporting, errors we cause are not reported again

export function shouldIgnore(message: string, file?: string): boolean {
  if (file && /^(chrome|moz|safari)-extension:/.test(file)) return true;
  return IGNORE.some((r) => r.test(message));
}

export function report(kind: Kind, message: string, stack = "", now = Date.now()): boolean {
  message = String(message ?? "").trim().slice(0, 480);
  if (!message || shouldIgnore(message) || sending || sent >= 20) return false;
  const key = kind + message.replace(/\d+/g, "N");
  if (now - (seen.get(key) ?? -1e9) < 30_000) return false;
  seen.set(key, now);
  sent += 1;
  sending = true;
  try {
    fetch(`${BASE}/client-errors`, {
      method: "POST", headers: { "Content-Type": "application/json" }, keepalive: true,
      body: JSON.stringify({ kind, message, stack: String(stack ?? "").slice(0, 3900), page: location.origin + location.pathname }),
    }).catch(() => { /* the inbox is unreachable: nothing more to do */ });
  } catch { /* ignore */ } finally { sending = false; }
  return true;
}

export function resetReporter() { seen.clear(); sent = 0; }

/** Start listening. Returns a function that stops. Off during development unless `force`, because React prints many harmless warnings there. */
export function installErrorReporter(force = false): () => void {
  if (!force && !import.meta.env.PROD) return () => {};
  const onError = (e: ErrorEvent) => { if (!shouldIgnore(e.message ?? "", e.filename)) report("error", e.message || String(e.error), e.error?.stack ?? `${e.filename}:${e.lineno}:${e.colno}`); };
  const onReject = (e: PromiseRejectionEvent) => { const r = e.reason; report("rejection", r?.message ?? String(r), r?.stack ?? ""); };
  window.addEventListener("error", onError);
  window.addEventListener("unhandledrejection", onReject);
  const original = console.error;
  console.error = (...args: unknown[]) => {
    original.apply(console, args);
    const first = args.find((a) => a instanceof Error) as Error | undefined;
    report("console", args.map((a) => (a instanceof Error ? `${a.name}: ${a.message}` : typeof a === "string" ? a : safeJson(a))).join(" "), first?.stack ?? "");
  };
  return () => { window.removeEventListener("error", onError); window.removeEventListener("unhandledrejection", onReject); console.error = original; };
}

function safeJson(v: unknown) { try { return JSON.stringify(v); } catch { return String(v); } }
