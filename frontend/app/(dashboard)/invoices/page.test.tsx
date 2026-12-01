import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { setAuthSession } from "@/lib/auth-storage";
import type { InvoiceListItem, PaginatedInvoices } from "@/lib/types";
import { resetOrganizationTodayCache } from "@/lib/use-organization-today";
import { renderWithProviders, screen, waitFor, within } from "@/tests/test-utils";

import InvoicesPage from "./page";

const pushMock = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: pushMock, replace: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

const apiFetchMock = vi.fn();
vi.mock("@/lib/api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api")>("@/lib/api");
  return {
    ...actual,
    apiFetch: (...args: unknown[]) => apiFetchMock(...args),
    apiFetchBlob: vi.fn(),
  };
});

function row(over: Partial<InvoiceListItem> & { id: string; invoice_number: string }): InvoiceListItem {
  return {
    customer_id: "c1",
    customer_name: "Acme Corp",
    customer_phone: null,
    subtotal: "1000.00",
    tax_amount: "0.00",
    total: "1000.00",
    payment_status: "pending",
    effective_payment_status: "pending",
    currency_code: "UYU",
    language: "en",
    due_date: "2999-01-01",
    created_at: "2026-11-01T10:00:00Z",
    adjusted_total: "1000.00",
    amount_paid: "0.00",
    balance_due: "1000.00",
    overpaid: false,
    ...over,
  };
}

const ROWS: InvoiceListItem[] = [
  row({ id: "i-unpaid", invoice_number: "INV-000001" }),
  row({
    id: "i-partial",
    invoice_number: "INV-000002",
    total: "29600.00",
    adjusted_total: "24476.00",
    amount_paid: "10000.00",
    balance_due: "14476.00",
  }),
  row({
    id: "i-paid",
    invoice_number: "INV-000003",
    payment_status: "paid",
    effective_payment_status: "paid",
    amount_paid: "1000.00",
    balance_due: "0.00",
  }),
  row({
    id: "i-overdue",
    invoice_number: "INV-000004",
    effective_payment_status: "overdue",
    due_date: "2020-01-01",
  }),
  row({
    id: "i-overpaid",
    invoice_number: "INV-000005",
    payment_status: "paid",
    effective_payment_status: "paid",
    adjusted_total: "750.00",
    amount_paid: "1000.00",
    balance_due: "-250.00",
    overpaid: true,
  }),
];

function serveList(items: InvoiceListItem[] = ROWS) {
  apiFetchMock.mockImplementation((path: string, init?: { method?: string }) => {
    const p = String(path);
    if (init?.method === "POST") {
      return Promise.resolve({
        payment: {},
        money: { balance_due: "0.00" },
      });
    }
    if (p.includes("/invoices?")) {
      const body: PaginatedInvoices = { total: items.length, items };
      return Promise.resolve(body);
    }
    if (p === "/organizations/org-1") return Promise.resolve({ timezone: "UTC" });
    return Promise.reject(new Error(`unexpected call: ${p}`));
  });
}

function signIn(permissions: string[], language = "en") {
  setAuthSession({
    token: "t",
    apiBaseUrl: "http://localhost:8000",
    organizationId: "org-1",
    userEmail: "self@example.com",
    organizationLanguage: language,
    organizationPermissions: permissions,
  });
}

beforeEach(() => {
  apiFetchMock.mockReset();
  pushMock.mockReset();
  resetOrganizationTodayCache();
  signIn(["invoice.read", "invoice.edit", "invoice.send"]);
});

async function openList() {
  renderWithProviders(<InvoicesPage />);
  await waitFor(() => expect(screen.getByText("INV-000001")).toBeInTheDocument());
}

const rowOf = (number: string) => screen.getByText(number).closest("tr") as HTMLElement;

