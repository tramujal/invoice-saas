"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useRef, useState } from "react";

import { AmountDueLine } from "@/components/payments/AmountDueLine";
import { PaymentStateBadge } from "@/components/payments/PaymentStateBadge";
import { RecordPaymentDialog } from "@/components/payments/RecordPaymentDialog";
import { ButtonLink } from "@/components/ui/Button";
import { EmptyState } from "@/components/ui/EmptyState";
import { type ActiveFilterChip, FilterToolbar } from "@/components/ui/FilterToolbar";
import { Input, Select } from "@/components/ui/Input";
import { PageContainer } from "@/components/ui/PageContainer";
import { PageHeader } from "@/components/ui/PageHeader";
import {
  RowActionsMenu,
  STICKY_ACTIONS_TD_CLASS,
  STICKY_ACTIONS_TH_CLASS,
} from "@/components/ui/RowActionsMenu";
import { SortControl, type SortDirection } from "@/components/ui/SortControl";
import { useToast } from "@/components/ui/toast";
import { ApiError, apiFetch, apiFetchBlob, orgPath } from "@/lib/api";
import { getOrganizationPermissions } from "@/lib/auth-storage";
import {
  formatApiError,
  getApiErrorCode,
  isEmailNotVerifiedError,
  isRateLimitedError,
} from "@/lib/format-api-error";
import { useTranslation } from "@/lib/i18n/useTranslation";
import { formatDueDateRelative } from "@/lib/invoice-due-date";
import { formatCurrency } from "@/lib/money";
import { hasPermission } from "@/lib/permissions";
import { toCents } from "@/lib/payment-state";
import {
  PAYMENT_STATUSES,
  getPaymentStatusLabel,
  isPaymentStatus,
  type PaymentStatus,
} from "@/lib/payment-status";
import { normalizePhoneForWhatsapp } from "@/lib/phone";
import type {
  InvoiceListItem,
  PaginatedInvoices,
  SendInvoiceEmailResponse,
  SendInvoiceReminderResponse,
} from "@/lib/types";
import { useDebouncedValue } from "@/lib/use-debounced-value";
import { buildInvoiceWhatsappMessage, buildWhatsappUrl } from "@/lib/whatsapp";

const REMINDER_ERROR_KEYS: Record<string, string> = {
  reminders_disabled: "invoices.reminderErrorRemindersDisabled",
  invoice_already_paid: "invoices.reminderErrorAlreadyPaid",
  invoice_due_date_missing: "invoices.reminderErrorDueDateMissing",
  customer_email_missing: "invoices.reminderErrorCustomerEmailMissing",
  reminder_already_sent: "invoices.reminderErrorAlreadySent",
};

const pageSize = 10;

// Translated at render time, not inside the useCallback below, since
// useTranslation()'s t is not identity-stable (see dashboard/customers/
// settings pages for the same pattern).
const GENERIC_LOAD_ERROR = "__generic_load_error__";

type PaymentStatusFilter = PaymentStatus | "all";
type DateRangePreset = "all" | "today" | "week" | "month" | "year";
type DueFilter = "all" | "overdue" | "due_soon" | "no_due_date";
type InvoiceSortBy = "invoice_number" | "created_at" | "total" | "customer_name";

function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

/** Converts a date-range preset into a "created_after" ISO timestamp in the
 * viewer's local time (so "Today"/"This week" match their own calendar day). */
function computeCreatedAfter(preset: DateRangePreset): string | null {
  if (preset === "all") return null;
  const start = new Date();
  if (preset === "today") {
    start.setHours(0, 0, 0, 0);
  } else if (preset === "week") {
    const day = start.getDay();
    const diffToMonday = (day + 6) % 7;
    start.setDate(start.getDate() - diffToMonday);
    start.setHours(0, 0, 0, 0);
  } else if (preset === "month") {
    start.setDate(1);
    start.setHours(0, 0, 0, 0);
  } else if (preset === "year") {
    start.setMonth(0, 1);
    start.setHours(0, 0, 0, 0);
  }
  return start.toISOString();
}

