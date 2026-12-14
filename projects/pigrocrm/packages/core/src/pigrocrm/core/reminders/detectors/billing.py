"""The money that slips, part one: `invoice_overdue`, `invoice_not_transmitted`,
`proforma_not_invoiced` and `hours_unbilled` (spec 2026-10-26 §3.3, REB-767). The
contract-side types of the same group are in `billing_contracts.py`.

Recipients are the owner of the invoice's customer and, when it has one, of its deal
(`links.py`); for `hours_unbilled` the deal's owner and its customer's. Nothing is stored:
each type is recomputed on every pass, so a reminder goes when the invoice is paid, the
file is sent, the proforma is invoiced or the hours land on an issued invoice.

**`invoice_overdue`** is the receivables page's «scaduto» (`invoices/repository.py`
`_overdue_predicate`): an issued fattura, not paid, `due_date` strictly before today.
Due today is not late. The measure is the days past the due date.

**`invoice_not_transmitted`** applies where the space exports FatturaPA: at least one
legal entity whose fiscal profile is not the `non-it` pack. It leaves out what this CRM never
produced an XML for, the invoices of a legal entity that was abroad when they were issued (the
frozen snapshot's `tax.pack_id`, as `InvoiceArtifacts.frozen_abroad` reads it) and the
imported ones (`imported_from`). The measure is the days since `issue_date`, and what
clears it is `transmitted_externally_at`.

**`proforma_not_invoiced`**: a confirmed proforma, or a draft one of a legal entity whose invoices
another system issues (`invoice_issuer = 'external'`, aged from its creation day). A converted
one is `consumed`, a discarded one is soft-deleted. The model keeps no «confirmed on» column, so
the day is the one the activity log recorded `confirmed` for it (latest, in the installation's
zone), and the day it was created when the log has none.

**`hours_unbilled`**: billable hours on no line of an issued invoice, the definition of
`AnalyticsRepository.unbilled_backlog` (hours on a draft's lines are still unbilled). The
subject is the **deal**: hours are logged on a deal, its owner is who bills them, and one
reminder per deal is what a person can act on, where one per entry would be a flood and one
per customer would hide which deal. The measure is the age in days of the deal's oldest
unbilled entry.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, Date, and_, case, cast, exists, func, or_, select

from pigrocrm.core.activities.models import Activity
from pigrocrm.core.deals.models import Deal
from pigrocrm.core.due_items.models import DueItem
from pigrocrm.core.due_items.sales import join_sales_item, remaining_amount, still_owed
from pigrocrm.core.fiscal.models import FiscalProfile
from pigrocrm.core.fiscal.pack import PACK_NON_IT
from pigrocrm.core.invoices.models import Invoice, InvoiceLine
from pigrocrm.core.invoices.naming import number_complete
from pigrocrm.core.legal_entities.models import LegalEntity
from pigrocrm.core.mail import day_short, euro
from pigrocrm.core.reminders.catalogue import REMINDER_TYPES
from pigrocrm.core.reminders.detect import Detection, Detector, DetectorContext
from pigrocrm.core.reminders.detectors.links import LinkResolver, Links
from pigrocrm.core.reminders.detectors.text import (
    format_days,
    format_days_ago,
    format_entries,
    format_hours,
)
from pigrocrm.core.timetracking.models import TimeEntry

OVERDUE = REMINDER_TYPES["invoice_overdue"]
NOT_TRANSMITTED = REMINDER_TYPES["invoice_not_transmitted"]
PROFORMA = REMINDER_TYPES["proforma_not_invoiced"]
HOURS = REMINDER_TYPES["hours_unbilled"]


def _issued() -> tuple[ColumnElement[bool], ...]:
    """An issued, live fattura: the register's own rows."""
    return (Invoice.deleted_at.is_(None), Invoice.type == "invoice", Invoice.status == "issued")


def _local_day(column: Any, zone: str) -> ColumnElement[date]:
    """An instant as the day it is in the installation's zone (`db/clock.py`)."""
    return cast(func.timezone(zone, column), Date)


def _label(year: int | None, number: int | None) -> str:
    if year is not None and number is not None:
        return f"fattura {number_complete(year, number)}"
    return "invoice"


def _links(ctx: DetectorContext, invoice_ids: Iterable[UUID]) -> dict[UUID, Links]:
    ids = list(invoice_ids)
    resolver = LinkResolver(ctx.session)
    resolver.preload(invoices=ids)
    return {invoice_id: resolver.resolve(invoice_id=invoice_id) for invoice_id in ids}


def _who(links: Links) -> str:
    return f" · {links.customer_name}" if links.customer_name else ""


