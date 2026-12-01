import { describe, expect, it } from "vitest";

import { PAYMENT_ERROR_CODES } from "@/lib/payment-errors";
import { PAYMENT_DISPLAY_STATES } from "@/lib/payment-state";

import { TRANSLATIONS } from "./translations";

const en = TRANSLATIONS.en;
const es = TRANSLATIONS.es;

function placeholders(text: string): string[] {
  return (text.match(/\{\w+\}/g) ?? []).sort();
}

describe("EN/ES translation parity", () => {
  it("has exactly the same keys in both languages", () => {
    const onlyEn = Object.keys(en).filter((k) => !(k in es));
    const onlyEs = Object.keys(es).filter((k) => !(k in en));
    expect({ onlyEn, onlyEs }).toEqual({ onlyEn: [], onlyEs: [] });
  });

  it("uses the same {placeholders} in both languages for every payments string", () => {
    const mismatched = Object.keys(en)
      .filter((k) => k.startsWith("payments.") && k in es)
      .filter((k) => placeholders(en[k]).join() !== placeholders(es[k]).join());
    expect(mismatched).toEqual([]);
  });

  it("has no empty payments translation", () => {
    for (const table of [en, es]) {
      for (const [key, value] of Object.entries(table)) {
        if (key.startsWith("payments.")) expect(value.trim(), key).not.toBe("");
      }
    }
  });

  it("translates every backend payment error code in both languages", () => {
    for (const code of PAYMENT_ERROR_CODES) {
      expect(en[`payments.error.${code}`], code).toBeTruthy();
      expect(es[`payments.error.${code}`], code).toBeTruthy();
    }
  });

  it("translates every display state in both languages", () => {
    for (const state of PAYMENT_DISPLAY_STATES) {
      expect(en[`payments.state.${state}`], state).toBeTruthy();
      expect(es[`payments.state.${state}`], state).toBeTruthy();
    }
  });

  it("translates every payment method and the audit-log and webhook events", () => {
    for (const method of ["cash", "bank_transfer", "card", "other"]) {
      expect(en[`payments.method.${method}`]).toBeTruthy();
      expect(es[`payments.method.${method}`]).toBeTruthy();
    }
    for (const key of [
      "settingsAuditLog.event.payment_recorded",
      "settingsAuditLog.event.payment_voided",
      "webhooks.event.payment_recorded",
      "webhooks.event.payment_voided",
      "webhooks.eventDomain.payment",
    ]) {
      expect(en[key], key).toBeTruthy();
      expect(es[key], key).toBeTruthy();
    }
  });

  it("keeps the Spanish labels the product asked for", () => {
    expect(es["payments.record"]).toBe("Registrar pago");
    expect(es["payments.void"]).toBe("Anular pago");
    expect(es["payments.summary.balanceDue"]).toBe("Saldo pendiente");
    expect(es["payments.state.paid"]).toBe("Pagado");
    expect(es["payments.state.partial"]).toBe("Pago parcial");
    expect(es["payments.state.overpaid"]).toBe("Pagado de más");
    expect(es["payments.dialog.method"]).toBe("Método de pago");
    expect(es["payments.dialog.reference"]).toBe("Referencia");
    expect(es["payments.dialog.paidOn"]).toBe("Fecha de pago");
  });
});
