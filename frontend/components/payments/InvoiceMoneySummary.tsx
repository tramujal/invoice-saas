"use client";

import { useTranslation } from "@/lib/i18n/useTranslation";
import { formatCurrency } from "@/lib/money";
import { toCents } from "@/lib/payment-state";
import type { InvoiceAdjustmentSummary, InvoiceMoney } from "@/lib/types";

/** The invoice's money position in one place:
 *
 *   Original total
 *   - Credit notes        (only when issued)
 *   + Debit notes         (only when issued)
 *   = Adjusted total      (only when it differs from the original)
 *   Paid
 *   Balance due           (or "Overpaid by X" when negative)
 *
 * Every figure is read from the backend (the money view and the
 * adjustment summary); nothing is recomputed here except the sign check
 * that decides how to word a negative balance. The invoice's own total is
 * shown unchanged as "Original total". */
export function InvoiceMoneySummary({
  money,
  summary,
}: {
  money: InvoiceMoney;
  summary: InvoiceAdjustmentSummary | null;
}) {
  const { t } = useTranslation();
  const currency = money.currency_code;

  const hasCredits = (summary?.issued_credit_note_count ?? 0) > 0;
  const hasDebits = (summary?.issued_debit_note_count ?? 0) > 0;
  const adjusted = toCents(money.adjusted_total) !== toCents(money.original_total);
  const balanceCents = toCents(money.balance_due);
  const overpaid = balanceCents < 0;
  const settledByCredit = balanceCents === 0 && toCents(money.amount_paid) === 0;

  return (
    <section
      aria-label={t("payments.summary.title")}
      className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm sm:p-6"
    >
      <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">
        {t("payments.summary.title")}
      </h2>
      <dl className="mt-4 w-full space-y-2 rounded-xl bg-slate-50 p-4 text-sm sm:max-w-md">
        <div className="flex justify-between gap-4">
          <dt className="text-slate-600">{t("payments.summary.original")}</dt>
          <dd className="font-medium text-slate-900">{formatCurrency(money.original_total, currency)}</dd>
        </div>
        {hasCredits && summary ? (
          <div className="flex justify-between gap-4">
            <dt className="text-slate-600">{t("payments.summary.credits")}</dt>
            <dd className="font-medium text-rose-700">-{formatCurrency(summary.credited_total, currency)}</dd>
          </div>
        ) : null}
        {hasDebits && summary ? (
          <div className="flex justify-between gap-4">
            <dt className="text-slate-600">{t("payments.summary.debits")}</dt>
            <dd className="font-medium text-sky-700">+{formatCurrency(summary.debited_total, currency)}</dd>
          </div>
        ) : null}
        {adjusted ? (
          <div className="flex justify-between gap-4 border-t border-slate-200 pt-2">
            <dt className="font-semibold text-slate-800">{t("payments.summary.adjusted")}</dt>
            <dd className="font-semibold text-slate-900">{formatCurrency(money.adjusted_total, currency)}</dd>
          </div>
        ) : null}
        <div className="flex justify-between gap-4">
          <dt className="text-slate-600">{t("payments.summary.paid")}</dt>
          <dd className="font-medium text-emerald-700">{formatCurrency(money.amount_paid, currency)}</dd>
        </div>
        <div className="flex justify-between gap-4 border-t border-slate-200 pt-2 text-base">
          <dt className="font-semibold text-slate-800">
            {overpaid ? t("payments.summary.balance") : t("payments.summary.balanceDue")}
          </dt>
          <dd
            data-testid="balance-due"
            className={`font-semibold ${overpaid ? "text-sky-700" : "text-slate-900"}`}
          >
            {overpaid
              ? t("payments.summary.overpaidBy", {
                  amount: formatCurrency(String(Math.abs(balanceCents) / 100), currency),
                })
              : formatCurrency(money.balance_due, currency)}
          </dd>
        </div>
      </dl>
      {overpaid ? (
        <p className="mt-3 text-xs text-slate-500">{t("payments.summary.overpaidHint")}</p>
      ) : settledByCredit ? (
        <p className="mt-3 text-xs text-slate-500">{t("payments.summary.settledHint")}</p>
      ) : null}
    </section>
  );
}
