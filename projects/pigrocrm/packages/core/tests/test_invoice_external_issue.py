"""A proforma that an external invoicing system issued (REB-1192): the register follows the
number that system gave, the proforma is consumed, and the invoice is a receivable."""

from datetime import timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from pigrocrm.core.activities.models import Activity
from pigrocrm.core.actor import Actor
from pigrocrm.core.db.clock import today_local
from pigrocrm.core.due_items.forecast import SALES_DRAFT
from pigrocrm.core.due_items.models import DueItem
from pigrocrm.core.errors import Conflict, PermissionDenied, ValidationFailed
from pigrocrm.core.invoices.models import Invoice, InvoiceCounter
from pigrocrm.core.invoices.schemas import (
    InvoiceCreate,
    InvoiceExternalIssue,
    InvoiceLineIn,
    InvoiceUpdate,
    PdfSource,
)
from pigrocrm.core.invoices.service import InvoiceService
from pigrocrm.core.organizations.models import Organization

ADMIN = Actor(id=None, type="system", role="admin")
TODAY = today_local()


def _customer(session: Session, **fields: object) -> UUID:
    values: dict[str, object] = dict(
        legal_name=f"Acme {uuid4()}",
        vat_number=f"{uuid4().int % 10**11:011d}",
        sdi_code="ABCDEFG",
        address="Corso Italia 5",
        postal_code="00100",
        city="Roma",
        province="RM",
        country="IT",
    )
    values.update(fields)
    customer = Organization(**values)
    session.add(customer)
    session.flush()
    return customer.id


def _svc(session: Session, tmp_path, *, pack_id: str | None = None) -> InvoiceService:  # noqa: ANN001
    """`InvoiceService` with the two profiles it reads already in place (copied from
    `test_invoice_import`: `conftest` is an ambiguous module name across the test roots)."""
    from pigrocrm.core.fiscal.repository import FiscalProfileRepository
    from pigrocrm.core.fiscal.schemas import FiscalProfileUpsert
    from pigrocrm.core.fiscal.service import FiscalProfileService
    from pigrocrm.core.legal_entities.repository import LegalEntityRepository
    from pigrocrm.core.legal_entities.schemas import LegalEntityUpsert
    from pigrocrm.core.legal_entities.service import LegalEntityService
    from pigrocrm.core.storage.local import LocalFileStorage

    LegalEntityService(session).upsert_default(
        LegalEntityUpsert(
            legal_name="Studio Rossi",
            vat_number="01234567890",
            tax_code="HMCRFT00A01H501K",
            address="Via Vittorio Veneto 12",
            postal_code="20124",
            city="Milano",
            province="MI",
            country="IT",
            email="mario@example.com",
        ),
        ADMIN,
    )
    legal_entity = LegalEntityRepository(session).default()
    assert legal_entity is not None
    if pack_id is not None:
        # The ordinary regime, the one that carries a withholding and a split payment.
        FiscalProfileService(session).upsert(FiscalProfileUpsert(pack_id=pack_id), ADMIN)
    elif FiscalProfileRepository(session).get(legal_entity.id) is None:
        FiscalProfileService(session).upsert(FiscalProfileUpsert(regime_code="RF19"), ADMIN)
    return InvoiceService(session, LocalFileStorage(tmp_path))


def _proforma(
    service: InvoiceService, customer_id: UUID, *, confirm: bool = False, **fields: object
) -> UUID:
    payload: dict[str, object] = {
        "customer_id": customer_id,
        "type": "proforma",
        "memo": "Consulenza novembre",
        "accrual_from": TODAY.replace(day=1),
        "accrual_to": TODAY,
        "purchase_order_number": "PO-77",
        "lines": [
            InvoiceLineIn(description="Consulenza", unit_price=Decimal("500.00"), quantity=3),
            InvoiceLineIn(
                description="Workshop",
                unit_price=Decimal("1000.00"),
                discount_percentage=Decimal("10.00"),
            ),
        ],
    }
    payload.update(fields)
    created = service.create(InvoiceCreate(**payload), ADMIN)  # type: ignore[arg-type]
    if confirm:
        service.confirm_proforma(created.id, ADMIN)
    return created.id


