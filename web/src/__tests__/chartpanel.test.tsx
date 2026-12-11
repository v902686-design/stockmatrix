import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { ChartPanel } from "../components/ChartsTab";

const ser = { dates: ["2026-11-19", "2026-11-20"], o: [100, 101], h: [102, 103], l: [99, 100], c: [101, 102], v: [1000, 1100], ma: [], swings: [], markers: [] };
const side = (conf = "Low") => ({ direction: "Sideways", score: 15, confidence: conf, summary: "The daily chart has no clear lean yet (score +15; it takes 25 or more to lean up, or -25 or less to lean down) and shows an uptrend; the latest candle signal is tweezer top.",
  chart_pattern: { name: "Uptrend", bias: "bull", status: "Established", text: "Each swing high and swing low is higher than the one before." }, parts: [{ id: "trend", name: "Trend structure", score: 10, max: 30, facts: ["Higher lows"] }],
  patterns: [], support: 98, resistance: 120, price: 110, change_pct: 8, high: 121, low: 95, candles: 126, as_of: "2026-11-20", series: ser, change_view: null });
const body = { advisory: true, daily: side(), weekly: side(), alignment: "Mixed", alignment_text: "Both charts lean sideways.", note: "A reading of recent candles." };

describe("ChartPanel", () => {
  afterEach(() => vi.unstubAllGlobals());
  it("never quotes a confidence for a sideways chart and explains an uptrend pattern next to a sideways lean", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => body, text: async () => JSON.stringify(body) }));
    render(<ChartPanel symbol="TCS" />);
    await waitFor(() => expect(screen.getAllByText("Weekly chart, last 1 year").length).toBeGreaterThan(0));
    expect(screen.queryByText(/low confidence/i)).toBeNull();
    expect(screen.getAllByText(/swing structure shows an uptrend/).length).toBe(2);
    expect(screen.getAllByText(/has no clear lean yet/).length).toBeGreaterThan(0);
  });
});
