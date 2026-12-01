import { ApiError } from "@/lib/api";
import type { TranslateFn } from "@/lib/i18n/useTranslation";
import { formatCurrency } from "@/lib/money";

/** Every machine-readable code the payments endpoints can return. Each has a
 * `payments.error.<code>` translation in both languages (a parity test
 * enforces it), so the UI never depends on the backend's text. */
export const PAYMENT_ERROR_CODES = [
  "invalid_payment_amount",
  "payment_date_required",
  "payment_date_in_future",
  "payment_currency_mismatch",
  "payment_exceeds_balance",
  "payment_already_void",
  "payments_exist",
  "payment_not_found",
] as const;

export type PaymentErrorCode = (typeof PAYMENT_ERROR_CODES)[number];

type Detail = Record<string, unknown> & { code?: unknown; message?: unknown };

function readDetail(err: unknown): Detail | string | null {
  if (!(err instanceof ApiError)) return null;
  const body = err.body;
  if (!body || typeof body !== "object" || !("detail" in body)) return null;
  const detail = (body as { detail: unknown }).detail;
  if (typeof detail === "string") return detail;
  if (detail && typeof detail === "object" && !Array.isArray(detail)) return detail as Detail;
  return null;
}

export function isPaymentErrorCode(code: string): code is PaymentErrorCode {
  return (PAYMENT_ERROR_CODES as readonly string[]).includes(code);
}

/** The payments error code of a failed request, or null. */
export function getPaymentErrorCode(err: unknown): PaymentErrorCode | null {
  const detail = readDetail(err);
  if (!detail || typeof detail === "string") return null;
  return typeof detail.code === "string" && isPaymentErrorCode(detail.code) ? detail.code : null;
}

function text(value: unknown): string {
  return typeof value === "string" ? value : "";
}

/** A user-facing message for a failed payments request.
 *
 * Known codes render from the app's own translations (so the message follows
 * the UI language and interpolates the structured fields the backend sent,
 * e.g. the real balance for `payment_exceeds_balance`). Anything else falls
 * back to the backend's own message -- already in the organization's
 * language -- and finally to a generic one. `formatApiError` cannot do this:
 * it does not render a structured `detail` object. */
export function describePaymentError(err: unknown, t: TranslateFn): string {
  const detail = readDetail(err);
  const status = err instanceof ApiError ? err.status : null;

  if (detail && typeof detail !== "string") {
    const code = typeof detail.code === "string" ? detail.code : "";
    if (isPaymentErrorCode(code)) {
      const currency = text(detail.currency_code) || text(detail.invoice_currency) || "";
      const params: Record<string, string | number> = {
        payment_currency: text(detail.payment_currency),
        invoice_currency: text(detail.invoice_currency),
        count: typeof detail.manual_payment_count === "number" ? detail.manual_payment_count : 0,
      };
      if (detail.balance_due !== undefined && currency) {
        params.balance_due = formatCurrency(text(detail.balance_due), currency);
      }
      if (detail.requested !== undefined && currency) {
        params.requested = formatCurrency(text(detail.requested), currency);
      }
      return t(`payments.error.${code}`, params);
    }
    const message = text(detail.message);
    if (message) return message;
  }

  if (status === 403) return t("payments.error.forbidden");
  if (status === 404) return t("payments.error.notFound");
  if (typeof detail === "string" && detail) return detail;
  return t("payments.error.generic");
}
