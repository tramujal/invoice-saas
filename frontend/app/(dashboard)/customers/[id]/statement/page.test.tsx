import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api";
import { setAuthSession } from "@/lib/auth-storage";
import { addDays } from "@/lib/statement-period";
import type { Statement, StatementLine } from "@/lib/types";
import { resetOrganizationTodayCache, todayInTimezone } from "@/lib/use-organization-today";
import { fireEvent, renderWithProviders, screen, waitFor, within } from "@/tests/test-utils";

import CustomerStatementPage from "./page";

let currencyParam = "UYU";
vi.mock("next/navigation", () => ({
  useParams: () => ({ id: "c-ana" }),
  useSearchParams: () => new URLSearchParams({ currency: currencyParam }),
}));

const apiFetchMock = vi.fn();
const apiFetchBlobMock = vi.fn();
vi.mock("@/lib/api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api")>("@/lib/api");
  return {
    ...actual,
    apiFetch: (...args: unknown[]) => apiFetchMock(...args),
    apiFetchBlob: (...args: unknown[]) => apiFetchBlobMock(...args),
  };
});
const downloadFileMock = vi.fn();
vi.mock("@/lib/download-file", () => ({ downloadFile: (...args: unknown[]) => downloadFileMock(...args) }));

const TODAY = todayInTimezone("UTC");

function line(over: Partial<StatementLine> & Pick<StatementLine, "kind" | "reference" | "amount" | "balance" | "source_id">): StatementLine {
  return { date: "2026-10-01", related_invoice: null, related_invoice_id: null, detail: "", ...over };
}

const STATEMENT: Statement = {
  customer_id: "c-ana",
  customer_name: "Ana Martínez",
  currency_code: "UYU",
  date_from: addDays(TODAY, -89),
  date_to: TODAY,
  opening_balance: "300.00",
  lines: [
    line({ kind: "invoice", reference: "INV-000008", amount: "1000.00", balance: "1300.00", source_id: "inv-8", date: "2026-10-01" }),
    line({ kind: "debit_note", reference: "DN-000001", amount: "100.00", balance: "1400.00", source_id: "dn-1", related_invoice: "INV-000008", related_invoice_id: "inv-8", detail: "Late fee", date: "2026-10-05" }),
    line({ kind: "credit_note", reference: "CN-000001", amount: "-250.00", balance: "1150.00", source_id: "cn-1", related_invoice: "INV-000008", related_invoice_id: "inv-8", detail: "Discount", date: "2026-10-10" }),
    line({ kind: "payment", reference: "TRF-9", amount: "-400.00", balance: "750.00", source_id: "pay-1", related_invoice: "INV-000008", related_invoice_id: "inv-8", detail: "bank_transfer", date: "2026-10-20" }),
  ],
  closing_balance: "750.00",
  total_invoiced: "1100.00",
  total_credited: "250.00",
  total_paid: "400.00",
  undated_payment_count: 0,
  undated_payment_total: "0.00",
  aging: {
    customer_id: "c-ana",
    customer_name: "Ana Martínez",
    buckets: [
      { bucket: "not_yet_due", amount: "0.00", invoice_count: 0 },
      { bucket: "overdue_1_30", amount: "750.00", invoice_count: 1 },
      { bucket: "overdue_31_60", amount: "0.00", invoice_count: 0 },
      { bucket: "overdue_61_90", amount: "0.00", invoice_count: 0 },
      { bucket: "overdue_90_plus", amount: "0.00", invoice_count: 0 },
    ],
    no_due_date_amount: "0.00",
    no_due_date_count: 0,
    outstanding_total: "750.00",
    invoice_count: 1,
    credits_total: "0.00",
    credit_invoice_count: 0,
  },
};

function serve(result: Statement | (() => Promise<Statement>) = STATEMENT) {
  apiFetchMock.mockImplementation((path: string) => {
    const p = String(path);
    if (p.includes("/statement")) return typeof result === "function" ? result() : Promise.resolve(result);
    if (p === "/organizations/org-1") return Promise.resolve({ timezone: "UTC" });
    return Promise.reject(new Error(`unexpected call: ${p}`));
  });
}