describe("invoice list: payment position", () => {
  it("shows the derived badge for each state", async () => {
    await (async () => {
      serveList();
      await openList();
    })();
    expect(within(rowOf("INV-000001")).getByText("Unpaid")).toBeInTheDocument();
    expect(within(rowOf("INV-000002")).getByText("Partially paid")).toBeInTheDocument();
    expect(within(rowOf("INV-000003")).getByText("Paid")).toBeInTheDocument();
    expect(within(rowOf("INV-000004")).getByText("Overdue")).toBeInTheDocument();
    expect(within(rowOf("INV-000005")).getByText("Overpaid")).toBeInTheDocument();
  });

  it("shows the amount still due as a secondary line under the total, only when it adds information", async () => {
    serveList();
    await openList();
    // Partially paid, with credit and debit notes: total stays the original.
    const partial = rowOf("INV-000002");
    expect(partial).toHaveTextContent(/29[.,]?600[.,]00/);
    expect(within(partial).getByText(/14[.,]?476[.,]00 due/)).toBeInTheDocument();
    // Overpaid reads as such, never as a negative number.
    const overpaid = rowOf("INV-000005");
    expect(within(overpaid).getByText(/Overpaid by .*250[.,]00/)).toBeInTheDocument();
    expect(overpaid.textContent).not.toMatch(/-\s?UYU/);
    // Untouched unpaid, paid and overdue-with-nothing-paid rows: no repeated figure.
    for (const n of ["INV-000001", "INV-000003", "INV-000004"]) {
      expect(within(rowOf(n)).queryByText(/ due$/)).not.toBeInTheDocument();
    }
  });

  it("adds no new column and no per-row status dropdown", async () => {
    serveList();
    await openList();
    const headers = screen.getAllByRole("columnheader").map((h) => h.textContent?.trim());
    // The same nine columns as before this feature (the last, the actions column, has no text).
    expect(headers).toHaveLength(9);
    expect(headers.join("|")).not.toMatch(/balance|amount due|saldo/i);
    // The old inline Pending/Paid select is gone from rows.
    for (const r of ROWS) {
      expect(within(rowOf(r.invoice_number)).queryByRole("combobox")).not.toBeInTheDocument();
    }
  });

  it("links each invoice number to its detail page", async () => {
    serveList();
    await openList();
    expect(screen.getByRole("link", { name: "INV-000002" })).toHaveAttribute("href", "/invoices/i-partial");
  });
});

describe("invoice list: row actions", () => {
  async function openMenu(number: string) {
    const user = userEvent.setup();
    await user.click(within(rowOf(number)).getByRole("button", { name: "More actions" }));
    return user;
  }

  it("'View invoice' opens the detail page", async () => {
    serveList();
    await openList();
    const user = await openMenu("INV-000002");
    await user.click(screen.getByRole("menuitem", { name: "View invoice" }));
    expect(pushMock).toHaveBeenCalledWith("/invoices/i-partial");
  });

  it("offers 'Record payment' only where something is owed and the user can edit", async () => {
    serveList();
    await openList();

    let user = await openMenu("INV-000002");
    expect(screen.getByRole("menuitem", { name: "Record payment" })).toBeInTheDocument();
    await user.keyboard("{Escape}");

    for (const settled of ["INV-000003", "INV-000005"]) {
      user = await openMenu(settled);
      expect(screen.queryByRole("menuitem", { name: "Record payment" })).not.toBeInTheDocument();
      await user.keyboard("{Escape}");
    }
  });

  it("hides 'Record payment' from a viewer", async () => {
    signIn(["invoice.read"]);
    serveList();
    await openList();
    await openMenu("INV-000002");
    expect(screen.getByRole("menuitem", { name: "View invoice" })).toBeInTheDocument();
    expect(screen.queryByRole("menuitem", { name: "Record payment" })).not.toBeInTheDocument();
  });

  it("records a payment from the list with the row's balance prefilled, then reloads the list", async () => {
    serveList();
    await openList();
    const user = await openMenu("INV-000002");
    await user.click(screen.getByRole("menuitem", { name: "Record payment" }));

    const dialog = await screen.findByRole("dialog", { name: "Record payment" });
    expect((within(dialog).getByLabelText(/Amount/) as HTMLInputElement).value).toBe("14476.00");

    const listCallsBefore = apiFetchMock.mock.calls.filter(([p]) => String(p).includes("/invoices?")).length;
    await user.click(within(dialog).getByRole("button", { name: "Record payment" }));

    await waitFor(() => {
      const post = apiFetchMock.mock.calls.find(([, init]) => init?.method === "POST");
      expect(post?.[0]).toContain("/invoices/i-partial/payments");
      expect(JSON.parse(post?.[1].body)).toMatchObject({ amount: "14476.00", currency_code: "UYU" });
    });
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    await waitFor(() => {
      const listCallsAfter = apiFetchMock.mock.calls.filter(([p]) => String(p).includes("/invoices?")).length;
      expect(listCallsAfter).toBeGreaterThan(listCallsBefore);
    });
  });

  it("is localized in Spanish", async () => {
    signIn(["invoice.read", "invoice.edit", "invoice.send"], "es");
    serveList();
    renderWithProviders(<InvoicesPage />);
    await waitFor(() => expect(screen.getByText("INV-000001")).toBeInTheDocument());
    expect(within(rowOf("INV-000002")).getByText("Pago parcial")).toBeInTheDocument();
    expect(within(rowOf("INV-000002")).getByText(/pendiente/)).toBeInTheDocument();
    expect(within(rowOf("INV-000005")).getByText("Pagado de más")).toBeInTheDocument();
    const user = userEvent.setup();
    await user.click(within(rowOf("INV-000002")).getByRole("button", { name: "Más acciones" }));
    expect(screen.getByRole("menuitem", { name: "Registrar pago" })).toBeInTheDocument();
    expect(screen.getByRole("menuitem", { name: "Ver factura" })).toBeInTheDocument();
  });
});