function InvoicesContent() {
  const toast = useToast();
  const { t } = useTranslation();
  const router = useRouter();
  const searchParams = useSearchParams();
  // Same value for every row -- computed once rather than per row. Reused
  // (not re-derived from a role name) from OrganizationSummary.permissions,
  // refreshed on every AppShell /auth/me call and organization switch.
  const canWhatsapp = hasPermission(
    { permissions: getOrganizationPermissions() },
    "invoice.send"
  );
  // Recording a payment edits the invoice's money position.
  const canRecordPayments = hasPermission(
    { permissions: getOrganizationPermissions() },
    "invoice.edit"
  );
  const [recordTarget, setRecordTarget] = useState<InvoiceListItem | null>(null);
  const [data, setData] = useState<PaginatedInvoices | null>(null);
  const [offset, setOffset] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [downloadingId, setDownloadingId] = useState<string | null>(null);
  const [sendingId, setSendingId] = useState<string | null>(null);
  const [remindingId, setRemindingId] = useState<string | null>(null);

  const [search, setSearch] = useState("");
  const debouncedSearch = useDebouncedValue(search, 300);
  const [paymentStatus, setPaymentStatus] = useState<PaymentStatusFilter>("all");
  const [dateRange, setDateRange] = useState<DateRangePreset>("all");
  const [dueFilter, setDueFilter] = useState<DueFilter>("all");
  const [minTotal, setMinTotal] = useState("");
  const [maxTotal, setMaxTotal] = useState("");
  const [sortBy, setSortBy] = useState<InvoiceSortBy>("created_at");
  const [sortDir, setSortDir] = useState<SortDirection>("desc");

  const sortFields: { value: InvoiceSortBy; label: string }[] = [
    { value: "created_at", label: t("invoices.sortCreatedDate") },
    { value: "invoice_number", label: t("invoices.sortInvoiceNumber") },
    { value: "total", label: t("invoices.sortTotalAmount") },
    { value: "customer_name", label: t("invoices.sortCustomerName") },
  ];

  const hasActiveFilters =
    debouncedSearch.trim() !== "" ||
    paymentStatus !== "all" ||
    dateRange !== "all" ||
    dueFilter !== "all" ||
    minTotal.trim() !== "" ||
    maxTotal.trim() !== "";
  const isDefaultState =
    !hasActiveFilters && sortBy === "created_at" && sortDir === "desc";

  const dateRangeLabels: Record<DateRangePreset, string> = {
    all: t("invoices.dateAll"),
    today: t("invoices.dateToday"),
    week: t("invoices.dateWeek"),
    month: t("invoices.dateMonth"),
    year: t("invoices.dateYear"),
  };
  const dueFilterLabels: Record<DueFilter, string> = {
    all: t("invoices.dueFilterAll"),
    overdue: t("invoices.dueFilterOverdue"),
    due_soon: t("invoices.dueFilterDueSoon"),
    no_due_date: t("invoices.dueFilterNoDueDate"),
  };

  const filterChips: ActiveFilterChip[] = [];
  if (paymentStatus !== "all") {
    const label = `${t("invoices.filterChipStatus")}: ${getPaymentStatusLabel(t, paymentStatus)}`;
    filterChips.push({
      key: "status",
      label,
      removeLabel: t("common.removeFilter", { label }),
      onRemove: () => resetToFirstPage(setPaymentStatus)("all"),
    });
  }
  if (dateRange !== "all") {
    const label = `${t("invoices.filterChipDate")}: ${dateRangeLabels[dateRange]}`;
    filterChips.push({
      key: "date",
      label,
      removeLabel: t("common.removeFilter", { label }),
      onRemove: () => resetToFirstPage(setDateRange)("all"),
    });
  }
  if (dueFilter !== "all") {
    const label = `${t("invoices.filterChipDue")}: ${dueFilterLabels[dueFilter]}`;
    filterChips.push({
      key: "due",
      label,
      removeLabel: t("common.removeFilter", { label }),
      onRemove: () => resetToFirstPage(setDueFilter)("all"),
    });
  }
  if (minTotal.trim() !== "") {
    const label = `${t("invoices.filterChipMin")}: ${minTotal.trim()}`;
    filterChips.push({
      key: "min",
      label,
      removeLabel: t("common.removeFilter", { label }),
      onRemove: () => resetToFirstPage(setMinTotal)(""),
    });
  }
  if (maxTotal.trim() !== "") {
    const label = `${t("invoices.filterChipMax")}: ${maxTotal.trim()}`;
    filterChips.push({
      key: "max",
      label,
      removeLabel: t("common.removeFilter", { label }),
      onRemove: () => resetToFirstPage(setMaxTotal)(""),
    });
  }

  function resetToFirstPage<T>(setter: (v: T) => void) {
    return (value: T) => {
      setter(value);
      setOffset(0);
    };
  }

  // Aborts any still-in-flight previous load() (e.g. a fast-typing
  // debounced search superseding an earlier request) so a slow stale
  // response can never overwrite a newer one, and so navigating away
  // mid-request actually cancels it instead of abandoning it.
  const abortRef = useRef<AbortController | null>(null);

  const load = useCallback(async () => {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setLoading(true);
    setError(null);
    try {
      const q = new URLSearchParams({
        limit: String(pageSize),
        offset: String(offset),
        sort_by: sortBy,
        sort_dir: sortDir,
      });
      if (debouncedSearch.trim()) q.set("search", debouncedSearch.trim());
      if (paymentStatus !== "all") q.set("payment_status", paymentStatus);
      const createdAfter = computeCreatedAfter(dateRange);
      if (createdAfter) q.set("created_after", createdAfter);
      if (dueFilter !== "all") q.set("due_filter", dueFilter);
      if (minTotal.trim()) q.set("min_total", minTotal.trim());
      if (maxTotal.trim()) q.set("max_total", maxTotal.trim());

      const json = await apiFetch<PaginatedInvoices>(
        `${orgPath("invoices")}?${q.toString()}`,
        { signal: controller.signal }
      );
      setData(json);
    } catch (e) {
      if (e instanceof DOMException && e.name === "AbortError") return;
      setData(null);
      setError(e instanceof ApiError ? e.message : GENERIC_LOAD_ERROR);
    } finally {
      // Only the still-current (non-superseded) call may clear the
      // loading flag -- otherwise an aborted call's finally could turn
      // off the spinner for a newer request that's still in flight.
      if (abortRef.current === controller) setLoading(false);
    }
  }, [
    offset,
    debouncedSearch,
    paymentStatus,
    dateRange,
    dueFilter,
    minTotal,
    maxTotal,
    sortBy,
    sortDir,
  ]);

  useEffect(() => {
    void load();
    return () => abortRef.current?.abort();
  }, [load]);

  // A dashboard insight's "View overdue invoices" / "Review pending
  // invoices" CTA links here with ?status=overdue|pending or
  // ?due_filter=due_soon prefilled -- read it once on mount, then strip it
  // from the URL so a later manual refresh of this page doesn't keep
  // re-applying it over a filter the user has since changed.
  useEffect(() => {
    const status = searchParams.get("status");
    const due = searchParams.get("due_filter");
    let shouldReplace = false;
    if (status && isPaymentStatus(status)) {
      resetToFirstPage(setPaymentStatus)(status);
      shouldReplace = true;
    }
    if (due && ["overdue", "due_soon", "no_due_date"].includes(due)) {
      resetToFirstPage(setDueFilter)(due as DueFilter);
      shouldReplace = true;
    }
    if (shouldReplace) {
      router.replace("/invoices");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function resetFilters() {
    setSearch("");
    setPaymentStatus("all");
    setDateRange("all");
    setDueFilter("all");
    setMinTotal("");
    setMaxTotal("");
    setSortBy("created_at");
    setSortDir("desc");
    setOffset(0);
  }

  async function downloadInvoicePdf(invoiceId: string, invoiceNumber: string) {
    if (downloadingId) return;
    setDownloadingId(invoiceId);
    const loadingId = toast.loading(t("invoices.toastPreparingPdf"));
    try {
      const blob = await apiFetchBlob(orgPath(`invoices/${invoiceId}/pdf`));
      downloadBlob(blob, `${invoiceNumber}.pdf`);
      toast.dismiss(loadingId);
      toast.success(t("invoices.toastPdfDownloaded"));
    } catch (err) {
      toast.dismiss(loadingId);
      toast.error(formatApiError(err, t("invoices.toastPdfError")));
    } finally {
      setDownloadingId(null);
    }
  }

  async function sendInvoiceEmail(invoiceId: string, invoiceNumber: string) {
    if (sendingId) return;
    setSendingId(invoiceId);
    const loadingId = toast.loading(t("invoices.toastSendingEmail"));
    try {
      const result = await apiFetch<SendInvoiceEmailResponse>(
        orgPath(`invoices/${invoiceId}/send-email`),
        { method: "POST" }
      );
      toast.dismiss(loadingId);
      toast.success(
        t("invoices.toastEmailSent", { number: invoiceNumber, email: result.sent_to })
      );
    } catch (err) {
      toast.dismiss(loadingId);
      toast.error(
        isEmailNotVerifiedError(err)
          ? t("errors.emailNotVerified")
          : isRateLimitedError(err)
            ? t("errors.rateLimitedInvoiceEmail")
            : formatApiError(err, t("invoices.toastEmailError"))
      );
    } finally {
      setSendingId(null);
    }
  }

  // Opens the user's own WhatsApp (Web or app) with a prefilled message --
  // never sends anything itself. No loading/error state: this is a
  // synchronous local redirect, not a network call.
  function openInvoiceWhatsapp(row: InvoiceListItem) {
    const normalizedPhone = normalizePhoneForWhatsapp(row.customer_phone);
    if (!normalizedPhone) return;
    const message = buildInvoiceWhatsappMessage({
      t,
      customerName: row.customer_name ?? t("invoiceForm.noCustomerOption"),
      invoiceNumber: row.invoice_number,
      total: row.total,
      currencyCode: row.currency_code,
    });
    window.open(buildWhatsappUrl(normalizedPhone, message), "_blank", "noopener,noreferrer");
  }

  async function sendReminder(row: InvoiceListItem) {
    if (remindingId) return;
    const customer = row.customer_name ?? t("invoiceForm.noCustomerOption");
    const confirmed = window.confirm(
      t("invoices.sendReminderConfirmBody", { customer, invoice: row.invoice_number })
    );
    if (!confirmed) return;

    setRemindingId(row.id);
    const loadingId = toast.loading(t("invoices.toastSendingReminder"));
    try {
      const result = await apiFetch<SendInvoiceReminderResponse>(
        orgPath(`invoices/${row.id}/send-reminder`),
        { method: "POST" }
      );
      toast.dismiss(loadingId);
      toast.success(t("invoices.toastReminderSent", { email: result.sent_to }));
    } catch (err) {
      toast.dismiss(loadingId);
      const code = getApiErrorCode(err);
      const key = code ? REMINDER_ERROR_KEYS[code] : undefined;
      toast.error(key ? t(key) : formatApiError(err, t("invoices.toastReminderError")));
    } finally {
      setRemindingId(null);
    }
  }

  const totalPages = data ? Math.max(1, Math.ceil(data.total / pageSize)) : 1;
  const currentPage = Math.floor(offset / pageSize) + 1;
  const showEmpty = !loading && data !== null && data.items.length === 0;

  return (
    <PageContainer>
      <PageHeader
        title={t("invoices.title")}
        subtitle={t("invoices.subtitle")}
        icon={
          <svg
            xmlns="http://www.w3.org/2000/svg"
            width="18"
            height="18"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden
          >
            <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z" />
            <path d="M14 2v6h6" />
            <path d="M9 13h6" />
            <path d="M9 17h6" />
          </svg>
        }
        actions={
          <ButtonLink href="/invoices/new" className="shrink-0">
            {t("invoices.newInvoice")}
          </ButtonLink>
        }
      />

      <FilterToolbar
        searchValue={search}
        onSearchChange={resetToFirstPage(setSearch)}
        searchPlaceholder={t("invoices.searchPlaceholder")}
        searchAriaLabel={t("invoices.searchAriaLabel")}
        onReset={resetFilters}
        resetLabel={t("invoices.resetFilters")}
        isDefaultState={isDefaultState}
        filtersLabel={t("common.filters")}
        chips={filterChips}
      >
        <Select
          value={paymentStatus}
          onChange={(e) =>
            resetToFirstPage(setPaymentStatus)(e.target.value as PaymentStatusFilter)
          }
          fullWidth={false}
          aria-label={t("invoices.filterStatusAriaLabel")}
        >
          <option value="all">{t("invoices.allStatuses")}</option>
          {PAYMENT_STATUSES.map((status) => (
            <option key={status} value={status}>
              {getPaymentStatusLabel(t, status)}
            </option>
          ))}
        </Select>

        <Select
          value={dateRange}
          onChange={(e) => resetToFirstPage(setDateRange)(e.target.value as DateRangePreset)}
          fullWidth={false}
          aria-label={t("invoices.filterDateAriaLabel")}
        >
          <option value="all">{t("invoices.dateAll")}</option>
          <option value="today">{t("invoices.dateToday")}</option>
          <option value="week">{t("invoices.dateWeek")}</option>
          <option value="month">{t("invoices.dateMonth")}</option>
          <option value="year">{t("invoices.dateYear")}</option>
        </Select>

        <Select
          value={dueFilter}
          onChange={(e) => resetToFirstPage(setDueFilter)(e.target.value as DueFilter)}
          fullWidth={false}
          aria-label={t("invoices.dueFilterAriaLabel")}
        >
          <option value="all">{t("invoices.dueFilterAll")}</option>
          <option value="overdue">{t("invoices.dueFilterOverdue")}</option>
          <option value="due_soon">{t("invoices.dueFilterDueSoon")}</option>
          <option value="no_due_date">{t("invoices.dueFilterNoDueDate")}</option>
        </Select>

        <Input
          type="number"
          inputMode="decimal"
          min="0"
          step="0.01"
          value={minTotal}
          onChange={(e) => resetToFirstPage(setMinTotal)(e.target.value)}
          placeholder={t("invoices.minTotalPlaceholder")}
          aria-label={t("invoices.minTotalAriaLabel")}
          fullWidth={false} className="w-28"
        />
        <Input
          type="number"
          inputMode="decimal"
          min="0"
          step="0.01"
          value={maxTotal}
          onChange={(e) => resetToFirstPage(setMaxTotal)(e.target.value)}
          placeholder={t("invoices.maxTotalPlaceholder")}
          aria-label={t("invoices.maxTotalAriaLabel")}
          fullWidth={false} className="w-28"
        />

        <SortControl
          fields={sortFields}
          sortBy={sortBy}
          sortDir={sortDir}
          onSortByChange={resetToFirstPage((v: string) => setSortBy(v as InvoiceSortBy))}
          onSortDirChange={resetToFirstPage(setSortDir)}
        />
      </FilterToolbar>

      {error ? (
        <div
          className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800"
          role="alert"
        >
          {error === GENERIC_LOAD_ERROR ? t("invoices.loadError") : error}
        </div>
      ) : null}

      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
            <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wide text-slate-700">
              <tr>
                <th className="px-4 py-2.5 sm:px-6">{t("invoices.colInvoice")}</th>
                <th className="hidden px-4 py-2.5 sm:table-cell sm:px-6">
                  {t("invoices.colCustomer")}
                </th>
                <th className="px-4 py-2.5 sm:px-6">{t("invoices.colStatus")}</th>
                <th className="px-4 py-2.5 sm:px-6">{t("invoices.colSubtotal")}</th>
                <th className="hidden px-4 py-2.5 md:table-cell md:px-6">
                  {t("invoices.colTax")}
                </th>
                <th className="px-4 py-2.5 sm:px-6">{t("invoices.colTotal")}</th>
                <th className="hidden px-4 py-2.5 lg:table-cell lg:px-6">
                  {t("invoices.colCreated")}
                </th>
                <th className="hidden px-4 py-2.5 lg:table-cell lg:px-6">
                  {t("invoices.colDueDate")}
                </th>
                <th className={STICKY_ACTIONS_TH_CLASS}>
                  <span className="sr-only">{t("invoices.colActions")}</span>
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {loading ? (
                <tr>
                  <td
                    colSpan={9}
                    className="px-4 py-8 text-center text-slate-500 sm:px-6"
                  >
                    {t("invoices.loading")}
                  </td>
                </tr>
              ) : showEmpty ? (
                <tr>
                  <td colSpan={9} className="px-4 py-6 sm:px-6">
                    {hasActiveFilters ? (
                      <EmptyState
                        title={t("invoices.emptyFilteredTitle")}
                        description={t("invoices.emptyFilteredDescription")}
                        action={
                          <button
                            type="button"
                            onClick={resetFilters}
                            className="font-medium text-slate-700 underline hover:text-slate-900"
                          >
                            {t("invoices.resetFilters")}
                          </button>
                        }
                      />
                    ) : (
                      <EmptyState
                        icon={
                          <svg
                            xmlns="http://www.w3.org/2000/svg"
                            width="22"
                            height="22"
                            viewBox="0 0 24 24"
                            fill="none"
                            stroke="currentColor"
                            strokeWidth="2"
                            strokeLinecap="round"
                            strokeLinejoin="round"
                            aria-hidden
                          >
                            <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z" />
                            <path d="M14 2v6h6" />
                            <path d="M9 13h6" />
                            <path d="M9 17h6" />
                          </svg>
                        }
                        title={t("invoices.emptyTitle")}
                        description={t("invoices.emptyDescription")}
                        action={
                          <ButtonLink href="/invoices/new" size="sm">
                            {t("invoices.newInvoice")}
                          </ButtonLink>
                        }
                      />
                    )}
                  </td>
                </tr>
              ) : (
                data?.items.map((row) => {
                  const status = isPaymentStatus(row.payment_status)
                    ? row.payment_status
                    : "pending";
                  const effectiveStatus = isPaymentStatus(row.effective_payment_status)
                    ? row.effective_payment_status
                    : status;
                  const canRemind =
                    effectiveStatus !== "paid" && row.due_date !== null && row.customer_id !== null;

                  return (
                    <tr key={row.id} className="group transition-colors hover:bg-slate-50/80">
                      <td className="px-4 py-2.5 font-mono text-xs text-slate-900 sm:px-6">
                        <Link
                          href={`/invoices/${row.id}`}
                          className="underline-offset-2 hover:underline focus-visible:underline"
                        >
                          {row.invoice_number}
                        </Link>
                      </td>
                      <td
                        className="hidden max-w-[180px] truncate px-4 py-2.5 text-slate-600 sm:table-cell sm:px-6"
                        title={row.customer_name ?? undefined}
                      >
                        {row.customer_name ?? (
                          <span className="text-slate-400">—</span>
                        )}
                      </td>
                      <td className="px-4 py-2.5 sm:px-6">
                        <PaymentStateBadge
                          effectivePaymentStatus={effectiveStatus}
                          amountPaid={row.amount_paid}
                          balanceDue={row.balance_due}
                        />
                      </td>
                      <td className="px-4 py-2.5 text-slate-800 sm:px-6">
                        {formatCurrency(row.subtotal, row.currency_code)}
                      </td>
                      <td className="hidden px-4 py-2.5 text-slate-800 md:table-cell md:px-6">
                        {formatCurrency(row.tax_amount, row.currency_code)}
                      </td>
                      <td className="px-4 py-2.5 font-medium text-slate-900 sm:px-6">
                        {formatCurrency(row.total, row.currency_code)}
                        <AmountDueLine
                          total={row.total}
                          adjustedTotal={row.adjusted_total}
                          amountPaid={row.amount_paid}
                          balanceDue={row.balance_due}
                          currencyCode={row.currency_code}
                        />
                      </td>
                      <td className="hidden px-4 py-2.5 text-slate-600 lg:table-cell lg:px-6">
                        {new Date(row.created_at).toLocaleString()}
                      </td>
                      <td className="hidden px-4 py-2.5 text-slate-600 lg:table-cell lg:px-6">
                        {formatDueDateRelative(row.due_date, effectiveStatus, t)}
                      </td>
                      <td className={STICKY_ACTIONS_TD_CLASS}>
                        <RowActionsMenu label={t("common.moreActions")}>
                          <RowActionsMenu.Item onSelect={() => router.push(`/invoices/${row.id}`)}>
                            {t("payments.list.viewInvoice")}
                          </RowActionsMenu.Item>
                          {canRecordPayments && toCents(row.balance_due) > 0 ? (
                            <RowActionsMenu.Item onSelect={() => setRecordTarget(row)}>
                              {t("payments.list.recordPayment")}
                            </RowActionsMenu.Item>
                          ) : null}
                          <RowActionsMenu.Item
                            onSelect={() => void downloadInvoicePdf(row.id, row.invoice_number)}
                            disabled={downloadingId === row.id || sendingId === row.id}
                          >
                            {t("invoices.downloadPdf")}
                          </RowActionsMenu.Item>
                          <RowActionsMenu.Item
                            onSelect={() => void sendInvoiceEmail(row.id, row.invoice_number)}
                            disabled={sendingId === row.id || downloadingId === row.id}
                          >
                            {t("invoices.sendEmail")}
                          </RowActionsMenu.Item>
                          <RowActionsMenu.Item
                            onSelect={() => openInvoiceWhatsapp(row)}
                            disabled={!normalizePhoneForWhatsapp(row.customer_phone) || !canWhatsapp}
                            title={
                              !normalizePhoneForWhatsapp(row.customer_phone)
                                ? t("common.whatsappMissingPhone")
                                : !canWhatsapp
                                  ? t("invoices.whatsappNoPermission")
                                  : undefined
                            }
                          >
                            {t("common.openInWhatsapp")}
                          </RowActionsMenu.Item>
                          {canRemind ? (
                            <RowActionsMenu.Item
                              onSelect={() => void sendReminder(row)}
                              disabled={remindingId === row.id}
                            >
                              {t("invoices.sendReminder")}
                            </RowActionsMenu.Item>
                          ) : null}
                        </RowActionsMenu>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
        {data && data.total > pageSize ? (
          <div className="flex flex-col gap-3 border-t border-slate-100 px-4 py-3 text-sm text-slate-600 sm:flex-row sm:items-center sm:justify-between sm:px-6">
            <span>
              {t("invoices.pagination", {
                page: currentPage,
                totalPages,
                total: data.total,
              })}
            </span>
            <div className="flex gap-2">
              <button
                type="button"
                disabled={offset === 0 || loading}
                onClick={() => setOffset((o) => Math.max(0, o - pageSize))}
                className="rounded-lg border border-slate-200 px-3 py-1.5 font-medium hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {t("invoices.previous")}
              </button>
              <button
                type="button"
                disabled={offset + pageSize >= data.total || loading}
                onClick={() => setOffset((o) => o + pageSize)}
                className="rounded-lg border border-slate-200 px-3 py-1.5 font-medium hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {t("invoices.next")}
              </button>
            </div>
          </div>
        ) : null}
      </div>

      {recordTarget ? (
        <RecordPaymentDialog
          invoiceId={recordTarget.id}
          invoiceNumber={recordTarget.invoice_number}
          currencyCode={recordTarget.currency_code}
          balanceDue={recordTarget.balance_due}
          onClose={() => setRecordTarget(null)}
          onStale={() => void load()}
          onRecorded={() => {
            setRecordTarget(null);
            void load();
          }}
        />
      ) : null}
    </PageContainer>
  );
}

export default function InvoicesPage() {
  return (
    <Suspense fallback={null}>
      <InvoicesContent />
    </Suspense>
  );
}
