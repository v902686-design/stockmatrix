import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { FairValueCard } from "../components/FairValue";

const base = { value: 500, cautious: 400, optimistic: 600, confidence: "Medium", kind: "stable", kind_label: "Steady company: valued on normalised earnings and book value", spread: 1.5, roe_used: 14.4, notes: ["The EV/EBITDA cross-check was not run: this data source has no borrowings or EBITDA, so the other methods carry its weight."],
  methods: [{ id: "book", name: "Justified price-to-book", value: 540, weight: 0.588, note: "book value x (ROE - g) / (Ke - g)" }, { id: "pe", name: "Normalised P/E", value: 440, weight: 0.412, note: "normalised EPS x own median P/E" }] };
const fv = { inputs: {}, base, price: 450, position: "near", to_value_pct: 11.1, price_vs_value_pct: -10 };

describe("FairValueCard", () => {
  let fetchMock: ReturnType<typeof vi.fn>;
  beforeEach(() => {
    const harsh = { base: { ...base, value: 350, cautious: 300, optimistic: 420 }, price: 450, position: "above", price_vs_value_pct: 28.6 };
    fetchMock = vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => harsh, text: async () => JSON.stringify(harsh) });
    vi.stubGlobal("fetch", fetchMock);
  });
  afterEach(() => vi.unstubAllGlobals());

  it("shows one fair value, its confidence, where the price sits, the weighted methods and the caveats", () => {
    render(<FairValueCard fv={fv} symbol="TCS" exchange="NSE" basis="consolidated" advisory />);
    expect(screen.getByText("Medium confidence")).toBeTruthy();
    expect(screen.getByText(/Steady company/)).toBeTruthy();
    expect(screen.getByText(/Rs\s?500/)).toBeTruthy();
    expect(screen.getByText(/10% below fair value/)).toBeTruthy();
    expect(screen.getByText("59%")).toBeTruthy();
    expect(screen.getByText("41%")).toBeTruthy();
    expect(screen.getByText(/cross-check was not run/)).toBeTruthy();
    expect(screen.getByText(/not a price target/)).toBeTruthy();
    expect(screen.queryByText(/Middle/)).toBeNull();
  });

  it("recalculates with the callers own assumptions and shows the change", async () => {
    render(<FairValueCard fv={fv} symbol="TCS" exchange="NSE" basis="consolidated" advisory />);
    fireEvent.change(screen.getByLabelText(/Cost of equity/), { target: { value: "15" } });
    await waitFor(() => expect(screen.getByText("With your assumptions")).toBeTruthy());
    const url = String(fetchMock.mock.calls[0][0]);
    expect(url).toMatch(/\/stocks\/TCS\/fair-value\?/);
    expect(url).toMatch(/rate=15/);
    expect(screen.getByText(/-30% against the value above/)).toBeTruthy();
  });

  it("gives a Standard account the multiples and nothing else", () => {
    render(<FairValueCard fv={{ facts: { pe: 20, sector_pe: 25, own_median_pe: 22, own_years: 3.4 } }} symbol="TCS" exchange="NSE" basis="consolidated" advisory={false} />);
    expect(screen.getByText("Valuation multiples")).toBeTruthy();
    expect(screen.getByText("22.0")).toBeTruthy();
    expect(screen.queryByText(/confidence/)).toBeNull();
    expect(screen.queryByLabelText(/Cost of equity/)).toBeNull();
  });

  it("says why there is no estimate", () => {
    render(<FairValueCard fv={{ reason: "Loss-making over the latest period: earnings-based values do not apply." }} symbol="TCS" exchange="NSE" basis="consolidated" advisory />);
    expect(screen.getByText(/Loss-making/)).toBeTruthy();
  });
});
