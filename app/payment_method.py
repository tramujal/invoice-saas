"""How a payment was received -- informational only (Phase 34).

A deliberately small closed list. It labels a ledger entry; it integrates
with nothing and drives no behaviour. Anything else is `other`, with the
free-text `reference` for detail.
"""

from enum import Enum


class PaymentMethod(str, Enum):
    cash = "cash"
    bank_transfer = "bank_transfer"
    card = "card"
    other = "other"
