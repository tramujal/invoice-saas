"use client";

import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";

import { PaymentDialogShell } from "@/components/payments/PaymentDialogShell";
import { Button } from "@/components/ui/Button";
import { Input, Select, Textarea } from "@/components/ui/Input";
import { useToast } from "@/components/ui/toast";
import { apiFetch, orgPath } from "@/lib/api";
import { useTranslation } from "@/lib/i18n/useTranslation";
import { formatCurrency } from "@/lib/money";
import { parsePaymentAmount, remainingBalanceValue } from "@/lib/payment-amount";
import { describePaymentError, getPaymentErrorCode } from "@/lib/payment-errors";
import { toCents } from "@/lib/payment-state";
import type { PaymentActionResponse, PaymentMethod } from "@/lib/types";
import { useOrganizationToday } from "@/lib/use-organization-today";

const METHODS: PaymentMethod[] = ["cash", "bank_transfer", "card", "other"];

type FieldErrors = Partial<Record<"amount" | "paid_on", string>>;

/** Record a payment against an invoice.
 *
 * The amount starts as the remaining balance, with a "Pay remaining
 * balance" shortcut for after the user has typed something else. The client
 * checks the obvious mistakes (empty, not a number, not positive, more than
 * the balance it knows about, a future date) so the user gets an instant
 * message -- but it is a convenience, never the authority: the backend
 * re-validates under a row lock, and whatever it answers (over the balance
 * because someone else just paid, wrong currency, permission) is rendered
 * from its structured error code, in EN or ES. */
