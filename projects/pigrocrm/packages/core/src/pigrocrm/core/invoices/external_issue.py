"""A proforma that an external invoicing system issued: what the CRM reads of it, and when it may
become the invoice that system numbered.

The write itself is `IssuedInvoiceImporter`'s, so a proforma consumed this way takes the same
register rules, counter and due item as an import. This module is the half that is about the
proforma: which rows may be consumed, and the declaration the import's checks run on.
"""

from dataclasses import dataclass
from uuid import UUID

from pigrocrm.core.errors import Conflict, ValidationFailed
from pigrocrm.core.invoices.checks import check_positive_total
from pigrocrm.core.invoices.constants import ENTITY
from pigrocrm.core.invoices.context import InvoiceContext
from pigrocrm.core.invoices.models import Invoice, InvoiceLine
from pigrocrm.core.invoices.schemas import (
    InvoiceExternalIssue,
    InvoiceImport,
    InvoiceLineImport,
)
from pigrocrm.core.labels import INVOICE_STATUS, label

# The states in which a proforma is still a proposal. `consumed` is the one that already
# became an invoice, whichever system numbered it.
EXTERNALLY_ISSUABLE = ("draft", "confirmed")


def check_externally_issuable(proforma: Invoice, lines: list[InvoiceLine]) -> None:
    """Whether this row may become an invoice issued elsewhere: a proforma not yet consumed,
    with lines and something to collect. Asked before the counter lock and again after the
    proforma's own row lock, so two requests on one proforma cannot both pass."""
    if proforma.type != "proforma":
        raise Conflict(
            ENTITY,
            "solo una proforma si segna come emessa altrove: una fattura ha gia' il suo numero",
            type=proforma.type,
            status=proforma.status,
        )
    if proforma.status not in EXTERNALLY_ISSUABLE:
        raise Conflict(
            ENTITY,
            f"una proforma in stato '{label(INVOICE_STATUS, proforma.status)}' e' gia' stata "
            "trasformata in fattura",
            status_current=proforma.status,
        )
    if not lines:
        raise ValidationFailed(
            ENTITY,
            "lines",
            "una proforma senza righe non si segna come emessa",
            expected="almeno una riga",
        )
    check_positive_total(proforma.total)


@dataclass(frozen=True)
class ProformaRead:
    """A proforma as one read of it shows it, with the declaration that read gives."""

    proforma: Invoice
    lines: list[InvoiceLine]
    declared: InvoiceImport


class ProformaSource:
    """The proforma `InvoiceService.issue_externally` was asked about, and what the person
    declared about it."""

    def __init__(self, proforma_id: UUID, data: InvoiceExternalIssue) -> None:
        self.proforma_id = proforma_id
        self.data = data

    def read(self, ctx: InvoiceContext, *, locked: bool) -> ProformaRead:
        """The proforma, checked, as the import's own input.

        Nothing is recomputed: the lines and the totals are the ones the proforma shows,
        declared to the import the way a document another system printed would be, so its
        checks (the lines add up to the taxable amount, the total is the taxable amount
        plus the VAT) hold the proforma to what it says. `locked` takes the row lock, which
        is only valid after the register's counter (`lock_counter`'s order)."""
        proforma = ctx.require_locked(self.proforma_id) if locked else ctx.require(self.proforma_id)
        lines = ctx.repo.lines(proforma.id)
        check_externally_issuable(proforma, lines)
        data = self.data
        declared = InvoiceImport(
            year=data.issue_date.year,
            number=data.number,
            issue_date=data.issue_date,
            # The date written on the proforma is what the person meant; otherwise the
            # import applies the customer's terms, as an emission does.
            due_date=data.due_date or proforma.due_date,
            customer_id=proforma.customer_id,
            deal_id=proforma.deal_id,
            memo=proforma.memo,
            accrual_from=proforma.accrual_from,
            accrual_to=proforma.accrual_to,
            lines=[
                InvoiceLineImport(
                    description=line.description,
                    quantity=line.quantity,
                    unit_of_measure=line.unit_of_measure,
                    unit_price=line.unit_price,
                    total_price=line.total_price,
                    vat_rate=line.vat_rate,
                    vat_nature=line.vat_nature,
                    legal_reference=line.legal_reference,
                )
                for line in lines
            ],
            taxable_amount=proforma.taxable_amount,
            vat_amount=proforma.vat_amount,
            stamp_duty=proforma.stamp_duty,
            total=proforma.total,
            withholding_amount=proforma.withholding_amount,
            split_payment=proforma.split_payment,
            transmitted_externally_at=data.transmitted_externally_at,
            pdf_source=data.pdf_source,
            internal_notes=(
                data.internal_notes if data.internal_notes is not None else proforma.internal_notes
            ),
        )
        return ProformaRead(proforma, lines, declared)
