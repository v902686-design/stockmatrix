import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { App } from "../App";
import { token } from "../api";
import { AuthProvider } from "../auth";
import { StockSearch } from "../components/StockSearch";

const config = { brand: { name: "StockMatrix", tagline: "t", headline: "Invest in businesses, not tips.", subline: "s", url: "https://x.in", support_email: "a@b.c" },
  disclaimer: { risk: "r", edu: "e", reg: "g", full: "FULL DISCLAIMER TEXT" }, nav: {}, auth: { google_client_ids: [], dev: true } };
const me = (over = {}) => ({ user: { uid: "google:1", name: "Asha", email: "a@x.com", provider: "google", guest: false }, role: "standard", role_label: "Standard User", is_admin: false,
  serving_role: "standard", consent: true, advisory: false, hidden: ["tab.planner"], nav: ["Market", "Stock Research", "Sectors", "Watch List"], usage: { analyses: { used: 3, limit: 50 }, ai: { used: 0, limit: 10 } },
  watchlist_max: 25, read_guide: null, popular: ["TCS", "NTPC"], ...over });

function route(table: Record<string, unknown>) {
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const u = String(input).replace("/api/v1", "").split("?")[0];
    if (!(u in table)) return new Response(JSON.stringify({ error: { code: "not_found", message: "no " + u } }), { status: 404 });
    return new Response(JSON.stringify(table[u]), { status: 200 });
  });
}
const mount = (path = "/") => render(<MemoryRouter initialEntries={[path]}><AuthProvider><App /></AuthProvider></MemoryRouter>);

beforeEach(() => { token.set(null); vi.restoreAllMocks(); });

describe("App", () => {
  it("shows the landing page with the disclaimer to visitors who are not signed in", async () => {
    route({ "/config": config, "/public/market": { market: null } });
    mount();
    expect(await screen.findByRole("heading", { name: /invest in businesses/i })).toBeInTheDocument();
    expect(screen.getByText(/FULL DISCLAIMER TEXT/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /continue as a local guest/i })).toBeInTheDocument();
  });
  it("asks for consent before showing anything else", async () => {
    token.set("t");
    route({ "/config": config, "/me": me({ consent: false }) });
    mount();
    expect(await screen.findByRole("button", { name: /i agree, continue/i })).toBeInTheDocument();
  });
  it("shows only the tabs the API allows, the usage chip, and no Trade Planner for Standard users", async () => {
    token.set("t");
    route({ "/config": config, "/me": me(), "/market": { market: null, message: "The market snapshot is not available right now." }, "/screens": { groups: [], scanned: null } });
    mount("/market");
    const nav = await screen.findByRole("navigation", { name: "Sections" });
    expect(within(nav).getAllByRole("link").map((a) => a.textContent)).toEqual(["Market", "Stock Research", "Sectors", "Watch List"]);
    expect(screen.getByText("3 of 50 analyses today")).toBeInTheDocument();
    expect(await screen.findByText(/snapshot is not available/)).toBeInTheDocument();
  });
  it("blocks a hidden page that is opened by its address", async () => {
    token.set("t");
    route({ "/config": config, "/me": me() });
    mount("/planner");
    expect(await screen.findByText(/not available for your account/i)).toBeInTheDocument();
  });
  it("shows an Admin tab for admins", async () => {
    token.set("t");
    route({ "/config": config, "/me": me({ is_admin: true, role: "admin", nav: ["Market", "Admin"], hidden: [] }), "/market": { market: null, message: "x" }, "/screens": { groups: [], scanned: null } });
    mount("/market");
    expect(await screen.findByRole("link", { name: "Admin" })).toBeInTheDocument();
  });
});

describe("StockSearch", () => {
  it("always shows the opened stock's company name, not an earlier search", async () => {
    const { rerender } = render(<StockSearch value="TCS" name="Tata Consultancy Services" onPick={() => {}} />);
    const box = screen.getByRole("combobox");
    expect(box).toHaveValue("TCS — Tata Consultancy Services");
    rerender(<StockSearch value="NTPC" name="NTPC Ltd" onPick={() => {}} />);
    await waitFor(() => expect(box).toHaveValue("NTPC — NTPC Ltd"));
  });
  it("opens the typed symbol on Enter", async () => {
    const pick = vi.fn();
    render(<StockSearch onPick={pick} />);
    await userEvent.type(screen.getByRole("combobox"), "itc{Enter}");
    expect(pick).toHaveBeenCalledWith("itc");
  });
});
