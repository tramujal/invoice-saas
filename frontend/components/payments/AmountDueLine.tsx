"use client";

import { useTranslation } from "@/lib/i18n/useTranslation";
import { formatCurrency } from "@/lib/money";
import { toCents } from "@/lib/payment-state";

/** The small secondary line under an invoice's total in the list.
 *
 * It appears only when it says something the total does not already say:
 *   - the customer paid more than is owed  -> "Overpaid by X"
 *   - part is paid, or credit/debit notes changed what is owed
 *                                           -> "X due"
 * An untouched unpaid invoice (balance == total) and a settled one show
 * nothing, so most rows stay a single line. */
export function AmountDueLine({
  total,
  adjustedTotal,
  amountPaid,
  balanceDue,
  currencyCode,
}: {
  total: string;
  adjustedTotal: string;
  amountPaid: string;
  balanceDue: string;
  currencyCode: string;
}) {
  const { t } = useTranslation();
  const balance = toCents(balanceDue);

  if (balance < 0) {
    return (
      <span className="block text-xs font-normal text-sky-700">
        {t("payments.list.overpaidBy", { amount: formatCurrency(Math.abs(balance) / 100, currencyCode) })}
      </span>
    );
  }
  const changed = toCents(amountPaid) > 0 || toCents(adjustedTotal) !== toCents(total);
  if (balance > 0 && changed) {
    return (
      <span className="block text-xs font-normal text-slate-500">
        {t("payments.list.amountDue", { amount: formatCurrency(balanceDue, currencyCode) })}
      </span>
    );
  }
  return null;
}
