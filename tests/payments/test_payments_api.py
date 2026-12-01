"""Phase 34 -- the payments HTTP surface: contract, permissions, tenant
isolation, error shapes (EN/ES), and the compatibility of the old
"mark paid / mark unpaid" endpoints (internal PATCH and public API v1).
"""

from datetime import timedelta
from decimal import Decimal

import pytest

from app.membership_role import MembershipRole
from app.models import Payment
from app.org_time import get_organization_today
from app.schemas import InvoiceLineItemCreate
from tests.factories import make_invoice, make_member_in_org, make_org_with_owner


def line(price="1000.00"):
    return InvoiceLineItemCreate(description="Service", quantity=Decimal("1"), unit_price=Decimal(price), tax_rate=Decimal("0"))


@pytest.fixture
def setup(db_session):
    owner = make_org_with_owner(db_session, email="pay-api@example.com", org_name="Pay API Co")
    invoice = make_invoice(db_session, owner.organization, owner.user, line_items=[line("1000.00")])
    today = get_organization_today(owner.organization)
    return owner, invoice, today


def base(owner):
    return f"/organizations/{owner.organization.id}"


def pay_url(owner, invoice):
    return f"{base(owner)}/invoices/{invoice.id}/payments"


def post_payment(client, owner, invoice, amount, paid_on, **extra):
    return client.post(
        pay_url(owner, invoice),
        json={"amount": amount, "paid_on": paid_on.isoformat() if paid_on else None, **extra},
        headers=owner.auth_headers,
    )


# --- contract ---------------------------------------------------------------


def test_recording_a_payment_returns_the_payment_and_the_money_view(client, setup):
    owner, invoice, today = setup
    r = post_payment(client, owner, invoice, "400.00", today, method="bank_transfer", reference="tr-1", notes="n")
    assert r.status_code == 201, r.text
    body = r.json()

    payment = body["payment"]
    assert payment["amount"] == "400.00"
    assert payment["invoice_id"] == invoice.id
    assert payment["currency_code"] == invoice.currency_code
    assert payment["method"] == "bank_transfer"
    assert payment["status"] == "recorded"
    assert payment["source"] == "manual"
    assert payment["paid_on"] == today.isoformat()

    money = body["money"]
    assert money["original_total"] == "1000.00"
    assert money["adjusted_total"] == "1000.00"
    assert money["amount_paid"] == "400.00"
    assert money["balance_due"] == "600.00"
    assert money["overpaid"] is False
    assert money["recorded_payment_count"] == 1


def test_the_ledger_lists_every_payment_including_void_ones(client, setup):
    owner, invoice, today = setup
    # Ledger order is by payment date, so the two dates are distinct here.
    first = post_payment(client, owner, invoice, "100.00", today - timedelta(days=2)).json()["payment"]
    post_payment(client, owner, invoice, "200.00", today)
    client.post(f"{pay_url(owner, invoice)}/{first['id']}/void", json={"reason": "typo"}, headers=owner.auth_headers)

    r = client.get(pay_url(owner, invoice), headers=owner.auth_headers)
    assert r.status_code == 200
    body = r.json()
    assert [p["status"] for p in body["payments"]] == ["void", "recorded"]
    assert body["payments"][0]["void_reason"] == "typo"
    assert body["money"]["amount_paid"] == "200.00"
    assert body["money"]["balance_due"] == "800.00"


def test_voiding_returns_the_reopened_balance(client, setup):
    owner, invoice, today = setup
    payment = post_payment(client, owner, invoice, "1000.00", today).json()["payment"]
    r = client.post(f"{pay_url(owner, invoice)}/{payment['id']}/void", json={}, headers=owner.auth_headers)
    assert r.status_code == 200, r.text
    assert r.json()["payment"]["status"] == "void"
    assert r.json()["money"]["balance_due"] == "1000.00"


def test_voiding_needs_no_request_body(client, setup):
    owner, invoice, today = setup
    payment = post_payment(client, owner, invoice, "50.00", today).json()["payment"]
    r = client.post(f"{pay_url(owner, invoice)}/{payment['id']}/void", headers=owner.auth_headers)
    assert r.status_code == 200


def test_the_original_invoice_total_is_unchanged_in_the_invoice_resource(client, db_session, setup):
    owner, invoice, today = setup
    post_payment(client, owner, invoice, "1000.00", today)
    r = client.get(f"{base(owner)}/invoices/{invoice.id}", headers=owner.auth_headers)
    assert r.status_code == 200
    assert r.json()["total"] == "1000.00"
    assert r.json()["payment_status"] == "paid"  # the stored status follows the ledger


