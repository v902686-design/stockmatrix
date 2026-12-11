import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { JournalPage } from "../pages/Journal";

const open = { id: 1, symbol: "TCS", side: "long", entry: 100, stop: 95, target: 110, qty: 20, opened: "2026-11-01", setup: "Breakout", thesis: "20-day high", status: "open", risk_amount: 100, planned_rr: 2 };
const closed = { ...open, id: 2, symbol: "INFY", status: "closed", exit_price: 110, closed: "2026-11-05", r: 2, pnl: 200 };
const summary = { open: 1, closed: 1, open_risk: 100, win_rate: 100, avg_r: 2, avg_win_r: 2, avg_loss_r: null, profit_factor: null, total_pnl: 200, by_setup: [{ setup: "Breakout", trades: 1, win_rate: 100, avg_r: 2, pnl: 200 }], note: "Only 1 closed trades: too few to say much." };

describe("JournalPage", () => {
  afterEach(() => vi.unstubAllGlobals());
  it("shows results, open and closed trades, a small-sample warning, and saves a new trade from a planner hand-off", async () => {
    const calls: [string, string][] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      calls.push([init?.method ?? "GET", String(url)]);
      const body = init?.method === "POST" ? { id: 3, trades: [open, closed], summary } : { trades: [open, closed], summary };
      return { ok: true, status: init?.method === "POST" ? 201 : 200, json: async () => body, text: async () => JSON.stringify(body) };
    }));
    render(<MemoryRouter initialEntries={["/journal?symbol=SBIN&entry=800&stop=780&qty=25"]}><JournalPage /></MemoryRouter>);
    await waitFor(() => expect(screen.getAllByText("Win rate").length).toBeGreaterThan(0));
    expect(screen.getByText(/too few to say much/)).toBeTruthy();
    expect(screen.getByText(/Open trades \(1\)/)).toBeTruthy();
    expect(screen.getByText("+2.00R")).toBeTruthy();
    expect((screen.getByLabelText("Symbol") as HTMLInputElement).value).toBe("SBIN");          // handed over from the planner
    expect((screen.getByLabelText(/Stop \(Rs\)/) as HTMLInputElement).value).toBe("780");
    fireEvent.click(screen.getByRole("button", { name: "Save trade" }));
    await waitFor(() => expect(calls.some(([m, u]) => m === "POST" && /\/journal$/.test(u))).toBe(true));
  });
});
