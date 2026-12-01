"use client";

import Link from "next/link";

import { useTranslation } from "@/lib/i18n/useTranslation";
import { formatMoney } from "@/lib/money";
import { toCents } from "@/lib/payment-state";
import type { AgingBucketName, AgingRow, CurrencyAging } from "@/lib/types";

const BUCKET_COLUMN_KEY: Record<AgingBucketName, string> = {
  not_yet_due: "receivables.col.notYetDue",
  overdue_1_30: "receivables.col.d1_30",
  overdue_31_60: "receivables.col.d31_60",
  overdue_61_90: "receivables.col.d61_90",
  overdue_90_plus: "receivables.col.d90_plus",
};

// The further past due, the stronger the colour; a bucket with nothing in it
// stays quiet. Colour is reinforcement only: every figure is also text.
const BUCKET_TEXT_CLASS: Record<AgingBucketName, string> = {
  not_yet_due: "text-slate-800",
  overdue_1_30: "text-amber-700",
  overdue_31_60: "text-orange-700",
  overdue_61_90: "text-red-600",
  overdue_90_plus: "font-semibold text-red-800",
};

const NUM = "whitespace-nowrap px-3 py-2.5 text-right tabular-nums";
const HEAD = "whitespace-nowrap px-3 py-2 text-right";

function Amount({ value, className = "" }: { value: string; className?: string }) {
  if (toCents(value) === 0) return <span className="text-slate-300">–</span>;
  return <span className={className}>{formatMoney(Number.parseFloat(value))}</span>;
}

function bucketOf(row: AgingRow, bucket: AgingBucketName) {
  return row.buckets.find((b) => b.bucket === bucket) ?? { bucket, amount: "0.00", invoice_count: 0 };
}

/** The aging report for ONE currency: a row per customer, a total row, and the
 * five aging buckets plus "no due date" and "credits / overpaid" as their own
 * columns. It scrolls inside its own wrapper, never the page. */
export function AgingTable({ aging }: { aging: CurrencyAging }) {
  const { t } = useTranslation();
  const code = aging.currency_code;

  function countLabel(count: number): string {
    return count === 1 ? t("receivables.invoiceCountOne") : t("receivables.invoiceCountMany", { count });
  }

  function cells(row: AgingRow) {
    return (
      <>
        {(Object.keys(BUCKET_COLUMN_KEY) as AgingBucketName[]).map((b) => (
          <td key={b} className={NUM} data-bucket={b}>
            <Amount value={bucketOf(row, b).amount} className={BUCKET_TEXT_CLASS[b]} />
          </td>
        ))}
        <td className={NUM} data-column="no-due-date">
          <Amount value={row.no_due_date_amount} className="text-slate-600" />
        </td>
        <td className={`${NUM} font-semibold text-slate-900`} data-column="total">
          <Amount value={row.outstanding_total} />
          {row.invoice_count > 0 ? (
            <span className="block text-xs font-normal text-slate-500">{countLabel(row.invoice_count)}</span>
          ) : null}
        </td>
        <td className={NUM} data-column="credits">
          <Amount value={row.credits_total} className="text-sky-700" />
        </td>
      </>
    );
  }

  return (
    <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
      <div className="overflow-x-auto">
        <table className="min-w-full divide-y divide-slate-200 text-sm" aria-label={t("receivables.title")}>
          <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wide text-slate-700">
            <tr>
              <th rowSpan={2} scope="col" className="sticky left-0 z-10 whitespace-nowrap bg-slate-50 px-3 py-2 text-left">
                {t("receivables.col.customer")}
              </th>
              <th rowSpan={2} scope="col" className={HEAD}>
                {t("receivables.col.notYetDue")}
              </th>
              <th colSpan={4} scope="colgroup" className="border-b border-slate-200 px-3 py-2 text-center">
                {t("receivables.col.pastDue")}
              </th>
              <th rowSpan={2} scope="col" className={HEAD}>
                {t("receivables.col.noDueDate")}
              </th>
              <th rowSpan={2} scope="col" className={HEAD}>
                {t("receivables.col.total")}
              </th>
              <th rowSpan={2} scope="col" className={HEAD}>
                {t("receivables.col.credits")}
              </th>
            </tr>
            <tr>
              <th scope="col" className={HEAD}>{t("receivables.col.d1_30")}</th>
              <th scope="col" className={HEAD}>{t("receivables.col.d31_60")}</th>
              <th scope="col" className={HEAD}>{t("receivables.col.d61_90")}</th>
              <th scope="col" className={HEAD}>{t("receivables.col.d90_plus")}</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {aging.customers.map((row) => (
              <tr key={row.customer_id ?? "none"} className="group transition-colors hover:bg-slate-50/80">
                <th
                  scope="row"
                  className="sticky left-0 z-10 max-w-[14rem] bg-white px-3 py-2.5 text-left font-medium text-slate-900 group-hover:bg-slate-50"
                >
                  {row.customer_id ? (
                    <Link
                      href={`/customers/${row.customer_id}/statement?currency=${code}`}
                      className="block truncate underline-offset-2 hover:underline focus-visible:underline"
                      title={`${row.customer_name ?? ""} — ${t("receivables.viewStatement")}`}
                    >
                      {row.customer_name}
                    </Link>
                  ) : (
                    <span className="block truncate text-slate-500">{t("receivables.noCustomer")}</span>
                  )}
                </th>
                {cells(row)}
              </tr>
            ))}
          </tbody>
          <tfoot className="border-t-2 border-slate-200 bg-slate-50 font-semibold">
            <tr>
              <th scope="row" className="sticky left-0 z-10 bg-slate-50 px-3 py-2.5 text-left text-slate-900">
                {t("receivables.totalRow")} · {code}
              </th>
              {cells(aging.totals)}
            </tr>
          </tfoot>
        </table>
      </div>
    </div>
  );
}
