import { describe, expect, it } from "vitest";

import { addDays, isValidPeriod, presetRange } from "@/lib/statement-period";

describe("statement period helpers", () => {
  it("adds and subtracts days across month and year boundaries", () => {
    expect(addDays("2026-12-01", -1)).toBe("2026-11-30");
    expect(addDays("2026-01-01", -1)).toBe("2025-12-31");
    expect(addDays("2024-02-28", 1)).toBe("2024-02-29"); // leap year
    expect(addDays("2026-03-01", -1)).toBe("2026-02-28");
  });

  it("builds the presets from the organization's today, inclusive of today", () => {
    expect(presetRange("last30", "2026-12-01")).toEqual({ from: "2026-11-02", to: "2026-12-01" });
    expect(presetRange("last90", "2026-12-01")).toEqual({ from: "2026-09-03", to: "2026-12-01" });
    expect(presetRange("thisYear", "2026-12-01")).toEqual({ from: "2026-01-01", to: "2026-12-01" });
  });

  it("accepts a period that ends today or earlier and does not start after it ends", () => {
    expect(isValidPeriod("2026-11-01", "2026-12-01", "2026-12-01")).toBe(true);
    expect(isValidPeriod("2026-12-01", "2026-12-01", "2026-12-01")).toBe(true);
    expect(isValidPeriod("2026-12-02", "2026-12-01", "2026-12-01")).toBe(false); // starts after it ends
    expect(isValidPeriod("2026-11-01", "2026-12-02", "2026-12-01")).toBe(false); // ends in the future
    expect(isValidPeriod("", "2026-12-01", "2026-12-01")).toBe(false);
  });
});
