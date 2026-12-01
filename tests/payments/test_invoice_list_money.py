"""Phase 34, pass 2 -- the internal invoice list carries each row's money
position (amount paid, balance due, adjusted total, overpaid) so the UI can
show what is still owed without one request per row.

The public /api/v1 list is deliberately NOT given these fields.
"""

from datetime import timedelta
from decimal import Decimal

import pytest

from app.membership_role import MembershipRole
from app.org_time import get_organization_today
from app.schemas import InvoiceLineItemCreate
from tests.factories import make_invoice, make_member_in_org, make_org_with_owner


def line(price):
    return InvoiceLineItemCreate(description="Service", quantity=Decimal("1"), unit_price=Decimal(price), tax_rate=Decimal("0"))


@pytest.fixture
def setup(db_session):
    owner = make_org_with_owner(db_session, email="list-money@example.com", org_name="List Money Co")
    return owner, get_organization_today(owner.organization)


def base(owner):
    return f"/organizations/{owner.organization.id}"


def pay(client, owner, invoice, amount, paid_on):
    r = client.post(
        f"{base(owner)}/invoices/{invoice.id}/payments",
        json={"amount": amount, "paid_on": paid_on.isoformat()},
        headers=owner.auth_headers,
    )
    assert r.status_code == 201, r.text
    return r.json()["payment"]


def note(client, owner, invoice, kind, price):
    created = client.post(
        f"{base(owner)}/invoices/{invoice.id}/adjustment-notes/{kind}",
        json={"line_items": [{"description": "Adj", "quantity": "1", "unit_price": price, "tax_rate": "0"}]},
        headers=owner.auth_headers,
    )
    assert created.status_code == 201, created.text
    issued = client.post(f"{base(owner)}/adjustment-notes/{created.json()['id']}/issue", headers=owner.auth_headers)
    assert issued.status_code == 200, issued.text


def rows(client, owner):
    r = client.get(f"{base(owner)}/invoices", headers=owner.auth_headers)
    assert r.status_code == 200, r.text
    return {row["id"]: row for row in r.json()["items"]}


def test_an_unpaid_invoice_owes_its_whole_total(client, db_session, setup):
    owner, _today = setup
    invoice = make_invoice(db_session, owner.organization, owner.user, line_items=[line("1000.00")])
    row = rows(client, owner)[invoice.id]
    assert row["total"] == "1000.00"
    assert row["adjusted_total"] == "1000.00"
    assert row["amount_paid"] == "0.00"
    assert row["balance_due"] == "1000.00"
    assert row["overpaid"] is False


def test_a_partial_payment_leaves_the_rest_due_without_touching_the_total(client, db_session, setup):
    owner, today = setup
    invoice = make_invoice(db_session, owner.organization, owner.user, line_items=[line("1000.00")])
    pay(client, owner, invoice, "400.00", today)
    row = rows(client, owner)[invoice.id]
    assert row["total"] == "1000.00"  # the invoice total is immutable
    assert row["amount_paid"] == "400.00"
    assert row["balance_due"] == "600.00"
    assert row["overpaid"] is False


def test_issued_notes_move_the_adjusted_total_and_balance(client, db_session, setup):
    owner, today = setup
    invoice = make_invoice(db_session, owner.organization, owner.user, line_items=[line("1000.00")])
    note(client, owner, invoice, "credit", "300.00")
    note(client, owner, invoice, "debit", "50.00")
    pay(client, owner, invoice, "200.00", today)
    row = rows(client, owner)[invoice.id]
    assert row["total"] == "1000.00"
    assert row["adjusted_total"] == "750.00"
    assert row["balance_due"] == "550.00"


def test_a_credit_note_after_full_payment_shows_a_negative_balance_and_overpaid(client, db_session, setup):
    owner, today = setup
    invoice = make_invoice(db_session, owner.organization, owner.user, line_items=[line("1000.00")])
    pay(client, owner, invoice, "1000.00", today)
    note(client, owner, invoice, "credit", "250.00")
    row = rows(client, owner)[invoice.id]
    assert row["adjusted_total"] == "750.00"
    assert row["amount_paid"] == "1000.00"
    assert row["balance_due"] == "-250.00"
    assert row["overpaid"] is True


def test_a_voided_payment_does_not_count(client, db_session, setup):
    owner, today = setup
    invoice = make_invoice(db_session, owner.organization, owner.user, line_items=[line("1000.00")])
    payment = pay(client, owner, invoice, "400.00", today - timedelta(days=1))
    client.post(
        f"{base(owner)}/invoices/{invoice.id}/payments/{payment['id']}/void",
        json={"reason": "typo"},
        headers=owner.auth_headers,
    )
    row = rows(client, owner)[invoice.id]
    assert row["amount_paid"] == "0.00"
    assert row["balance_due"] == "1000.00"


def test_every_row_of_a_page_gets_its_own_numbers(client, db_session, setup):
    owner, today = setup
    a = make_invoice(db_session, owner.organization, owner.user, line_items=[line("100.00")])
    b = make_invoice(db_session, owner.organization, owner.user, line_items=[line("200.00")])
    pay(client, owner, b, "50.00", today)
    found = rows(client, owner)
    assert found[a.id]["balance_due"] == "100.00"
    assert found[b.id]["balance_due"] == "150.00"


def test_an_empty_list_still_works(client, setup):
    owner, _today = setup
    r = client.get(f"{base(owner)}/invoices", headers=owner.auth_headers)
    assert r.status_code == 200
    assert r.json() == {"total": 0, "items": []}


def test_the_list_stays_readable_by_a_viewer_and_closed_to_outsiders(client, db_session, setup):
    owner, _today = setup
    invoice = make_invoice(db_session, owner.organization, owner.user, line_items=[line("100.00")])
    viewer = make_member_in_org(db_session, owner.organization, email="lv@example.com", role=MembershipRole.viewer)
    r = client.get(f"{base(owner)}/invoices", headers=viewer.auth_headers)
    assert r.status_code == 200
    assert r.json()["items"][0]["balance_due"] == "100.00"

    other = make_org_with_owner(db_session, email="other-list@example.com", org_name="Other Co")
    assert client.get(f"{base(owner)}/invoices", headers=other.auth_headers).status_code == 403
    assert invoice.id not in rows(client, other)


def test_public_v1_list_gained_no_money_fields(client, db_session):
    from app.api_key_permissions import ApiKeyPermission
    from app.services.organization_api_keys import create_api_key
    from tests.factories import make_org_with_owner_on_plan

    owner = make_org_with_owner_on_plan(db_session, email="v1-list@example.com", org_name="V1 List Co", max_api_keys=5)
    make_invoice(db_session, owner.organization, owner.user, line_items=[line("100.00")])
    _row, key = create_api_key(
        db_session, owner.organization.id, owner.user,
        name="ci", description="", permissions=frozenset({ApiKeyPermission.invoices_read}), expires_at=None,
    )
    body = client.get("/api/v1/invoices", headers={"Authorization": f"Bearer {key}"}).json()
    assert body["items"], "the v1 list should return the invoice"
    for new_field in ("amount_paid", "balance_due", "adjusted_total", "overpaid"):
        assert new_field not in body["items"][0], new_field