def _declared(number: int = 4, **fields: object) -> InvoiceExternalIssue:
    payload: dict[str, object] = {"number": number, "issue_date": TODAY}
    payload.update(fields)
    return InvoiceExternalIssue(**payload)  # type: ignore[arg-type]


def _counter(session: Session, service: InvoiceService, year: int) -> InvoiceCounter | None:
    legal_entity = service.legal_entity.resolve(None)
    return session.get(InvoiceCounter, (legal_entity.id, year))


def _kinds(session: Session, invoice_id: UUID) -> list[str]:
    return list(
        session.scalars(
            select(Activity.kind).where(
                Activity.entity_type == "invoice", Activity.entity_id == invoice_id
            )
        )
    )


@pytest.mark.parametrize("confirm", [False, True], ids=["draft", "confirmed"])
def test_a_proforma_becomes_the_invoice_the_other_system_numbered(
    db_session: Session, tmp_path, confirm: bool
) -> None:  # noqa: ANN001
    service = _svc(db_session, tmp_path)
    customer_id = _customer(db_session)
    proforma_id = _proforma(service, customer_id, confirm=confirm)
    before = service.get(proforma_id, ADMIN)
    forecast = db_session.scalars(
        select(DueItem).where(DueItem.source_kind == SALES_DRAFT, DueItem.state == "forecast")
    ).all()
    assert [item.source_id for item in forecast] == [proforma_id]

    read = service.issue_externally(proforma_id, _declared(4), ADMIN)

    assert (read.type, read.status, read.year, read.number) == ("invoice", "issued", TODAY.year, 4)
    assert read.issue_date == TODAY
    assert read.origin_proforma_id == proforma_id
    assert read.imported_from == "external"
    assert read.xml_hash_sha256 is None and read.pdf_document_id is None
    # Everything the proforma showed, as it showed it.
    assert (read.customer_id, read.memo, read.accrual_from, read.accrual_to) == (
        customer_id,
        "Consulenza novembre",
        before.accrual_from,
        before.accrual_to,
    )
    assert read.purchase_order_number == "PO-77"
    assert (read.taxable_amount, read.vat_amount, read.stamp_duty, read.total) == (
        before.taxable_amount,
        before.vat_amount,
        before.stamp_duty,
        before.total,
    )
    assert read.total == Decimal("2400.00")
    assert (read.net_receivable, read.withholding_amount) == (
        before.net_receivable,
        before.withholding_amount,
    )

    def shape(invoice_id: UUID) -> list[tuple[object, ...]]:
        return [
            (
                line.line_number,
                line.description,
                line.quantity,
                line.unit_price,
                line.discount_percentage,
                line.total_price,
                line.vat_nature,
            )
            for line in service.lines(invoice_id, ADMIN)
        ]

    assert shape(read.id) == shape(proforma_id)
    assert service.get(proforma_id, ADMIN).status == "consumed"

    counter = _counter(db_session, service, TODAY.year)
    assert counter is not None and counter.last_number == 4
    row = db_session.get(Invoice, read.id)
    assert row is not None and row.snapshot is not None

    # The invoice is a receivable and the proforma is no longer counted as still to invoice.
    (item,) = db_session.scalars(
        select(DueItem).where(DueItem.source_kind == "sales_invoice", DueItem.source_id == read.id)
    ).all()
    assert (item.state, item.amount) == ("expected", Decimal("2400.00"))
    assert (
        db_session.scalars(
            select(DueItem).where(DueItem.source_kind == SALES_DRAFT, DueItem.state == "forecast")
        ).all()
        == []
    )

    assert _kinds(db_session, read.id) == ["issued_externally"]
    assert "issued_externally" in _kinds(db_session, proforma_id)


def test_the_gaps_below_the_declared_number_are_reported_as_an_import_reports_them(
    db_session: Session, tmp_path
) -> None:  # noqa: ANN001
    service = _svc(db_session, tmp_path)
    proforma_id = _proforma(service, _customer(db_session), confirm=True)
    service.issue_externally(proforma_id, _declared(3), ADMIN)
    assert service.undeclared_gaps(TODAY.year) == [1, 2]


