import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { setAuthSession } from "@/lib/auth-storage";
import type { Notification, PaginatedNotificationsResponse } from "@/lib/types";
import { renderWithProviders, screen, waitFor } from "@/tests/test-utils";

import { NotificationBell } from "./NotificationBell";

const apiFetchMock = vi.fn();
vi.mock("@/lib/api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api")>("@/lib/api");
  return {
    ...actual,
    apiFetch: (...args: unknown[]) => apiFetchMock(...args),
  };
});

function makeNotification(overrides: Partial<Notification> = {}): Notification {
  return {
    id: "notif-1",
    event_type: "invoice.created",
    title: "Invoice created",
    body: "Invoice INV-1 was created.",
    object_type: "invoice",
    object_id: "inv-1",
    read_at: null,
    created_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

beforeEach(() => {
  window.localStorage.clear();
  apiFetchMock.mockReset();
  setAuthSession({
    token: "test-token",
    apiBaseUrl: "http://localhost:8000",
    organizationId: "org-1",
    userEmail: "owner@example.com",
  });
});

describe("NotificationBell", () => {
  it("shows the unread count badge from the initial fetch", async () => {
    const response: PaginatedNotificationsResponse = {
      total: 2,
      unread_count: 2,
      items: [makeNotification(), makeNotification({ id: "notif-2" })],
    };
    apiFetchMock.mockResolvedValue(response);

    renderWithProviders(<NotificationBell />);

    expect(await screen.findByText("2")).toBeInTheDocument();
  });

  it("shows no badge when there are no unread notifications", async () => {
    apiFetchMock.mockResolvedValue({ total: 0, unread_count: 0, items: [] });
    renderWithProviders(<NotificationBell />);

    await waitFor(() => expect(apiFetchMock).toHaveBeenCalled());
    expect(screen.queryByText("0")).not.toBeInTheDocument();
  });

  it("opens the dropdown and shows the preview items", async () => {
    const response: PaginatedNotificationsResponse = {
      total: 1,
      unread_count: 1,
      items: [makeNotification()],
    };
    apiFetchMock.mockResolvedValue(response);

    const user = userEvent.setup();
    renderWithProviders(<NotificationBell />);
    await waitFor(() => expect(apiFetchMock).toHaveBeenCalled());

    await user.click(screen.getByRole("button", { name: "Notifications" }));

    expect(await screen.findByText("Invoice created")).toBeInTheDocument();
    expect(screen.getByText("Invoice INV-1 was created.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "View all notifications" })).toHaveAttribute(
      "href",
      "/settings/notifications"
    );
  });

  it("renders the payment notifications the backend sends, in English and in Spanish", async () => {
    // The bell shows the backend's own localized title and body (it is
    // rendered per the organization's language, app/notifications/copy.py);
    // these are the two payment events exactly as that copy produces them.
    const response: PaginatedNotificationsResponse = {
      total: 4,
      unread_count: 4,
      items: [
        makeNotification({
          id: "p1",
          event_type: "payment.recorded",
          title: "Payment recorded",
          body: "UYU 10,000.00 was recorded for invoice INV-000008. Balance due: UYU 14,476.00.",
          object_type: "payment",
          object_id: "pay-1",
        }),
        makeNotification({
          id: "p2",
          event_type: "payment.voided",
          title: "Payment voided",
          body: "A UYU 500.00 payment on invoice INV-000008 was voided. Balance due: UYU 14,976.00.",
          object_type: "payment",
          object_id: "pay-2",
        }),
        makeNotification({
          id: "p3",
          event_type: "payment.recorded",
          title: "Pago registrado",
          body: "Se registró un pago de UYU 10.000,00 en la factura INV-000008. Saldo pendiente: UYU 14.476,00.",
          object_type: "payment",
          object_id: "pay-3",
        }),
        makeNotification({
          id: "p4",
          event_type: "payment.voided",
          title: "Pago anulado",
          body: "Se anuló un pago de UYU 500,00 en la factura INV-000008. Saldo pendiente: UYU 14.976,00.",
          object_type: "payment",
          object_id: "pay-4",
        }),
      ],
    };
    apiFetchMock.mockResolvedValue(response);
    const user = userEvent.setup();
    renderWithProviders(<NotificationBell />);

    await user.click(await screen.findByRole("button", { name: /notifications/i }));
    for (const text of [
      "Payment recorded",
      "Payment voided",
      "Pago registrado",
      "Pago anulado",
      /Balance due: UYU 14,476\.00/,
      /Saldo pendiente: UYU 14\.476,00/,
    ]) {
      expect(await screen.findByText(text)).toBeInTheDocument();
    }
  });

  it("shows an empty message when there are no notifications at all", async () => {
    apiFetchMock.mockResolvedValue({ total: 0, unread_count: 0, items: [] });
    const user = userEvent.setup();
    renderWithProviders(<NotificationBell />);
    await waitFor(() => expect(apiFetchMock).toHaveBeenCalled());

    await user.click(screen.getByRole("button", { name: "Notifications" }));

    expect(await screen.findByText("You're all caught up.")).toBeInTheDocument();
  });

  it("shows a loading skeleton instead of the empty message while the fetch is in flight", async () => {
    // Phase UX4 regression: `items` starts null, and the pre-redesign
    // component treated null identically to "loaded, and it's empty" --
    // every open flashed "You're all caught up." before real data
    // arrived. A never-resolving promise keeps the component in its
    // loading state indefinitely so this is actually observable.
    apiFetchMock.mockImplementation(() => new Promise(() => {}));
    const user = userEvent.setup();
    renderWithProviders(<NotificationBell />);

    await user.click(screen.getByRole("button", { name: "Notifications" }));

    expect(screen.getByText("Loading notifications…")).toBeInTheDocument();
    expect(screen.queryByText("You're all caught up.")).not.toBeInTheDocument();
  });

  it("renders a relative timestamp for each notification", async () => {
    const recent = new Date(Date.now() - 5 * 60_000).toISOString();
    apiFetchMock.mockResolvedValue({
      total: 1,
      unread_count: 1,
      items: [makeNotification({ created_at: recent })],
    });
    const user = userEvent.setup();
    renderWithProviders(<NotificationBell />);
    await waitFor(() => expect(apiFetchMock).toHaveBeenCalled());

    await user.click(screen.getByRole("button", { name: "Notifications" }));

    expect(await screen.findByText("5m ago")).toBeInTheDocument();
  });

  it("renders the panel as a dialog with a close button", async () => {
    apiFetchMock.mockResolvedValue({ total: 0, unread_count: 0, items: [] });
    const user = userEvent.setup();
    renderWithProviders(<NotificationBell />);
    await waitFor(() => expect(apiFetchMock).toHaveBeenCalled());

    await user.click(screen.getByRole("button", { name: "Notifications" }));

    const panel = await screen.findByRole("dialog", { name: "Notifications" });
    expect(panel).toHaveClass("md:w-[400px]");
    await user.click(screen.getByRole("button", { name: "Close notifications" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("marks a notification read on click and decrements the badge", async () => {
    const initial: PaginatedNotificationsResponse = {
      total: 1,
      unread_count: 1,
      items: [makeNotification()],
    };
    apiFetchMock.mockImplementation((path: string) => {
      if (path.endsWith("/read")) {
        return Promise.resolve(makeNotification({ read_at: "2026-01-02T00:00:00Z" }));
      }
      return Promise.resolve(initial);
    });

    const user = userEvent.setup();
    renderWithProviders(<NotificationBell />);
    await screen.findByText("1");

    await user.click(screen.getByRole("button", { name: "Notifications" }));
    await user.click(await screen.findByText("Invoice created"));

    await waitFor(() => expect(screen.queryByText("1")).not.toBeInTheDocument());
  });
});
