"""Where a ledger payment came from (Phase 34).

  manual           -- a person deliberately recorded it ("record a payment").
                      This is real payment history; it is never silently
                      voided by anything.
  status_update    -- created by the legacy "mark invoice paid" action
                      (PATCH payment_status=paid, the AI assistant, API v1),
                      which now means "record a payment for the full
                      remaining balance". The matching "mark unpaid" may
                      void these, because it exists to undo exactly that.
  legacy_migration -- backfilled once from an invoice that was already
                      marked paid before the ledger existed. Its date may be
                      unknown (NULL), because no real date was ever stored.

The distinction exists so that "mark unpaid" can keep working for old-style
clients without ever destroying hand-entered payment history.
"""

from enum import Enum


class PaymentSource(str, Enum):
    manual = "manual"
    status_update = "status_update"
    legacy_migration = "legacy_migration"

    @property
    def undone_by_marking_unpaid(self) -> bool:
        """True for the sources the old paid/unpaid toggle is allowed to
        void. Manual payments are deliberate history and are not."""
        return self is not PaymentSource.manual
