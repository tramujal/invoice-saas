"use client";

import { useEffect, useId, type ReactNode } from "react";
import { createPortal } from "react-dom";

/** The modal frame shared by the record-payment and void-payment dialogs
 * (the same portal + Escape + backdrop pattern as PlanLimitReachedDialog).
 *
 * Mobile: the backdrop itself scrolls and the panel is capped to the
 * viewport height, so a tall form on a 320px-wide phone with the keyboard
 * open is still reachable. While `busy` (a request in flight) Escape is
 * ignored so a submit cannot be abandoned half-way. */
export function PaymentDialogShell({
  title,
  onClose,
  busy = false,
  children,
}: {
  title: string;
  onClose: () => void;
  busy?: boolean;
  children: ReactNode;
}) {
  const titleId = useId();

  useEffect(() => {
    function handleKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape" && !busy) {
        e.stopPropagation();
        onClose();
      }
    }
    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [busy, onClose]);

  // Rendered only after a click, never during server rendering, so the portal
  // can mount immediately. Mounting on the first render (rather than after a
  // "mounted" effect) matters: the dialogs focus their first field in their own
  // mount effect, which needs the field to exist by then.
  if (typeof document === "undefined") return null;

  return createPortal(
    <div className="fixed inset-0 z-50 flex animate-backdrop-in items-start justify-center overflow-y-auto bg-slate-900/40 p-4 sm:items-center">
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        className="my-auto max-h-[calc(100dvh-2rem)] w-full max-w-md animate-modal-in overflow-y-auto rounded-2xl border border-slate-200 bg-white p-4 shadow-xl sm:p-5"
      >
        <h2 id={titleId} className="text-base font-semibold text-slate-900">
          {title}
        </h2>
        {children}
      </div>
    </div>,
    document.body
  );
}
