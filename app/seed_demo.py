"""Seed a realistic Uruguayan demo organization (idempotent).

    python -m app.seed_demo

Creates, in one organization on the Pro plan:

* an **owner** demo user and a read-only **viewer** demo user
* a Uruguayan business profile (UYU, Spanish, RUT label, Montevideo time zone)
* customers (with structurally valid but fictional RUTs), products/services
* quotes in several lifecycle states
* fourteen invoices spread over ~6 months -- paid, pending and overdue, including
  a mixed-IVA invoice (22% / 10% / exempt) and one USD invoice. The four newest
  numbers (INV-000011..14) are older unpaid invoices that give the receivables
  aging report (Phase 35) something in every bucket: 31-60, 61-90 and 90+ days
  past due, and one with no due date at all
* an issued credit note, an issued debit note and a draft credit note against
  those invoices, and a second issued credit note that lands AFTER its
  invoice was paid in full (so that invoice is overpaid)
* the payments ledger (Phase 34): partial and split payments with real dates,
  alongside invoices marked paid in one step

Everything goes through the same service layer the API uses (numbering,
totals, per-line tax, customer snapshots, the credit-ceiling check, event
emission), so the demo data obeys the real business rules. Only presentation
fields that the services intentionally stamp with "now" (created_at, due
dates, paid_at) are back-dated afterwards, so dashboards show a believable
history instead of one burst of activity.

Idempotent: the identity rows (users, membership, subscription) are upserted,
and the documents are created only when the demo organization has no invoices
yet. Re-running it adds no rows (verified by comparing every table's row count
before and after). Run it only against a disposable or dedicated demo database.

Environment (optional):
    DEMO_USER_PASSWORD     owner password (default: demo12345 -- public, local use only)
    DEMO_VIEWER_PASSWORD   viewer password (default: viewer12345)

Nothing here is a real taxpayer: names are invented, e-mail addresses use
example.com, and the RUTs are fictional numbers whose check digit happens to
be valid, which is what the app's validator requires.
"""

from __future__ import annotations

import os
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.adjustment_note_type import AdjustmentNoteType
from app.billing.service import BillingService
from app.database import SessionLocal
from app.membership_role import MembershipRole
from app.models import (
    Customer,
    Invoice,
    Notification,
    NotificationPreference,
    Organization,
    OrganizationMember,
    Payment,
    Product,
    Quote,
    Subscription,
    User,
    init_db,
)
from app.org_time import get_organization_today
from app.payment_method import PaymentMethod
from app.payment_status import PaymentStatus
from app.product_type import ProductType
from app.quote_status import QuoteStatus
from app.schemas import (
    AdjustmentNoteLineItemCreate,
    CurrencyCode,
    InvoiceLineItemCreate,
    QuoteLineItemCreate,
)
from app.security import hash_password
from app.services.adjustment_notes import create_adjustment_note
from app.services.customers import create_customer_record
from app.services.invoices import create_invoice_record, update_invoice_payment_status_record
from app.services.payments import record_payment
from app.services.products import create_product_record
from app.services.quotes import create_quote_record, mark_quote_accepted_record
from app.uruguay_rut import compute_rut_check_digit

DEMO_USER_ID = "11111111-1111-1111-1111-111111111111"
DEMO_ORG_ID = "22222222-2222-2222-2222-222222222222"
DEMO_VIEWER_ID = "33333333-3333-3333-3333-333333333333"
DEMO_USER_EMAIL = "demo@example.com"
DEMO_VIEWER_EMAIL = "viewer@example.com"
DEFAULT_OWNER_PASSWORD = "demo12345"
DEFAULT_VIEWER_PASSWORD = "viewer12345"
DEMO_ORG_NAME = "Estudio Demo"

DEMO_PLAN_ID = "plan_pro"

IVA_BASIC = Decimal("0.22")
IVA_MINIMUM = Decimal("0.10")
IVA_EXEMPT = Decimal("0")


def _rut(first_eleven_digits: str) -> str:
    """A fictional RUT: 11 invented digits plus the real mod-11 check digit.

    Raises if the arithmetic yields no valid check digit for that base, so a
    typo here fails loudly instead of seeding an invalid identifier."""
    digit = compute_rut_check_digit(first_eleven_digits)
    if digit > 9:
        raise ValueError(f"No valid RUT check digit for base {first_eleven_digits}")
    return f"{first_eleven_digits}{digit}"