# --- errors: shape, status and language ------------------------------------------


def test_over_balance_is_a_409_with_a_structured_localized_error(client, setup):
    owner, invoice, today = setup
    r = post_payment(client, owner, invoice, "1000.01", today)
    assert r.status_code == 409
    detail = r.json()["detail"]
    assert detail["code"] == "payment_exceeds_balance"
    assert detail["balance_due"] == "1000.00"
    assert detail["requested"] == "1000.01"
    assert detail["currency_code"] == invoice.currency_code
    assert "1000.01" in detail["message"] and "1000.00" in detail["message"]


def test_the_error_message_follows_the_organizations_language(client, db_session, setup):
    owner, invoice, today = setup
    en = post_payment(client, owner, invoice, "2000.00", today).json()["detail"]["message"]

    owner.organization.language = "es"
    db_session.commit()
    es = post_payment(client, owner, invoice, "2000.00", today).json()["detail"]
    assert es["code"] == "payment_exceeds_balance"  # the code never changes
    assert es["message"] != en
    assert "saldo pendiente" in es["message"].lower()
    assert "balance due" in en.lower()


@pytest.mark.parametrize(
    ("payload", "code"),
    [
        ({"amount": "0.00"}, "invalid_payment_amount"),
        ({"amount": "-1.00"}, "invalid_payment_amount"),
        ({"amount": "1.005"}, "invalid_payment_amount"),
        ({"amount": "10.00", "currency_code": "UYU"}, "payment_currency_mismatch"),
        ({"amount": "10.00", "paid_on": None}, "payment_date_required"),
    ],
)
def test_malformed_payments_are_422_with_a_code(client, setup, payload, code):
    owner, invoice, today = setup
    body = {"paid_on": today.isoformat(), **payload}
    r = client.post(pay_url(owner, invoice), json=body, headers=owner.auth_headers)
    assert r.status_code == 422, r.text
    assert r.json()["detail"]["code"] == code
    assert r.json()["detail"]["message"]


def test_a_future_date_is_a_422(client, setup):
    owner, invoice, today = setup
    r = post_payment(client, owner, invoice, "10.00", today + timedelta(days=1))
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "payment_date_in_future"


def test_a_rejected_payment_stores_nothing(client, db_session, setup):
    owner, invoice, today = setup
    post_payment(client, owner, invoice, "5000.00", today)
    post_payment(client, owner, invoice, "-1", today)
    assert db_session.query(Payment).filter_by(invoice_id=invoice.id).count() == 0


def test_voiding_twice_is_a_409(client, setup):
    owner, invoice, today = setup
    payment = post_payment(client, owner, invoice, "10.00", today).json()["payment"]
    url = f"{pay_url(owner, invoice)}/{payment['id']}/void"
    assert client.post(url, json={}, headers=owner.auth_headers).status_code == 200
    r = client.post(url, json={}, headers=owner.auth_headers)
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "payment_already_void"


# --- permissions ------------------------------------------------------------------


def test_a_viewer_can_read_the_ledger_but_not_record_or_void(client, db_session, setup):
    owner, invoice, today = setup
    payment = post_payment(client, owner, invoice, "10.00", today).json()["payment"]
    viewer = make_member_in_org(db_session, owner.organization, email="v@example.com", role=MembershipRole.viewer)

    assert client.get(pay_url(owner, invoice), headers=viewer.auth_headers).status_code == 200
    assert client.post(
        pay_url(owner, invoice), json={"amount": "5.00", "paid_on": today.isoformat()}, headers=viewer.auth_headers
    ).status_code == 403
    assert client.post(
        f"{pay_url(owner, invoice)}/{payment['id']}/void", json={}, headers=viewer.auth_headers
    ).status_code == 403
    assert db_session.query(Payment).filter_by(invoice_id=invoice.id, status="recorded").count() == 1


def test_a_member_can_record_a_payment(client, db_session, setup):
    owner, invoice, today = setup
    member = make_member_in_org(db_session, owner.organization, email="m@example.com", role=MembershipRole.member)
    r = client.post(
        pay_url(owner, invoice), json={"amount": "5.00", "paid_on": today.isoformat()}, headers=member.auth_headers
    )
    assert r.status_code == 201, r.text


def test_unauthenticated_requests_are_rejected(client, setup):
    owner, invoice, today = setup
    assert client.get(pay_url(owner, invoice)).status_code in (401, 403)
    assert client.post(pay_url(owner, invoice), json={"amount": "1", "paid_on": today.isoformat()}).status_code in (401, 403)


