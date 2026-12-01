import { beforeEach, describe, expect, it } from "vitest";

import { setAuthSession } from "@/lib/auth-storage";
import type { AnalyticsRevenueBreakdown } from "@/lib/types";
import { renderWithProviders, screen, within } from "@/tests/test-utils";

import { RevenueBreakdownSection } from "./RevenueBreakdownSection";

// The demo's hero invoice: original 29,600, credits 6,100, debit 976, paid 10,000.
const ROW: AnalyticsRevenueBreakdown = {
  currency_code: "UYU",
  total: "29600.00",
  adjustments: "-5124.00",
  paid: "10000.00",
  outstanding: "14476.00",
  overdue: "0.00",
  overpaid: "250.00",
};

function signIn(language: string) {
  setAuthSession({
    token: "t",
    apiBaseUrl: "http://localhost:8000",
    organizationId: "org-1",
    userEmail: "self@example.com",
    organizationLanguage: language,
  });
}

beforeEach(() => {
  window.localStorage.clear();
});

describe("RevenueBreakdownSection (Phase 34 columns)", () => {
  it("shows adjustments and overpaid next to the existing columns, with the identity spelled out", () => {
    signIn("en");
    renderWithProviders(
      <RevenueBreakdownSection revenueBreakdown={[ROW]} averageInvoiceValue={{ UYU: "100.00" }} loading={false} />
    );
    const headers = screen.getAllByRole("columnheader").map((h) => h.textContent);
    expect(headers).toEqual([
      "Currency",
      "Total",
      "Adjustments",
      "Paid",
      "Outstanding",
      "Overdue",
      "Overpaid",
      "Avg. invoice value",
    ]);
    const row = screen.getByText("UYU").closest("tr")!;
    expect(within(row).getAllByRole("cell")).toHaveLength(8);
    expect(row).toHaveTextContent(/-5[.,]?124[.,]00/);
    expect(row).toHaveTextContent(/250[.,]00/);
    expect(screen.getByText(/Total \+ adjustments .* = paid \+ outstanding/)).toBeInTheDocument();
  });

  it("is localized in Spanish", () => {
    signIn("es");
    renderWithProviders(
      <RevenueBreakdownSection revenueBreakdown={[ROW]} averageInvoiceValue={{}} loading={false} />
    );
    expect(screen.getByRole("columnheader", { name: "Ajustes" })).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "Pagado de más" })).toBeInTheDocument();
    expect(screen.getByText(/Total \+ ajustes .* = pagado \+ pendiente/)).toBeInTheDocument();
  });

  it("shows no footnote while loading or when empty", () => {
    signIn("en");
    const { rerender } = renderWithProviders(
      <RevenueBreakdownSection revenueBreakdown={[ROW]} averageInvoiceValue={{}} loading />
    );
    expect(screen.queryByText(/Total \+ adjustments/)).not.toBeInTheDocument();
    rerender(<RevenueBreakdownSection revenueBreakdown={[]} averageInvoiceValue={{}} loading={false} />);
    expect(screen.queryByText(/Total \+ adjustments/)).not.toBeInTheDocument();
  });
});
