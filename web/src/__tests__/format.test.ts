import { band, callTone, median, moneyFmt } from "./helpers";
import { money, num, signed, crore, moveTone, ist } from "../format";

describe("format", () => {
  it("formats money, numbers and signed changes, with n/a for missing values", () => {
    expect(money(1234.5)).toBe("Rs 1,234.50");
    expect(money(null)).toBe("n/a");
    expect(num(12.345, 1)).toBe("12.3");
    expect(signed(1.234)).toBe("+1.23%");
    expect(signed(-0.5, 1)).toBe("-0.5%");
    expect(signed(undefined)).toBe("n/a");
    expect(crore(150000)).toBe("Rs 1,50,000 Cr");
  });
  it("uses one rule for score bands", () => {
    expect(band(66)).toEqual({ tone: "good", word: "STRONG" });
    expect(band(65.9)).toEqual({ tone: "warn", word: "MIXED" });
    expect(band(40).word).toBe("MIXED");
    expect(band(39).word).toBe("WEAK");
    expect(band(null)).toEqual({ tone: "muted", word: "N/A" });
  });
  it("colours calls", () => {
    expect(callTone("BUY / ACCUMULATE")).toBe("good");
    expect(callTone("ACCUMULATE")).toBe("good");
    expect(callTone("WAIT / HOLD")).toBe("warn");
    expect(callTone("AVOID")).toBe("bad");
    expect(callTone("INSUFFICIENT DATA")).toBe("muted");
    expect(callTone(undefined)).toBe("muted");
  });
  it("median, move tone, India time", () => {
    expect(median([3, 1, 2])).toBe(2);
    expect(median([4, 1, 2, 3])).toBe(2.5);
    expect(median([])).toBeNull();
    expect(moveTone(1)).toBe("good");
    expect(moveTone(-1)).toBe("bad");
    expect(moveTone(0)).toBe("muted");
    expect(ist(0)).toBe("never");
    expect(ist(1700000000)).toContain("IST");
  });
  it("re-exports are the same functions", () => { expect(moneyFmt).toBe(money); });
});
