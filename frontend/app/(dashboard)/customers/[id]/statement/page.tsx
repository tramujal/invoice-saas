"use client";

import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";

import { StatementTable } from "@/components/receivables/StatementTable";
import { Button } from "@/components/ui/Button";
import { EmptyState } from "@/components/ui/EmptyState";
import { Input, Select } from "@/components/ui/Input";
import { PageContainer } from "@/components/ui/PageContainer";
import { PageHeader } from "@/components/ui/PageHeader";
import { Skeleton } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/toast";
import { ApiError, apiFetch, apiFetchBlob, orgPath } from "@/lib/api";
import { getOrganizationCurrency } from "@/lib/auth-storage";
import { downloadFile } from "@/lib/download-file";
import { useTranslation } from "@/lib/i18n/useTranslation";
import { formatCurrency } from "@/lib/money";
import { CURRENCY_CODES } from "@/lib/organization-settings";
import { toCents } from "@/lib/payment-state";
import { type StatementPreset, isValidPeriod, presetRange } from "@/lib/statement-period";
import type { AgingBucketName, Statement } from "@/lib/types";
import { useOrganizationToday } from "@/lib/use-organization-today";

type Failure = "generic" | "forbidden" | "not_found" | "period";

const BUCKET_LABEL: Record<AgingBucketName, string> = {
  not_yet_due: "receivables.col.notYetDue",
  overdue_1_30: "receivables.col.d1_30",
  overdue_31_60: "receivables.col.d31_60",
  overdue_61_90: "receivables.col.d61_90",
  overdue_90_plus: "receivables.col.d90_plus",
};

/** A customer's statement of account (Phase 35): invoices, issued notes and
 * recorded payments in one currency, with a running balance, over a period.
 * A management document, not a tax document. Every figure is the backend's;
 * the closing balance reconciles with the customer's invoices' balances due. */
