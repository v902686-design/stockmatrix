import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

const bar = (t: string, mode: string, rows: object[], delta: number) => ({ t, mode, rows, delta, cum_delta: delta, poc: 100.1, high: 100.4, low: 100.0, open: 100, close: 100.3, volume: 300 });
const data = {
  symbol: "TCS", range: "today", bar_minutes: 5, price: 100.3, as_of: "2026-11-26 15:29", mode: "mixed", live_from: "2026-11-26 10:00",
  profile: { step: 0.1, poc: 100.1, vah: 100.3, val: 100.0, sessions: 1, levels: [{ price: 100.0, vol: 50 }, { price: 100.1, vol: 120 }, { price: 100.2, vol: 80 }, { price: 100.3, vol: 40 }],
    hvn: [{ price: 100.1, vol: 120 }], lvn: [] },
  prev: { poc: 99.5, vah: 99.8, val: 99.2 },
  reading: { position: "inside value", lines: ["Price 100.30 is inside the value area."] }, summary: ["Cumulative delta +45."],
  bars: [bar("2026-11-26 09:55", "estimate", [{ price: 100.0, sell: 10, buy: 12 }], 2),
         bar("2026-11-26 10:00", "live", [{ price: 100.1, sell: 5, buy: 200, buy_imb: true }, { price: 100.2, sell: 4, buy: 180, buy_imb: true }], 371)],
  signals: [{ t: "2026-11-26 10:00", kind: "stacked", side: "buy", bias: "bull", title: "Stacked buy imbalance 100.10-100.30 (3 rows)", text: "Buyers took control.", mode: "live", price: 100.1 }],
  recording: { listed: false, session: null },
};
vi.mock("../api", () => ({ api: { get: vi.fn(() => Promise.resolve(data)), post: vi.fn(() => Promise.resolve({ message: "TCS is on today's recording list." })) } }));
import { OrderFlow } from "../components/OrderFlow";

describe("Order flow tab", () => {
  it("shows the profile levels, the mixed-data notice, signals and a footprint with imbalances", async () => {
    const { container } = render(<OrderFlow symbol="TCS" />);
    await waitFor(() => expect(screen.getByText(/Stacked buy imbalance/)).toBeInTheDocument());
    expect(screen.getByText(/Live from 10:00; earlier bars are estimated/)).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /POC 100.10, value area 100.00 to 100.30/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Record this stock live" })).toBeInTheDocument();
    expect(container.querySelectorAll("td.fp-bi").length).toBe(2);
    expect(screen.getByText("est.")).toBeInTheDocument();
  });
});