# How far back `invoice_not_transmitted` looks. An invoice issued longer ago than this with
# no transmission date was almost surely sent through the intermediary's own portal and
# never marked here: raising it forever would bury the ones that matter.
NOT_TRANSMITTED_LOOKBACK_DAYS = 180

_LIST = (
    Invoice.id,
    Invoice.year,
    Invoice.number,
    Invoice.total,
    Invoice.legal_entity_id,
    Invoice.customer_id,
    Invoice.issue_date,
    Invoice.due_date,
)


def detect_overdue(ctx: DetectorContext) -> list[Detection]:
    """Issued, unpaid invoices past their due date by at least `bound` days, never fewer
    than one: due today is not overdue."""
    cutoff = ctx.today - timedelta(days=max(ctx.bound(OVERDUE), 1))
    rows = ctx.session.execute(
        join_sales_item(
            select(
                Invoice.id,
                Invoice.year,
                Invoice.number,
                remaining_amount().label("remaining"),
                Invoice.legal_entity_id,
                Invoice.customer_id,
                Invoice.issue_date,
                DueItem.due_date,
            )
        )
        .where(
            *_issued(),
            still_owed(),
            DueItem.due_date.is_not(None),
            DueItem.due_date <= cutoff,
        )
        .order_by(DueItem.due_date, Invoice.id)
    ).all()
    links = _links(ctx, (row.id for row in rows))
    found: list[Detection] = []
    for row in rows:
        assert row.due_date is not None
        late = (ctx.today - row.due_date).days
        link = links[row.id]
        found.append(
            Detection(
                type="invoice_overdue",
                subject_id=row.id,
                measure=float(late),
                recipients=ctx.directory.recipients(link.owners, row.legal_entity_id),
                title=f"Incasso in ritardo: {_label(row.year, row.number)}",
                detail=(
                    f"{euro(row.remaining)} da incassare, scaduta il "
                    f"{day_short(row.due_date)} ({format_days_ago(late)}){_who(link)}"
                ),
                entity="invoice",
                entity_id=row.id,
                legal_entity_id=row.legal_entity_id,
                customer_id=row.customer_id,
            )
        )
    return found


def _exports_fatturapa(ctx: DetectorContext) -> bool:
    """Whether any azienda of the space issues under an Italian pack."""
    return bool(ctx.session.scalar(select(exists().where(FiscalProfile.pack_id != PACK_NON_IT))))


def detect_not_transmitted(ctx: DetectorContext) -> list[Detection]:
    """Issued invoices this CRM produced an XML for, not marked transmitted `bound` days
    after their issue date (never fewer than one) and not more than
    `NOT_TRANSMITTED_LOOKBACK_DAYS` ago. The snapshot is tested in SQL, never loaded."""
    cutoff = ctx.today - timedelta(days=max(ctx.bound(NOT_TRANSMITTED), 1))
    oldest = ctx.today - timedelta(days=NOT_TRANSMITTED_LOOKBACK_DAYS)
    abroad = func.coalesce(Invoice.snapshot["tax"]["pack_id"].as_string(), "") == PACK_NON_IT
    rows = ctx.session.execute(
        select(*_LIST)
        .where(
            *_issued(),
            Invoice.transmitted_externally_at.is_(None),
            Invoice.imported_from.is_(None),
            ~abroad,
            Invoice.issue_date.is_not(None),
            Invoice.issue_date <= cutoff,
            Invoice.issue_date >= oldest,
        )
        .order_by(Invoice.issue_date, Invoice.id)
    ).all()
    links = _links(ctx, (row.id for row in rows))
    found: list[Detection] = []
    for row in rows:
        assert row.issue_date is not None
        age = (ctx.today - row.issue_date).days
        link = links[row.id]
        found.append(
            Detection(
                type="invoice_not_transmitted",
                subject_id=row.id,
                measure=float(age),
                recipients=ctx.directory.recipients(link.owners, row.legal_entity_id),
                title=f"Fattura non trasmessa: {_label(row.year, row.number)}",
                detail=(
                    f"Emessa {day_short(row.issue_date)}, da {format_days(age)} "
                    f"il file non risulta consegnato all'intermediario{_who(link)}"
                ),
                entity="invoice",
                entity_id=row.id,
                legal_entity_id=row.legal_entity_id,
                customer_id=row.customer_id,
            )
        )
    return found