# --- identity ---------------------------------------------------------------


def _upsert_user(
    session: Session,
    *,
    user_id: str,
    email: str,
    password: str | None,
    force_password: bool,
) -> User:
    user = session.get(User, user_id)
    if user is None:
        user = User(
            id=user_id,
            email=email,
            hashed_password=hash_password(password or DEFAULT_OWNER_PASSWORD),
        )
        session.add(user)
    elif force_password and password:
        user.hashed_password = hash_password(password)
    # Verified so write actions that require a verified e-mail work in the demo.
    if user.email_verified_at is None:
        user.email_verified_at = datetime.now(timezone.utc)
    user.language = "es"
    return user


def _ensure_organization(session: Session) -> Organization:
    org = session.get(Organization, DEMO_ORG_ID)
    if org is None:
        org = Organization(id=DEMO_ORG_ID, name=DEMO_ORG_NAME)
        session.add(org)
    # Apply the Uruguayan profile only while the organization is still bare
    # (a fresh seed, or an org created by the previous minimal seed) -- never
    # overwrite a demo org someone has already customised.
    if org.tax_id is None:
        org.name = DEMO_ORG_NAME
        org.business_name = "Estudio Demo S.R.L."
        org.tax_id = _rut("21999001001")
        org.address = "Av. Ejemplo 1234, Montevideo"
        org.phone = "+598 2 000 0000"
        org.email = "contacto@example.com"
        org.language = "es"
        org.currency_code = "UYU"
        org.tax_label = "RUT"
        org.timezone = "America/Montevideo"
    return org


def _ensure_membership(
    session: Session, *, user_id: str, org_id: str, role: MembershipRole
) -> None:
    member = session.scalar(
        select(OrganizationMember).where(
            OrganizationMember.user_id == user_id,
            OrganizationMember.organization_id == org_id,
        )
    )
    if member is None:
        session.add(
            OrganizationMember(user_id=user_id, organization_id=org_id, role=role.value)
        )
    elif member.role != role.value:
        member.role = role.value


def _ensure_subscription(session: Session, org: Organization, owner: User) -> None:
    """Registration always gives an organization one Subscription; the
    entitlement layer (plan limits, analytics/forecasting gates) reads it."""
    has_subscription = session.scalar(
        select(func.count()).select_from(Subscription).where(Subscription.organization_id == org.id)
    )
    if not has_subscription:
        BillingService(session).create_subscription(org.id, DEMO_PLAN_ID, actor=owner)


def _ensure_quiet_notifications(session: Session, org_id: str, users: list[User]) -> None:
    """The demo users opt out of notification e-mail, so seeding never queues
    outbound mail jobs and a running worker has nothing to fail on."""
    for user in users:
        pref = session.scalar(
            select(NotificationPreference).where(
                NotificationPreference.user_id == user.id,
                NotificationPreference.organization_id == org_id,
            )
        )
        if pref is None:
            session.add(
                NotificationPreference(
                    user_id=user.id, organization_id=org_id, email_enabled=False
                )
            )
        else:
            pref.email_enabled = False


# --- documents ---------------------------------------------------------------


def _stamp(today: date, days_ago: int) -> datetime:
    return datetime.combine(today - timedelta(days=days_ago), time(10, 15), tzinfo=timezone.utc)


def _get_or_create_customer(
    session: Session, org: Organization, owner: User, *, name: str, email: str,
    phone: str, address: str, tax_id: str,
) -> Customer:
    existing = session.scalar(
        select(Customer).where(Customer.organization_id == org.id, Customer.name == name)
    )
    if existing is not None:
        return existing
    return create_customer_record(
        session, org.id, name, email, phone, address, tax_id, actor_user_id=owner.id
    )


