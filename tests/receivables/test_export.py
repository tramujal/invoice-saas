"""Phase 35 -- the aging CSV and the statement PDF (endpoints and renderers).

CSV: exactly the screen's numbers, per currency, UTF-8 with BOM, localized
headers, correct escaping, and formula-injection protection against hostile
customer names. PDF: real content assertions, EN and ES, management-document
wording, no fiscal terms, user text escaped.
"""

import csv
import io
from datetime import timedelta
from decimal import Decimal

import pytest

from app.membership_role import MembershipRole
from app.receivables_export import neutralize_csv_text
from app.schemas import CurrencyCode
from tests.factories import (
    make_customer,
    make_member_in_org,
    make_org_with_owner,
    make_org_with_owner_on_plan,
)
from tests.pdf_text import pdf_text
from tests.receivables.helpers import days, invoice, note, pay, today_of


@pytest.fixture
def org(db_session):
    return make_org_with_owner_on_plan(db_session, email="exp-owner@example.com", org_name="Export Co", analytics_enabled=True)


def base(org):
    return f"/organizations/{org.organization.id}/reports/receivables"


def squash(text: str) -> str:
    return "".join(text.split())


def parse_csv(content: bytes):
    assert content.startswith(b"\xef\xbb\xbf"), "UTF-8 BOM expected so Excel reads accents"
    return list(csv.reader(io.StringIO(content.decode("utf-8-sig"))))


# --- CSV: shape --------------------------------------------------------------------------------


def test_csv_matches_the_screen_for_one_currency_with_a_total_row(client, db_session, org):
    ana = make_customer(db_session, org.organization, name="Ana", email="a@example.com")
    bob = make_customer(db_session, org.organization, name="Bob", email="b@example.com")
    invoice(db_session, org, customer=ana, price="100.00", due=days(5, org), issued=days(30, org))
    invoice(db_session, org, customer=ana, price="40.00", due=None, issued=days(30, org))
    over = invoice(db_session, org, customer=bob, price="50.00", due=days(5, org), issued=days(30, org))
    pay(db_session, org, over, "50.00", days(3, org))
    note(db_session, org, over, "credit", "15.00")

    r = client.get(f"{base(org)}/aging.csv?currency=UYU", headers=org.auth_headers)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert "charset=utf-8" in r.headers["content-type"]
    assert r.headers["content-disposition"] == f'attachment; filename="receivables-aging-UYU-{today_of(org).isoformat()}.csv"'

    rows = parse_csv(r.content)
    assert rows[0] == [
        "Customer", "Not yet due", "1-30 days past due", "31-60 days past due", "61-90 days past due",
        "90+ days past due", "No due date", "Total outstanding", "Open invoices", "Credits / overpaid",
    ]
    by_name = {row[0]: row for row in rows[1:]}
    assert by_name["Ana"] == ["Ana", "0.00", "100.00", "0.00", "0.00", "0.00", "40.00", "140.00", "2", "0.00"]
    assert by_name["Bob"] == ["Bob", "0.00", "0.00", "0.00", "0.00", "0.00", "0.00", "0.00", "0", "15.00"]
    assert rows[-1] == ["Total", "0.00", "100.00", "0.00", "0.00", "0.00", "40.00", "140.00", "2", "15.00"]


def test_csv_is_localized_in_spanish_and_the_language_can_be_chosen(client, db_session, org):
    ana = make_customer(db_session, org.organization, name="Ana", email="a@example.com")
    invoice(db_session, org, customer=ana, price="100.00", due=days(5, org), issued=days(30, org))
    r = client.get(f"{base(org)}/aging.csv?currency=UYU&language=es", headers=org.auth_headers)
    header = parse_csv(r.content)[0]
    assert header[0] == "Cliente" and header[1] == "Sin vencer" and header[-1] == "Créditos / pagado de más"
    assert header[2] == "Vencido 1-30 días"  # accents survive UTF-8 + BOM
    # default language = the organization's
    org.organization.language = "es"
    db_session.commit()
    assert parse_csv(client.get(f"{base(org)}/aging.csv?currency=UYU", headers=org.auth_headers).content)[0][0] == "Cliente"
    assert client.get(f"{base(org)}/aging.csv?language=fr", headers=org.auth_headers).status_code == 422


def test_csv_needs_a_currency_only_when_there_are_several(client, db_session, org):
    ana = make_customer(db_session, org.organization, name="Ana", email="a@example.com")
    invoice(db_session, org, customer=ana, price="100.00", currency=CurrencyCode.UYU, due=days(5, org), issued=days(30, org))
    assert client.get(f"{base(org)}/aging.csv", headers=org.auth_headers).status_code == 200  # only one
    invoice(db_session, org, customer=ana, price="9.00", currency=CurrencyCode.USD, due=days(5, org), issued=days(30, org))
    r = client.get(f"{base(org)}/aging.csv", headers=org.auth_headers)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "currency_required"
    usd = parse_csv(client.get(f"{base(org)}/aging.csv?currency=USD", headers=org.auth_headers).content)
    assert usd[-1][7] == "9.00"  # currencies are never summed into one file
    assert [row[0] for row in usd[1:-1]] == ["Ana"]