function StatementContent() {
  const { t, language } = useTranslation();
  const toast = useToast();
  const params = useParams<{ id: string }>();
  const customerId = params?.id ?? "";
  const searchParams = useSearchParams();
  const today = useOrganizationToday();

  const requested = searchParams.get("currency");
  const [currency, setCurrency] = useState<string>(
    requested && (CURRENCY_CODES as readonly string[]).includes(requested)
      ? requested
      : (getOrganizationCurrency() ?? "UYU")
  );
  const [from, setFrom] = useState(""); // "" = the backend's default period
  const [to, setTo] = useState("");
  // null = follow the interface language. (useTranslation reports "en" on the very
  // first render and the real language one effect later, so the default must be
  // derived at render time rather than captured once.)
  const [pdfLanguageChoice, setPdfLanguageChoice] = useState<string | null>(null);
  const pdfLanguage = pdfLanguageChoice ?? (language === "es" ? "es" : "en");
  const [statement, setStatement] = useState<Statement | null>(null);
  const [loading, setLoading] = useState(true);
  const [failure, setFailure] = useState<Failure | null>(null);
  const [downloading, setDownloading] = useState(false);

  const shownFrom = from || statement?.date_from || "";
  const shownTo = to || statement?.date_to || today;
  const customPeriod = from !== "" || to !== "";
  const periodInvalid = customPeriod && !isValidPeriod(shownFrom, shownTo, today);

  function periodQuery(): URLSearchParams {
    const q = new URLSearchParams({ currency });
    if (from) q.set("date_from", from);
    if (to) q.set("date_to", to);
    return q;
  }

  const load = useCallback(async () => {
    if (!customerId || periodInvalid) return;
    setLoading(true);
    setFailure(null);
    try {
      setStatement(
        await apiFetch<Statement>(orgPath(`reports/receivables/customers/${customerId}/statement?${periodQuery().toString()}`))
      );
    } catch (err) {
      setStatement(null);
      if (err instanceof ApiError && err.status === 404) setFailure("not_found");
      else if (err instanceof ApiError && err.status === 403) setFailure("forbidden");
      else if (err instanceof ApiError && err.status === 422) setFailure("period");
      else setFailure("generic");
    } finally {
      setLoading(false);
    }
  }, [customerId, currency, from, to, periodInvalid]); // eslint-disable-line react-hooks/exhaustive-deps -- periodQuery reads these

  useEffect(() => {
    void load();
  }, [load]);

  function applyPreset(preset: StatementPreset) {
    const range = presetRange(preset, today);
    setFrom(range.from);
    setTo(range.to);
  }

  async function downloadPdf() {
    if (!statement || downloading) return;
    setDownloading(true);
    try {
      const q = periodQuery();
      q.set("language", pdfLanguage);
      const blob = await apiFetchBlob(
        orgPath(`reports/receivables/customers/${customerId}/statement.pdf?${q.toString()}`)
      );
      const slug = statement.customer_name.replace(/[^A-Za-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 40) || "customer";
      downloadFile(blob, `statement-${slug}-${statement.currency_code}-${statement.date_to}.pdf`);
      toast.success(t("statement.pdfDownloaded"));
    } catch {
      toast.error(t("statement.pdfError"));
    } finally {
      setDownloading(false);
    }
  }

  const back = (
    <Link href="/analytics/receivables" className="text-sm font-medium text-slate-600 hover:text-slate-900">
      {t("statement.back")}
    </Link>
  );

  if (failure === "not_found") {
    return (
      <PageContainer width="form" spacing="8">
        <EmptyState title={t("statement.notFoundTitle")} description={t("statement.loadError")} />
        {back}
      </PageContainer>
    );
  }

  const aging = statement?.aging ?? null;

  return (
    <PageContainer width="wide" spacing="6" className="pb-12">
      <div>
        {back}
        <PageHeader
          title={statement?.customer_name ?? t("statement.title")}
          subtitle={
            statement
              ? t("statement.subtitle", { currency: statement.currency_code, from: statement.date_from, to: statement.date_to })
              : t("statement.title")
          }
          actions={
            <>
              <div className="flex items-center gap-2">
                <label htmlFor="pdf-language" className="sr-only">
                  {t("statement.pdfLanguage")}
                </label>
                <Select
                  id="pdf-language"
                  fullWidth={false}
                  value={pdfLanguage}
                  onChange={(e) => setPdfLanguageChoice(e.target.value)}
                  aria-label={t("statement.pdfLanguage")}
                  className="!py-1.5"
                >
                  <option value="en">{t("statement.langEn")}</option>
                  <option value="es">{t("statement.langEs")}</option>
                </Select>
                <Button variant="secondary" onClick={() => void downloadPdf()} disabled={!statement || downloading} loading={downloading}>
                  {t("statement.downloadPdf")}
                </Button>
              </div>
            </>
          }
        />
      </div>

      <div className="flex flex-wrap items-end gap-x-4 gap-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
        <div>
          <label htmlFor="stmt-currency" className="block text-xs font-medium uppercase tracking-wide text-slate-500">
            {t("common.currencyLabel")}
          </label>
          <Select id="stmt-currency" fullWidth={false} value={currency} onChange={(e) => setCurrency(e.target.value)} className="mt-1">
            {CURRENCY_CODES.map((code) => (
              <option key={code} value={code}>
                {code}
              </option>
            ))}
          </Select>
        </div>
        <div>
          <label htmlFor="stmt-from" className="block text-xs font-medium uppercase tracking-wide text-slate-500">
            {t("statement.from")}
          </label>
          <Input id="stmt-from" type="date" fullWidth={false} value={shownFrom} max={shownTo || today} onChange={(e) => setFrom(e.target.value)} className="mt-1" />
        </div>
        <div>
          <label htmlFor="stmt-to" className="block text-xs font-medium uppercase tracking-wide text-slate-500">
            {t("statement.to")}
          </label>
          <Input id="stmt-to" type="date" fullWidth={false} value={shownTo} max={today} onChange={(e) => setTo(e.target.value)} className="mt-1" />
        </div>
        <div className="flex flex-wrap gap-2">
          {(["last30", "last90", "thisYear"] as StatementPreset[]).map((preset) => (
            <Button key={preset} variant="secondary" size="sm" onClick={() => applyPreset(preset)}>
              {t(`statement.${preset}`)}
            </Button>
          ))}
        </div>
      </div>
      {periodInvalid || failure === "period" ? (
        <p role="alert" className="text-sm font-medium text-red-700">
          {t("statement.invalidPeriod")}
        </p>
      ) : null}

      {failure === "forbidden" ? (
        <div role="alert" className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
          {t("receivables.forbidden")}
        </div>
      ) : failure === "generic" ? (
        <div role="alert" className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
          <p>{t("statement.loadError")}</p>
          <Button variant="secondary" size="sm" className="mt-3" onClick={() => void load()}>
            {t("receivables.retry")}
          </Button>
        </div>
      ) : loading && !statement ? (
        <div className="space-y-2" role="status" aria-label={t("statement.title")}>
          <Skeleton className="h-20 w-full" />
          <Skeleton className="h-10 w-full" />
          <Skeleton className="h-10 w-full" />
        </div>
      ) : statement ? (
        <div className={loading ? "space-y-6 opacity-60 transition-opacity" : "space-y-6 transition-opacity"} aria-busy={loading || undefined}>
          <dl className="grid grid-cols-2 gap-3 lg:grid-cols-5">
            {[
              ["opening", t("statement.opening"), statement.opening_balance],
              ["charges", t("statement.totalInvoiced"), statement.total_invoiced],
              ["credited", t("statement.totalCredited"), statement.total_credited],
              ["paid", t("statement.totalPaid"), statement.total_paid],
              ["closing", t("statement.closing"), statement.closing_balance],
            ].map(([key, label, value]) => (
              <div key={key} className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm" data-summary={key}>
                <dt className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</dt>
                <dd className={`mt-1 text-lg font-semibold tabular-nums ${key === "closing" ? "text-slate-900" : "text-slate-800"}`}>
                  {formatCurrency(value, statement.currency_code)}
                </dd>
              </div>
            ))}
          </dl>

          <StatementTable statement={statement} />

          {statement.undated_payment_count > 0 ? (
            <p className="text-xs text-slate-500">
              {t("statement.undated", {
                count: statement.undated_payment_count,
                amount: formatCurrency(statement.undated_payment_total, statement.currency_code),
              })}
            </p>
          ) : null}

          {aging ? (
            <section aria-label={t("statement.agingTitle")} className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">{t("statement.agingTitle")}</h2>
              <p className="text-xs text-slate-500">{t("statement.agingAsOf", { date: statement.date_to })}</p>
              <dl className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-8">
                {aging.buckets.map((b) => (
                  <div key={b.bucket} data-aging={b.bucket}>
                    <dt className="text-xs text-slate-500">{t(BUCKET_LABEL[b.bucket])}</dt>
                    <dd className="font-medium tabular-nums text-slate-900">{formatCurrency(b.amount, statement.currency_code)}</dd>
                  </div>
                ))}
                <div data-aging="no_due_date">
                  <dt className="text-xs text-slate-500">{t("receivables.col.noDueDate")}</dt>
                  <dd className="font-medium tabular-nums text-slate-900">{formatCurrency(aging.no_due_date_amount, statement.currency_code)}</dd>
                </div>
                <div data-aging="total">
                  <dt className="text-xs text-slate-500">{t("receivables.col.total")}</dt>
                  <dd className="font-semibold tabular-nums text-slate-900">{formatCurrency(aging.outstanding_total, statement.currency_code)}</dd>
                </div>
              </dl>
              {toCents(aging.credits_total) > 0 ? (
                <p className="mt-3 text-xs text-slate-500">
                  {t("receivables.col.credits")}: {formatCurrency(aging.credits_total, statement.currency_code)}
                </p>
              ) : null}
            </section>
          ) : null}
        </div>
      ) : null}
    </PageContainer>
  );
}

export default function CustomerStatementPage() {
  return (
    <Suspense fallback={null}>
      <StatementContent />
    </Suspense>
  );
}