export function RecordPaymentDialog({
  invoiceId,
  invoiceNumber,
  currencyCode,
  balanceDue,
  onClose,
  onRecorded,
  onStale,
}: {
  invoiceId: string;
  invoiceNumber: string;
  currencyCode: string;
  /** The balance the caller last saw (signed string). */
  balanceDue: string;
  onClose: () => void;
  onRecorded: (result: PaymentActionResponse) => void;
  /** Called when the backend says the balance changed under us, so the
   * caller can refresh what it shows. */
  onStale?: () => void;
}) {
  const { t } = useTranslation();
  const toast = useToast();
  const today = useOrganizationToday();

  const remaining = useMemo(() => remainingBalanceValue(balanceDue), [balanceDue]);
  const [amount, setAmount] = useState(remaining);
  const [paidOn, setPaidOn] = useState("");
  const [method, setMethod] = useState<PaymentMethod>("bank_transfer");
  const [reference, setReference] = useState("");
  const [notes, setNotes] = useState("");
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
  const [serverError, setServerError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const amountRef = useRef<HTMLInputElement>(null);

  // "" means "the organization's today", so the default tracks the timezone
  // as soon as it loads without clobbering a date the user picked.
  const effectivePaidOn = paidOn || today;

  useEffect(() => {
    amountRef.current?.focus();
    amountRef.current?.select();
  }, []);

  function validate(): { amount: string; paid_on: string } | null {
    const errors: FieldErrors = {};
    const parsed = parsePaymentAmount(amount);
    if (!parsed.ok) {
      errors.amount = t(
        {
          required: "payments.validation.amountRequired",
          invalid: "payments.validation.amountInvalid",
          decimals: "payments.validation.amountDecimals",
          positive: "payments.validation.amountPositive",
        }[parsed.reason]
      );
    } else if (parsed.cents > Math.max(0, toCents(balanceDue))) {
      errors.amount = t("payments.validation.amountExceeds", {
        balance_due: formatCurrency(remaining, currencyCode),
      });
    }
    if (!effectivePaidOn) errors.paid_on = t("payments.validation.dateRequired");
    else if (effectivePaidOn > today) errors.paid_on = t("payments.validation.dateFuture");

    setFieldErrors(errors);
    if (Object.keys(errors).length > 0 || !parsed.ok) return null;
    return { amount: parsed.value, paid_on: effectivePaidOn };
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (submitting) return;
    setServerError(null);
    const valid = validate();
    if (!valid) return;

    setSubmitting(true);
    try {
      const result = await apiFetch<PaymentActionResponse>(orgPath(`invoices/${invoiceId}/payments`), {
        method: "POST",
        body: JSON.stringify({
          amount: valid.amount,
          paid_on: valid.paid_on,
          method,
          reference: reference.trim(),
          notes: notes.trim(),
          // The invoice's own currency: the backend compares it and rejects
          // a mismatch (there is no conversion).
          currency_code: currencyCode,
        }),
      });
      toast.success(
        toCents(result.money.balance_due) <= 0 ? t("payments.toast.paidInFull") : t("payments.toast.recorded")
      );
      onRecorded(result);
    } catch (err) {
      setServerError(describePaymentError(err, t));
      if (getPaymentErrorCode(err) === "payment_exceeds_balance") onStale?.();
    } finally {
      setSubmitting(false);
    }
  }

  const amountId = "payment-amount";
  const dateId = "payment-paid-on";

  return (
    <PaymentDialogShell title={t("payments.dialog.title")} onClose={onClose} busy={submitting}>
      <p className="mt-1 text-sm text-slate-500">
        {t("payments.dialog.forInvoice", { number: invoiceNumber })}
      </p>

      <form onSubmit={(e) => void onSubmit(e)} className="mt-4 space-y-4" noValidate>
        <div>
          <label htmlFor={amountId} className="block text-sm font-medium text-slate-700">
            {t("payments.dialog.amount", { currency: currencyCode })}
          </label>
          <Input
            ref={amountRef}
            id={amountId}
            type="text"
            inputMode="decimal"
            autoComplete="off"
            value={amount}
            onChange={(e) => setAmount(e.target.value)}
            aria-invalid={fieldErrors.amount ? true : undefined}
            aria-describedby={`${amountId}-hint`}
            className="mt-1"
          />
          <div id={`${amountId}-hint`} className="mt-1 flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
            <p className="text-xs text-slate-500">
              {t("payments.dialog.balanceDue", { amount: formatCurrency(remaining, currencyCode) })}
            </p>
            <button
              type="button"
              onClick={() => setAmount(remaining)}
              className="text-xs font-semibold text-slate-700 underline underline-offset-2 hover:text-slate-900"
            >
              {t("payments.dialog.payRemaining")}
            </button>
          </div>
          {fieldErrors.amount ? (
            <p role="alert" className="mt-1 text-xs font-medium text-red-700">
              {fieldErrors.amount}
            </p>
          ) : null}
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor={dateId} className="block text-sm font-medium text-slate-700">
              {t("payments.dialog.paidOn")}
            </label>
            <Input
              id={dateId}
              type="date"
              value={effectivePaidOn}
              max={today}
              onChange={(e) => setPaidOn(e.target.value)}
              aria-invalid={fieldErrors.paid_on ? true : undefined}
              className="mt-1"
            />
            {fieldErrors.paid_on ? (
              <p role="alert" className="mt-1 text-xs font-medium text-red-700">
                {fieldErrors.paid_on}
              </p>
            ) : null}
          </div>
          <div>
            <label htmlFor="payment-method" className="block text-sm font-medium text-slate-700">
              {t("payments.dialog.method")}
            </label>
            <Select
              id="payment-method"
              value={method}
              onChange={(e) => setMethod(e.target.value as PaymentMethod)}
              className="mt-1"
            >
              {METHODS.map((m) => (
                <option key={m} value={m}>
                  {t(`payments.method.${m}`)}
                </option>
              ))}
            </Select>
          </div>
        </div>

        <div>
          <label htmlFor="payment-reference" className="block text-sm font-medium text-slate-700">
            {t("payments.dialog.reference")}
          </label>
          <Input
            id="payment-reference"
            type="text"
            value={reference}
            maxLength={255}
            placeholder={t("payments.dialog.referencePlaceholder")}
            onChange={(e) => setReference(e.target.value)}
            className="mt-1"
          />
        </div>

        <div>
          <label htmlFor="payment-notes" className="block text-sm font-medium text-slate-700">
            {t("payments.dialog.notes")}
          </label>
          <Textarea
            id="payment-notes"
            rows={2}
            value={notes}
            maxLength={1000}
            placeholder={t("payments.dialog.notesPlaceholder")}
            onChange={(e) => setNotes(e.target.value)}
            className="mt-1"
          />
        </div>

        {serverError ? (
          <p role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">
            {serverError}
          </p>
        ) : null}

        <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
          <Button type="button" variant="secondary" onClick={onClose} disabled={submitting}>
            {t("payments.dialog.cancel")}
          </Button>
          <Button type="submit" loading={submitting}>
            {submitting ? t("payments.dialog.submitting") : t("payments.dialog.submit")}
          </Button>
        </div>
      </form>
    </PaymentDialogShell>
  );
}
