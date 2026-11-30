"""Phase 34 -- the AI assistant's update_invoice_status tool (and so the
WhatsApp assistant, which executes the same tools) goes through the ledger:
"paid" records a payment for the remaining balance, and "unpaid" refuses to
erase payments somebody recorded by hand, with a clear 409 instead of a 500.
"""

import json
from decimal import Decimal

from app.ai.base import ToolInvocation
from app.assistant_action_status import AssistantActionStatus
from app.invoice_numbering import format_invoice_number
from app.models import AssistantAction, Payment
from app.org_time import get_organization_today
from app.payment_status import PaymentStatus
from app.services.payments import record_payment
from tests.factories import make_invoice, make_org_with_owner_on_plan


def _propose(client, owner, invoice, fake_ai_provider, new_status):
    fake_ai_provider.events = [
        ToolInvocation(
            name="update_invoice_status",
            arguments={
                "invoice_reference": format_invoice_number(invoice.invoice_number),
                "new_status": new_status,
            },
        )
    ]
    response = client.post(
        f"/organizations/{owner.organization.id}/assistant/chat",
        json={"message": f"mark this invoice {new_status}"},
        headers=owner.auth_headers,
    )
    assert response.status_code == 200, response.text
    events = [json.loads(line) for line in response.text.strip().splitlines() if line]
    return next(e for e in events if e["type"] == "action_proposal")


def _confirm(client, owner, proposal):
    return client.post(
        f"/organizations/{owner.organization.id}/assistant/actions/{proposal['proposal_id']}/confirm",
        headers=owner.auth_headers,
    )


def test_confirming_paid_records_a_payment_for_the_remaining_balance(client, db_session, fake_ai_provider):
    owner = make_org_with_owner_on_plan(db_session, ai_enabled=True, email="ai-pay1@example.com")
    invoice = make_invoice(db_session, owner.organization, owner.user)
    total = Decimal(invoice.total)

    response = _confirm(client, owner, _propose(client, owner, invoice, fake_ai_provider, "paid"))
    assert response.status_code == 200, response.text

    db_session.refresh(invoice)
    assert invoice.payment_status == PaymentStatus.paid.value
    payments = db_session.query(Payment).filter_by(invoice_id=invoice.id).all()
    assert [(p.source, p.amount) for p in payments] == [("status_update", total)]


def test_confirming_unpaid_on_hand_recorded_payments_is_a_clear_409(client, db_session, fake_ai_provider):
    owner = make_org_with_owner_on_plan(db_session, ai_enabled=True, email="ai-pay2@example.com")
    invoice = make_invoice(db_session, owner.organization, owner.user)
    record_payment(
        db_session, owner.organization.id, invoice.id,
        amount=Decimal(invoice.total), paid_on=get_organization_today(owner.organization), actor=owner.user,
    )
    assert invoice.payment_status == PaymentStatus.paid.value

    proposal = _propose(client, owner, invoice, fake_ai_provider, "pending")
    response = _confirm(client, owner, proposal)

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "payments_exist"
    assert response.json()["detail"]["message"]

    db_session.expire_all()
    assert invoice.payment_status == PaymentStatus.paid.value  # nothing was erased
    assert db_session.query(Payment).filter_by(invoice_id=invoice.id, status="recorded").count() == 1
    action = db_session.query(AssistantAction).filter_by(id=proposal["proposal_id"]).one()
    assert action.status == AssistantActionStatus.failed.value
    assert action.failure_code == "payments_exist"