function signIn(language = "en", currency = "UYU") {
  setAuthSession({
    token: "t",
    apiBaseUrl: "http://localhost:8000",
    organizationId: "org-1",
    userEmail: "self@example.com",
    organizationLanguage: language,
    organizationCurrency: currency,
    organizationPermissions: ["invoice.read", "customer.read"],
  });
}

const statementCalls = () => apiFetchMock.mock.calls.map(([p]) => String(p)).filter((p) => p.includes("/statement"));

beforeEach(() => {
  apiFetchMock.mockReset();
  apiFetchBlobMock.mockReset();
  downloadFileMock.mockReset();
  resetOrganizationTodayCache();
  currencyParam = "UYU";
  signIn();
});

describe("statement view", () => {
  it("shows the customer, the opening and closing balance and the summary", async () => {
    serve();
    renderWithProviders(<CustomerStatementPage />);
    expect(await screen.findByRole("heading", { name: "Ana Martínez" })).toBeInTheDocument();
    expect(screen.getByText(/Statement of account in UYU/)).toBeInTheDocument();

    const opening = document.querySelector('[data-row="opening"]') as HTMLElement;
    const closing = document.querySelector('[data-row="closing"]') as HTMLElement;
    expect(opening).toHaveTextContent(/Opening balance/);
    expect(opening).toHaveTextContent(/300[.,]00/);
    expect(closing).toHaveTextContent(/Closing balance/);
    expect(closing).toHaveTextContent(/750[.,]00/);

    for (const [key, amount] of [["opening", /300[.,]00/], ["charges", /1[.,]?100[.,]00/], ["credited", /250[.,]00/], ["paid", /400[.,]00/], ["closing", /750[.,]00/]] as const) {
      expect(document.querySelector(`[data-summary="${key}"]`), key).toHaveTextContent(amount);
    }
  });

  it("lists every document in order with charges, credits and a running balance", async () => {
    serve();
    renderWithProviders(<CustomerStatementPage />);
    await screen.findByText("Invoice INV-000008");
    const rows = Array.from(document.querySelectorAll<HTMLElement>("tbody tr[data-kind]"));
    expect(rows.map((r) => r.dataset.kind)).toEqual(["invoice", "debit_note", "credit_note", "payment"]);
    const col = (r: HTMLElement, c: string) => r.querySelector(`[data-column="${c}"]`)!;

    expect(col(rows[0], "charges")).toHaveTextContent(/1[.,]?000[.,]00/);
    expect(col(rows[0], "balance")).toHaveTextContent(/1[.,]?300[.,]00/);
    expect(col(rows[1], "charges")).toHaveTextContent(/100[.,]00/);
    expect(col(rows[2], "credits")).toHaveTextContent(/250[.,]00/);
    expect(col(rows[2], "charges")).toHaveTextContent("");
    expect(col(rows[3], "credits")).toHaveTextContent(/400[.,]00/);
    expect(col(rows[3], "balance")).toHaveTextContent(/750[.,]00/);
  });

  it("describes notes and payments, and links each document to where it lives", async () => {
    serve();
    renderWithProviders(<CustomerStatementPage />);
    await screen.findByText("Invoice INV-000008");
    expect(screen.getByRole("link", { name: "Invoice INV-000008" })).toHaveAttribute("href", "/invoices/inv-8");
    expect(screen.getByRole("link", { name: "Debit note DN-000001" })).toHaveAttribute("href", "/notes/dn-1");
    expect(screen.getByRole("link", { name: "Credit note CN-000001" })).toHaveAttribute("href", "/notes/cn-1");
    // a payment belongs to its invoice
    expect(screen.getByRole("link", { name: "Payment" })).toHaveAttribute("href", "/invoices/inv-8");
    expect(screen.getByText("Late fee · invoice INV-000008")).toBeInTheDocument();
    expect(screen.getByText("Bank transfer · TRF-9 · invoice INV-000008")).toBeInTheDocument();
  });

  it("shows this customer's aging, with credits separately when there are any", async () => {
    serve({ ...STATEMENT, aging: { ...STATEMENT.aging!, credits_total: "40.00", credit_invoice_count: 1 } });
    renderWithProviders(<CustomerStatementPage />);
    const aging = await screen.findByRole("region", { name: "Balance by age" });
    expect(aging.querySelector('[data-aging="overdue_1_30"]')).toHaveTextContent(/750[.,]00/);
    expect(aging.querySelector('[data-aging="total"]')).toHaveTextContent(/750[.,]00/);
    expect(within(aging).getByText(/Credits \/ overpaid: UYU 40/)).toBeInTheDocument();
  });

  it("explains undated legacy payments that sit in the opening balance", async () => {
    serve({ ...STATEMENT, undated_payment_count: 2, undated_payment_total: "800.00" });
    renderWithProviders(<CustomerStatementPage />);
    expect(await screen.findByText(/2 payment\(s\) totalling UYU 800.*opening balance/)).toBeInTheDocument();
  });

  it("says so when there was no activity in the period", async () => {
    serve({ ...STATEMENT, lines: [], opening_balance: "0.00", closing_balance: "0.00", aging: null });
    renderWithProviders(<CustomerStatementPage />);
    expect(await screen.findByText("No activity in this period.")).toBeInTheDocument();
  });

  it("keeps the table inside its own scrolling wrapper", async () => {
    serve();
    renderWithProviders(<CustomerStatementPage />);
    const table = await screen.findByRole("table", { name: "Statement of account" });
    expect(table.closest(".overflow-x-auto")).not.toBeNull();
  });
});

