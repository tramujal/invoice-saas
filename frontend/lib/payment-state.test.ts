import { describe, expect, it } from "vitest";

import { derivePaymentDisplayState, toCents } from "@/lib/payment-state";

const derive = (
  effectivePaymentStatus: "pending" | "paid" | "overdue",
  amountPaid: string,
  balanceDue: string
) => derivePaymentDisplayState({ effectivePaymentStatus, amountPaid, balanceDue });

describe("derivePaymentDisplayState", () => {
  it("unpaid: nothing paid, money owed, not past due", () => {
    expect(derive("pending", "0.00", "1000.00")).toBe("unpaid");
  });

  it("partial: some paid, rest still owed and not past due", () => {
    expect(derive("pending", "400.00", "600.00")).toBe("partial");
  });

  it("paid: something paid and nothing owed", () => {
    expect(derive("paid", "1000.00", "0.00")).toBe("paid");
  });

  it("overdue: owed and past due, with or without a partial payment", () => {
    expect(derive("overdue", "0.00", "1000.00")).toBe("overdue");
    expect(derive("overdue", "400.00", "600.00")).toBe("overdue");
  });

  it("overpaid: a negative balance wins over everything", () => {
    expect(derive("paid", "1000.00", "-250.00")).toBe("overpaid");
    expect(derive("overdue", "1000.00", "-0.01")).toBe("overpaid");
  });

  it("settled: nothing owed and nothing paid (a credit note covered it)", () => {
    expect(derive("paid", "0.00", "0.00")).toBe("settled");
  });

  it("never lets float noise flip a sign", () => {
    expect(toCents("0.10") + toCents("0.20")).toBe(toCents("0.30"));
    expect(derive("pending", "0.30", "0.00")).toBe("paid");
  });

  it("treats unparsable amounts as zero instead of throwing", () => {
    expect(toCents("abc")).toBe(0);
  });
});
