import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "./api";

export interface Loaded<T> { data: T | null; error: ApiError | Error | null; loading: boolean; reload(): void; setData(d: T | null): void }

/** Run an async loader whenever `deps` change; keeps the previous data while reloading and ignores out-of-date answers. */
export function useLoad<T>(loader: () => Promise<T>, deps: unknown[], enabled = true): Loaded<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ApiError | Error | null>(null);
  const [loading, setLoading] = useState(enabled);
  const [tick, setTick] = useState(0);
  const seq = useRef(0);
  useEffect(() => {
    if (!enabled) { setLoading(false); return; }
    const mine = ++seq.current;
    setLoading(true);
    loader().then((d) => { if (mine === seq.current) { setData(d); setError(null); } })
      .catch((e) => { if (mine === seq.current) setError(e); })
      .finally(() => { if (mine === seq.current) setLoading(false); });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick, enabled]);
  return { data, error, loading, reload: useCallback(() => setTick((t) => t + 1), []), setData };
}

export function useDebounced<T>(value: T, ms = 250) {
  const [v, setV] = useState(value);
  useEffect(() => { const t = setTimeout(() => setV(value), ms); return () => clearTimeout(t); }, [value, ms]);
  return v;
}

/** State that survives navigation inside the tab (and a page refresh): used to keep a chosen sector, tab or filter. */
export function useRemembered<T extends string | number>(key: string, initial: T): [T, (v: T) => void] {
  const [v, setV] = useState<T>(() => {
    try { const s = sessionStorage.getItem("sm:" + key); if (s !== null) return (typeof initial === "number" ? Number(s) : s) as T; } catch { /* blocked */ }
    return initial;
  });
  const set = useCallback((n: T) => { setV(n); try { sessionStorage.setItem("sm:" + key, String(n)); } catch { /* blocked */ } }, [key]);
  return [v, set];
}

export function useTheme(): [string, (t: string) => void] {
  const [t, setT] = useState(() => { try { return localStorage.getItem("sm:theme") || "system"; } catch { return "system"; } });
  useEffect(() => {
    const el = document.documentElement;
    if (t === "system") el.removeAttribute("data-theme"); else el.setAttribute("data-theme", t);
    try { localStorage.setItem("sm:theme", t); } catch { /* blocked */ }
  }, [t]);
  return [t, setT];
}