describe("period and currency", () => {
  it("starts with the backend's default period and the currency from the link", async () => {
    currencyParam = "USD";
    serve();
    renderWithProviders(<CustomerStatementPage />);
    await screen.findByRole("heading", { name: "Ana Martínez" });
    expect(statementCalls()[0]).toContain("currency=USD");
    expect(statementCalls()[0]).not.toContain("date_from");
  });

  it("applies a preset period and asks the backend for exactly that", async () => {
    const user = userEvent.setup();
    serve();
    renderWithProviders(<CustomerStatementPage />);
    await screen.findByRole("heading", { name: "Ana Martínez" });
    await user.click(screen.getByRole("button", { name: "Last 30 days" }));
    await waitFor(() => {
      const last = statementCalls().at(-1)!;
      expect(last).toContain(`date_from=${addDays(TODAY, -29)}`);
      expect(last).toContain(`date_to=${TODAY}`);
    });
  });

  it("refetches in another currency", async () => {
    serve();
    renderWithProviders(<CustomerStatementPage />);
    await screen.findByRole("heading", { name: "Ana Martínez" });
    fireEvent.change(screen.getByLabelText("Currency"), { target: { value: "EUR" } });
    await waitFor(() => expect(statementCalls().at(-1)).toContain("currency=EUR"));
  });

  it("refuses an invalid period on the client without a request", async () => {
    serve();
    renderWithProviders(<CustomerStatementPage />);
    await screen.findByRole("heading", { name: "Ana Martínez" });
    // Moving "From" to today is a valid period, so it is fetched...
    fireEvent.change(screen.getByLabelText("From"), { target: { value: TODAY } });
    await waitFor(() => expect(statementCalls().at(-1)).toContain(`date_from=${TODAY}`));
    const calls = statementCalls().length;
    // ...but then ending before it starts is not, and asks the backend nothing.
    fireEvent.change(screen.getByLabelText("To"), { target: { value: addDays(TODAY, -5) } });
    expect(await screen.findByText(/Choose a period that ends today or earlier/)).toBeInTheDocument();
    await new Promise((r) => setTimeout(r, 50));
    expect(statementCalls().length).toBe(calls);
  });
});

