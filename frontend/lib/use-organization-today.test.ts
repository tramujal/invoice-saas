import { describe, expect, it } from "vitest";

import { todayInTimezone } from "@/lib/use-organization-today";

describe("todayInTimezone", () => {
  // 2026-12-01 02:30 UTC is still the evening of Nov 30 in Montevideo (UTC-3).
  const instant = new Date("2026-12-01T02:30:00Z");

  it("uses the organization's timezone, not the browser's", () => {
    expect(todayInTimezone("America/Montevideo", instant)).toBe("2026-11-30");
    expect(todayInTimezone("UTC", instant)).toBe("2026-12-01");
    expect(todayInTimezone("Pacific/Auckland", instant)).toBe("2026-12-01");
  });

  it("returns a YYYY-MM-DD string", () => {
    expect(todayInTimezone("America/Montevideo", instant)).toMatch(/^\d{4}-\d{2}-\d{2}$/);
  });

  it("falls back to a valid local date for a missing or invalid timezone", () => {
    expect(todayInTimezone(null, instant)).toMatch(/^\d{4}-\d{2}-\d{2}$/);
    expect(todayInTimezone("Not/AZone", instant)).toMatch(/^\d{4}-\d{2}-\d{2}$/);
  });
});
