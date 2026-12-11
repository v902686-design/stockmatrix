// Typed fetch client for the StockMatrix API. Every call sends the session token; errors become ApiError with the API's code and message.
export const BASE = (import.meta.env.VITE_API_BASE ?? "") + "/api/v1";
const KEY = "sm_token";
const PREVIEW = "sm_preview";

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public feature?: string) {
    super(message);
  }
}

const safe = {
  get: (k: string, s: Storage = localStorage) => { try { return s.getItem(k); } catch { return null; } },
  set: (k: string, v: string | null, s: Storage = localStorage) => { try { v === null ? s.removeItem(k) : s.setItem(k, v); } catch { /* storage blocked: stay signed in for this page only */ } },
};

let memoryToken: string | null = null;
export const token = {
  get: () => memoryToken ?? safe.get(KEY),
  set: (t: string | null) => { memoryToken = t; safe.set(KEY, t); },
};
export const preview = {
  get: () => safe.get(PREVIEW, sessionStorage),
  set: (r: string | null) => safe.set(PREVIEW, r, sessionStorage),
};

type Query = Record<string, string | number | boolean | null | undefined>;

function url(path: string, q?: Query) {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(q ?? {})) if (v !== undefined && v !== null && v !== "") p.set(k, String(v));
  const s = p.toString();
  return BASE + path + (s ? "?" + s : "");
}

function headers(json: boolean): HeadersInit {
  const h: Record<string, string> = {};
  const t = token.get();
  if (t) h.Authorization = `Bearer ${t}`;
  const pr = preview.get();
  if (pr) h["X-Preview-Role"] = pr;
  if (json) h["Content-Type"] = "application/json";
  return h;
}

async function fail(res: Response): Promise<never> {
  let code = "error", message = `Request failed (${res.status}).`, feature: string | undefined;
  try {
    const b = await res.json();
    if (b?.error) ({ code, message, feature } = { feature: undefined, ...b.error });
  } catch { /* not JSON */ }
  if (res.status === 401 && code !== "google_rejected") { token.set(null); window.dispatchEvent(new Event("sm:signed-out")); }
  throw new ApiError(res.status, code, message, feature);
}

export async function request<T>(method: string, path: string, opts: { q?: Query; body?: unknown } = {}): Promise<T> {
  const res = await fetch(url(path, opts.q), { method, headers: headers(opts.body !== undefined), body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined });
  if (!res.ok) await fail(res);
  return (await res.json()) as T;
}

export const api = {
  get: <T,>(path: string, q?: Query) => request<T>("GET", path, { q }),
  post: <T,>(path: string, body?: unknown, q?: Query) => request<T>("POST", path, { body: body ?? {}, q }),
  put: <T,>(path: string, body?: unknown) => request<T>("PUT", path, { body: body ?? {} }),
  patch: <T,>(path: string, body: unknown) => request<T>("PATCH", path, { body }),
  del: <T,>(path: string) => request<T>("DELETE", path),
  /** Download a file (PDF, CSV) with the session token and hand it to the browser. */
  async download(path: string, q: Query | undefined, fallbackName: string) {
    const res = await fetch(url(path, q), { headers: headers(false) });
    if (!res.ok) await fail(res);
    const m = /filename="?([^";]+)"?/.exec(res.headers.get("Content-Disposition") ?? "");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(await res.blob());
    a.download = m?.[1] ?? fallbackName;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 4000);
  },
};