describe("PDF download", () => {
  it("downloads the statement for the shown period in the chosen language", async () => {
    const user = userEvent.setup();
    serve();
    apiFetchBlobMock.mockResolvedValue(new Blob(["%PDF"], { type: "application/pdf" }));
    renderWithProviders(<CustomerStatementPage />);
    await screen.findByRole("heading", { name: "Ana Martínez" });

    fireEvent.change(screen.getByLabelText("PDF language"), { target: { value: "es" } });
    await user.click(screen.getByRole("button", { name: "Download PDF" }));

    await waitFor(() => expect(apiFetchBlobMock).toHaveBeenCalled());
    const url = String(apiFetchBlobMock.mock.calls[0][0]);
    expect(url).toContain("/customers/c-ana/statement.pdf?");
    expect(url).toContain("currency=UYU");
    expect(url).toContain("language=es");
    await waitFor(() => expect(downloadFileMock).toHaveBeenCalled());
    expect(downloadFileMock.mock.calls[0][1]).toBe(`statement-Ana-Mart-nez-UYU-${TODAY}.pdf`);
  });

  it("defaults the PDF language to the interface language", async () => {
    signIn("es");
    serve();
    renderWithProviders(<CustomerStatementPage />);
    await screen.findByRole("heading", { name: "Ana Martínez" });
    expect((screen.getByLabelText("Idioma del PDF") as HTMLSelectElement).value).toBe("es");
  });

  it("reports a failed download", async () => {
    const user = userEvent.setup();
    serve();
    apiFetchBlobMock.mockRejectedValue(new ApiError("x", 500, "boom"));
    renderWithProviders(<CustomerStatementPage />);
    await screen.findByRole("heading", { name: "Ana Martínez" });
    await user.click(screen.getByRole("button", { name: "Download PDF" }));
    expect(await screen.findByText("Could not download the PDF.")).toBeInTheDocument();
    expect(downloadFileMock).not.toHaveBeenCalled();
  });
});

describe("states", () => {
  it("shows loading first", () => {
    apiFetchMock.mockImplementation((p: string) =>
      String(p).includes("/statement") ? new Promise(() => {}) : Promise.resolve({ timezone: "UTC" })
    );
    renderWithProviders(<CustomerStatementPage />);
    expect(screen.getByRole("status", { name: "Statement of account" })).toBeInTheDocument();
  });

  it("shows an error with retry and recovers", async () => {
    const user = userEvent.setup();
    let fail = true;
    serve(() => (fail ? Promise.reject(new ApiError("x", 500, "boom")) : Promise.resolve(STATEMENT)));
    renderWithProviders(<CustomerStatementPage />);
    expect(await screen.findByText("Could not load the statement.")).toBeInTheDocument();
    fail = false;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("heading", { name: "Ana Martínez" })).toBeInTheDocument();
  });

  it("shows not-found for an unknown or another tenant's customer", async () => {
    serve(() => Promise.reject(new ApiError("x", 404, { detail: { code: "customer_not_found", message: "x" } })));
    renderWithProviders(<CustomerStatementPage />);
    expect(await screen.findByText("Customer not found")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Back to receivables aging" })).toHaveAttribute("href", "/analytics/receivables");
  });

  it("shows a permission message for a 403", async () => {
    serve(() => Promise.reject(new ApiError("x", 403, { detail: "Forbidden" })));
    renderWithProviders(<CustomerStatementPage />);
    expect(await screen.findByText("You do not have access to this report.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Download PDF", hidden: false })).toBeDisabled();
  });

  it("renders the backend's period refusal", async () => {
    serve(() => Promise.reject(new ApiError("x", 422, { detail: { code: "invalid_statement_period", message: "x" } })));
    renderWithProviders(<CustomerStatementPage />);
    expect(await screen.findByText(/Choose a period that ends today or earlier/)).toBeInTheDocument();
  });
});

describe("Spanish", () => {
  it("labels the statement in Spanish", async () => {
    signIn("es");
    serve();
    renderWithProviders(<CustomerStatementPage />);
    await screen.findByRole("heading", { name: "Ana Martínez" });
    for (const label of ["Saldo anterior", "Saldo final", "Descargar PDF", "Antigüedad del saldo", "Últimos 30 días"]) {
      expect(screen.getAllByText(label).length, label).toBeGreaterThan(0);
    }
    expect(screen.getByRole("link", { name: "Nota de crédito CN-000001" })).toBeInTheDocument();
    expect(screen.getByText("Transferencia bancaria · TRF-9 · factura INV-000008")).toBeInTheDocument();
  });
});