def test_an_empty_report_is_a_header_and_nothing_else(client, org):
    rows = parse_csv(client.get(f"{base(org)}/aging.csv", headers=org.auth_headers).content)
    assert len(rows) == 1 and rows[0][0] == "Customer"


def test_csv_follows_the_aging_permissions_and_plan(client, db_session, org):
    viewer = make_member_in_org(db_session, org.organization, email="exp-v@example.com", role=MembershipRole.viewer)
    assert client.get(f"{base(org)}/aging.csv", headers=viewer.auth_headers).status_code == 200
    free = make_org_with_owner(db_session, email="exp-free@example.com", org_name="Free Co")
    r = client.get(f"/organizations/{free.organization.id}/reports/receivables/aging.csv", headers=free.auth_headers)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "feature_not_available"
    outsider = make_org_with_owner_on_plan(db_session, email="exp-out@example.com", org_name="Out Co", analytics_enabled=True)
    assert client.get(f"{base(org)}/aging.csv", headers=outsider.auth_headers).status_code == 403


# --- CSV: escaping and injection ----------------------------------------------------------------


HOSTILE = [
    "=HYPERLINK(\"http://evil.example\",\"click\")",
    "+1+1",
    "-2+3",
    "@SUM(A1:A9)",
    "\t=1+1",
    "\r=1+1",
    " =1+1",
    "  \t+cmd|' /C calc'!A0",
]


@pytest.mark.parametrize("name", HOSTILE)
def test_hostile_customer_names_are_neutralized_in_the_export(client, db_session, org, name):
    c = make_customer(db_session, org.organization, name=name, email="h@example.com")
    invoice(db_session, org, customer=c, price="10.00", due=days(5, org), issued=days(30, org))
    rows = parse_csv(client.get(f"{base(org)}/aging.csv", headers=org.auth_headers).content)
    cell = rows[1][0]
    assert cell == "'" + name  # kept readable, but a spreadsheet reads it as text
    assert not cell.startswith(("=", "+", "-", "@", "\t", "\r"))
    assert rows[1][7] == "10.00"  # the numbers are untouched


def test_every_cell_of_the_export_is_safe(client, db_session, org):
    for i, name in enumerate(HOSTILE):
        c = make_customer(db_session, org.organization, name=name, email=f"h{i}@example.com")
        invoice(db_session, org, customer=c, price="10.00", due=days(5, org), issued=days(30, org))
    rows = parse_csv(client.get(f"{base(org)}/aging.csv", headers=org.auth_headers).content)
    for row in rows:
        for cell in row:
            probe = cell.lstrip(" \t\r\n")
            assert not (probe and probe[0] in "=+-@") or cell.startswith("'"), cell


def test_commas_quotes_and_newlines_in_names_are_quoted_not_broken(client, db_session, org):
    nasty = 'Smith, "Jr." & Sons\nLine two'
    c = make_customer(db_session, org.organization, name=nasty, email="s@example.com")
    invoice(db_session, org, customer=c, price="10.00", due=days(5, org), issued=days(30, org))
    r = client.get(f"{base(org)}/aging.csv", headers=org.auth_headers)
    rows = parse_csv(r.content)
    assert rows[1][0] == nasty  # round-trips exactly
    assert all(len(row) == 10 for row in rows)  # the row structure survived


def test_a_name_with_accents_and_emoji_round_trips(client, db_session, org):
    name = "Ñandú S.A. — Café ☕"
    c = make_customer(db_session, org.organization, name=name, email="n@example.com")
    invoice(db_session, org, customer=c, price="10.00", due=days(5, org), issued=days(30, org))
    assert parse_csv(client.get(f"{base(org)}/aging.csv", headers=org.auth_headers).content)[1][0] == name


@pytest.mark.parametrize(
    "value,expected",
    [("Acme", "Acme"), ("", ""), ("=1", "'=1"), ("+1", "'+1"), ("-1", "'-1"), ("@x", "'@x"),
     ("\tx", "'\tx"), ("\rx", "'\rx"), (" =x", "' =x"), ("a=b", "a=b"), ("1=1", "1=1"), ("'=1", "'=1")],
)
def test_neutralize_csv_text(value, expected):
    assert neutralize_csv_text(value) == expected


# --- PDF --------------------------------------------------------------------------------------------


def _statement_url(org, customer, extra=""):
    return f"{base(org)}/customers/{customer.id}/statement.pdf?currency=UYU{extra}"


def _scenario(db_session, org, name="Ana Martínez"):
    ana = make_customer(db_session, org.organization, name=name, email="ana@example.com", phone="+598 99 000 000")
    inv = invoice(db_session, org, customer=ana, price="1000.00", due=days(40, org), issued=days(70, org))
    note(db_session, org, inv, "credit", "100.00", issue_date=days(50, org), reason="Bonificación")
    pay(db_session, org, inv, "300.00", days(20, org), reference="TRF-777")
    return ana


