import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { DecisionCard, Ladder, Playbook, Triggers } from "../components/PlanSection";

const plan = {
  price: 100, atr: 2, support: 92, support2: 85, resistance: 112, up_pct: 12, down_pct: 8, rr: 1.5, lean: { weekly: "Up", daily: "Sideways" },
  decision: { action: "Wait for a better entry", tone: "warn", headline: "Use the triggers.", why: ["Reason one."] },
  triggers: [
    { id: "breakout", title: "Breakout buy", condition: "A daily close above 112.", entry: [112.2, 114], entry_mid: 113.1, entry_rule: "Buy the retest.", stop: 110, stop_rule: "Close below 110.", t1: 119, t2: 125, t1_rule: "Book half at 119.", t2_rule: "Rest at 125.", time_rule: "Exit after 4 weeks.", risk_pct: 2.7, reward_pct: 5.2, rr: 2,
      sizing: { quantity: 33, position_value: 3732, position_pct: 3.7, max_loss: 100, notes: [] } },
    { id: "dip", title: "Dip buy", condition: "Price falls to 92.", entry: [92.4, 94], entry_mid: 93.2, entry_rule: "Buy after a green candle.", stop: 90, stop_rule: "Close below 90.", t1: 112, t2: null, t1_rule: "Target 112.", t2_rule: null, time_rule: "Exit after 3 weeks.", risk_pct: 3.4, reward_pct: 20, rr: 6 }],
  skip_rule: "Skip after 4 weeks.", alerts: [{ label: "Breakout buy", level: 112 }],
};