def _seed_documents(session: Session, org: Organization, owner: User) -> dict[str, int]:
    today = get_organization_today(org)

    customers = {
        "teros": _get_or_create_customer(
            session, org, owner,
            name="Cafetería Los Teros S.R.L.", email="compras@example.com",
            phone="+598 2 111 1111", address="Bvar. Artigas 2100, Montevideo",
            tax_id=_rut("21999002001"),
        ),
        "plata": _get_or_create_customer(
            session, org, owner,
            name="Ferretería Del Plata S.A.", email="administracion@example.com",
            phone="+598 2 222 2222", address="Av. 8 de Octubre 3300, Montevideo",
            tax_id=_rut("21999007001"),
        ),
        "pocitos": _get_or_create_customer(
            session, org, owner,
            name="Clínica Veterinaria Pocitos", email="clinica@example.com",
            phone="+598 2 333 3333", address="Benito Blanco 900, Montevideo",
            tax_id=_rut("21999004001"),
        ),
        "arapey": _get_or_create_customer(
            session, org, owner,
            name="Estudio Contable Arapey", email="estudio@example.com",
            phone="+598 2 444 4444", address="Arapey 1500, Salto",
            tax_id=_rut("21999005001"),
        ),
        "rambla": _get_or_create_customer(
            session, org, owner,
            name="Hotel Rambla Sur S.A.", email="reservas@example.com",
            phone="+598 2 555 5555", address="Rambla República de México 5000, Montevideo",
            tax_id=_rut("21999006001"),
        ),
        # A final consumer with no RUT: the tax-id field is optional.
        "ana": _get_or_create_customer(
            session, org, owner,
            name="Ana Martínez", email="ana@example.com",
            phone="+598 99 000 000", address="Calle Ficticia 456, Montevideo", tax_id="",
        ),
    }

    # Catalog: description + default price + default IVA (a prefill, never
    # re-read by issued documents).
    catalog = [
        ("Mantenimiento web mensual", ProductType.service, "WEB-MNT", "6500.00", IVA_BASIC),
        ("Diseño de catálogo", ProductType.service, "DIS-CAT", "18000.00", IVA_BASIC),
        ("Viandas semanales", ProductType.product, "VIA-SEM", "3200.00", IVA_MINIMUM),
        ("Alojamiento corporativo (noche)", ProductType.service, "ALO-NOC", "4800.00", IVA_MINIMUM),
        ("Libro técnico", ProductType.product, "LIB-TEC", "2400.00", IVA_EXEMPT),
    ]
    existing_names = set(
        session.scalars(select(Product.name).where(Product.organization_id == org.id))
    )
    for name, type_, sku, price, tax in catalog:
        if name not in existing_names:
            create_product_record(
                session, org.id, name, "", type_, sku, Decimal(price),
                CurrencyCode.UYU, tax, actor_user_id=owner.id,
            )

    def line(description: str, qty: str, price: str, tax: Decimal) -> InvoiceLineItemCreate:
        return InvoiceLineItemCreate(
            description=description, quantity=Decimal(qty),
            unit_price=Decimal(price), tax_rate=tax,
        )

    def quote_line(description: str, qty: str, price: str, tax: Decimal) -> QuoteLineItemCreate:
        return QuoteLineItemCreate(
            description=description, quantity=Decimal(qty),
            unit_price=Decimal(price), tax_rate=tax,
        )

    # (key, customer, days_ago, due_in_days_from_created, status, currency, lines)
    # status: "paid" | "split" | "partial" | "pending". "paid" is the one-step
    # mark-paid (one ledger payment); "split" is paid in full through two dated
    # manual payments (a deposit and the balance); "partial" has one manual
    # payment and still owes the rest. A pending invoice whose due date has
    # passed is shown as overdue by the app -- status is derived at read time.
    # due_in_days_from_created may be None: an invoice with no due date.
    plan = [
        ("inv1", "teros", 165, 15, "paid", CurrencyCode.UYU, [
            line("Mantenimiento web mensual", "1", "6500.00", IVA_BASIC),
            line("Hosting anual", "1", "14400.00", IVA_BASIC),
        ]),
        ("inv2", "rambla", 138, 15, "paid", CurrencyCode.UYU, [
            line("Alojamiento corporativo (noche)", "3", "4800.00", IVA_MINIMUM),
            line("Desayunos", "3", "650.00", IVA_MINIMUM),
        ]),
        ("inv3", "plata", 110, 30, "paid", CurrencyCode.UYU, [
            line("Diseño de catálogo", "1", "18000.00", IVA_BASIC),
            line("Libro técnico", "1", "2400.00", IVA_EXEMPT),
        ]),
        ("inv4", "pocitos", 84, 30, "split", CurrencyCode.UYU, [
            line("Consultoría de sistemas", "10", "1200.00", IVA_BASIC),
        ]),
        ("inv5", "arapey", 58, 30, "paid", CurrencyCode.UYU, [
            line("Mantenimiento web mensual", "2", "6500.00", IVA_BASIC),
        ]),
        ("inv6", "teros", 41, 30, "pending", CurrencyCode.UYU, [   # overdue
            line("Viandas semanales", "4", "3200.00", IVA_MINIMUM),
        ]),
        ("inv7", "ana", 27, 7, "pending", CurrencyCode.UYU, [      # overdue
            line("Capacitación (hora)", "2", "2500.00", IVA_BASIC),
        ]),
        # The mixed-IVA showcase invoice: 22% + 10% + exempt on one document.
        ("hero", "rambla", 20, 30, "pending", CurrencyCode.UYU, [
            line("Consultoría fiscal", "1", "15000.00", IVA_BASIC),
            line("Almuerzo ejecutivo", "1", "8000.00", IVA_MINIMUM),
            line("Material impreso", "1", "2500.00", IVA_EXEMPT),
        ]),
        ("usd", "arapey", 9, 30, "pending", CurrencyCode.USD, [
            line("Consultoría internacional", "1", "1500.00", IVA_EXEMPT),
        ]),
        ("inv10", "plata", 3, 30, "pending", CurrencyCode.UYU, [
            line("Diseño de catálogo", "1", "18000.00", IVA_BASIC),
            line("Mantenimiento web mensual", "1", "6500.00", IVA_BASIC),
        ]),
        # Phase 35 -- older unpaid invoices so the aging report has a real spread.
        # Days past due as of the day you seed = days_ago - due_days.
        ("inv11", "plata", 150, 30, "partial", CurrencyCode.UYU, [   # 120 days past due: 90+
            line("Mantenimiento web mensual", "3", "6500.00", IVA_BASIC),
        ]),
        ("inv12", "pocitos", 105, 30, "pending", CurrencyCode.UYU, [   # 75 days past due: 61-90
            line("Consultoría de sistemas", "5", "1200.00", IVA_BASIC),
        ]),
        ("inv13", "teros", 85, 30, "pending", CurrencyCode.UYU, [   # 55 days past due: 31-60
            line("Viandas semanales", "6", "3200.00", IVA_MINIMUM),
        ]),
        ("inv14", "ana", 200, None, "pending", CurrencyCode.UYU, [   # no due date at all
            line("Capacitación (hora)", "3", "2500.00", IVA_BASIC),
        ]),
    ]

    invoices: dict[str, Invoice] = {}
    for key, customer_key, days_ago, due_days, status, currency, lines in plan:
        # Real invoice creation: allocates the number under a row lock,
        # computes totals per tax group, snapshots the customer, emits events.
        invoice = create_invoice_record(
            session, org.id, owner, customers[customer_key], currency, lines, Decimal("0"),
        )
        created = _stamp(today, days_ago)
        invoice.created_at = created
        invoice.due_date = None if due_days is None else created.date() + timedelta(days=due_days)
        session.commit()
        if status == "paid":
            update_invoice_payment_status_record(
                session, invoice, PaymentStatus.paid, actor_user_id=owner.id
            )
            invoice.paid_at = created + timedelta(days=due_days - 3)
            # Phase 34 -- "mark paid" now records a ledger payment dated today.
            # Back-date it with the invoice, so the demo's collected figures
            # fall in the month each invoice was paid, not all in this one.
            for payment in session.query(Payment).filter_by(invoice_id=invoice.id):
                payment.paid_on = invoice.paid_at.date()
            session.commit()
        elif status == "partial":
            # Phase 35 -- one 5,000 payment a few weeks after issue; the rest is
            # still owed, and long past due.
            record_payment(
                session, org.id, invoice.id,
                amount=Decimal("5000.00"), paid_on=created.date() + timedelta(days=25),
                method=PaymentMethod.bank_transfer, reference="TRF-19877",
                notes="Pago parcial", actor=owner,
            )
        elif status == "split":
            # Phase 34 -- paid in two real payments: a deposit just after the
            # invoice went out, and the balance a few days before it fell due.
            # paid_at follows the last payment's date, so nothing to back-date.
            deposit = (invoice.total / 2).quantize(Decimal("1"))
            record_payment(
                session, org.id, invoice.id,
                amount=deposit, paid_on=created.date() + timedelta(days=2),
                method=PaymentMethod.bank_transfer, reference="TRF-20310",
                notes="Anticipo del 50%", actor=owner,
            )
            record_payment(
                session, org.id, invoice.id,
                amount=invoice.total - deposit,
                paid_on=created.date() + timedelta(days=due_days - 3),
                method=PaymentMethod.cash, reference="REC-0457",
                notes="Saldo, pagado en el local", actor=owner,
            )
        invoices[key] = invoice

    # --- quotes: one draft, one sent, one accepted (ready to convert live) ---
    quote_plan = [
        ("draft", "plata", 2, 28, [quote_line("Diseño de catálogo", "1", "18000.00", IVA_BASIC)]),
        ("sent", "pocitos", 12, 18, [quote_line("Consultoría de sistemas", "6", "1200.00", IVA_BASIC)]),
        ("accepted", "teros", 9, 21, [
            quote_line("Viandas semanales", "8", "3200.00", IVA_MINIMUM),
            quote_line("Mantenimiento web mensual", "1", "6500.00", IVA_BASIC),
        ]),
    ]
    for state, customer_key, days_ago, valid_days, lines in quote_plan:
        quote = create_quote_record(
            session, org.id, owner, customers[customer_key], CurrencyCode.UYU, lines,
            Decimal("0"), expiry_date=today + timedelta(days=valid_days),
            notes="Validez de la oferta según fecha indicada.",
        )
        quote.created_at = _stamp(today, days_ago)
        quote.issue_date = today - timedelta(days=days_ago)
        if state in ("sent", "accepted"):
            quote.status = QuoteStatus.sent.value
        session.commit()
        if state == "accepted":
            mark_quote_accepted_record(session, quote, owner.id)

    # --- credit and debit notes against the mixed-IVA invoice ---------------
    hero = invoices["hero"]
    consulting_line = hero.line_items[0]
    create_adjustment_note(
        session, org.id,
        note_type=AdjustmentNoteType.credit,
        source_invoice_id=hero.id,
        line_items=[
            # Credits part of the 22% line. Tax rate is inherited from the
            # source line's historical snapshot, not re-supplied.
            AdjustmentNoteLineItemCreate(
                description=consulting_line.description,
                quantity=Decimal("1"),
                unit_price=Decimal("5000.00"),
                source_invoice_line_item_id=consulting_line.id,
            )
        ],
        reason="Bonificación parcial acordada con el cliente",
        current_user=owner,
        issue_immediately=True,
    )
    create_adjustment_note(
        session, org.id,
        note_type=AdjustmentNoteType.debit,
        source_invoice_id=hero.id,
        line_items=[
            AdjustmentNoteLineItemCreate(
                description="Gastos de envío de material impreso",
                quantity=Decimal("1"),
                unit_price=Decimal("800.00"),
                tax_rate=IVA_BASIC,
            )
        ],
        reason="Cargo adicional no incluido en la factura original",
        current_user=owner,
        issue_immediately=True,
    )
    # Phase 34 -- the hero invoice has been PARTLY paid: one bank transfer, dated
    # a few days ago. Original 29,600 - credits 6,100 + debit 976 = adjusted
    # 24,476, so 10,000 paid leaves 14,476 due. Invoice.total stays 29,600.
    record_payment(
        session, org.id, hero.id,
        amount=Decimal("10000.00"), paid_on=today - timedelta(days=6),
        method=PaymentMethod.bank_transfer, reference="TRF-20481",
        notes="Anticipo acordado", actor=owner,
    )

    # Phase 34 -- an OVERPAID invoice: inv5 was paid in full, and a credit note
    # is issued afterwards. Adjusted 15,860 - 2,440 = 13,420 against 15,860
    # paid, so the customer is owed 2,440 back. The app does not issue
    # refunds; it reports the position as "Overpaid".
    paid_early = invoices["inv5"]
    create_adjustment_note(
        session, org.id,
        note_type=AdjustmentNoteType.credit,
        source_invoice_id=paid_early.id,
        line_items=[
            AdjustmentNoteLineItemCreate(
                description=paid_early.line_items[0].description,
                quantity=Decimal("1"),
                unit_price=Decimal("2000.00"),
                source_invoice_line_item_id=paid_early.line_items[0].id,
            )
        ],
        reason="Bonificación por interrupción del servicio, posterior al pago",
        current_user=owner,
        issue_immediately=True,
    )

    # A draft credit note is economically inert until issued -- handy to show.
    overdue = invoices["inv6"]
    create_adjustment_note(
        session, org.id,
        note_type=AdjustmentNoteType.credit,
        source_invoice_id=overdue.id,
        line_items=[
            AdjustmentNoteLineItemCreate(
                description=overdue.line_items[0].description,
                quantity=Decimal("1"),
                unit_price=Decimal("1500.00"),
                source_invoice_line_item_id=overdue.line_items[0].id,
            )
        ],
        reason="Borrador pendiente de aprobación",
        current_user=owner,
        issue_immediately=False,
    )

    # Seeding fires the same events real use does. Mark them read so the
    # bell starts at zero and the *next* action (e.g. issuing a note live)
    # is the visible one.
    session.execute(
        update(Notification)
        .where(Notification.organization_id == org.id, Notification.read_at.is_(None))
        .values(read_at=datetime.now(timezone.utc))
    )
    session.commit()

    return {
        "customers": len(customers),
        "products": len(catalog),
        "quotes": len(quote_plan),
        "invoices": len(plan),
        "credit_notes": 3,
        "debit_notes": 1,
    }


