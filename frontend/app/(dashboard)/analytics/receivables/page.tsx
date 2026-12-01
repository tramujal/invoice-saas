"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";

import { CurrencySelector } from "@/components/dashboard/CurrencySelector";
import { AgingTable } from "@/components/receivables/AgingTable";
import { Button } from "@/components/ui/Button";
import { EmptyState } from "@/components/ui/EmptyState";
import { Input } from "@/components/ui/Input";
import { PageContainer } from "@/components/ui/PageContainer";
import { PageHeader } from "@/components/ui/PageHeader";
import { Skeleton } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/toast";
import { ApiError, apiFetch, apiFetchBlob, orgPath } from "@/lib/api";
import { getOrganizationCurrency } from "@/lib/auth-storage";
import { downloadFile } from "@/lib/download-file";
import { getCapabilityDeniedDetail } from "@/lib/format-api-error";
import { useTranslation } from "@/lib/i18n/useTranslation";
import { toCents } from "@/lib/payment-state";
import type { AgingReport, CapabilityDeniedDetail } from "@/lib/types";
import { useOrganizationToday } from "@/lib/use-organization-today";

type LoadFailure = "generic" | "forbidden";

/** Receivables aging (Phase 35): what each customer still owes, by how late it
 * is, as of a date. A deterministic management report; every figure comes from
 * the backend's money view and nothing is computed here. One currency at a
 * time (they are never added together). Credits / overpaid are their own
 * column, never netted. The customer name opens that customer's statement. */
export default function ReceivablesAgingPage() {
  const { t } = useTranslation();
  const toast = useToast();
  const today = useOrganizationToday();

  const [asOf, setAsOf] = useState(""); // "" = the backend's default, today
  const [report, setReport] = useState<AgingReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [failure, setFailure] = useState<LoadFailure | null>(null);
  const [denied, setDenied] = useState<CapabilityDeniedDetail | null>(null);
  const [currency, setCurrency] = useState<string | null>(null);
  const [downloading, setDownloading] = useState(false);

  const dateInFuture = asOf !== "" && asOf > today;

  const load = useCallback(async () => {
    if (dateInFuture) return;
    setLoading(true);
    setFailure(null);
    setDenied(null);
    try {
      const query = asOf ? `?as_of=${encodeURIComponent(asOf)}` : "";
      setReport(await apiFetch<AgingReport>(orgPath(`reports/receivables/aging${query}`)));
    } catch (err) {
      const capability = getCapabilityDeniedDetail(err);
      if (capability) setDenied(capability);
      else setFailure(err instanceof ApiError && err.status === 403 ? "forbidden" : "generic");
      setReport(null);
    } finally {
      setLoading(false);
    }
  }, [asOf, dateInFuture]);

  useEffect(() => {
    void load();
  }, [load]);

  const codes = useMemo(() => (report?.currencies ?? []).map((c) => c.currency_code), [report]);
  // Keep the chosen currency while it still has data; otherwise the
  // organization's own currency if present, else the first.
  const selected = useMemo(() => {
    if (currency && codes.includes(currency)) return currency;
    const own = getOrganizationCurrency();
    if (own && codes.includes(own)) return own;
    return codes[0] ?? null;
  }, [currency, codes]);
  const aging = report?.currencies.find((c) => c.currency_code === selected) ?? null;
  const shownDate = asOf || report?.as_of || today;

  async function downloadCsv() {
    if (!report || !selected || downloading) return;
    setDownloading(true);
    try {
      const params = new URLSearchParams({ currency: selected });
      if (asOf) params.set("as_of", asOf);
      const blob = await apiFetchBlob(orgPath(`reports/receivables/aging.csv?${params.toString()}`));
      downloadFile(blob, `receivables-aging-${selected}-${report.as_of}.csv`);
      toast.success(t("receivables.csvDownloaded"));
    } catch {
      toast.error(t("receivables.csvError"));
    } finally {
      setDownloading(false);
    }
  }

  const header = (
    <PageHeader
      title={t("receivables.title")}
      subtitle={t("receivables.subtitle", { date: shownDate })}
      actions={
        denied || failure === "forbidden" ? undefined : (
          <Button variant="secondary" onClick={() => void downloadCsv()} disabled={!aging || downloading} loading={downloading}>
            {t("receivables.downloadCsv")}
          </Button>
        )
      }
    />
  );

  if (denied) {
    return (
      <PageContainer width="wide" spacing="6">
        {header}
        <EmptyState
          title={t("analytics.planRestrictedTitle")}
          description={t("analytics.planRestrictedDescription", { plan: denied.plan.name })}
        />
      </PageContainer>
    );
  }

  return (
    <PageContainer width="wide" spacing="6" className="pb-12">
      <div>
        <Link href="/analytics" className="text-sm font-medium text-slate-600 hover:text-slate-900">
          {t("nav.analytics")}
        </Link>
        {header}
      </div>

      <div className="flex flex-wrap items-end gap-x-4 gap-y-3">
        <div>
          <label htmlFor="aging-as-of" className="block text-xs font-medium uppercase tracking-wide text-slate-500">
            {t("receivables.asOf")}
          </label>
          <Input
            id="aging-as-of"
            type="date"
            fullWidth={false}
            value={asOf || report?.as_of || today}
            max={today}
            onChange={(e) => setAsOf(e.target.value === today ? "" : e.target.value)}
            aria-invalid={dateInFuture || undefined}
            className="mt-1"
          />
        </div>
        <CurrencySelector currencies={codes} selected={selected ?? ""} onSelect={setCurrency} t={t} />
      </div>
      {dateInFuture ? (
        <p role="alert" className="text-sm font-medium text-red-700">
          {t("receivables.dateFuture")}
        </p>
      ) : null}

      {failure ? (
        <div role="alert" className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
          <p>{failure === "forbidden" ? t("receivables.forbidden") : t("receivables.loadError")}</p>
          {failure === "generic" ? (
            <Button variant="secondary" size="sm" className="mt-3" onClick={() => void load()}>
              {t("receivables.retry")}
            </Button>
          ) : null}
        </div>
      ) : loading && !report ? (
        <div className="space-y-2" role="status" aria-label={t("receivables.title")}>
          <Skeleton className="h-10 w-full" />
          <Skeleton className="h-10 w-full" />
          <Skeleton className="h-10 w-full" />
        </div>
      ) : report && !aging ? (
        <EmptyState
          title={t("receivables.emptyTitle")}
          description={t("receivables.emptyDescription", { date: report.as_of })}
        />
      ) : aging ? (
        <>
          <div className={loading ? "opacity-60 transition-opacity" : "transition-opacity"} aria-busy={loading || undefined}>
            <AgingTable aging={aging} />
          </div>
          <div className="space-y-1 text-xs text-slate-500">
            {toCents(aging.totals.credits_total) > 0 ? <p>{t("receivables.creditsNote")}</p> : null}
            <p>{t("receivables.footnote")}</p>
          </div>
        </>
      ) : null}
    </PageContainer>
  );
}
