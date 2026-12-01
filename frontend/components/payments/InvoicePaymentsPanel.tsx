"use client";

import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Skeleton } from "@/components/ui/Skeleton";
import { useTranslation } from "@/lib/i18n/useTranslation";
import { formatCurrency } from "@/lib/money";
import { toCents } from "@/lib/payment-state";
import type { Payment, PaymentLedger } from "@/lib/types";

/** The payments ledger of one invoice.
 *
 * Every payment is listed -- recorded and voided -- oldest first, as the
 * backend orders them. A voided payment is shown struck through and faded,
 * with who voided it and why, and offers no action: it is inert history.
 * Permissions: only someone who can edit invoices sees "Record payment" and
 * "Void"; a viewer sees the ledger plus a line saying why there are no
 * buttons. (The backend enforces this too; hiding is only courtesy.) */
export function InvoicePaymentsPanel({
  ledger,
  loading,
  error,
  canManage,
  onRetry,
  onRecord,
  onVoid,
}: {
  ledger: PaymentLedger | null;
  loading: boolean;
  error: string | null;
  canManage: boolean;
  onRetry: () => void;
  onRecord: () => void;
  onVoid: (payment: Payment) => void;
}) {
  const { t } = useTranslation();
  const canRecord = canManage && ledger !== null && toCents(ledger.money.balance_due) > 0;

  return (
    <section
      aria-label={t("payments.title")}
      className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm sm:p-6"
    >
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0">
          <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">
            {t("payments.title")}
          </h2>
          <p className="mt-1 text-xs text-slate-500">{t("payments.subtitle")}</p>
        </div>
        {canRecord ? (
          <Button size="sm" onClick={onRecord} className="self-start whitespace-nowrap">
            {t("payments.record")}
          </Button>
        ) : null}
      </div>

      {loading ? (
        <div className="mt-4 space-y-2" role="status" aria-label={t("payments.loading")}>
          <Skeleton className="h-12 w-full" />
          <Skeleton className="h-12 w-full" />
        </div>
      ) : error ? (
        <div role="alert" className="mt-4 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">
          <p>{error}</p>
          <Button variant="secondary" size="sm" onClick={onRetry} className="mt-3">
            {t("payments.retry")}
          </Button>
        </div>
      ) : ledger && ledger.payments.length === 0 ? (
        <div className="mt-4 rounded-xl border border-dashed border-slate-300 bg-slate-50/80 px-4 py-6 text-center">
          <p className="text-sm font-medium text-slate-800">{t("payments.empty")}</p>
          <p className="mx-auto mt-1 max-w-sm text-xs text-slate-500">{t("payments.emptyHint")}</p>
        </div>
      ) : ledger ? (
        <ul className="mt-4 divide-y divide-slate-100 rounded-xl border border-slate-100">
          {ledger.payments.map((payment) => (
            <PaymentRow key={payment.id} payment={payment} canVoid={canManage} onVoid={onVoid} />
          ))}
        </ul>
      ) : null}

      {ledger && !loading && !error ? (
        <p className="mt-3 text-xs text-slate-500">
          {!canManage
            ? t("payments.viewOnly")
            : toCents(ledger.money.balance_due) <= 0
              ? t("payments.nothingToPay")
              : null}
        </p>
      ) : null}
    </section>
  );
}

function PaymentRow({
  payment,
  canVoid,
  onVoid,
}: {
  payment: Payment;
  canVoid: boolean;
  onVoid: (payment: Payment) => void;
}) {
  const { t } = useTranslation();
  const isVoid = payment.status === "void";
  const method = t(`payments.method.${payment.method}`);
  const date = payment.paid_on ?? t("payments.undated");
  const sourceNote =
    payment.source === "manual"
      ? null
      : t(`payments.source.${payment.source}`);

  return (
    <li
      data-payment-status={payment.status}
      className={`flex flex-wrap items-start gap-x-4 gap-y-2 px-3 py-3 ${isVoid ? "bg-slate-50/60" : ""}`}
    >
      <div className={`min-w-0 flex-1 basis-48 ${isVoid ? "opacity-60" : ""}`}>
        <p className="text-sm font-medium text-slate-900">
          {date} · {method}
        </p>
        {payment.reference ? (
          <p className="break-words text-xs text-slate-500">
            {t("payments.referenceLine", { reference: payment.reference })}
          </p>
        ) : null}
        {payment.notes ? (
          <p className="break-words text-xs text-slate-500">{t("payments.notesLine", { notes: payment.notes })}</p>
        ) : null}
        {sourceNote ? <p className="text-xs text-slate-500">{sourceNote}</p> : null}
        {payment.created_by_email ? (
          <p className="break-all text-xs text-slate-500">
            {t("payments.recordedByLine", { email: payment.created_by_email })}
          </p>
        ) : null}
        {isVoid ? (
          <p className="mt-1 break-words text-xs text-slate-600">
            {payment.voided_by_email ? `${t("payments.voidedBy", { email: payment.voided_by_email })}. ` : ""}
            {payment.void_reason ? t("payments.voidReasonLine", { reason: payment.void_reason }) : ""}
          </p>
        ) : null}
      </div>

      <p
        className={`text-sm font-semibold tabular-nums ${
          isVoid ? "text-slate-400 line-through" : "text-slate-900"
        }`}
        data-testid="payment-amount"
      >
        {formatCurrency(payment.amount, payment.currency_code)}
      </p>

      <Badge
        className={
          isVoid
            ? "bg-slate-100 text-slate-600 ring-slate-200/80"
            : "bg-emerald-100 text-emerald-900 ring-emerald-200/80"
        }
      >
        {t(`payments.status.${payment.status}`)}
      </Badge>

      {canVoid && !isVoid ? (
        <Button
          variant="secondary"
          size="sm"
          onClick={() => onVoid(payment)}
          aria-label={`${t("payments.void")} ${formatCurrency(payment.amount, payment.currency_code)}`}
        >
          {t("payments.void")}
        </Button>
      ) : null}
    </li>
  );
}
