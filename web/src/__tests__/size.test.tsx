import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { SizeCard } from "../components/SizeCard";

const reply = { quantity: 1000, position_value: 100000, position_pct: 20, risk_amount: 5000, max_loss: 5000, per_share_risk: 5, stop_pct: 5,
  targets: [{ r: 1, price: 105, gain: 5000 }, { r: 2, price: 110, gain: 10000 }, { r: 3, price: 115, gain: 15000 }], notes: ["This position is 20% of your capital in one stock."] };

describe("SizeCard", () => {
  let fetchMock: ReturnType<typeof vi.fn>;
  beforeEach(() => {
    try { sessionStorage.clear(); } catch { /* blocked */ }
    fetchMock = vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => reply, text: async () => JSON.stringify(reply) });
    vi.stubGlobal("fetch", fetchMock);
  });
  afterEach(() => vi.unstubAllGlobals());

  it("asks for entry and stop until both are given", () => {
    render(<SizeCard />);
    expect(screen.getByText(/Enter capital, risk, entry and stop/)).toBeTruthy();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("fills entry and stop from a handed-over setup and shows quantity, targets and notes", async () => {
    render(<SizeCard symbol="TCS" entry="100" stop="95" />);
    await waitFor(() => expect(screen.getByText("1,000")).toBeTruthy());
    const body = JSON.parse(fetchMock.mock.calls[0][1].body);
    expect(body).toEqual({ capital: 500000, risk_pct: 1, entry: 100, stop: 95 });
    expect(screen.getByText("2R target")).toBeTruthy();
    expect(screen.getByText(/20% of your capital in one stock/)).toBeTruthy();
    expect(screen.getByText(/For TCS/)).toBeTruthy();
  });

  it("recalculates when the risk changes, and ignores letters", async () => {
    render(<SizeCard entry="100" stop="95" />);
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    fireEvent.change(screen.getByLabelText(/Risk per trade/), { target: { value: "2x" } });
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
    expect(JSON.parse(fetchMock.mock.calls[1][1].body).risk_pct).toBe(2);
  });
});
