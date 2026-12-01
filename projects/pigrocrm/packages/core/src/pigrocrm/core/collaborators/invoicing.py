"""The approved monthly reports a client has not been invoiced for yet (company Home brief
2026-11-30, decision 4, `docs/design/2026-11-30-company-home-brief.md`; REB-1181).

A monthly «Rendiconto» counts when a person approved it or its tacit date passed with no decision
(`rules.counts_as_approved`, REB-1002), for an `active` or `concluded` engagement. It is still
to invoice to the client when no issued sales invoice of the engagement's deal or contract covers
its month, by the pairing rule the `on_collection` forecasts use
(`forecast.period_invoice_conditions`: the accrual period overlaps the month, or, with no
accrual period, the invoice was issued in the month after it), where a line on one of the
contract's rate cards also bills the contract: a daily or hourly card's line when one is in
force over the month, so a fee invoice of that month does not take the days out, and a fee
line when the contract is priced by fees alone. An engagement that rule cannot pair (no client,
or neither a deal nor a contract) is left out: no invoice could ever cover it, and the Home's
«Da fare» already counts it among the engagements waiting for a person. The months read are the
last `LOOKBACK_MONTHS`, so a forgotten month from years ago does not grow the read for ever.
Nothing here is written and
nothing is invented: a month is priced only when its engagement is a daily letter whose
client contract has a daily rate card in force on the month's first day
(the days payable in that month, as the engagement's page reads them live from the freelancer's
space, `days_report.DaysReportService`, times the card's amount); every other one, and every month
whose live read fails or is not available, is counted as `unpriced` rather than guessed at.
"""

import datetime as dt
from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from sqlalchemy import Engine, or_, select
from sqlalchemy.orm import Session

from pigrocrm.core.actor import Actor
from pigrocrm.core.collaborators import rules
from pigrocrm.core.collaborators.days_report import DaysReportService
from pigrocrm.core.collaborators.forecast import period_invoice_conditions
from pigrocrm.core.collaborators.models import REPORTING_STATES, Engagement, MonthlyReport
from pigrocrm.core.collaborators.repository import EngagementRepository
from pigrocrm.core.config import Settings
from pigrocrm.core.contracts.models import RateCard
from pigrocrm.core.db import today_local
from pigrocrm.core.errors import DomainError
from pigrocrm.core.invoices.models import Invoice
from pigrocrm.core.money import round_money, sum_money
from pigrocrm.core.organizations.models import Organization

# The months of reports read: a year, the window a client is still invoiced in.
LOOKBACK_MONTHS = 12


@dataclass(frozen=True)
class ReportsToInvoice:
    """`count` months to invoice, `unpriced` of them without a price, and the `amount` of the
    others (`None` when none is priced)."""

    count: int
    amount: Decimal | None
    unpriced: int


def reports_to_invoice(
    session: Session,
    settings: Settings,
    actor: Actor,
    today: dt.date | None = None,
    *,
    space_slug: str | None = None,
    registry_engine: Engine | None = None,
) -> ReportsToInvoice:
    """The approved monthly reports of the engagements the session may see whose month no sales
    invoice covers yet, with the amount of the ones a daily rate prices (module docstring).

    One live read of the days report per engagement, over all its uninvoiced months; it fails
    softly (those months are `unpriced`), because the Home must open when a freelancer's space
    does not answer."""
    today = today or today_local(settings)
    oldest = today.replace(day=1)
    for _ in range(LOOKBACK_MONTHS - 1):
        oldest = (oldest - dt.timedelta(days=1)).replace(day=1)
    rows = session.execute(
        select(MonthlyReport, Engagement)
        .join(Engagement, Engagement.id == MonthlyReport.engagement_id)
        .join(Organization, Organization.id == Engagement.freelancer_id)
        .where(
            Engagement.state.in_(REPORTING_STATES),
            Engagement.client_organization_id.is_not(None),
            or_(Engagement.deal_id.is_not(None), Engagement.contract_id.is_not(None)),
            MonthlyReport.month >= oldest,
            or_(MonthlyReport.state == "approved", MonthlyReport.tacit_on < today),
        )
        .order_by(Engagement.id, MonthlyReport.month)
    ).all()
    repo = EngagementRepository(session)
    reader = DaysReportService(
        session, settings, space_slug=space_slug, registry_engine=registry_engine
    )
    uninvoiced: dict[UUID, tuple[Engagement, list[dt.date]]] = {}
    for report, engagement in rows:
        period_start = max(report.month, engagement.starts_on)
        period_end = rules.next_month(report.month) - dt.timedelta(days=1)
        if engagement.ends_on is not None:
            period_end = min(period_end, engagement.ends_on)
        if period_end < period_start:
            continue
        covered = session.scalar(
            select(Invoice.id)
            .where(
                *period_invoice_conditions(
                    engagement, period_start, period_end, contract_rate_lines=True
                )
            )
            .limit(1)
        )
        if covered is None:
            uninvoiced.setdefault(engagement.id, (engagement, []))[1].append(report.month)
    amounts: list[Decimal] = []
    count = 0
    for engagement, months in uninvoiced.values():
        count += len(months)
        amounts.extend(_priced(session, repo, reader, actor, engagement, months))
    return ReportsToInvoice(
        count=count,
        amount=sum_money(amounts) if amounts else None,
        unpriced=count - len(amounts),
    )


def _priced(
    session: Session,
    repo: EngagementRepository,
    reader: DaysReportService,
    actor: Actor,
    engagement: Engagement,
    months: list[dt.date],
) -> list[Decimal]:
    """The amount of each month of `months` that can be priced: the days payable in it (the
    engagement page's live report) times the client contract's daily rate in force on the month's
    first day. A letter that is not a daily one, an engagement with no contract, a client the
    session may not see, a month with no daily rate and a failed or unavailable live read price
    nothing."""
    if engagement.fee_unit != "day" or engagement.contract_id is None:
        return []
    client = engagement.client_organization_id
    if client is not None and repo.visible_organization(client) is None:
        return []
    cards: dict[dt.date, RateCard] = {}
    for month in months:
        first = max(month, engagement.starts_on)
        card = session.scalars(
            select(RateCard)
            .where(
                RateCard.contract_id == engagement.contract_id,
                RateCard.type == "daily",
                RateCard.valid_from <= first,
                or_(RateCard.valid_to.is_(None), RateCard.valid_to >= first),
            )
            .order_by(RateCard.valid_from.desc())
            .limit(1)
        ).first()
        if card is not None:
            cards[month] = card
    if not cards:
        return []
    try:
        found = reader.report(
            engagement.id,
            actor,
            min(cards),
            rules.next_month(max(cards)) - dt.timedelta(days=1),
        )
    except DomainError:
        return []
    if not found.available:
        return []
    payable = {row.month: row.payable_quantity for row in found.months}
    return [
        round_money(payable[month] * card.amount)
        for month, card in cards.items()
        if month in payable
    ]
