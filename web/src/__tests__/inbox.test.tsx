import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { report, resetReporter, shouldIgnore, installErrorReporter } from "../errorReporter";
import { ErrorBoundary } from "../components/ErrorBoundary";

describe("error reporter", () => {
  let fetchMock: ReturnType<typeof vi.fn>;
  beforeEach(() => { resetReporter(); fetchMock = vi.fn().mockResolvedValue({ ok: true }); vi.stubGlobal("fetch", fetchMock); });
  afterEach(() => vi.unstubAllGlobals());

  it("sends one report to the client-errors endpoint", () => {
    expect(report("error", "x is undefined", "at a.js:1")).toBe(true);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0];
    expect(String(url)).toMatch(/\/api\/v1\/client-errors$/);
    expect(JSON.parse(init.body)).toMatchObject({ kind: "error", message: "x is undefined", stack: "at a.js:1" });
  });

  it("sends the same problem only once in 30 seconds, treating numbers as the same", () => {
    expect(report("error", "Row 5 failed", "", 1000)).toBe(true);
    expect(report("error", "Row 9 failed", "", 2000)).toBe(false);
    expect(report("error", "Row 9 failed", "", 40000)).toBe(true);
  });

  it("stops after 20 reports in one page load", () => {
    const sent = Array.from({ length: 30 }, (_, i) => report("error", `Problem ${"x".repeat(i + 1)}`)).filter(Boolean);
    expect(sent).toHaveLength(20);
  });

  it("ignores known noise", () => {
    expect(shouldIgnore("ResizeObserver loop completed with undelivered notifications.")).toBe(true);
    expect(shouldIgnore("Script error.")).toBe(true);
    expect(shouldIgnore("Failed to fetch")).toBe(true);
    expect(shouldIgnore("boom", "chrome-extension://abc/content.js")).toBe(true);
    expect(shouldIgnore("TypeError: x is undefined")).toBe(false);
  });

  it("reports uncaught errors, rejected promises and console.error, and stops when uninstalled", () => {
    const quiet = vi.spyOn(console, "error").mockImplementation(() => {});
    const hush = (e: Event) => e.preventDefault();                       // the test environment would otherwise fail the run on the fake error
    window.addEventListener("error", hush, true);
    const original = console.error;
    const off = installErrorReporter(true);
    expect(console.error).not.toBe(original);
    window.dispatchEvent(new ErrorEvent("error", { message: "Uncaught boom", error: new Error("Uncaught boom") }));
    const rej = new Event("unhandledrejection") as Event & { reason: unknown };
    rej.reason = new Error("promise failed");
    window.dispatchEvent(rej);
    console.error("Something broke", { id: 3 });
    const kinds = fetchMock.mock.calls.map((c) => JSON.parse(c[1].body).kind);
    expect(kinds).toEqual(["error", "rejection", "console"]);
    off();
    expect(console.error).toBe(original);
    window.dispatchEvent(new ErrorEvent("error", { message: "after uninstall", error: new Error("after uninstall") }));
    expect(fetchMock).toHaveBeenCalledTimes(3);
    window.removeEventListener("error", hush, true);
    quiet.mockRestore();
  });
});

describe("error boundary", () => {
  it("shows a calm message, reports the crash, and offers a reload", async () => {
    resetReporter();
    const fetchMock = vi.fn().mockResolvedValue({ ok: true });
    vi.stubGlobal("fetch", fetchMock);
    const quiet = vi.spyOn(console, "error").mockImplementation(() => {});
    const Bomb = () => { throw new Error("render exploded"); };
    render(<ErrorBoundary><Bomb /></ErrorBoundary>);
    expect(screen.getByText("Something went wrong")).toBeTruthy();
    expect(screen.getByRole("button", { name: /reload/i })).toBeTruthy();
    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toMatchObject({ kind: "render" });
    quiet.mockRestore();
    vi.unstubAllGlobals();
  });
});