def test_the_english_pdf_says_what_it_should(client, db_session, org):
    ana = _scenario(db_session, org)
    r = client.get(_statement_url(org, ana, f"&date_from={days(90, org)}&language=en"), headers=org.auth_headers)
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF")
    assert 'filename="statement-Ana-Mart-nez-UYU-' in r.headers["content-disposition"]  # ASCII-safe
    text = squash(pdf_text(r.content))
    for expected in [
        "STATEMENT OF ACCOUNT", "Export Co", "AnaMartínez", "UYU", "Opening balance", "Closing balance",
        "TRF-777", "Credit note", "Payment",
    ]:
        assert squash(expected) in text, expected
    assert "600.00" in text  # closing: 1000 - 100 (credit) - 300 (payment) = 600
    assert squash("Management document") in text
    assert squash("not a tax document") in text


def test_the_spanish_pdf_is_in_spanish(client, db_session, org):
    ana = _scenario(db_session, org)
    r = client.get(_statement_url(org, ana, f"&date_from={days(90, org)}&language=es"), headers=org.auth_headers)
    text = squash(pdf_text(r.content))
    for expected in ["ESTADO DE CUENTA", "Saldo anterior", "Saldo final", "Factura", "Nota de crédito", "Pago", "Antigüedad del saldo",
                     "Documento de gestión", "no es un documento tributario"]:
        assert squash(expected).lower() in text.lower(), expected
    assert "STATEMENT OF ACCOUNT" not in pdf_text(r.content)


def test_the_pdf_defaults_to_the_organizations_language(client, db_session, org):
    ana = _scenario(db_session, org)
    org.organization.language = "es"
    db_session.commit()
    text = squash(pdf_text(client.get(_statement_url(org, ana), headers=org.auth_headers).content))
    assert squash("ESTADO DE CUENTA") in text


def test_the_pdf_has_no_fiscal_content(client, db_session, org):
    ana = _scenario(db_session, org)
    for lang in ("en", "es"):
        pdf = client.get(_statement_url(org, ana, f"&language={lang}"), headers=org.auth_headers).content
        text = pdf_text(pdf)
        for term in ("DGI", "CFE", "CAE", "e-Factura", "e-Ticket", "QR", "firma", "signature", "Dirección General"):
            assert term.lower() not in text.lower(), (lang, term)
        assert b"/Subtype /Image" not in pdf  # no QR or any image at all


def test_markup_in_a_customer_name_is_printed_not_interpreted(client, db_session, org):
    ana = _scenario(db_session, org, name="Acme <b>&</b> <unclosed")
    r = client.get(_statement_url(org, ana), headers=org.auth_headers)
    assert r.status_code == 200
    assert squash("Acme <b>&</b> <unclosed") in squash(pdf_text(r.content))


def test_an_empty_period_still_produces_a_pdf(client, db_session, org):
    ana = make_customer(db_session, org.organization, name="Ana", email="a@example.com")
    r = client.get(_statement_url(org, ana, f"&language=en"), headers=org.auth_headers)
    assert r.status_code == 200
    assert squash("No activity in this period.") in squash(pdf_text(r.content))


def test_the_pdf_mentions_undated_payments_when_there_are_any(client, db_session, org):
    from app.models import Payment

    ana = make_customer(db_session, org.organization, name="Ana", email="a@example.com")
    inv = invoice(db_session, org, customer=ana, price="500.00", due=days(40, org), issued=days(70, org))
    p = pay(db_session, org, inv, "500.00", days(20, org))
    db_session.query(Payment).filter_by(id=p.id).update({"paid_on": None})
    db_session.commit()
    text = squash(pdf_text(client.get(_statement_url(org, ana, "&language=en"), headers=org.auth_headers).content))
    assert squash("have no recorded date") in text and "500.00" in text


def test_the_pdf_follows_statement_permissions_and_tenancy(client, db_session, org):
    ana = _scenario(db_session, org)
    viewer = make_member_in_org(db_session, org.organization, email="pdf-v@example.com", role=MembershipRole.viewer)
    assert client.get(_statement_url(org, ana), headers=viewer.auth_headers).status_code == 200
    other = make_org_with_owner(db_session, email="pdf-o@example.com", org_name="Other Co")
    assert client.get(_statement_url(org, ana), headers=other.auth_headers).status_code == 403
    stranger = make_customer(db_session, other.organization, name="Zed", email="z@example.com")
    assert client.get(_statement_url(org, stranger), headers=org.auth_headers).status_code == 404
    assert client.get(f"{base(org)}/customers/{ana.id}/statement.pdf", headers=org.auth_headers).status_code == 422  # currency


def test_existing_pdf_modules_do_not_know_about_the_statement_module():
    """The statement is its own module: the invoice, quote and note PDFs neither
    import it nor were changed to support it."""
    import app.adjustment_note_pdf as note_pdf
    import app.invoice_pdf as inv_pdf
    import app.quote_pdf as q_pdf

    for module in (inv_pdf, q_pdf, note_pdf):
        source = open(module.__file__, encoding="utf-8").read()
        assert "statement_pdf" not in source and "receivables" not in source
