"""Phase 35 -- the receivables report endpoints: access, plan gating, tenant
isolation, error shapes (EN/ES), and that /api/v1 gained nothing."""

from datetime import timedelta
from decimal import Decimal

import pytest

from app.main import app
from app.membership_role import MembershipRole
from tests.factories import (
    make_customer,
    make_member_in_org,
    make_org_with_owner,
    make_org_with_owner_on_plan,
)
from tests.receivables.helpers import days, invoice, note, pay, today_of


@pytest.fixture
def org(db_session):
    """An organization on a plan that includes Analytics."""
    return make_org_with_owner_on_plan(db_session, email="rr-owner@example.com", org_name="RR Co", analytics_enabled=True)


@pytest.fixture
def ana(db_session, org):
    return make_customer(db_session, org.organization, name="Ana", email="ana@example.com")


def base(org):
    return f"/organizations/{org.organization.id}/reports/receivables"


def seed_one(db_session, org, ana):
    inv = invoice(db_session, org, customer=ana, price="1000.00", due=days(40, org), issued=days(70, org))
    pay(db_session, org, inv, "250.00", days(10, org))
    return inv


# --- aging endpoint ---------------------------------------------------------------------


def test_aging_returns_buckets_totals_and_credits(client, db_session, org, ana):
    seed_one(db_session, org, ana)
    over = invoice(db_session, org, customer=ana, price="100.00", due=days(5, org), issued=days(30, org))
    pay(db_session, org, over, "100.00", days(3, org))
    note(db_session, org, over, "credit", "30.00")

    r = client.get(f"{base(org)}/aging", headers=org.auth_headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["as_of"] == today_of(org).isoformat()
    uyu = body["currencies"][0]
    assert uyu["currency_code"] == "UYU"
    row = uyu["customers"][0]
    assert row["customer_name"] == "Ana"
    assert [b["bucket"] for b in row["buckets"]] == [
        "not_yet_due", "overdue_1_30", "overdue_31_60", "overdue_61_90", "overdue_90_plus",
    ]
    by_bucket = {b["bucket"]: b for b in row["buckets"]}
    assert by_bucket["overdue_31_60"] == {"bucket": "overdue_31_60", "amount": "750.00", "invoice_count": 1}
    assert row["outstanding_total"] == "750.00"
    assert row["credits_total"] == "30.00"  # separate, never netted
    assert uyu["totals"]["outstanding_total"] == "750.00"
    assert uyu["totals"]["customer_id"] is None


def test_aging_filters_by_currency_and_as_of(client, db_session, org, ana):
    seed_one(db_session, org, ana)
    r = client.get(f"{base(org)}/aging?currency=USD", headers=org.auth_headers)
    assert r.status_code == 200 and r.json()["currencies"] == []
    past = (today_of(org) - timedelta(days=15)).isoformat()
    r = client.get(f"{base(org)}/aging?as_of={past}", headers=org.auth_headers)
    assert r.json()["currencies"][0]["totals"]["outstanding_total"] == "1000.00"  # before the payment
    assert client.get(f"{base(org)}/aging?currency=XXX", headers=org.auth_headers).status_code == 422


def test_a_future_as_of_is_a_localized_422(client, db_session, org, ana):
    future = (today_of(org) + timedelta(days=1)).isoformat()
    r = client.get(f"{base(org)}/aging?as_of={future}", headers=org.auth_headers)
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "invalid_report_date"
    assert "future" in r.json()["detail"]["message"]
    org.organization.language = "es"
    db_session.commit()
    r = client.get(f"{base(org)}/aging?as_of={future}", headers=org.auth_headers)
    assert "futura" in r.json()["detail"]["message"]


# --- access: permissions, plan, tenants -----------------------------------------------------


def test_aging_needs_the_analytics_plan_capability(client, db_session):
    free = make_org_with_owner(db_session, email="rr-free@example.com", org_name="Free Co")  # Free tier
    r = client.get(f"/organizations/{free.organization.id}/reports/receivables/aging", headers=free.auth_headers)
    assert r.status_code == 403
    assert r.json()["detail"]["code"] == "feature_not_available"
    assert r.json()["detail"]["feature"] == "analytics"


def test_a_viewer_can_read_both_reports(client, db_session, org, ana):
    seed_one(db_session, org, ana)
    viewer = make_member_in_org(db_session, org.organization, email="rr-viewer@example.com", role=MembershipRole.viewer)
    assert client.get(f"{base(org)}/aging", headers=viewer.auth_headers).status_code == 200
    r = client.get(f"{base(org)}/customers/{ana.id}/statement?currency=UYU", headers=viewer.auth_headers)
    assert r.status_code == 200


def test_a_non_member_is_refused_on_every_endpoint(client, db_session, org, ana):
    outsider = make_org_with_owner_on_plan(db_session, email="rr-out@example.com", org_name="Out Co", analytics_enabled=True)
    for path in (f"/aging", f"/customers/{ana.id}/statement?currency=UYU"):
        assert client.get(f"{base(org)}{path}", headers=outsider.auth_headers).status_code == 403


def test_another_tenants_customer_is_a_404_not_an_oracle(client, db_session, org, ana):
    other = make_org_with_owner_on_plan(db_session, email="rr-other@example.com", org_name="Other Co", analytics_enabled=True)
    stranger = make_customer(db_session, other.organization, name="Zed", email="z@example.com")
    r = client.get(f"{base(org)}/customers/{stranger.id}/statement?currency=UYU", headers=org.auth_headers)
    unknown = client.get(f"{base(org)}/customers/no-such/statement?currency=UYU", headers=org.auth_headers)
    assert r.status_code == unknown.status_code == 404
    assert r.json()["detail"]["code"] == "customer_not_found"
    assert r.json() == unknown.json()


def test_the_statement_does_not_need_the_analytics_plan(client, db_session):
    free = make_org_with_owner(db_session, email="rr-free2@example.com", org_name="Free2 Co")
    c = make_customer(db_session, free.organization, name="Ana", email="a@example.com")
    r = client.get(
        f"/organizations/{free.organization.id}/reports/receivables/customers/{c.id}/statement?currency=UYU",
        headers=free.auth_headers,
    )
    assert r.status_code == 200


def test_unauthenticated_requests_are_refused(client, org, ana):
    assert client.get(f"{base(org)}/aging").status_code in (401, 403)


# --- statement endpoint ---------------------------------------------------------------------


def test_statement_shape_and_values(client, db_session, org, ana):
    inv = seed_one(db_session, org, ana)
    df = days(90, org).isoformat()
    r = client.get(f"{base(org)}/customers/{ana.id}/statement?currency=UYU&date_from={df}", headers=org.auth_headers)
    assert r.status_code == 200, r.text
    s = r.json()
    assert (s["customer_name"], s["currency_code"]) == ("Ana", "UYU")
    assert s["opening_balance"] == "0.00"
    assert [l["kind"] for l in s["lines"]] == ["invoice", "payment"]
    assert s["lines"][0]["balance"] == "1000.00" and s["lines"][1]["balance"] == "750.00"
    assert s["lines"][0]["source_id"] == inv.id
    assert s["closing_balance"] == "750.00"
    assert s["aging"]["outstanding_total"] == "750.00"


def test_statement_requires_a_currency_and_validates_the_period(client, db_session, org, ana):
    assert client.get(f"{base(org)}/customers/{ana.id}/statement", headers=org.auth_headers).status_code == 422
    bad = client.get(
        f"{base(org)}/customers/{ana.id}/statement?currency=UYU&date_from={days(1, org)}&date_to={days(5, org)}",
        headers=org.auth_headers,
    )
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "invalid_statement_period"


# --- /api/v1 ------------------------------------------------------------------------------------


def test_api_v1_gained_no_receivables_routes():
    paths = [getattr(r, "path", "") for r in app.routes]
    assert not [p for p in paths if p.startswith("/api/v1") and ("receivable" in p or "aging" in p or "statement" in p)]
