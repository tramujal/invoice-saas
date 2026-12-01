"use client";

import { Badge } from "@/components/ui/Badge";
import { useTranslation } from "@/lib/i18n/useTranslation";
import {
  PAYMENT_DISPLAY_BADGE_CLASS,
  derivePaymentDisplayState,
  getPaymentDisplayLabel,
  type PaymentDisplayState,
} from "@/lib/payment-state";
import type { PaymentStatus } from "@/lib/payment-status";

/** The invoice's payment position as a badge: Paid / Partially paid /
 * Unpaid / Overdue / Overpaid / Settled by credit. Derived from values the
 * backend already returned; the stored status enum is not involved. */
export function PaymentStateBadge({
  effectivePaymentStatus,
  amountPaid,
  balanceDue,
  state,
}: {
  effectivePaymentStatus?: PaymentStatus;
  amountPaid?: string;
  balanceDue?: string;
  /** Pass an already-derived state instead of the three inputs. */
  state?: PaymentDisplayState;
}) {
  const { t } = useTranslation();
  const resolved =
    state ??
    derivePaymentDisplayState({
      effectivePaymentStatus: effectivePaymentStatus ?? "pending",
      amountPaid: amountPaid ?? "0",
      balanceDue: balanceDue ?? "0",
    });
  return (
    <Badge className={`whitespace-nowrap ${PAYMENT_DISPLAY_BADGE_CLASS[resolved]}`}>
      <span data-payment-state={resolved}>{getPaymentDisplayLabel(t, resolved)}</span>
    </Badge>
  );
}
