"""The lifecycle of one payment in the ledger (Phase 34).

Deliberately minimal and one-way, like app.adjustment_note_status:

  recorded -> counts toward the invoice's amount_paid. A recorded payment
              is immutable: its amount, date, method and reference are never
              edited. A mistake is corrected by voiding it and recording a
              new one, which keeps an honest trail.
  void     -> retained forever for audit but economically inert again: it
              never counts toward amount_paid, collected figures, status
              derivation or analytics. Never deleted, never hidden.

There is no "pending" or "failed" state: this is a bookkeeping ledger of
money the business says it received, not a payment processor. Nothing here
moves money.
"""

from enum import Enum


class PaymentRecordStatus(str, Enum):
    recorded = "recorded"
    void = "void"

    @property
    def counts_toward_balance(self) -> bool:
        """The single predicate every derived money figure asks, so "which
        payments count" is decided in exactly one place rather than being
        re-spelled as `status == "recorded"` across analytics, reminders
        and the API."""
        return self is PaymentRecordStatus.recorded