def detect_proforma(ctx: DetectorContext) -> list[Detection]:
    """Confirmed proformas `bound` days after the day they were confirmed (created, when
    the activity log has no confirmation), never fewer than one. A draft proforma of a legal
    entity whose invoices another system issues counts too, from the day it was created
    (REB-1195): nothing confirms it there, it waits for «Segna come emessa»."""
    cutoff = ctx.today - timedelta(days=max(ctx.bound(PROFORMA), 1))
    confirmed = (
        select(func.max(Activity.occurred_at))
        .where(
            Activity.entity_type == "invoice",
            Activity.entity_id == Invoice.id,
            Activity.kind == "confirmed",
        )
        .scalar_subquery()
    )
    created = _local_day(Invoice.created_at, ctx.timezone)
    since = case(
        (Invoice.status == "draft", created),
        else_=_local_day(func.coalesce(confirmed, Invoice.created_at), ctx.timezone),
    )
    issued_elsewhere = (
        select(LegalEntity.id).where(LegalEntity.invoice_issuer == "external").scalar_subquery()
    )
    rows = ctx.session.execute(
        select(Invoice, since.label("since"))
        .where(Invoice.deleted_at.is_(None), Invoice.type == "proforma")
        .where(
            or_(
                Invoice.status == "confirmed",
                and_(Invoice.status == "draft", Invoice.legal_entity_id.in_(issued_elsewhere)),
            )
        )
        .where(since <= cutoff)
        .order_by(since, Invoice.id)
    ).all()
    links = _links(ctx, (row[0].id for row in rows))
    found: list[Detection] = []
    for invoice, day in rows:
        age = (ctx.today - day).days
        link = links[invoice.id]
        what = f"proforma {invoice.reference}" if invoice.reference else "proforma"
        found.append(
            Detection(
                type="proforma_not_invoiced",
                subject_id=invoice.id,
                measure=float(age),
                recipients=ctx.directory.recipients(link.owners, invoice.legal_entity_id),
                title=f"Proforma da fatturare: {what}",
                detail=(
                    f"{euro(invoice.total)}, "
                    f"{'creata' if invoice.status == 'draft' else 'confermata'} {day_short(day)}: "
                    f"{format_days(age)} e non è ancora diventata una fattura{_who(link)}"
                ),
                entity="proforma",
                entity_id=invoice.id,
                legal_entity_id=invoice.legal_entity_id,
                customer_id=invoice.customer_id,
            )
        )
    return found


def detect_hours_unbilled(ctx: DetectorContext) -> list[Detection]:
    """Deals whose oldest billable entry on no issued invoice is at least `bound` days
    old, never fewer than one."""
    cutoff = ctx.today - timedelta(days=max(ctx.bound(HOURS), 1))
    on_issued = (
        select(InvoiceLine.id)
        .join(Invoice, Invoice.id == InvoiceLine.invoice_id)
        .where(InvoiceLine.id == TimeEntry.invoice_line_id, *_issued())
        .exists()
    )
    # An entry whose line this session cannot see at all is not unbilled either: an import
    # may bind a deal's hours to an invoice of another legal entity, and «no issued invoice
    # found» under the row policies must not read as «not yet invoiced» (the same guard as
    # `AnalyticsRepository.unbilled_backlog`).
    visible_line = select(InvoiceLine.id).where(InvoiceLine.id == TimeEntry.invoice_line_id)
    oldest = func.min(TimeEntry.date)
    rows = ctx.session.execute(
        select(Deal, oldest, func.sum(TimeEntry.hours), func.count(TimeEntry.id))
        .join(Deal, Deal.id == TimeEntry.deal_id)
        .where(
            TimeEntry.deleted_at.is_(None),
            TimeEntry.billable.is_(True),
            Deal.deleted_at.is_(None),
            or_(TimeEntry.invoice_line_id.is_(None), and_(visible_line.exists(), ~on_issued)),
        )
        .group_by(Deal.id)
        .having(oldest <= cutoff)
        .order_by(oldest, Deal.id)
    ).all()
    resolver = LinkResolver(ctx.session)
    resolver.preload(deals=(deal.id for deal, *_ in rows))
    found: list[Detection] = []
    for deal, first, hours, entries in rows:
        age = (ctx.today - first).days
        link = resolver.resolve(deal_id=deal.id)
        total = Decimal(hours)
        found.append(
            Detection(
                type="hours_unbilled",
                subject_id=deal.id,
                measure=float(age),
                recipients=ctx.directory.recipients(link.owners, deal.legal_entity_id),
                title=f"Ore da fatturare: {deal.name}",
                detail=(
                    f"{format_hours(total)} in {format_entries(entries)} "
                    "non sono su una fattura emessa, "
                    f"la più vecchia è del {day_short(first)} ({format_days(age)}){_who(link)}"
                ),
                entity="deal",
                entity_id=deal.id,
                legal_entity_id=deal.legal_entity_id,
                customer_id=deal.customer_id,
            )
        )
    return found


DETECTORS = (
    Detector(OVERDUE, detect_overdue),
    Detector(NOT_TRANSMITTED, detect_not_transmitted, applies=_exports_fatturapa),
    Detector(PROFORMA, detect_proforma),
    Detector(HOURS, detect_hours_unbilled),
)
