"use client";

import Link from "next/link";

import { useTranslation } from "@/lib/i18n/useTranslation";
import { formatMoney } from "@/lib/money";
import { toCents } from "@/lib/payment-state";
import type { Statement, StatementLine } from "@/lib/types";

const NUM = "whitespace-nowrap px-3 py-2.5 text-right tabular-nums";

function money(value: string): string {
  return formatMoney(Number.parseFloat(value));
}

/** Where a statement line leads: an invoice and its notes have their own
 * pages; a payment belongs to an invoice. */
function lineHref(line: StatementLine): string | null {
  if (line.kind === "invoice") return `/invoices/${line.source_id}`;
  if (line.kind === "credit_note" || line.kind === "debit_note") return `/notes/${line.source_id}`;
  return line.related_invoice_id ? `/invoices/${line.related_invoice_id}` : null;
}

/** The statement's lines with a running balance, an opening row and a closing
 * row. Every number is the backend's. It scrolls inside its own wrapper. */
export function StatementTable({ statement }: { statement: Statement }) {
  const { t } = useTranslation();

  function detail(line: StatementLine): string {
    const parts: string[] = [];
    if (line.kind === "payment") {
      parts.push(t(`payments.method.${line.detail}`));
      if (line.reference) parts.push(line.reference);
    } else if (line.detail) {
      parts.push(line.detail);
    }
    if (line.related_invoice) parts.push(t("statement.relatedInvoice", { invoice: line.related_invoice }));
    return parts.join(" · ");
  }

  return (
    <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
      <div className="overflow-x-auto">
        <table className="min-w-full divide-y divide-slate-200 text-sm" aria-label={t("statement.title")}>
          <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wide text-slate-700">
            <tr>
              <th scope="col" className="whitespace-nowrap px-3 py-2 text-left">{t("statement.col.date")}</th>
              <th scope="col" className="px-3 py-2 text-left">{t("statement.col.document")}</th>
              <th scope="col" className="px-3 py-2 text-left">{t("statement.col.detail")}</th>
              <th scope="col" className="whitespace-nowrap px-3 py-2 text-right">{t("statement.col.charges")}</th>
              <th scope="col" className="whitespace-nowrap px-3 py-2 text-right">{t("statement.col.credits")}</th>
              <th scope="col" className="whitespace-nowrap px-3 py-2 text-right">{t("statement.col.balance")}</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            <tr className="bg-slate-50/60" data-row="opening">
              <td className="px-3 py-2.5" />
              <th scope="row" colSpan={4} className="px-3 py-2.5 text-left font-semibold text-slate-800">
                {t("statement.opening")}
              </th>
              <td className={`${NUM} font-semibold text-slate-900`} data-column="balance">{money(statement.opening_balance)}</td>
            </tr>
            {statement.lines.map((line) => {
              const href = lineHref(line);
              const amount = toCents(line.amount);
              const label = `${t(`statement.kind.${line.kind}`)} ${line.kind === "payment" ? "" : line.reference}`.trim();
              return (
                <tr key={`${line.kind}-${line.source_id}`} data-kind={line.kind} className="transition-colors hover:bg-slate-50/80">
                  <td className="whitespace-nowrap px-3 py-2.5 tabular-nums text-slate-700">{line.date}</td>
                  <td className="whitespace-nowrap px-3 py-2.5 font-medium text-slate-900">
                    {href ? (
                      <Link href={href} className="underline-offset-2 hover:underline focus-visible:underline">
                        {label}
                      </Link>
                    ) : (
                      label
                    )}
                  </td>
                  <td className="min-w-[10rem] px-3 py-2.5 text-slate-600 [overflow-wrap:anywhere]">{detail(line)}</td>
                  <td className={NUM} data-column="charges">{amount > 0 ? money(line.amount) : ""}</td>
                  <td className={`${NUM} text-emerald-700`} data-column="credits">
                    {amount < 0 ? money(String(-Number.parseFloat(line.amount))) : ""}
                  </td>
                  <td className={`${NUM} font-medium text-slate-900`} data-column="balance">{money(line.balance)}</td>
                </tr>
              );
            })}
            {statement.lines.length === 0 ? (
              <tr>
                <td colSpan={6} className="px-3 py-6 text-center text-sm text-slate-500">
                  {t("statement.noActivity")}
                </td>
              </tr>
            ) : null}
          </tbody>
          <tfoot className="border-t-2 border-slate-200 bg-slate-50">
            <tr data-row="closing">
              <td className="px-3 py-2.5" />
              <th scope="row" colSpan={4} className="px-3 py-2.5 text-left font-semibold text-slate-900">
                {t("statement.closing")}
              </th>
              <td className={`${NUM} text-base font-semibold text-slate-900`} data-column="balance">
                {money(statement.closing_balance)}
              </td>
            </tr>
          </tfoot>
        </table>
      </div>
    </div>
  );
}
