import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api";
import { setAuthSession } from "@/lib/auth-storage";
import type { AgingReport, AgingRow, AgingBucketName } from "@/lib/types";
import { resetOrganizationTodayCache, todayInTimezone } from "@/lib/use-organization-today";
import { fireEvent, renderWithProviders, screen, waitFor, within } from "@/tests/test-utils";

import ReceivablesAgingPage from "./page";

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

function row(
  id: string | null,
  name: string | null,
  amounts: Partial<Record<AgingBucketName, [string, number]>>,
  extra: Partial<AgingRow> = {}
): AgingRow {
  const order: AgingBucketName[] = ["not_yet_due", "overdue_1_30", "overdue_31_60", "overdue_61_90", "overdue_90_plus"];
  const buckets = order.map((b) => ({ bucket: b, amount: amounts[b]?.[0] ?? "0.00", invoice_count: amounts[b]?.[1] ?? 0 }));
  const total = buckets.reduce((s, b) => s + Number(b.amount), 0) + Number(extra.no_due_date_amount ?? 0);
  return {
    customer_id: id,
    customer_name: name,
    buckets,
    no_due_date_amount: "0.00",
    no_due_date_count: 0,
    outstanding_total: total.toFixed(2),
    invoice_count: buckets.reduce((s, b) => s + b.invoice_count, 0) + (extra.no_due_date_count ?? 0),
    credits_total: "0.00",
    credit_invoice_count: 0,
    ...extra,
  };
}

const ANA = row("c-ana", "Ana Martínez", { overdue_1_30: ["1000.00", 1], overdue_61_90: ["500.00", 1] }, { credits_total: "250.00", credit_invoice_count: 1 });
const BOB = row("c-bob", "Bob S.A.", { not_yet_due: ["200.00", 2], overdue_90_plus: ["300.00", 1] }, { no_due_date_amount: "40.00", no_due_date_count: 1 });
const NONE = row(null, null, { not_yet_due: ["10.00", 1] });
const UYU_TOTAL = row(null, null, {
  not_yet_due: ["210.00", 3], overdue_1_30: ["1000.00", 1], overdue_61_90: ["500.00", 1], overdue_90_plus: ["300.00", 1],
}, { no_due_date_amount: "40.00", no_due_date_count: 1, credits_total: "250.00", credit_invoice_count: 1 });

const REPORT: AgingReport = {
  as_of: TODAY,
  currencies: [
    { currency_code: "USD", totals: row(null, null, { overdue_31_60: ["99.00", 1] }), customers: [row("c-zed", "Zed LLC", { overdue_31_60: ["99.00", 1] })] },
    { currency_code: "UYU", totals: UYU_TOTAL, customers: [ANA, BOB, NONE] },
  ],
};

function serve(report: AgingReport | (() => Promise<AgingReport>) = REPORT) {
  apiFetchMock.mockImplementation((path: string) => {
    const p = String(path);
    if (p.includes("/reports/receivables/aging")) {
      return typeof report === "function" ? report() : Promise.resolve(report);
    }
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
    organizationPermissions: ["dashboard.view", "invoice.read", "customer.read"],
  });
}

beforeEach(() => {
  apiFetchMock.mockReset();
  apiFetchBlobMock.mockReset();
  downloadFileMock.mockReset();
  resetOrganizationTodayCache();
  signIn();
});

const cell = (tr: HTMLElement, column: string) => tr.querySelector(`[data-bucket="${column}"], [data-column="${column}"]`) as HTMLElement;
const customerRow = (name: string) => screen.getByText(name).closest("tr") as HTMLElement;

