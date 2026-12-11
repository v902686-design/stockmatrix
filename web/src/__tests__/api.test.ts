import { api, ApiError, preview, token } from "../api";

const json = (body: unknown, status = 200, headers: Record<string, string> = {}) => new Response(JSON.stringify(body), { status, headers });

beforeEach(() => { token.set(null); preview.set(null); vi.restoreAllMocks(); });

describe("api client", () => {
  it("sends the session token and the preview role", async () => {
    token.set("abc"); preview.set("standard");
    const f = vi.spyOn(globalThis, "fetch").mockResolvedValue(json({ ok: true }));
    await api.get("/me", { a: 1, b: undefined, c: "" });
    const [url, init] = f.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/api/v1/me?a=1");
    expect((init.headers as Record<string, string>).Authorization).toBe("Bearer abc");
    expect((init.headers as Record<string, string>)["X-Preview-Role"]).toBe("standard");
  });
  it("posts JSON bodies", async () => {
    const f = vi.spyOn(globalThis, "fetch").mockResolvedValue(json({}));
    await api.post("/planner", { symbol: "TCS" });
    const init = f.mock.calls[0][1] as RequestInit;
    expect(init.method).toBe("POST");
    expect(init.body).toBe('{"symbol":"TCS"}');
    expect((init.headers as Record<string, string>)["Content-Type"]).toBe("application/json");
  });
  it("turns API errors into ApiError with code, message and feature", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(json({ error: { code: "feature_hidden", message: "Not for you.", feature: "tab.planner" } }, 403));
    await expect(api.get("/planner/options")).rejects.toMatchObject({ status: 403, code: "feature_hidden", message: "Not for you.", feature: "tab.planner" });
  });
  it("a 401 forgets the token and announces the sign-out", async () => {
    token.set("old");
    const seen = vi.fn();
    window.addEventListener("sm:signed-out", seen);
    vi.spyOn(globalThis, "fetch").mockResolvedValue(json({ error: { code: "session_expired", message: "Please sign in again." } }, 401));
    await expect(api.get("/me")).rejects.toBeInstanceOf(ApiError);
    expect(token.get()).toBeNull();
    expect(seen).toHaveBeenCalled();
    window.removeEventListener("sm:signed-out", seen);
  });
  it("copes with a non-JSON error body", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response("Bad gateway", { status: 502 }));
    await expect(api.get("/market")).rejects.toMatchObject({ status: 502, message: "Request failed (502)." });
  });
});