# --- tenant isolation ----------------------------------------------------------------


def test_another_tenant_cannot_read_record_or_void(client, db_session, setup):
    owner, invoice, today = setup
    payment = post_payment(client, owner, invoice, "10.00", today).json()["payment"]
    stranger = make_org_with_owner(db_session, email="stranger-pay@example.com", org_name="Stranger Co")
    s_base = f"/organizations/{stranger.organization.id}/invoices/{invoice.id}/payments"

    # An invoice id that exists, but in someone else's organization: 404, not 403.
    assert client.get(s_base, headers=stranger.auth_headers).status_code == 404
    assert client.post(s_base, json={"amount": "1", "paid_on": today.isoformat()}, headers=stranger.auth_headers).status_code == 404
    assert client.post(f"{s_base}/{payment['id']}/void", json={}, headers=stranger.auth_headers).status_code == 404

    # Using the owner's organization path with the stranger's token: not a member -> 403.
    assert client.get(pay_url(owner, invoice), headers=stranger.auth_headers).status_code == 403
    assert db_session.query(Payment).filter_by(invoice_id=invoice.id, status="recorded").count() == 1


# --- the legacy status endpoints keep working -------------------------------------------


def test_the_invoice_patch_mark_paid_records_a_payment_for_the_remaining_balance(client, setup):
    owner, invoice, today = setup
    post_payment(client, owner, invoice, "300.00", today)

    r = client.patch(f"{base(owner)}/invoices/{invoice.id}", json={"payment_status": "paid"}, headers=owner.auth_headers)
    assert r.status_code == 200, r.text
    assert r.json()["payment_status"] == "paid"

    ledger = client.get(pay_url(owner, invoice), headers=owner.auth_headers).json()
    assert ledger["money"]["amount_paid"] == "1000.00"
    assert ledger["money"]["balance_due"] == "0.00"
    assert sorted(p["amount"] for p in ledger["payments"]) == ["300.00", "700.00"]
    assert {p["source"] for p in ledger["payments"]} == {"manual", "status_update"}


def test_the_invoice_patch_mark_unpaid_undoes_mark_paid(client, setup):
    owner, invoice, today = setup
    client.patch(f"{base(owner)}/invoices/{invoice.id}", json={"payment_status": "paid"}, headers=owner.auth_headers)
    r = client.patch(f"{base(owner)}/invoices/{invoice.id}", json={"payment_status": "pending"}, headers=owner.auth_headers)
    assert r.status_code == 200, r.text
    assert r.json()["payment_status"] == "pending"
    assert client.get(pay_url(owner, invoice), headers=owner.auth_headers).json()["money"]["balance_due"] == "1000.00"


def test_the_invoice_patch_refuses_to_erase_a_hand_recorded_payment(client, setup):
    owner, invoice, today = setup
    post_payment(client, owner, invoice, "1000.00", today)

    r = client.patch(f"{base(owner)}/invoices/{invoice.id}", json={"payment_status": "pending"}, headers=owner.auth_headers)
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "payments_exist"
    assert r.json()["detail"]["manual_payment_count"] == 1
    # nothing changed
    ledger = client.get(pay_url(owner, invoice), headers=owner.auth_headers).json()
    assert ledger["money"]["amount_paid"] == "1000.00"
    assert client.get(f"{base(owner)}/invoices/{invoice.id}", headers=owner.auth_headers).json()["payment_status"] == "paid"


def test_the_invoice_patch_viewer_still_cannot_change_status(client, db_session, setup):
    owner, invoice, today = setup
    viewer = make_member_in_org(db_session, owner.organization, email="v2@example.com", role=MembershipRole.viewer)
    r = client.patch(f"{base(owner)}/invoices/{invoice.id}", json={"payment_status": "paid"}, headers=viewer.auth_headers)
    assert r.status_code == 403
    assert db_session.query(Payment).filter_by(invoice_id=invoice.id).count() == 0


# --- public API v1: the contract is unchanged, with one additive 409 -----------------