def test_the_due_date_is_the_declared_one_then_the_proformas_then_the_terms(
    db_session: Session, tmp_path
) -> None:  # noqa: ANN001
    service = _svc(db_session, tmp_path)
    customer_id = _customer(db_session)
    days = service.fiscal.snapshot().due_days

    by_terms = service.issue_externally(_proforma(service, customer_id), _declared(1), ADMIN)
    assert by_terms.due_date == service.ctx.due_date_from_terms(TODAY, customer_id, days)

    written = _proforma(service, customer_id)
    service.update(written, InvoiceUpdate(due_date=TODAY + timedelta(days=45)), ADMIN)
    assert service.issue_externally(written, _declared(2), ADMIN).due_date == TODAY + timedelta(
        days=45
    )

    declared = _proforma(service, customer_id)
    service.update(declared, InvoiceUpdate(due_date=TODAY + timedelta(days=45)), ADMIN)
    assert service.issue_externally(
        declared, _declared(3, due_date=TODAY + timedelta(days=10)), ADMIN
    ).due_date == TODAY + timedelta(days=10)


def test_the_issuers_pdf_and_the_transmission_date_are_recorded(
    db_session: Session, tmp_path
) -> None:  # noqa: ANN001
    from pigrocrm.core.config import get_settings
    from pigrocrm.core.documents.schemas import DocumentCreate
    from pigrocrm.core.documents.service import DocumentService

    service = _svc(db_session, tmp_path)
    customer_id = _customer(db_session)
    documents = DocumentService(db_session, service.storage, get_settings())
    document = documents.create(
        DocumentCreate(customer_id=customer_id, type="invoice", title="Fattura 4 (emittente)"),
        ADMIN,
    )
    documents.add_version(document.id, b"%PDF-1.4 fake", "application/pdf", ADMIN)

    read = service.issue_externally(
        _proforma(service, customer_id),
        _declared(
            4,
            transmitted_externally_at=TODAY,
            pdf_source=PdfSource(document_id=document.id),
            internal_notes="Emessa dal commercialista",
        ),
        ADMIN,
    )

    assert read.pdf_document_id == document.id
    assert read.transmitted_externally_at == TODAY
    assert read.internal_notes == "Emessa dal commercialista"


def test_a_consumed_proforma_and_an_invoice_are_refused(db_session: Session, tmp_path) -> None:  # noqa: ANN001
    service = _svc(db_session, tmp_path)
    customer_id = _customer(db_session)
    proforma_id = _proforma(service, customer_id, confirm=True)
    issued = service.issue_externally(proforma_id, _declared(1), ADMIN)

    with pytest.raises(Conflict):
        service.issue_externally(proforma_id, _declared(2), ADMIN)
    with pytest.raises(Conflict):
        service.issue_externally(issued.id, _declared(2), ADMIN)
    draft = service.create(
        InvoiceCreate(
            customer_id=customer_id,
            lines=[InvoiceLineIn(description="Consulenza", unit_price=Decimal("100.00"))],
        ),
        ADMIN,
    )
    with pytest.raises(Conflict):
        service.issue_externally(draft.id, _declared(2), ADMIN)
    counter = _counter(db_session, service, TODAY.year)
    assert counter is not None and counter.last_number == 1


def test_a_proforma_without_lines_is_refused(db_session: Session, tmp_path) -> None:  # noqa: ANN001
    service = _svc(db_session, tmp_path)
    proforma_id = _proforma(service, _customer(db_session), lines=[])

    with pytest.raises(ValidationFailed) as refused:
        service.issue_externally(proforma_id, _declared(1), ADMIN)

    assert refused.value.details["field"] == "lines"
    assert service.get(proforma_id, ADMIN).status == "draft"


def test_a_number_already_in_the_register_is_a_conflict_and_nothing_is_consumed(
    db_session: Session, tmp_path
) -> None:  # noqa: ANN001
    service = _svc(db_session, tmp_path)
    customer_id = _customer(db_session)
    service.issue_externally(_proforma(service, customer_id), _declared(4), ADMIN)
    second = _proforma(service, customer_id, confirm=True)

    with pytest.raises(Conflict):
        service.issue_externally(second, _declared(4), ADMIN)

    assert service.get(second, ADMIN).status == "confirmed"
    assert (
        db_session.scalars(select(Invoice).where(Invoice.origin_proforma_id == second)).first()
        is None
    )
    counter = _counter(db_session, service, TODAY.year)
    assert counter is not None and counter.last_number == 4


