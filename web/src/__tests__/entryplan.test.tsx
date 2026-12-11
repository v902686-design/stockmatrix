import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { EntryPlan } from "../components/EntryPlan";

const trig = (id: string, title: string) => ({ id, title, condition: "A daily close above 13,110.00.", entry: [13150, 13300], entry_rule: "Buy the retest.", stop: 12950, stop_rule: "A daily close below 12,950.00.", t1: 13700, t2: 14000,
  t1_rule: "Book half at 13,700.00.", t2_rule: "Book the rest at 14,000.00.", time_stop_weeks: 4, time_rule: "Exit after 4 weeks.", risk_pct: 2.5, reward_pct: 5.7, rr: 2 });
const plan = { price: 12650, support: 12062, support2: 11266, resistance: 13110, up_pct: 3.6, down_pct: 4.6, down2_pct: 10.9, rr: 0.8, lean: { weekly: "Sideways", daily: "Up" },
  decision: { action: "Do not buy at this price", tone: "bad", headline: "The room to run is small against the room to fall.", why: ["From 12,650, the nearest resistance is 13,110."] },
  triggers: [trig("breakout", "Breakout buy"), trig("dip", "Dip buy")], skip_after_weeks: 3, skip_rule: "If neither trigger happens within 3 weeks, skip this stock.", summary: ["Action today: DO NOT BUY AT THIS PRICE."],
  alerts: [{ label: "Breakout buy", level: 13110, rule: "x" }], assumptions: ["Levels come from the daily chart."], holding: null as unknown };
const holding = { action: "Hold, do not add", tone: "warn", pnl_pct: 12, lines: ["You are up 12.0% on an average cost of 11,000.00."], stop: 11900, stop_rule: "Exit on a daily close below 11,900.00.", trim: 13110, trim_rule: "Consider trimming near 13,110.00.", add_rule: "Buy the retest." };

describe("EntryPlan", () => {
  afterEach(() => vi.unstubAllGlobals());
  it("shows today's action, the levels and two triggers; switching to Holding asks for a cost and shows the hold view", async () => {
    const urls: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (u: string) => {
      urls.push(String(u));
      const body = /avg_cost=11000/.test(String(u)) ? { ...plan, holding } : plan;
      return { ok: true, status: 200, json: async () => body, text: async () => JSON.stringify(body) };
    }));
    render(<EntryPlan symbol="ULTRACEMCO" />);
    await waitFor(() => expect(screen.getByText("Do not buy at this price")).toBeTruthy());
    expect(screen.getByText("Breakout buy")).toBeTruthy();
    expect(screen.getByText("Dip buy")).toBeTruthy();
    expect(screen.getByText(/skip this stock/)).toBeTruthy();
    expect(urls[0]).toMatch(/months=3/);
    fireEvent.click(screen.getByRole("button", { name: "6 months" }));
    await waitFor(() => expect(urls.some((u) => /months=6/.test(u))).toBe(true));
    fireEvent.click(screen.getByRole("button", { name: "Holding" }));
    expect(screen.getByText(/Enter your average cost/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText(/Average cost/), { target: { value: "11000" } });
    await waitFor(() => expect(screen.getByText("Hold, do not add")).toBeTruthy());
    expect(urls.some((u) => /avg_cost=11000/.test(u))).toBe(true);
  });
});