describe("aging report", () => {
  it("shows the five buckets, no-due-date, total and credits per customer, and a total row", async () => {
    serve();
    renderWithProviders(<ReceivablesAgingPage />);
    await screen.findByText("Ana Martínez");

    const ana = customerRow("Ana Martínez");
    expect(cell(ana, "overdue_1_30")).toHaveTextContent(/1[.,]?000[.,]00/);
    expect(cell(ana, "overdue_61_90")).toHaveTextContent(/500[.,]00/);
    expect(cell(ana, "not_yet_due")).toHaveTextContent("–"); // empty buckets stay quiet
    expect(cell(ana, "total")).toHaveTextContent(/1[.,]?500[.,]00/);
    expect(cell(ana, "total")).toHaveTextContent("2 invoices");
    expect(cell(ana, "credits")).toHaveTextContent(/250[.,]00/);

    const bob = customerRow("Bob S.A.");
    expect(cell(bob, "no-due-date")).toHaveTextContent(/40[.,]00/);
    expect(cell(bob, "total")).toHaveTextContent(/540[.,]00/);
    expect(cell(bob, "total")).toHaveTextContent("4 invoices");

    const totals = screen.getByText(/^Total · UYU$/).closest("tr") as HTMLElement;
    expect(cell(totals, "not_yet_due")).toHaveTextContent(/210[.,]00/);
    expect(cell(totals, "total")).toHaveTextContent(/2[.,]?050[.,]00/);
    expect(cell(totals, "credits")).toHaveTextContent(/250[.,]00/);
  });

  it("never nets credits into what is owed, and says so", async () => {
    serve();
    renderWithProviders(<ReceivablesAgingPage />);
    await screen.findByText("Ana Martínez");
    // Ana owes 1,500 and is separately credited 250; the total is not 1,250.
    expect(cell(customerRow("Ana Martínez"), "total")).not.toHaveTextContent(/1[.,]?250/);
    expect(screen.getByText(/never netted against what customers owe/i)).toBeInTheDocument();
  });

  it("opens a customer's statement from the customer name, in the chosen currency", async () => {
    serve();
    renderWithProviders(<ReceivablesAgingPage />);
    await screen.findByText("Ana Martínez");
    expect(screen.getByRole("link", { name: /Ana Martínez/ })).toHaveAttribute(
      "href",
      "/customers/c-ana/statement?currency=UYU"
    );
  });

  it("shows invoices with no customer as a plain row, not a link", async () => {
    serve();
    renderWithProviders(<ReceivablesAgingPage />);
    await screen.findByText("No customer");
    expect(screen.getByText("No customer").closest("a")).toBeNull();
  });

  it("starts in the organization's currency and switches currency without adding them together", async () => {
    const user = userEvent.setup();
    serve();
    renderWithProviders(<ReceivablesAgingPage />);
    await screen.findByText("Ana Martínez");
    expect(screen.queryByText("Zed LLC")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "USD" }));
    expect(await screen.findByText("Zed LLC")).toBeInTheDocument();
    expect(screen.queryByText("Ana Martínez")).not.toBeInTheDocument();
    expect(screen.getByText(/^Total · USD$/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Zed LLC/ })).toHaveAttribute("href", "/customers/c-zed/statement?currency=USD");
  });

  it("hides the currency toggle when there is only one currency", async () => {
    serve({ ...REPORT, currencies: [REPORT.currencies[1]] });
    renderWithProviders(<ReceivablesAgingPage />);
    await screen.findByText("Ana Martínez");
    expect(screen.queryByRole("group", { name: /currency/i })).not.toBeInTheDocument();
  });

  it("keeps the table inside its own scrolling wrapper, so the page never scrolls sideways", async () => {
    serve();
    renderWithProviders(<ReceivablesAgingPage />);
    const table = await screen.findByRole("table", { name: "Receivables aging" });
    expect(table.closest(".overflow-x-auto")).not.toBeNull();
  });
});

describe("as-of date", () => {
  it("asks for today by default (no as_of) and refetches with the chosen past date", async () => {
    serve();
    renderWithProviders(<ReceivablesAgingPage />);
    await screen.findByText("Ana Martínez");
    const firstCall = String(apiFetchMock.mock.calls.find(([p]) => String(p).includes("aging"))?.[0]);
    expect(firstCall).not.toContain("as_of");

    const input = screen.getByLabelText("As of") as HTMLInputElement;
    expect(input.max).toBe(TODAY);
    fireEvent.change(input, { target: { value: "2026-10-01" } });
    await waitFor(() => {
      const last = String(apiFetchMock.mock.calls.filter(([p]) => String(p).includes("aging")).at(-1)?.[0]);
      expect(last).toContain("as_of=2026-10-01");
    });
  });

  it("refuses a future date on the client without calling the backend", async () => {
    serve();
    renderWithProviders(<ReceivablesAgingPage />);
    await screen.findByText("Ana Martínez");
    const calls = apiFetchMock.mock.calls.length;
    fireEvent.change(screen.getByLabelText("As of"), { target: { value: "2999-01-01" } });
    expect(await screen.findByText("The date cannot be in the future.")).toBeInTheDocument();
    expect(apiFetchMock.mock.calls.length).toBe(calls);
  });
});

