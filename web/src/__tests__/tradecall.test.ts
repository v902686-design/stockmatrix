import { describe, expect, it } from "vitest";
import { resolveTrade, scorePct } from "../tradecall";
import data from "../tradecall_cases.json";

describe("trade call (same table as stockmatrix/tradecall.py)", () => {
  it("matches every shared case", () => {
    for (const c of data.cases) {
      const r = resolveTrade(c.chart, c.verdict, c.score, data.levels, c.holding);
      expect([c.chart, c.verdict, c.holding, r.call, r.size_factor]).toEqual([c.chart, c.verdict, c.holding, c.call, c.size_factor]);
    }
  });
  it("never prints a score just under a threshold as the threshold", () => {
    expect(scorePct(44.6)).toBe("44.6%");
    expect(scorePct(45)).toBe("45%");
  });
});