# --- entry points ---------------------------------------------------------------


def seed(session: Session) -> dict[str, int] | None:
    """Idempotent. Returns a summary when documents were created, or None when
    the demo organization already holds data (nothing is changed then)."""
    owner_password = os.environ.get("DEMO_USER_PASSWORD")
    viewer_password = os.environ.get("DEMO_VIEWER_PASSWORD")

    owner = _upsert_user(
        session, user_id=DEMO_USER_ID, email=DEMO_USER_EMAIL,
        password=owner_password or DEFAULT_OWNER_PASSWORD, force_password=bool(owner_password),
    )
    viewer = _upsert_user(
        session, user_id=DEMO_VIEWER_ID, email=DEMO_VIEWER_EMAIL,
        password=viewer_password or DEFAULT_VIEWER_PASSWORD, force_password=bool(viewer_password),
    )
    org = _ensure_organization(session)
    session.flush()

    _ensure_membership(session, user_id=owner.id, org_id=org.id, role=MembershipRole.owner)
    _ensure_membership(session, user_id=viewer.id, org_id=org.id, role=MembershipRole.viewer)
    session.commit()

    _ensure_subscription(session, org, owner)
    _ensure_quiet_notifications(session, org.id, [owner, viewer])
    session.commit()

    already = session.scalar(
        select(func.count()).select_from(Invoice).where(Invoice.organization_id == org.id)
    )
    if already:
        return None
    return _seed_documents(session, org, owner)


def main() -> None:
    init_db()
    db = SessionLocal()
    try:
        summary = seed(db)
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

    if summary is None:
        print("Seed OK (demo documents already present -- left unchanged).")
    else:
        counts = ", ".join(f"{n} {k.replace('_', ' ')}" for k, n in summary.items())
        print(f"Seed OK. Created: {counts}.")

    owner_note = (
        "password from DEMO_USER_PASSWORD"
        if os.environ.get("DEMO_USER_PASSWORD")
        else f"password={DEFAULT_OWNER_PASSWORD}"
    )
    viewer_note = (
        "password from DEMO_VIEWER_PASSWORD"
        if os.environ.get("DEMO_VIEWER_PASSWORD")
        else f"password={DEFAULT_VIEWER_PASSWORD}"
    )
    print(f"Owner : email={DEMO_USER_EMAIL} {owner_note}")
    print(f"Viewer: email={DEMO_VIEWER_EMAIL} {viewer_note} (read-only)")


if __name__ == "__main__":
    main()
