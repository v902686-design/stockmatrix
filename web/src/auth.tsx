import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, ApiError, preview, token } from "./api";
import type { Config, Me } from "./types";

interface AuthState {
  config: Config | null; me: Me | null; loading: boolean; error: string | null;
  signInWithGoogle(idToken: string): Promise<void>; devSignIn(): Promise<void>; signOut(): void;
  acceptTerms(): Promise<void>; refresh(): Promise<void>; previewAs(role: string | null): void; vis(featureId: string): boolean;
}
export const Ctx = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [config, setConfig] = useState<Config | null>(null);
  const [me, setMe] = useState<Me | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    if (!token.get()) { setMe(null); return; }
    try { setMe(await api.get<Me>("/me")); } catch (e) { if (e instanceof ApiError && e.status === 401) setMe(null); else throw e; }
  }, []);

  useEffect(() => {
    (async () => {
      try {
        setConfig(await api.get<Config>("/config"));
        await refresh();
      } catch (e) { setError(e instanceof Error ? e.message : "The server could not be reached."); }
      finally { setLoading(false); }
    })();
    const out = () => setMe(null);
    window.addEventListener("sm:signed-out", out);
    return () => window.removeEventListener("sm:signed-out", out);
  }, [refresh]);

  const value = useMemo<AuthState>(() => ({
    config, me, loading, error,
    async signInWithGoogle(idToken) { const r = await api.post<{ token: string }>("/auth/google", { id_token: idToken }); token.set(r.token); await refresh(); },
    async devSignIn() { const r = await api.post<{ token: string }>("/auth/dev"); token.set(r.token); await refresh(); },
    signOut() { token.set(null); preview.set(null); setMe(null); },
    async acceptTerms() { await api.post("/me/consent"); await refresh(); },
    refresh,
    previewAs(role) { preview.set(role); void refresh(); },
    vis: (id) => !me || !me.hidden.includes(id),
  }), [config, me, loading, error, refresh]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

/** Standard accounts read neutral wording: no Strong / Mixed / Weak labels anywhere. */
export function useAdvisory() { return useAuth().me?.advisory !== false; }

export function useAuth() {
  const c = useContext(Ctx);
  if (!c) throw new Error("useAuth must be used inside AuthProvider");
  return c;
}