@pytest.fixture
def v1(db_session):
    """An organization with a write-scoped API key, an unpaid 1000.00 invoice."""
    from app.api_key_permissions import ApiKeyPermission
    from app.services.organization_api_keys import create_api_key
    from tests.factories import make_org_with_owner_on_plan

    owner = make_org_with_owner_on_plan(db_session, email="v1-pay@example.com", org_name="V1 Pay Co", max_api_keys=5)
    invoice = make_invoice(db_session, owner.organization, owner.user, line_items=[line("1000.00")])
    _row, full_key = create_api_key(
        db_session, owner.organization.id, owner.user,
        name="ci", description="", permissions=frozenset({ApiKeyPermission.invoices_read, ApiKeyPermission.invoices_write}),
        expires_at=None,
    )
    return owner, invoice, {"Authorization": f"Bearer {full_key}"}, get_organization_today(owner.organization)


def test_v1_mark_paid_still_works_and_returns_the_same_shape(client, v1):
    owner, invoice, headers, today = v1
    r = client.patch(f"/api/v1/invoices/{invoice.id}", json={"payment_status": "paid"}, headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["payment_status"] == "paid"
    assert body["effective_payment_status"] == "paid"
    assert body["total"] == "1000.00"


def test_v1_mark_unpaid_still_undoes_mark_paid(client, v1):
    owner, invoice, headers, today = v1
    client.patch(f"/api/v1/invoices/{invoice.id}", json={"payment_status": "paid"}, headers=headers)
    r = client.patch(f"/api/v1/invoices/{invoice.id}", json={"payment_status": "pending"}, headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["payment_status"] == "pending"


def test_v1_responses_gained_no_new_fields(client, v1):
    """The public contract is untouched: the money view lives on the internal
    payments endpoints only. Nothing in a v1 invoice became wrong, so nothing
    was added to it."""
    owner, invoice, headers, today = v1
    body = client.get(f"/api/v1/invoices/{invoice.id}", headers=headers).json()
    for new_field in ("amount_paid", "balance_due", "adjusted_total", "overpaid", "payments", "money"):
        assert new_field not in body, new_field
    assert body["total"] == "1000.00"  # still the original, immutable total


def test_v1_mark_unpaid_with_hand_recorded_payments_is_a_documented_409(client, v1):
    owner, invoice, headers, today = v1
    post_payment(client, owner, invoice, "1000.00", today)  # recorded through the ledger, by hand

    r = client.patch(f"/api/v1/invoices/{invoice.id}", json={"payment_status": "pending"}, headers=headers)
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "payments_exist"
    assert client.get(f"/api/v1/invoices/{invoice.id}", headers=headers).json()["payment_status"] == "paid"


def test_v1_list_filter_by_payment_status_follows_the_ledger(client, db_session, v1):
    owner, invoice, headers, today = v1
    paid_ids = lambda: {i["id"] for i in client.get("/api/v1/invoices?payment_status=paid", headers=headers).json()["items"]}  # noqa: E731
    assert invoice.id not in paid_ids()
    post_payment(client, owner, invoice, "400.00", today)   # partial: still not paid
    assert invoice.id not in paid_ids()
    post_payment(client, owner, invoice, "600.00", today)   # settles it
    assert invoice.id in paid_ids()


# --- who recorded / voided (pass 2) --------------------------------------------------


def test_the_ledger_says_who_recorded_and_who_voided(client, db_session, setup):
    owner, invoice, today = setup
    other = make_member_in_org(db_session, owner.organization, email="cashier@example.com", role=MembershipRole.member)
    recorded = client.post(
        pay_url(owner, invoice),
        json={"amount": "100.00", "paid_on": today.isoformat()},
        headers=other.auth_headers,
    )
    assert recorded.status_code == 201, recorded.text
    assert recorded.json()["payment"]["created_by_email"] == "cashier@example.com"
    assert recorded.json()["payment"]["voided_by_email"] is None

    pid = recorded.json()["payment"]["id"]
    client.post(f"{pay_url(owner, invoice)}/{pid}/void", json={"reason": "wrong"}, headers=owner.auth_headers)
    row = client.get(pay_url(owner, invoice), headers=owner.auth_headers).json()["payments"][0]
    assert row["created_by_email"] == "cashier@example.com"
    assert row["voided_by_email"] == "pay-api@example.com"


def test_a_payment_with_no_known_author_has_no_email(client, db_session, setup):
    owner, invoice, today = setup
    from app.models import Payment as PaymentRow

    # a status_update/legacy style row with no user attached
    post_payment(client, owner, invoice, "50.00", today)
    row = db_session.query(PaymentRow).filter_by(invoice_id=invoice.id).one()
    row.created_by_user_id = None
    db_session.commit()
    body = client.get(pay_url(owner, invoice), headers=owner.auth_headers).json()
    assert body["payments"][0]["created_by_email"] is None
