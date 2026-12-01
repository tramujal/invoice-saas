import { toCents } from "@/lib/payment-state";

export type ParsedPaymentAmount =
  | { ok: true; cents: number; value: string }
  | { ok: false; reason: "required" | "invalid" | "decimals" | "positive" };

/** Parses what the user typed into the payment amount field.
 *
 * Accepts "1500", "1500.5", "1500,50" (a single comma used as the decimal
 * separator, common in Spanish-speaking locales). Rejects thousands
 * separators and anything that is not a plain number: money is never
 * guessed at. `value` is the canonical two-decimal string sent to the
 * backend, which re-validates everything anyway. */
export function parsePaymentAmount(raw: string): ParsedPaymentAmount {
  let text = raw.trim();
  if (!text) return { ok: false, reason: "required" };
  if (text.includes(",") && !text.includes(".")) text = text.replace(",", ".");
  if (!/^\d+(\.\d+)?$/.test(text)) return { ok: false, reason: "invalid" };
  const decimals = text.split(".")[1]?.length ?? 0;
  if (decimals > 2) return { ok: false, reason: "decimals" };
  const cents = toCents(text);
  if (cents <= 0) return { ok: false, reason: "positive" };
  return { ok: true, cents, value: (cents / 100).toFixed(2) };
}

/** The amount that pays the invoice off: the balance due, never negative. */
export function remainingBalanceValue(balanceDue: string): string {
  return (Math.max(0, toCents(balanceDue)) / 100).toFixed(2);
}
