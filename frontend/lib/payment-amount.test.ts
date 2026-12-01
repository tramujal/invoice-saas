import { describe, expect, it } from "vitest";

import { parsePaymentAmount, remainingBalanceValue } from "@/lib/payment-amount";

describe("parsePaymentAmount", () => {
  it("accepts whole numbers, decimals and a single comma as the decimal separator", () => {
    expect(parsePaymentAmount("1500")).toEqual({ ok: true, cents: 150000, value: "1500.00" });
    expect(parsePaymentAmount(" 1500.5 ")).toEqual({ ok: true, cents: 150050, value: "1500.50" });
    expect(parsePaymentAmount("1500,25")).toEqual({ ok: true, cents: 150025, value: "1500.25" });
    expect(parsePaymentAmount("0.01")).toEqual({ ok: true, cents: 1, value: "0.01" });
  });

  it("rejects empty, non-numeric, negative and thousands-separated input", () => {
    expect(parsePaymentAmount("")).toEqual({ ok: false, reason: "required" });
    expect(parsePaymentAmount("   ")).toEqual({ ok: false, reason: "required" });
    for (const bad of ["abc", "-5", "1.500,50", "1,500.50", "1e3", "NaN", "Infinity", "12 3"]) {
      expect(parsePaymentAmount(bad), bad).toEqual({ ok: false, reason: "invalid" });
    }
  });

  it("rejects more than two decimals and zero", () => {
    expect(parsePaymentAmount("1.234")).toEqual({ ok: false, reason: "decimals" });
    expect(parsePaymentAmount("0")).toEqual({ ok: false, reason: "positive" });
    expect(parsePaymentAmount("0.00")).toEqual({ ok: false, reason: "positive" });
  });
});

describe("remainingBalanceValue", () => {
  it("is the balance due with two decimals, never negative", () => {
    expect(remainingBalanceValue("600")).toBe("600.00");
    expect(remainingBalanceValue("14476.00")).toBe("14476.00");
    expect(remainingBalanceValue("0.00")).toBe("0.00");
    expect(remainingBalanceValue("-250.00")).toBe("0.00");
  });
});
