import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { ChartsTab } from "../components/ChartsTab";

const ser = { dates: ["2026-11-17", "2026-11-18", "2026-11-19", "2026-11-20", "2026-11-21", "2026-11-22"], o: [100, 101, 102, 101, 103, 104], h: [102, 103, 104, 103, 105, 106], l: [99, 100, 101, 100, 102, 103],
  c: [101, 102, 101, 103, 104, 105], v: [1000, 1100, 900, 1200, 1300, 1000], ma: [{ name: "10-week average", values: [null, null, 101, 101.5, 102, 102.5] }, { name: "30-week average", values: [null, null, null, null, null, 100] }],
  swings: [{ i: 0, kind: "L", price: 99 }, { i: 2, kind: "H", price: 104 }, { i: 3, kind: "L", price: 100 }], markers: [{ i: 3, name: "Hammer", bias: "bull" }] };
const view = (dir: string, score: number, name: string) => ({ direction: dir, score, confidence: "High", summary: `The chart leans ${dir.toLowerCase()}.`, chart_pattern: { name, bias: "bull", status: "Confirmed", text: "Two troughs near 100.", implication: "Usually read as a bottom.", level: 112, target: 124 },
  parts: [{ id: "trend", name: "Trend structure", score: 20, max: 30, facts: ["Higher highs and higher lows"] }], patterns: [{ name: "Hammer", bias: "bull", age: 1, date: "2026-11-18", candles: 1 }],
  support: 98, resistance: 120, price: 110, change_pct: 8.5, high: 121, low: 95, candles: 52, as_of: "2026-11-20", series: ser, change_view: "A close below 98.00 would weaken this reading." });
const adv = { advisory: true, daily: view("Down", -40, "Double top"), weekly: view("Up", 60, "Double bottom"), alignment: "Opposed", alignment_text: "The daily and weekly charts point opposite ways.", summary: ["The daily and weekly charts point opposite ways.", "Weekly (1 year): The weekly chart leans up."], note: "A reading of recent candles, not a forecast." };
const std = { advisory: false, daily: { chart_pattern: { name: "Double top", status: "Forming", text: "Two peaks.", level: 120 }, patterns: [], support: 98, resistance: 120, price: 110, change_pct: 1, high: 121, low: 95, candles: 126, as_of: "2026-11-20", series: ser, facts: ["Close above the 50-day average"] },
  weekly: { chart_pattern: null, patterns: [], support: null, resistance: null, price: 110, change_pct: 1, high: 121, low: 95, candles: 52, as_of: "2026-11-20", series: ser, facts: [] }, summary: ["Weekly (1 year): no clear chart pattern."], note: "What the recent candles show, for study. Not advice." };

describe("ChartsTab", () => {
  const serve = (body: unknown) => vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => body, text: async () => JSON.stringify(body) }));
  beforeEach(() => serve(adv));
  afterEach(() => vi.unstubAllGlobals());

  it("shows weekly and daily candlestick charts, each with its pattern and direction, then a summary", async () => {
    render(<ChartsTab symbol="TCS" exchange="NSE" />);
    await waitFor(() => expect(screen.getByText(/Weekly chart · last 1 year/)).toBeTruthy());
    expect(screen.getByText(/Daily chart · last 6 months/)).toBeTruthy();
    expect(screen.getAllByRole("img", { name: /Candlestick chart/ }).length).toBe(2);
    expect(screen.getByText(/Leaning UP/)).toBeTruthy();
    expect(screen.getByText(/Leaning DOWN/)).toBeTruthy();
    expect(screen.getByText("Double bottom")).toBeTruthy();
    expect(screen.getByText("Double top")).toBeTruthy();
    expect(screen.getByText("Summary")).toBeTruthy();
    expect(screen.getAllByText(/opposite ways/).length).toBeGreaterThan(0);
  });

  it("gives a Standard account the pattern and levels with no lean, score or implication", async () => {
    serve(std);
    render(<ChartsTab symbol="TCS" exchange="NSE" />);
    await waitFor(() => expect(screen.getByText(/No clear chart pattern/)).toBeTruthy());
    expect(screen.getByText("Double top")).toBeTruthy();
    expect(screen.getByText(/no clear chart pattern\./)).toBeTruthy();
    expect(screen.queryByText(/Leaning|confidence|score/i)).toBeNull();
    expect(screen.queryByText(/Usually read as/)).toBeNull();
  });
});
