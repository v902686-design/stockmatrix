import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Link, MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { Ctx } from "../auth";
import { ErrorBoundary } from "../components/ErrorBoundary";
import { TieredScreen } from "../pages/Market";

const row = { symbol: "PIDILITIND", sector: "Chemicals", price: 1599.8, chg_pct: 2.55, vol_x: 2.09, turnover_cr: 301.53, prior_up_days: 1, above50: true, above200: null, from_high: -6.3, rsi: 56.8, conviction: 76, flags: ["test flag"] };
const data = { scanned: 1711, session: "2026-12-10", params: { vol_min: 2.5, chg_min: 1, avg_days: 20 }, tiers: { large: [row], mid: [], small: [] } };

const auth = { me: { advisory: true, hidden: [] }, vis: () => true } as never;
const show = (id: string) => render(<Ctx.Provider value={auth}><MemoryRouter><TieredScreen id={id} data={data} /></MemoryRouter></Ctx.Provider>);

beforeEach(() => sessionStorage.clear());

describe("Volume Gainers screen", () => {
  it("shows the volume multiple, the day's gain and the rule used", () => {
    show("volume");
    expect(screen.getByText("Volume Gainers")).toBeInTheDocument();
    expect(screen.getByText("2.1x average")).toBeInTheDocument();
    expect(screen.getByText(/\+2\.[56]% on the day/)).toBeInTheDocument();
    expect(screen.getByText("200-day n/a")).toBeInTheDocument();
    expect(screen.getByText(/at least 2\.5x the average/)).toBeInTheDocument();
  });
  it("shows a note, not a crash, for a list this version does not know", () => {
    show("brand_new");
    expect(screen.getByText(/this page cannot show it yet/i)).toBeInTheDocument();
  });
});

describe("a page that crashes", () => {
  it("does not take the other pages with it", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true }));
    const quiet = vi.spyOn(console, "error").mockImplementation(() => {});
    const Bomb = () => { throw new Error("boom"); };
    const Pages = () => <><Link to="/good">Good page</Link><ErrorBoundary resetKey={useLocation().pathname}><Routes><Route path="/bad" element={<Bomb />} /><Route path="/good" element={<p>All fine</p>} /></Routes></ErrorBoundary></>;
    render(<MemoryRouter initialEntries={["/bad"]}><Pages /></MemoryRouter>);
    expect(screen.getByText("Something went wrong")).toBeInTheDocument();
    await userEvent.click(screen.getByText("Good page"));
    expect(await screen.findByText("All fine")).toBeInTheDocument();
    quiet.mockRestore();
    vi.unstubAllGlobals();
  });
});
