"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";

import { PaymentDialogShell } from "@/components/payments/PaymentDialogShell";
import { Button } from "@/components/ui/Button";
import { Textarea } from "@/components/ui/Input";
import { useToast } from "@/components/ui/toast";
import { apiFetch, orgPath } from "@/lib/api";
import { useTranslation } from "@/lib/i18n/useTranslation";
import { formatCurrency } from "@/lib/money";
import { describePaymentError, getPaymentErrorCode } from "@/lib/payment-errors";
import type { Payment, PaymentActionResponse } from "@/lib/types";

/** Void a payment, with a reason. The payment is not deleted: it stays in
 * the ledger as voided, and the amount returns to the balance due. A reason
 * is required here so the history says why. */
export function VoidPaymentDialog({
  payment,
  onClose,
  onVoided,
  onStale,
}: {
  payment: Payment;
  onClose: () => void;
  onVoided: (result: PaymentActionResponse) => void;
  /** The backend said the payment is already void or gone: refresh. */
  onStale?: () => void;
}) {
  const { t } = useTranslation();
  const toast = useToast();
  const [reason, setReason] = useState("");
  const [reasonError, setReasonError] = useState<string | null>(null);
  const [serverError, setServerError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const reasonRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    reasonRef.current?.focus();
  }, []);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (submitting) return;
    setServerError(null);
    const trimmed = reason.trim();
    if (!trimmed) {
      setReasonError(t("payments.voidDialog.reasonRequired"));
      return;
    }
    setReasonError(null);

    setSubmitting(true);
    try {
      const result = await apiFetch<PaymentActionResponse>(
        orgPath(`invoices/${payment.invoice_id}/payments/${payment.id}/void`),
        { method: "POST", body: JSON.stringify({ reason: trimmed }) }
      );
      toast.success(t("payments.toast.voided"));
      onVoided(result);
    } catch (err) {
      setServerError(describePaymentError(err, t));
      const code = getPaymentErrorCode(err);
      if (code === "payment_already_void" || code === "payment_not_found") onStale?.();
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <PaymentDialogShell title={t("payments.voidDialog.title")} onClose={onClose} busy={submitting}>
      <p className="mt-2 text-sm text-slate-600">
        {t("payments.voidDialog.body", {
          amount: formatCurrency(payment.amount, payment.currency_code),
          date: payment.paid_on ?? t("payments.undated"),
        })}
      </p>

      <form onSubmit={(e) => void onSubmit(e)} className="mt-4 space-y-4" noValidate>
        <div>
          <label htmlFor="void-reason" className="block text-sm font-medium text-slate-700">
            {t("payments.voidDialog.reason")}
          </label>
          <Textarea
            ref={reasonRef}
            id="void-reason"
            rows={3}
            value={reason}
            maxLength={1000}
            placeholder={t("payments.voidDialog.reasonPlaceholder")}
            onChange={(e) => setReason(e.target.value)}
            aria-invalid={reasonError ? true : undefined}
            className="mt-1"
          />
          {reasonError ? (
            <p role="alert" className="mt-1 text-xs font-medium text-red-700">
              {reasonError}
            </p>
          ) : null}
        </div>

        {serverError ? (
          <p role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">
            {serverError}
          </p>
        ) : null}

        <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
          <Button type="button" variant="secondary" onClick={onClose} disabled={submitting}>
            {t("payments.voidDialog.cancel")}
          </Button>
          <Button type="submit" variant="danger" loading={submitting}>
            {submitting ? t("payments.voidDialog.confirming") : t("payments.voidDialog.confirm")}
          </Button>
        </div>
      </form>
    </PaymentDialogShell>
  );
}
