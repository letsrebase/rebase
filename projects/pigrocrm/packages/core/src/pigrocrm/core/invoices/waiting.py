"""Which proformas are waiting to become an invoice: one predicate for the reminder
«Proforma non fatturata» and the Home's «Da fatturare» (REB-1195).

A confirmed proforma waits for «Emetti». For a legal entity whose invoices another system
issues nothing confirms a proforma, so a draft one waits too, for «Segna come emessa».
"""

from sqlalchemy import ColumnElement, and_, or_, select

from pigrocrm.core.invoices.models import Invoice
from pigrocrm.core.legal_entities.models import LegalEntity


def proforma_waiting_for_invoice() -> ColumnElement[bool]:
    """On `Invoice`: a live proforma, confirmed, or draft and of an `external` legal entity."""
    issued_elsewhere = (
        select(LegalEntity.id).where(LegalEntity.invoice_issuer == "external").scalar_subquery()
    )
    return and_(
        Invoice.deleted_at.is_(None),
        Invoice.type == "proforma",
        or_(
            Invoice.status == "confirmed",
            and_(Invoice.status == "draft", Invoice.legal_entity_id.in_(issued_elsewhere)),
        ),
    )