def test_a_future_date_and_a_delivery_before_the_issue_are_refused(
    db_session: Session, tmp_path
) -> None:  # noqa: ANN001
    service = _svc(db_session, tmp_path)
    proforma_id = _proforma(service, _customer(db_session))

    with pytest.raises(ValidationFailed) as future:
        service.issue_externally(
            proforma_id, _declared(1, issue_date=TODAY + timedelta(days=1)), ADMIN
        )
    assert future.value.details["field"] == "issue_date"
    with pytest.raises(ValidationFailed) as early:
        service.issue_externally(
            proforma_id,
            _declared(1, issue_date=TODAY, transmitted_externally_at=TODAY - timedelta(days=1)),
            ADMIN,
        )
    assert early.value.details["field"] == "transmitted_externally_at"
    assert service.get(proforma_id, ADMIN).status == "draft"


def test_a_collaborator_cannot_mark_a_proforma_issued(db_session: Session, tmp_path) -> None:  # noqa: ANN001
    service = _svc(db_session, tmp_path)
    proforma_id = _proforma(service, _customer(db_session))

    with pytest.raises(PermissionDenied):
        service.issue_externally(
            proforma_id, _declared(1), Actor(id=None, type="user", role="collaborator")
        )


def test_a_withholding_and_a_split_payment_are_copied_from_the_proforma(
    db_session: Session, tmp_path
) -> None:  # noqa: ANN001
    service = _svc(db_session, tmp_path, pack_id="it-standard")
    withheld = _proforma(service, _customer(db_session, is_withholding_agent=True))
    split = _proforma(
        service,
        _customer(db_session, customer_kind="public_body", sdi_code="UFABCD"),
    )
    expected_withheld = service.get(withheld, ADMIN)
    expected_split = service.get(split, ADMIN)
    assert expected_withheld.withholding_amount > 0 and expected_split.split_payment

    first = service.issue_externally(withheld, _declared(1), ADMIN)
    second = service.issue_externally(split, _declared(2), ADMIN)

    row = db_session.get(Invoice, first.id)
    assert row is not None
    assert (row.withholding_amount, row.withholding_rate, row.net_receivable) == (
        expected_withheld.withholding_amount,
        Decimal("20.00"),
        expected_withheld.net_receivable,
    )
    assert row.net_receivable == row.total - row.withholding_amount
    assert (second.split_payment, second.net_receivable) == (True, expected_split.net_receivable)
    assert second.net_receivable == second.total - second.vat_amount
    # What is owed is the net, in the due item too.
    (item,) = db_session.scalars(
        select(DueItem).where(DueItem.source_kind == "sales_invoice", DueItem.source_id == first.id)
    ).all()
    assert item.amount == first.net_receivable


def test_a_date_in_a_closed_iva_period_is_refused_and_nothing_is_consumed(
    db_session: Session, tmp_path
) -> None:  # noqa: ANN001
    import calendar
    from datetime import UTC, date, datetime

    from pigrocrm.core.fiscal.models import IvaPeriodLock

    service = _svc(db_session, tmp_path)
    legal_entity = service.legal_entity.resolve(None)
    quarter = (TODAY.month - 1) // 3
    first_month = quarter * 3 + 1
    db_session.add(
        IvaPeriodLock(
            legal_entity_id=legal_entity.id,
            frequency="quarterly",
            year=TODAY.year,
            period_number=quarter + 1,
            period_start=date(TODAY.year, first_month, 1),
            period_end=date(
                TODAY.year, first_month + 2, calendar.monthrange(TODAY.year, first_month + 2)[1]
            ),
            closed_at=datetime.now(UTC),
        )
    )
    db_session.flush()
    proforma_id = _proforma(service, _customer(db_session), confirm=True)

    with pytest.raises(Conflict, match="chiuso"):
        service.issue_externally(proforma_id, _declared(1), ADMIN)

    assert service.get(proforma_id, ADMIN).status == "confirmed"
    counter = _counter(db_session, service, TODAY.year)
    assert counter is None or counter.last_number == 0
