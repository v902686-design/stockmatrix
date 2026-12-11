import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { ChecklistScreen } from "../pages/Market";

const pick = { symbol: "NTPC", sector: "Power", price: 312.4, zone: { case: "Dip buy", lo: 310, hi: 318 }, stop: 298.2, stop_pct: 4.5, target: 350, rr: 2.6, rsi: 44, rsi_dip: false, gain_5d: 1.2 };
const near = { symbol: "TCS", sector: "IT", price: 4100, failed: ["Am I buying without FOMO?"], failed_detail: "No: up 11.2% in five sessions.", rr: 2.2, rsi: 66 };
const data = { scanned: 1800, periods: { "1": { picks: { large: [], mid: [], small: [] }, near: {} }, "3": { picks: { large: [pick], mid: [], small: [] }, near: { large: [near] } }, "6": { picks: {}, near: {} } } };

describe("All 5 Yes screen", () => {
  it("lists the passing stocks with zone, stop and reward:risk, and the near misses with the failed question", () => {
    localStorage.clear();
    render(<MemoryRouter><ChecklistScreen data={data} /></MemoryRouter>);
    expect(screen.getByRole("button", { name: "NTPC" })).toBeInTheDocument();
    expect(screen.getByText("2.6x")).toBeInTheDocument();
    expect(screen.getByText(/310\.00–318\.00/)).toBeInTheDocument();
    expect(screen.getByText("Am I buying without FOMO?")).toBeInTheDocument();
    expect(screen.getByText(/1–3 months \(1\)/)).toBeInTheDocument();
  });
});
