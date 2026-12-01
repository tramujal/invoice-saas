import type { TranslateFn } from "@/lib/i18n/useTranslation";
import type { PaymentStatus } from "@/lib/payment-status";

/** What to SHOW for an invoice's payment position (Phase 34).
 *
 * The stored `payment_status` enum stays pending/paid (+ the derived
 * overdue) and is not changed; this is a presentation layer computed from
 * values the backend already returned -- `effective_payment_status`,
 * `amount_paid` and `balance_due` -- never from the ledger rows, and never
 * a second source of truth for money:
 *
 *   overpaid  paid more than is now owed (balance_due < 0)
 *   paid      something was paid and nothing is owed
 *   settled   nothing owed and nothing paid: a credit note covered it all
 *   overdue   still owes money and past due (even if partly paid)
 *   partial   part paid, rest not yet due
 *   unpaid    nothing paid yet
 */
export type PaymentDisplayState =
  | "overpaid"
  | "paid"
  | "settled"
  | "overdue"
  | "partial"
  | "unpaid";

export const PAYMENT_DISPLAY_STATES: readonly PaymentDisplayState[] = [
  "overpaid",
  "paid",
  "settled",
  "overdue",
  "partial",
  "unpaid",
];

/** Whole cents, so "0.10 + 0.20" style float noise can never flip a sign. */
export function toCents(amount: string | number): number {
  const value = typeof amount === "string" ? Number.parseFloat(amount) : amount;
  if (!Number.isFinite(value)) return 0;
  return Math.round(value * 100);
}

export function derivePaymentDisplayState(input: {
  effectivePaymentStatus: PaymentStatus;
  amountPaid: string;
  balanceDue: string;
}): PaymentDisplayState {
  const paid = toCents(input.amountPaid);
  const balance = toCents(input.balanceDue);

  if (balance < 0) return "overpaid";
  if (balance === 0) return paid > 0 ? "paid" : "settled";
  // Something is still owed.
  if (input.effectivePaymentStatus === "overdue") return "overdue";
  return paid > 0 ? "partial" : "unpaid";
}

export const PAYMENT_DISPLAY_BADGE_CLASS: Record<PaymentDisplayState, string> = {
  paid: "bg-emerald-100 text-emerald-900 ring-emerald-200/80",
  overpaid: "bg-sky-100 text-sky-900 ring-sky-200/80",
  settled: "bg-slate-100 text-slate-700 ring-slate-200/80",
  overdue: "bg-red-100 text-red-900 ring-red-200/80",
  partial: "bg-amber-100 text-amber-900 ring-amber-200/80",
  unpaid: "bg-slate-100 text-slate-800 ring-slate-200/80",
};

export function getPaymentDisplayLabel(t: TranslateFn, state: PaymentDisplayState): string {
  return t(`payments.state.${state}`);
}
