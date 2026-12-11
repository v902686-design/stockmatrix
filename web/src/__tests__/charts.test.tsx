import { fireEvent, render, screen } from "@testing-library/react";
import { PriceChart } from "../components/charts";
import { HowToRead } from "../pages/Research";
import { Ctx as AuthContext } from "../auth";

const chart = { dates: ["2026-01-01", "2026-01-02", "2026-01-03", "2026-01-04", "2026-01-05"], close: [100, 110, 105, 120, 90], sma50: [null, null, 100, 101, 102], sma200: [null, null, null, null, null] };

function box(svg: Element) {
  svg.getBoundingClientRect = () => ({ left: 0, top: 0, width: 760, height: 300, right: 760, bottom: 300, x: 0, y: 0, toJSON() {} }) as DOMRect;
  (svg as unknown as { setPointerCapture: () => void }).setPointerCapture = () => {};
}

describe("PriceChart", () => {
  it("shows a tooltip on hover with the values of every line", () => {
    const { container } = render(<PriceChart chart={chart} />);
    const svg = container.querySelector("svg.scrub")!; box(svg);
    fireEvent.pointerMove(svg, { clientX: 760 * 0.7, clientY: 50 });
    expect(screen.getByRole("status")).toHaveTextContent(/Close/);
    expect(screen.getByRole("status")).toHaveTextContent(/50-day/);
  });
  it("measures the % change only while the left button is held, then keeps the result", () => {
    const { container } = render(<PriceChart chart={chart} />);
    const svg = container.querySelector("svg.scrub")!; box(svg);
    fireEvent.pointerMove(svg, { clientX: 400 });                                       // hovering alone shows values, no measurement
    expect(screen.getByRole("status")).not.toHaveTextContent("%");
    fireEvent.pointerDown(svg, { clientX: 52, pointerId: 1, button: 0 });              // point A: 100
    fireEvent.pointerMove(svg, { clientX: 760 - 12, pointerId: 1 });                   // point B: 90
    expect(screen.getByRole("status")).toHaveTextContent("-10.0%");
    fireEvent.pointerUp(svg, { pointerId: 1 });
    fireEvent.pointerMove(svg, { clientX: 300 });                                      // moving afterwards must not change the result
    expect(screen.getByText("-10.0%")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /clear measurement/i })).toBeInTheDocument();
  });
  it("ignores the right mouse button", () => {
    const { container } = render(<PriceChart chart={chart} />);
    const svg = container.querySelector("svg.scrub")!; box(svg);
    fireEvent.pointerDown(svg, { clientX: 52, pointerId: 1, button: 2 });
    fireEvent.pointerMove(svg, { clientX: 700, pointerId: 1 });
    expect(screen.queryByText(/[+-]\d+\.\d%/)).toBeNull();
  });
});

describe("HowToRead", () => {
  const ctx = (read_guide: string[] | null) => ({ me: { read_guide } }) as never;
  it("is not shown to accounts without a reading guide (Standard)", () => {
    const { container } = render(<AuthContext.Provider value={ctx(null)}><HowToRead /></AuthContext.Provider>);
    expect(container).toBeEmptyDOMElement();
  });
  it("is shown when the API provides one", () => {
    render(<AuthContext.Provider value={ctx(["BUY", "a", "WAIT", "b", "AVOID", "c"])}><HowToRead /></AuthContext.Provider>);
    expect(screen.getByText("How to read a call")).toBeInTheDocument();
  });
});

import { ScoreLegend, ScorePanel } from "../components/ui";
import { Combo } from "../components/Combo";
import userEvent from "@testing-library/user-event";

describe("Strong / Mixed / Weak words", () => {
  const as = (advisory: boolean, ui: React.ReactNode) => render(<AuthContext.Provider value={{ me: { advisory } } as never}>{ui}</AuthContext.Provider>);
  it("are shown to Premium and Admin", () => {
    as(true, <><ScorePanel title="Technical" pct={18} parts={[]} /><ScoreLegend /></>);
    expect(screen.getAllByText(/weak/i).length).toBeGreaterThan(0);
  });
  it("are hidden from Standard users (score and bars stay)", () => {
    as(false, <><ScorePanel title="Technical" pct={18} parts={[{ name: "Trend", points: 1, max: 3 }]} /><ScoreLegend /></>);
    expect(screen.queryByText(/weak|strong|mixed/i)).toBeNull();
    expect(screen.getByText("Trend")).toBeInTheDocument();
  });
});

describe("Combo", () => {
  it("narrows the list as you type and picks with Enter", async () => {
    const onChange = vi.fn();
    render(<Combo label="Sector" placeholder="pick" value="" onChange={onChange} items={[{ id: "a", label: "Banks" }, { id: "b", label: "IT - Software" }, { id: "c", label: "Auto" }]} />);
    const box = screen.getByRole("combobox");
    await userEvent.click(box);
    expect(screen.getAllByRole("option")).toHaveLength(3);
    await userEvent.type(box, "soft");
    expect(screen.getAllByRole("option")).toHaveLength(1);
    await userEvent.keyboard("{Enter}");
    expect(onChange).toHaveBeenCalledWith("b");
  });
});

import { HistoryNote } from "../components/ui";
describe("HistoryNote", () => {
  it("shows the title and the explanation, and nothing when there is no note", () => {
    const { container, rerender } = render(<HistoryNote note={{ level: "warn", title: "Limited price history", body: "Only 34 trading days." }} />);
    expect(screen.getByText("Limited price history")).toBeInTheDocument();
    rerender(<HistoryNote note={null} />);
    expect(container).toBeEmptyDOMElement();
  });
});
