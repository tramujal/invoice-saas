import { describe, expect, it } from "vitest";

import { ApiError } from "@/lib/api";
import { formatCurrency } from "@/lib/money";
import { TRANSLATIONS, translate } from "@/lib/i18n/translations";
import { describePaymentError, getPaymentErrorCode, PAYMENT_ERROR_CODES } from "@/lib/payment-errors";

const tEn = (key: string, params?: Record<string, string | number>) => translate("en", key, params);
const tEs = (key: string, params?: Record<string, string | number>) => translate("es", key, params);

function apiError(status: number, detail: unknown): ApiError {
  return new ApiError("Request failed", status, { detail });
}

describe("describePaymentError", () => {
  it("renders payment_exceeds_balance with the real balance, in EN and ES", () => {
    const err = apiError(409, {
      code: "payment_exceeds_balance",
      message: "backend text",
      balance_due: "600.00",
      requested: "700.00",
      currency_code: "UYU",
    });
    expect(describePaymentError(err, tEn)).toContain(formatCurrency("600.00", "UYU"));
    expect(describePaymentError(err, tEs)).toContain(`Saldo pendiente: ${formatCurrency("600.00", "UYU")}`);
    expect(describePaymentError(err, tEn)).not.toContain("backend text");
  });

  it("renders the future-date and currency errors, with the currencies", () => {
    expect(describePaymentError(apiError(422, { code: "payment_date_in_future", message: "x" }), tEs)).toBe(
      "La fecha de pago no puede ser futura."
    );
    const mismatch = apiError(422, {
      code: "payment_currency_mismatch",
      message: "x",
      payment_currency: "USD",
      invoice_currency: "UYU",
    });
    const text = describePaymentError(mismatch, tEn);
    expect(text).toContain("USD");
    expect(text).toContain("UYU");
  });

  it("renders payments_exist with how many payments block marking unpaid", () => {
    const err = apiError(409, { code: "payments_exist", message: "x", manual_payment_count: 2 });
    expect(describePaymentError(err, tEn)).toContain("2 payment(s)");
    expect(describePaymentError(err, tEs)).toContain("2 pago(s)");
  });

  it("has a message for every known code, in both languages, with no unfilled placeholder", () => {
    for (const code of PAYMENT_ERROR_CODES) {
      const err = apiError(409, {
        code,
        message: "x",
        balance_due: "1.00",
        currency_code: "UYU",
        manual_payment_count: 1,
        payment_currency: "USD",
        invoice_currency: "UYU",
      });
      for (const t of [tEn, tEs]) {
        const text = describePaymentError(err, t);
        expect(text, code).toBeTruthy();
        expect(text, code).not.toMatch(/\{\w+\}/);
        expect(text, code).not.toContain("payments.error.");
      }
    }
  });

  it("falls back to the message the backend sent for an unknown code", () => {
    const err = apiError(400, { code: "something_new", message: "Mensaje del servidor" });
    expect(describePaymentError(err, tEn)).toBe("Mensaje del servidor");
  });

  it("maps permission and not-found statuses, and a plain-string detail", () => {
    expect(describePaymentError(apiError(403, "Forbidden"), tEn)).toBe(TRANSLATIONS.en["payments.error.forbidden"]);
    expect(describePaymentError(apiError(404, "Invoice not found"), tEs)).toBe(
      TRANSLATIONS.es["payments.error.notFound"]
    );
    expect(describePaymentError(apiError(500, "Boom"), tEn)).toBe("Boom");
  });

  it("falls back to a generic message for anything unrecognizable", () => {
    expect(describePaymentError(new Error("network"), tEn)).toBe(TRANSLATIONS.en["payments.error.generic"]);
    expect(describePaymentError(new ApiError("x", 500, null), tEs)).toBe(TRANSLATIONS.es["payments.error.generic"]);
  });

  it("getPaymentErrorCode only recognizes payment codes", () => {
    expect(getPaymentErrorCode(apiError(409, { code: "payments_exist", message: "x" }))).toBe("payments_exist");
    expect(getPaymentErrorCode(apiError(409, { code: "plan_limit_reached" }))).toBeNull();
    expect(getPaymentErrorCode(new Error("x"))).toBeNull();
  });
});