describe("CSV download", () => {
  it("downloads exactly the selected currency and date", async () => {
    const user = userEvent.setup();
    serve();
    apiFetchBlobMock.mockResolvedValue(new Blob(["a,b"], { type: "text/csv" }));
    renderWithProviders(<ReceivablesAgingPage />);
    await screen.findByText("Ana Martínez");

    await user.click(screen.getByRole("button", { name: "USD" }));
    await user.click(screen.getByRole("button", { name: "Download CSV" }));

    await waitFor(() => expect(apiFetchBlobMock).toHaveBeenCalled());
    expect(String(apiFetchBlobMock.mock.calls[0][0])).toContain("reports/receivables/aging.csv?currency=USD");
    await waitFor(() => expect(downloadFileMock).toHaveBeenCalled());
    expect(downloadFileMock.mock.calls[0][1]).toBe(`receivables-aging-USD-${TODAY}.csv`);
  });

  it("reports a failed download without crashing", async () => {
    const user = userEvent.setup();
    serve();
    apiFetchBlobMock.mockRejectedValue(new ApiError("x", 500, "boom"));
    renderWithProviders(<ReceivablesAgingPage />);
    await screen.findByText("Ana Martínez");
    await user.click(screen.getByRole("button", { name: "Download CSV" }));
    expect(await screen.findByText("Could not download the CSV.")).toBeInTheDocument();
    expect(downloadFileMock).not.toHaveBeenCalled();
  });
});

describe("states", () => {
  it("shows a loading state first", () => {
    apiFetchMock.mockImplementation((p: string) =>
      String(p).includes("aging") ? new Promise(() => {}) : Promise.resolve({ timezone: "UTC" })
    );
    renderWithProviders(<ReceivablesAgingPage />);
    expect(screen.getByRole("status", { name: "Receivables aging" })).toBeInTheDocument();
  });

  it("shows an error with retry, and recovers", async () => {
    const user = userEvent.setup();
    let fail = true;
    serve(() => (fail ? Promise.reject(new ApiError("x", 500, "boom")) : Promise.resolve(REPORT)));
    renderWithProviders(<ReceivablesAgingPage />);
    expect(await screen.findByText("Could not load the report.")).toBeInTheDocument();
    fail = false;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Ana Martínez")).toBeInTheDocument();
  });

  it("shows a permission message for a 403", async () => {
    serve(() => Promise.reject(new ApiError("x", 403, { detail: "Forbidden" })));
    renderWithProviders(<ReceivablesAgingPage />);
    expect(await screen.findByText("You do not have access to this report.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Download CSV" })).not.toBeInTheDocument();
  });

  it("explains a plan restriction using the plan's name", async () => {
    serve(() =>
      Promise.reject(
        new ApiError("x", 403, {
          detail: { code: "feature_not_available", feature: "analytics", plan: { id: "p", code: "free", name: "Free" }, message: "x" },
        })
      )
    );
    renderWithProviders(<ReceivablesAgingPage />);
    expect(await screen.findByText("Analytics not included in your plan")).toBeInTheDocument();
    expect(screen.getByText(/not included in your Free plan/)).toBeInTheDocument();
  });

  it("has an empty state when nothing is owed", async () => {
    serve({ as_of: TODAY, currencies: [] });
    renderWithProviders(<ReceivablesAgingPage />);
    expect(await screen.findByText("No open receivables")).toBeInTheDocument();
    expect(screen.getByText(`Nothing is owed as of ${TODAY}.`)).toBeInTheDocument();
  });
});

describe("Spanish", () => {
  it("labels the report in Spanish", async () => {
    signIn("es");
    serve();
    renderWithProviders(<ReceivablesAgingPage />);
    await screen.findByText("Ana Martínez");
    expect(screen.getAllByText("Antigüedad de saldos").length).toBeGreaterThan(0);
    for (const label of ["Sin vencer", "Vencido", "Sin fecha de vencimiento", "Total pendiente", "Créditos / pagado de más", "Más de 90 días", "Descargar CSV"]) {
      expect(screen.getAllByText(label).length, label).toBeGreaterThan(0);
    }
    expect(screen.getByLabelText("Al")).toBeInTheDocument();
    expect(within(customerRow("Ana Martínez")).getByText("2 facturas")).toBeInTheDocument();
  });
});