describe("plan sections", () => {
  const lv = { watch_pct: 45, buy_pct: 60, risk: "Moderate" };
  it("shows ONE call when the chart and the score disagree (the score gate wins)", () => {
    render(<DecisionCard plan={{ ...plan, score_levels: lv, decision: { ...plan.decision, action: "Wait for the retest", tone: "warn" } }} scoreCheck={{ verdict: "AVOID", score: 44.6, reason: "Weak." }} />);
    expect(screen.getByText("NO TRADE")).toBeInTheDocument();
    expect(screen.getAllByText(/44\.6%/).length).toBeGreaterThan(0);
    expect(screen.queryByText(/Score check says/)).toBeNull();
    expect(screen.getByText("Wait for the retest")).toBeInTheDocument();          // the chart reading stays visible, as a reason
  });
  it("tightens Hold to Hold, do not add when the score does not support buying", () => {
    const holding = { action: "Hold", tone: "good", pnl_pct: 0.2, lines: ["You are up 0.2%."], stop: 3983.75, stop_rule: "Exit below.", trim: 4125.3, trim_rule: "Trim.", add_rule: "Buy the retest." };
    render(<DecisionCard plan={{ ...plan, holding, score_levels: lv }} scoreCheck={{ verdict: "AVOID", score: 30, reason: "x" }} />);
    expect(screen.getByText("HOLD, DO NOT ADD")).toBeInTheDocument();
    expect(screen.getByText("Do not add")).toBeInTheDocument();
  });
  it("turns a BUY score with a poor price into wait for trigger", () => {
    render(<DecisionCard plan={{ ...plan, score_levels: lv, decision: { ...plan.decision, action: "Do not buy at this price", tone: "bad" } }} scoreCheck={{ verdict: "BUY / ENTER", score: 69, reason: "x" }} />);
    expect(screen.getByText("WAIT FOR TRIGGER")).toBeInTheDocument();
  });
  it("calls BUY NOW when both agree, and explains a different investor call", () => {
    render(<DecisionCard plan={{ ...plan, score_levels: lv, investor: { call: "AVOID" }, decision: { ...plan.decision, action: "Buy now", tone: "good" } }} scoreCheck={{ verdict: "BUY / ENTER", score: 69, reason: "Agrees." }} />);
    expect(screen.getByText("BUY NOW")).toBeInTheDocument();
    expect(screen.getByText(/not an investment in the business/)).toBeInTheDocument();
  });
  it("halves the sizes for a watch-level score and gives none for no trade", () => {
    const { unmount } = render(<MemoryRouter><Playbook plan={plan} factor={0.5} /></MemoryRouter>);
    expect(screen.getAllByText(/16 shares/).length).toBe(2);
    unmount();
    render(<MemoryRouter><Playbook plan={plan} factor={0} /></MemoryRouter>);
    expect(screen.queryByText(/shares \(/)).toBeNull();
  });
  it("hides the score check when not advisory", () => {
    render(<DecisionCard plan={plan} scoreCheck={{ verdict: "AVOID", score: 20, reason: "Weak." }} advisory={false} />);
    expect(screen.queryByText(/Score check/)).toBeNull();
  });
  it("lists ladder levels highest first with the price now", () => {
    render(<Ladder plan={plan} />);
    const items = screen.getAllByRole("listitem").map((l) => l.textContent ?? "");
    expect(items[0]).toMatch(/Target 2/);
    expect(items.some((t) => t.startsWith("Price now"))).toBe(true);
    expect(items[items.length - 1]).toMatch(/Support 2 \(stronger\)/);
  });
  it("shows the five-question checklist and the profit-booking choice", () => {
    const checklist = { ok: false, passed: 4, verdict: "Wait: 1 of 5 answer is no (Am I buying without FOMO).", items: [
      { q: "Is the price in a buy zone?", ok: true, detail: "Yes" }, { q: "Is the stop clear?", ok: true, detail: "Stop 270" },
      { q: "Is reward:risk 2 or more?", ok: true, detail: "2.4" }, { q: "Is RSI below 70?", ok: true, detail: "RSI 45" },
      { q: "Am I buying without FOMO?", ok: false, detail: "No: up 11.2% in five sessions." }] };
    const tgt = { ...plan, booking: "30-30-40", checklist, triggers: plan.triggers.map((t: Record<string, unknown>) => ({ ...t, targets: [
      { price: 350, pct: 30, rule: "Book 30% at 350.00." }, { price: 380, pct: 30, rule: "Book 30% at 380.00." }, { price: 420, pct: 40, rule: "Hold the last 40% toward 420.00; trail it." }] })) };
    let picked = "";
    render(<MemoryRouter><Triggers plan={tgt} symbol="NTPC" period="1–3 months" journal={false} capital="" risk="1" setCapital={() => {}} setRisk={() => {}} sizable={false} booking="30-30-40" setBooking={(v) => { picked = v; }} /></MemoryRouter>);
    expect(screen.getByText("Before you buy: 5 questions")).toBeInTheDocument();
    expect(screen.getByText(/1 of 5 answer is no/)).toBeInTheDocument();
    expect(screen.getAllByText("Book 30% at 350.00.").length).toBeGreaterThan(0);
    screen.getByRole("tab", { name: "Half and half" }).click();
    expect(picked).toBe("half");
  });
  it("shows size and a journal link only where sizing exists", () => {
    render(<MemoryRouter><Triggers plan={plan} symbol="TCS" period="1–3 months" journal capital="100000" risk="1" setCapital={() => {}} setRisk={() => {}} sizable /></MemoryRouter>);
    expect(screen.getByText(/33 shares \(/)).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /journal/i })).toHaveLength(1);
    expect(screen.getByRole("link", { name: /journal/i }).getAttribute("href")).toContain("qty=33");
  });
});

describe("Triggers heading", () => {
  it("names the chosen holding period", () => {
    render(<MemoryRouter><Triggers plan={plan} symbol="TCS" period="Swing" journal={false} capital="" risk="1" setCapital={() => {}} setRisk={() => {}} sizable={false} /></MemoryRouter>);
    expect(screen.getByText(/Your swing entry plan/)).toBeInTheDocument();
  });
});

describe("Playbook", () => {
  it("gives each case an if-it-works and an if-it-does-not branch", () => {
    render(<Playbook plan={plan} />);
    expect(screen.getByText("Case A")).toBeInTheDocument();
    expect(screen.getByText("Case B")).toBeInTheDocument();
    expect(screen.getByText("Case C")).toBeInTheDocument();
    expect(screen.getAllByText("If it works")).toHaveLength(2);
    expect(screen.getAllByText("If it does not work")).toHaveLength(2);
    expect(screen.getByText(/Move your stop up to your buy price/)).toBeInTheDocument();
  });
});
