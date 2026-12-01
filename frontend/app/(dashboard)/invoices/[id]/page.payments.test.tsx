import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api";
import { setAuthSession } from "@/lib/auth-storage";
import type {
  InvoiceCreatedResponse,
  InvoiceCreditability,
  InvoiceMoney,
  Payment,
  PaymentLedger,
} from "@/lib/types";
import { resetOrganizationTodayCache, todayInTimezone } from "@/lib/use-organization-today";
import { fireEvent, renderWithProviders, screen, waitFor, within } from "@/tests/test-utils";

import InvoiceDetailPage from "./page";

vi.mock("next/navigation", () => ({
  useParams: () => ({ id: "invoice-1" }),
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

const TODAY = todayInTimezone("UTC");
const YESTERDAY = new Date(Date.now() - 86_400_000).toISOString().slice(0, 10);
const TOMORROW = new Date(Date.now() + 2 * 86_400_000).toISOString().slice(0, 10);

const INVOICE: InvoiceCreatedResponse = {
  id: "invoice-1",
  invoice_number: "INV-000001",
  organization_id: "org-1",
  created_by_user_id: "user-1",
  customer_id: "cust-1",
  customer_name: "Acme Corp",
  subtotal: "1000.00",
  tax_amount: "0.00",
  total: "1000.00",
  payment_status: "pending",
  effective_payment_status: "pending",
  currency_code: "UYU",
  language: "en",
  due_date: "2999-01-01",
  line_items: [
    {
      id: "line-a",
      description: "Consulting",
      quantity: "1",
      unit_price: "1000.00",
      line_total: "1000.00",
      tax_rate: "0",
      product_id: null,
    },
  ],
  tax_groups: [{ rate: "0", base: "1000.00", tax: "0.00" }],
};

function creditability(over: Partial<InvoiceCreditability["summary"]> = {}): InvoiceCreditability {
  return {
    summary: {
      original_total: "1000.00",
      credited_total: "0.00",
      debited_total: "0.00",
      adjusted_total: "1000.00",
      remaining_creditable: "1000.00",
      currency_code: "UYU",
      issued_credit_note_count: 0,
      issued_debit_note_count: 0,
      ...over,
    },
    lines: [],
  };
}

function money(over: Partial<InvoiceMoney> = {}): InvoiceMoney {
  return {
    invoice_id: "invoice-1",
    currency_code: "UYU",
    original_total: "1000.00",
    adjusted_total: "1000.00",
    amount_paid: "0.00",
    balance_due: "1000.00",
    overpaid: false,
    recorded_payment_count: 0,
    ...over,
  };
}

function payment(over: Partial<Payment> = {}): Payment {
  return {
    id: "pay-1",
    invoice_id: "invoice-1",
    amount: "400.00",
    currency_code: "UYU",
    paid_on: YESTERDAY,
    method: "bank_transfer",
    reference: "TR-9001",
    notes: "",
    status: "recorded",
    source: "manual",
    created_by_user_id: "user-1",
    voided_by_user_id: null,
    created_by_email: "ana@example.com",
    voided_by_email: null,
    created_at: "2026-11-01T10:00:00Z",
    voided_at: null,
    void_reason: "",
    ...over,
  };
}

type Server = {
  ledger: PaymentLedger;
  credit: InvoiceCreditability;
  /** Set to make the next payments POST fail. */
  postError: ApiError | null;
  ledgerFetches: number;
  ledgerFails: boolean;
  posts: Array<{ path: string; body: Record<string, unknown> }>;
};

function server(over: Partial<Server> = {}): Server {
  return {
    ledger: { payments: [], money: money() },
    credit: creditability(),
    postError: null,
    ledgerFetches: 0,
    ledgerFails: false,
    posts: [],
    ...over,
  };
}

/** A tiny stateful fake of the API: recording and voiding really change the
 * ledger, the way the backend would, so the page's refresh is exercised. */
function wire(s: Server) {
  apiFetchMock.mockImplementation((path: string, init?: { method?: string; body?: string }) => {
    const p = String(path);
    const method = init?.method ?? "GET";

    if (method === "POST" && p.includes("/payments")) {
      const body = JSON.parse(String(init?.body ?? "{}"));
      s.posts.push({ path: p, body });
      if (s.postError) return Promise.reject(s.postError);
      if (p.endsWith("/void")) {
        const id = p.split("/").slice(-2)[0];
        const target = s.ledger.payments.find((x) => x.id === id)!;
        target.status = "void";
        target.void_reason = String(body.reason);
        target.voided_by_email = "self@example.com";
        const paid = s.ledger.payments
          .filter((x) => x.status === "recorded")
          .reduce((sum, x) => sum + Number(x.amount), 0);
        s.ledger.money = money({ amount_paid: paid.toFixed(2), balance_due: (1000 - paid).toFixed(2) });
        return Promise.resolve({ payment: target, money: s.ledger.money });
      }
      const created = payment({
        id: `pay-${s.ledger.payments.length + 1}`,
        amount: String(body.amount),
        paid_on: String(body.paid_on),
        method: body.method as Payment["method"],
        reference: String(body.reference ?? ""),
      });
      s.ledger.payments.push(created);
      const paid = s.ledger.payments
        .filter((x) => x.status === "recorded")
        .reduce((sum, x) => sum + Number(x.amount), 0);
      s.ledger.money = money({
        amount_paid: paid.toFixed(2),
        balance_due: (1000 - paid).toFixed(2),
        recorded_payment_count: s.ledger.payments.length,
      });
      return Promise.resolve({ payment: created, money: s.ledger.money });
    }

    if (p.endsWith("/payments")) {
      s.ledgerFetches += 1;
      if (s.ledgerFails) return Promise.reject(new ApiError("boom", 500, "x"));
      return Promise.resolve(structuredClone(s.ledger));
    }
    if (p.includes("/creditability")) return Promise.resolve(s.credit);
    if (p.includes("/adjustment-notes")) return Promise.resolve([]);
    if (p.includes("/invoices/")) return Promise.resolve(INVOICE);
    if (p === "/organizations/org-1") return Promise.resolve({ timezone: "UTC" });
    return Promise.reject(new Error(`unexpected call: ${p}`));
  });
}

function signIn(permissions: string[], language = "en") {
  setAuthSession({
    token: "test-token",
    apiBaseUrl: "http://localhost:8000",
    organizationId: "org-1",
    userEmail: "self@example.com",
    organizationLanguage: language,
    organizationPermissions: permissions,
  });
}

const EDITOR = ["invoice.read", "invoice.edit", "invoice.create"];
const VIEWER = ["invoice.read"];

beforeEach(() => {
  apiFetchMock.mockReset();
  resetOrganizationTodayCache();
  signIn(EDITOR);
});

async function openPage() {
  renderWithProviders(<InvoiceDetailPage />);
  await waitFor(() => expect(screen.getByText("INV-000001")).toBeInTheDocument());
}

describe("money summary", () => {
  it("shows original, credit notes, debit notes, adjusted total, paid and balance due", async () => {
    const s = server({
      credit: creditability({
        credited_total: "200.00",
        debited_total: "50.00",
        adjusted_total: "850.00",
        issued_credit_note_count: 1,
        issued_debit_note_count: 1,
      }),
      ledger: {
        payments: [payment({ amount: "300.00" })],
        money: money({ adjusted_total: "850.00", amount_paid: "300.00", balance_due: "550.00", recorded_payment_count: 1 }),
      },
    });
    wire(s);
    await openPage();

    const summary = await screen.findByRole("region", { name: "Payment summary" });
    const row = (label: string) => within(summary).getByText(label).parentElement!;
    expect(row("Original total")).toHaveTextContent(/1[.,]?000[.,]00/);
    expect(row("Credit notes")).toHaveTextContent(/-.*200[.,]00/);
    expect(row("Debit notes")).toHaveTextContent(/\+.*50[.,]00/);
    expect(row("Adjusted total")).toHaveTextContent(/850[.,]00/);
    expect(row("Paid")).toHaveTextContent(/300[.,]00/);
    expect(row("Balance due")).toHaveTextContent(/550[.,]00/);
  });

  it("omits the credit, debit and adjusted rows for an invoice with no notes", async () => {
    wire(server());
    await openPage();
    const summary = await screen.findByRole("region", { name: "Payment summary" });
    expect(within(summary).queryByText("Credit notes")).not.toBeInTheDocument();
    expect(within(summary).queryByText("Debit notes")).not.toBeInTheDocument();
    expect(within(summary).queryByText("Adjusted total")).not.toBeInTheDocument();
    expect(within(summary).getByText("Balance due")).toBeInTheDocument();
  });

  it("says 'Overpaid by X' instead of a negative balance, and the badge says Overpaid", async () => {
    const s = server({
      credit: creditability({ credited_total: "250.00", adjusted_total: "750.00", issued_credit_note_count: 1 }),
      ledger: {
        payments: [payment({ amount: "1000.00" })],
        money: money({ adjusted_total: "750.00", amount_paid: "1000.00", balance_due: "-250.00", overpaid: true, recorded_payment_count: 1 }),
      },
    });
    wire(s);
    await openPage();

    const summary = await screen.findByRole("region", { name: "Payment summary" });
    expect(within(summary).getByTestId("balance-due")).toHaveTextContent(/Overpaid by .*250[.,]00/);
    // The balance cell never shows a minus sign (the credit-notes row above does, legitimately).
    expect(within(summary).getByTestId("balance-due").textContent).not.toContain("-");
    expect(within(summary).queryByText("Balance due")).not.toBeInTheDocument();
    expect(screen.getAllByText("Overpaid").length).toBeGreaterThan(0);
    // No refunds: the page says so instead of implying money moves.
    expect(within(summary).getByText(/does not issue refunds/i)).toBeInTheDocument();
  });

  it("shows the badge for a partial payment", async () => {
    wire(server({ ledger: { payments: [payment()], money: money({ amount_paid: "400.00", balance_due: "600.00", recorded_payment_count: 1 }) } }));
    await openPage();
    await waitFor(() => expect(screen.getByText("Partially paid")).toBeInTheDocument());
  });
});

describe("payments list", () => {
  it("lists date, method, reference, amount, status and who recorded it", async () => {
    wire(server({ ledger: { payments: [payment()], money: money({ amount_paid: "400.00", balance_due: "600.00", recorded_payment_count: 1 }) } }));
    await openPage();
    const panel = await screen.findByRole("region", { name: "Payments" });
    expect(within(panel).getByText(new RegExp(`${YESTERDAY} · Bank transfer`))).toBeInTheDocument();
    expect(within(panel).getByText(/TR-9001/)).toBeInTheDocument();
    expect(within(panel).getByTestId("payment-amount")).toHaveTextContent(/400[.,]00/);
    expect(within(panel).getByText("Recorded")).toBeInTheDocument();
    expect(within(panel).getByText(/ana@example.com/)).toBeInTheDocument();
  });

  it("shows a voided payment as inert history: no action, struck through, with its reason", async () => {
    const voided = payment({
      status: "void",
      void_reason: "Wrong invoice",
      voided_by_email: "boss@example.com",
      voided_at: "2026-11-02T10:00:00Z",
    });
    wire(server({ ledger: { payments: [voided], money: money({ recorded_payment_count: 0 }) } }));
    await openPage();
    const panel = await screen.findByRole("region", { name: "Payments" });
    const row = panel.querySelector('[data-payment-status="void"]') as HTMLElement;
    expect(row).toBeTruthy();
    expect(within(row).getByText("Voided")).toBeInTheDocument();
    expect(within(row).getByText(/Wrong invoice/)).toBeInTheDocument();
    expect(within(row).getByTestId("payment-amount").className).toContain("line-through");
    expect(within(row).queryByRole("button")).not.toBeInTheDocument();
  });

  it("marks a payment migrated from before the ledger, with no date", async () => {
    const legacy = payment({ paid_on: null, source: "legacy_migration", created_by_email: null, reference: "" });
    wire(server({ ledger: { payments: [legacy], money: money({ amount_paid: "400.00", balance_due: "600.00", recorded_payment_count: 1 }) } }));
    await openPage();
    const panel = await screen.findByRole("region", { name: "Payments" });
    expect(within(panel).getByText(/No date \(before the ledger\)/)).toBeInTheDocument();
    expect(within(panel).getByText("From before the ledger")).toBeInTheDocument();
  });

  it("has an empty state", async () => {
    wire(server());
    await openPage();
    expect(await screen.findByText("No payments recorded yet.")).toBeInTheDocument();
  });

  it("shows a loading state while the ledger loads, without blocking the invoice", async () => {
    apiFetchMock.mockImplementation((path: string) => {
      const p = String(path);
      if (p.endsWith("/payments")) return new Promise(() => {});
      if (p.includes("/creditability")) return Promise.resolve(creditability());
      if (p.includes("/adjustment-notes")) return Promise.resolve([]);
      if (p.includes("/invoices/")) return Promise.resolve(INVOICE);
      return Promise.resolve({ timezone: "UTC" });
    });
    await openPage();
    expect(screen.getByRole("status", { name: "Loading payments…" })).toBeInTheDocument();
    expect(screen.getByText("Consulting")).toBeInTheDocument();
  });

  it("shows an error with retry when the ledger fails, and recovers", async () => {
    const user = userEvent.setup();
    const s = server({ ledgerFails: true });
    wire(s);
    await openPage();
    expect(await screen.findByText("Could not load the payments.")).toBeInTheDocument();
    // The invoice itself is still there.
    expect(screen.getByText("Consulting")).toBeInTheDocument();

    s.ledgerFails = false;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("No payments recorded yet.")).toBeInTheDocument();
  });
});

describe("permissions", () => {
  it("lets a viewer see the ledger but not record or void, and says why", async () => {
    signIn(VIEWER);
    wire(server({ ledger: { payments: [payment()], money: money({ amount_paid: "400.00", balance_due: "600.00", recorded_payment_count: 1 }) } }));
    await openPage();
    const panel = await screen.findByRole("region", { name: "Payments" });
    expect(within(panel).getByText(/TR-9001/)).toBeInTheDocument();
    expect(within(panel).queryByRole("button", { name: /record payment/i })).not.toBeInTheDocument();
    expect(within(panel).queryByRole("button", { name: /void payment/i })).not.toBeInTheDocument();
    expect(within(panel).getByText(/view payments but not record or void/i)).toBeInTheDocument();
  });

  it("offers no 'Record payment' once nothing is left to pay", async () => {
    wire(server({ ledger: { payments: [payment({ amount: "1000.00" })], money: money({ amount_paid: "1000.00", balance_due: "0.00", recorded_payment_count: 1 }) } }));
    await openPage();
    const panel = await screen.findByRole("region", { name: "Payments" });
    expect(within(panel).queryByRole("button", { name: "Record payment" })).not.toBeInTheDocument();
    expect(within(panel).getByText("Nothing left to pay on this invoice.")).toBeInTheDocument();
    expect(screen.getAllByText("Paid").length).toBeGreaterThan(0);
  });
});

describe("record payment", () => {
  async function openDialog() {
    const user = userEvent.setup();
    wire(currentServer);
    await openPage();
    await user.click(await screen.findByRole("button", { name: "Record payment" }));
    const dialog = await screen.findByRole("dialog", { name: "Record payment" });
    return { user, dialog };
  }
  let currentServer: Server;

  beforeEach(() => {
    currentServer = server();
  });

  it("puts the cursor in the amount field as soon as the dialog opens", async () => {
    const { dialog } = await openDialog();
    expect(within(dialog).getByLabelText(/Amount/)).toHaveFocus();
  });

  it("prefills the remaining balance and records it in full", async () => {
    currentServer = server({
      ledger: { payments: [payment()], money: money({ amount_paid: "400.00", balance_due: "600.00", recorded_payment_count: 1 }) },
    });
    const { user, dialog } = await openDialog();
    const amount = within(dialog).getByLabelText(/Amount/) as HTMLInputElement;
    expect(amount.value).toBe("600.00");
    expect((within(dialog).getByLabelText("Payment date") as HTMLInputElement).value).toBe(TODAY);

    await user.click(within(dialog).getByRole("button", { name: "Record payment" }));

    await waitFor(() => expect(currentServer.posts).toHaveLength(1));
    expect(currentServer.posts[0].body).toMatchObject({
      amount: "600.00",
      paid_on: TODAY,
      method: "bank_transfer",
      currency_code: "UYU",
    });
    // The page refreshed from the (fake) backend: paid in full.
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    await waitFor(() => expect(screen.getAllByText("Paid").length).toBeGreaterThan(0));
    expect(screen.queryByRole("button", { name: "Record payment" })).not.toBeInTheDocument();
  });

  it("records a partial payment with the chosen method, reference and notes", async () => {
    const { user, dialog } = await openDialog();
    const amount = within(dialog).getByLabelText(/Amount/);
    await user.clear(amount);
    await user.type(amount, "250.50");
    await user.selectOptions(within(dialog).getByLabelText("Payment method"), "card");
    await user.type(within(dialog).getByLabelText("Reference"), "POS-77");
    await user.type(within(dialog).getByLabelText("Notes"), "paid at the counter");
    await user.click(within(dialog).getByRole("button", { name: "Record payment" }));

    await waitFor(() => expect(currentServer.posts).toHaveLength(1));
    expect(currentServer.posts[0].body).toMatchObject({
      amount: "250.50",
      method: "card",
      reference: "POS-77",
      notes: "paid at the counter",
    });
    await waitFor(() => expect(screen.getByText("Partially paid")).toBeInTheDocument());
    expect(screen.getByTestId("balance-due")).toHaveTextContent(/749[.,]50/);
  });

  it("accepts a comma as the decimal separator", async () => {
    const { user, dialog } = await openDialog();
    const amount = within(dialog).getByLabelText(/Amount/);
    await user.clear(amount);
    await user.type(amount, "100,25");
    await user.click(within(dialog).getByRole("button", { name: "Record payment" }));
    await waitFor(() => expect(currentServer.posts[0]?.body.amount).toBe("100.25"));
  });

  it("'Pay remaining balance' puts the exact remaining amount back", async () => {
    const { user, dialog } = await openDialog();
    const amount = within(dialog).getByLabelText(/Amount/) as HTMLInputElement;
    await user.clear(amount);
    await user.type(amount, "1");
    await user.click(within(dialog).getByRole("button", { name: "Pay remaining balance" }));
    expect(amount.value).toBe("1000.00");
  });

  it("blocks an amount above the balance on the client, without calling the API", async () => {
    const { user, dialog } = await openDialog();
    const amount = within(dialog).getByLabelText(/Amount/);
    await user.clear(amount);
    await user.type(amount, "1000.01");
    await user.click(within(dialog).getByRole("button", { name: "Record payment" }));
    expect(await within(dialog).findByText(/cannot be more than the balance due/i)).toBeInTheDocument();
    expect(currentServer.posts).toHaveLength(0);
  });

  it.each([
    ["", /Enter the amount/i],
    ["abc", /valid number/i],
    ["0", /greater than zero/i],
    ["-5", /valid number/i],
    ["1.234", /two decimal places/i],
  ])("rejects the amount %j on the client", async (typed, message) => {
    const { user, dialog } = await openDialog();
    const amount = within(dialog).getByLabelText(/Amount/);
    await user.clear(amount);
    if (typed) await user.type(amount, typed);
    await user.click(within(dialog).getByRole("button", { name: "Record payment" }));
    expect(await within(dialog).findByText(message)).toBeInTheDocument();
    expect(currentServer.posts).toHaveLength(0);
  });

  it("blocks a future date on the client and caps the date picker at today", async () => {
    const { user, dialog } = await openDialog();
    const date = within(dialog).getByLabelText("Payment date") as HTMLInputElement;
    expect(date.max).toBe(TODAY);
    fireEvent.change(date, { target: { value: TOMORROW } });
    await user.click(within(dialog).getByRole("button", { name: "Record payment" }));
    expect(await within(dialog).findByText(/cannot be in the future/i)).toBeInTheDocument();
    expect(currentServer.posts).toHaveLength(0);
  });

  it("renders the backend's over-balance error (someone else paid first) and refreshes the balance", async () => {
    const { user, dialog } = await openDialog();
    currentServer.postError = new ApiError("Request failed (409)", 409, {
      detail: {
        code: "payment_exceeds_balance",
        message: "x",
        balance_due: "300.00",
        requested: "1000.00",
        currency_code: "UYU",
      },
    });
    const before = currentServer.ledgerFetches;
    await user.click(within(dialog).getByRole("button", { name: "Record payment" }));
    const alert = await within(dialog).findByRole("alert");
    expect(alert).toHaveTextContent(/balance due: UYU 300[.,]00/i);
    // The dialog stays open so the user can fix the amount, and the page re-read the ledger.
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    await waitFor(() => expect(currentServer.ledgerFetches).toBeGreaterThan(before));
  });

  it("renders the backend's future-date, currency and permission errors", async () => {
    const { user, dialog } = await openDialog();
    const submit = () => user.click(within(dialog).getByRole("button", { name: "Record payment" }));

    currentServer.postError = new ApiError("x", 422, { detail: { code: "payment_date_in_future", message: "x" } });
    await submit();
    expect(await within(dialog).findByRole("alert")).toHaveTextContent(/cannot be in the future/i);

    currentServer.postError = new ApiError("x", 422, {
      detail: { code: "payment_currency_mismatch", message: "x", payment_currency: "USD", invoice_currency: "UYU" },
    });
    await submit();
    await waitFor(() => expect(within(dialog).getByRole("alert")).toHaveTextContent(/USD.*UYU/));

    currentServer.postError = new ApiError("Request failed (403)", 403, { detail: "Not allowed" });
    await submit();
    await waitFor(() => expect(within(dialog).getByRole("alert")).toHaveTextContent(/do not have permission/i));
  });

  it("renders backend errors in Spanish when the interface is Spanish", async () => {
    signIn(EDITOR, "es");
    const user = userEvent.setup();
    currentServer = server();
    wire(currentServer);
    await openPage();
    await user.click(await screen.findByRole("button", { name: "Registrar pago" }));
    const dialog = await screen.findByRole("dialog", { name: "Registrar pago" });
    expect(within(dialog).getByLabelText("Fecha de pago")).toBeInTheDocument();
    expect(within(dialog).getByLabelText("Método de pago")).toBeInTheDocument();
    expect(within(dialog).getByLabelText("Referencia")).toBeInTheDocument();

    currentServer.postError = new ApiError("x", 409, {
      detail: {
        code: "payment_exceeds_balance",
        message: "x",
        balance_due: "300.00",
        requested: "1000.00",
        currency_code: "UYU",
      },
    });
    await user.click(within(dialog).getByRole("button", { name: "Registrar pago" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent(/Saldo pendiente: UYU 300/);
    // The page is Spanish too.
    expect(screen.getByText("Resumen de pagos")).toBeInTheDocument();
    expect(screen.getAllByText("Sin pagar").length).toBeGreaterThan(0);
  });

  it("closes with Escape and with Cancel without recording anything", async () => {
    const { user, dialog } = await openDialog();
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());

    await user.click(screen.getByRole("button", { name: "Record payment" }));
    await user.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(currentServer.posts).toHaveLength(0);
    expect(dialog).toBeTruthy();
  });
});

describe("void payment", () => {
  function withPayments(): Server {
    return server({
      ledger: {
        payments: [payment({ id: "pay-1", amount: "400.00" }), payment({ id: "pay-2", amount: "100.00", reference: "" })],
        money: money({ amount_paid: "500.00", balance_due: "500.00", recorded_payment_count: 2 }),
      },
    });
  }

  it("puts the cursor in the reason field as soon as the dialog opens", async () => {
    const user = userEvent.setup();
    wire(withPayments());
    await openPage();
    const panel = await screen.findByRole("region", { name: "Payments" });
    await user.click(within(panel).getByRole("button", { name: /Void payment .*400/ }));
    const dialog = await screen.findByRole("dialog", { name: "Void payment" });
    expect(within(dialog).getByLabelText("Reason")).toHaveFocus();
  });

  it("requires a reason, voids the payment, and restores the balance", async () => {
    const user = userEvent.setup();
    const s = withPayments();
    wire(s);
    await openPage();

    const panel = await screen.findByRole("region", { name: "Payments" });
    await user.click(within(panel).getByRole("button", { name: /Void payment .*400/ }));
    const dialog = await screen.findByRole("dialog", { name: "Void payment" });

    // No reason -> blocked on the client.
    await user.click(within(dialog).getByRole("button", { name: "Void payment" }));
    expect(await within(dialog).findByText("Enter a reason.")).toBeInTheDocument();
    expect(s.posts).toHaveLength(0);

    await user.type(within(dialog).getByLabelText("Reason"), "Entered twice");
    await user.click(within(dialog).getByRole("button", { name: "Void payment" }));

    await waitFor(() => expect(s.posts).toHaveLength(1));
    expect(s.posts[0].path).toContain("/payments/pay-1/void");
    expect(s.posts[0].body).toEqual({ reason: "Entered twice" });

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    // 400 returned to the balance: 1000 - 100 = 900. The row is now inert.
    await waitFor(() => expect(screen.getByTestId("balance-due")).toHaveTextContent(/900[.,]00/));
    const row = panel.querySelector('[data-payment-status="void"]') as HTMLElement;
    expect(within(row).queryByRole("button")).not.toBeInTheDocument();
    expect(within(row).getByText(/Entered twice/)).toBeInTheDocument();
  });

  it("renders the backend's already-void error and refreshes", async () => {
    const user = userEvent.setup();
    const s = withPayments();
    wire(s);
    await openPage();
    const panel = await screen.findByRole("region", { name: "Payments" });
    await user.click(within(panel).getByRole("button", { name: /Void payment .*400/ }));
    const dialog = await screen.findByRole("dialog", { name: "Void payment" });

    s.postError = new ApiError("x", 409, { detail: { code: "payment_already_void", message: "x" } });
    const before = s.ledgerFetches;
    await user.type(within(dialog).getByLabelText("Reason"), "dup");
    await user.click(within(dialog).getByRole("button", { name: "Void payment" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent(/already voided/i);
    await waitFor(() => expect(s.ledgerFetches).toBeGreaterThan(before));
  });

  it("keeps the payment when the user chooses to keep it", async () => {
    const user = userEvent.setup();
    const s = withPayments();
    wire(s);
    await openPage();
    const panel = await screen.findByRole("region", { name: "Payments" });
    await user.click(within(panel).getByRole("button", { name: /Void payment .*400/ }));
    const dialog = await screen.findByRole("dialog", { name: "Void payment" });
    await user.click(within(dialog).getByRole("button", { name: "Keep payment" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(s.posts).toHaveLength(0);
  });
});
