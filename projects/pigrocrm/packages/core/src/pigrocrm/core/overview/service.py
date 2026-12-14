"""The read behind the company Home's «Panoramica» tab (brief 2026-11-30, REB-1181).

Composition: every count comes from the service or repository the page it links to already
uses (the sidebar's counts, the invoice list's filters, the contract's fee occurrences, the
commercial dashboard's predicates), and the one figure that did not exist, the approved monthly
reports still to invoice, is `collaborators.invoicing.reports_to_invoice`. The read is one
`REPEATABLE READ` transaction, like the dashboards, so the three blocks describe one instant.

A block follows its module (`registry.enabled_modules`) and a row follows what the caller may
read: an administrator-only row is `None` for anybody else, and a refusal never fails the whole
read, because the Home is opened by every role.
"""

from collections.abc import Callable
from collections.abc import Set as AbstractSet
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from pigrocrm.core.actor import Actor
from pigrocrm.core.analytics.service import AnalyticsService
from pigrocrm.core.collaborators.invoicing import reports_to_invoice
from pigrocrm.core.collaborators.models import REPORTING_STATES, Engagement, MonthlyReport
from pigrocrm.core.config import Settings, get_settings
from pigrocrm.core.contracts.fee_billing import FeeBillingService
from pigrocrm.core.contracts.repository import ContractRepository
from pigrocrm.core.dashboard.service import open_snapshot
from pigrocrm.core.db import today_local
from pigrocrm.core.db.clock import month_bounds
from pigrocrm.core.deals.repository import DealRepository
from pigrocrm.core.errors import AgentForbidden, PermissionDenied, ScopedAdmin
from pigrocrm.core.expense_notes.service import ExpenseNoteService
from pigrocrm.core.inbox.access import visible_to as inbox_visible_to
from pigrocrm.core.inbox.repository import InboxRepository
from pigrocrm.core.inbox.schemas import InboxListQuery
from pigrocrm.core.invoices.models import Invoice
from pigrocrm.core.invoices.waiting import proforma_waiting_for_invoice
from pigrocrm.core.money import round_money, sum_money
from pigrocrm.core.overview.schemas import (
    CountAmount,
    CountOptionalAmount,
    HomeOverview,
    ReportsToInvoiceRow,
    SalesBlock,
    ToDo,
    ToInvoice,
    UnbilledHours,
)
from pigrocrm.core.proposals.access import visible_to as proposals_visible_to
from pigrocrm.core.proposals.repository import ProposalRepository
from pigrocrm.core.reminders.detectors.deals import count_stale
from pigrocrm.core.reminders.preferences import ReminderSettings

# How far back the fee occurrences are looked for: a closed period nobody invoiced a year later
# is still money to bill. The window `FeeBillingService.occurrences` accepts is 800 days.
_FEE_LOOKBACK_DAYS = 365


def _readable[T](read: Callable[[], T]) -> T | None:
    """What `read` answers, or `None` when the caller may not read it."""
    try:
        return read()
    except (PermissionDenied, AgentForbidden, ScopedAdmin):
        return None


class HomeOverviewService:
    def __init__(
        self,
        session: Session,
        settings: Settings | None = None,
        modules: AbstractSet[str] | None = None,
        *,
        space_slug: str | None = None,
        registry_engine: Engine | None = None,
    ) -> None:
        """`modules` is what the space has on (`None`: every module); `space_slug` and
        `registry_engine` are what the live days report needs (`DaysReportService`)."""
        self.session = session
        self.settings = settings or get_settings()
        self.modules = modules
        self.space_slug = space_slug
        self.registry_engine = registry_engine

    def _on(self, *keys: str) -> bool:
        return self.modules is None or all(key in self.modules for key in keys)

    def get_home_overview(self, actor: Actor) -> HomeOverview:
        """The three blocks of the company Home. No period: every figure is today's."""
        calculated_at = open_snapshot(self.session)
        today = today_local(self.settings)
        return HomeOverview(
            to_do=self._to_do(actor),
            to_invoice=self._to_invoice(actor, today),
            sales=self._sales(today) if self._on("deals") else None,
            calculated_at=calculated_at,
        )

    # ---- «Da fare» --------------------------------------------------------------------------

    def _to_do(self, actor: Actor) -> ToDo:
        return ToDo(
            monthly_reports_to_approve=(
                _readable(lambda: self._reports_to_approve(actor))
                if self._on("collaborators")
                else None
            ),
            inbox_waiting=self._inbox_waiting(actor),
            proposals_pending=_readable(
                lambda: ProposalRepository(self.session).count_pending(proposals_visible_to(actor))
            ),
            expense_notes_waiting=(
                _readable(lambda: self._notes_to_approve(actor))
                if self._on("staff", "purchases")
                else None
            ),
        )

    def _reports_to_approve(self, actor: Actor) -> int:
        """The monthly reports a freelancer sent that still wait for a decision: requested and
        not yet approved by silence (`rules.counts_as_approved`), of an engagement that still
        reports. A draft engagement or one missing its client link waits for a person too, but
        on the engagements page, not here."""
        actor.require_admin("read_engagements")
        today = today_local(self.settings)
        return int(
            self.session.execute(
                select(func.count())
                .select_from(MonthlyReport)
                .join(Engagement, Engagement.id == MonthlyReport.engagement_id)
                .where(
                    Engagement.state.in_(REPORTING_STATES),
                    MonthlyReport.state == "requested",
                    MonthlyReport.tacit_on >= today,
                )
            ).scalar_one()
        )

    def _inbox_waiting(self, actor: Actor) -> int:
        """New and proposed items, as the sidebar adds them."""
        repo = InboxRepository(self.session)
        visible = inbox_visible_to(actor)
        new = repo.count(InboxListQuery(state="new"), visible)
        proposed = repo.count(InboxListQuery(state="proposed"), visible)
        return new + proposed

    def _notes_to_approve(self, actor: Actor) -> int | None:
        """The sidebar's count: an administrator's, who decides; for anybody else the summary
        counts their own notes, which are not waiting for them."""
        if not actor.can_administer:
            return None
        return ExpenseNoteService(self.session).summarize_expense_notes(actor).to_approve

    # ---- «Da fatturare» ---------------------------------------------------------------------

    def _to_invoice(self, actor: Actor, today: date) -> ToInvoice:
        return ToInvoice(
            confirmed_proformas=self._confirmed_proformas(),
            closed_period_fees=self._closed_period_fees(today) if self._on("contracts") else None,
            unbilled_hours=self._unbilled_hours(actor) if self._on("time") else None,
            reports_to_invoice=(
                _readable(lambda: self._reports_to_invoice(actor, today))
                if self._on("collaborators")
                else None
            ),
        )

    def _confirmed_proformas(self) -> CountAmount:
        # The reminder's own predicate: a draft proforma of a legal entity whose invoices another
        # system issues waits for «Segna come emessa» as a confirmed one waits for «Emetti».
        count, total = self.session.execute(
            select(func.count(), func.coalesce(func.sum(Invoice.total), 0)).where(
                proforma_waiting_for_invoice()
            )
        ).one()
        return CountAmount(count=int(count), amount=round_money(Decimal(total)))

    def _closed_period_fees(self, today: date) -> CountOptionalAmount:
        """The occurrences of an active contract's recurring fee whose period ended before today
        and that no draft, proforma or invoice bills (`FeeBillingService.occurrences`, the
        contract page's own read). A contract the CRM cannot bill a fee of (one in a currency
        other than the invoices', `billable` false) is not counted, as its page offers no
        «Fattura il canone» either; so every amount added is in the invoices' currency."""
        fees = FeeBillingService(self.session)
        amounts = []
        count = 0
        for contract in ContractRepository(self.session).list_active():
            if contract.status != "active":
                continue
            found = fees.occurrences(
                contract.id,
                date_from=today - timedelta(days=_FEE_LOOKBACK_DAYS),
                date_to=today,
            )
            if not found.billable:
                continue
            for occurrence in found.occurrences:
                if (
                    occurrence.state == "to_bill"
                    and occurrence.period_end is not None
                    and occurrence.period_end < today
                ):
                    count += 1
                    amounts.append(occurrence.amount)
        return CountOptionalAmount(count=count, amount=sum_money(amounts) if amounts else None)

    def _unbilled_hours(self, actor: Actor) -> UnbilledHours | None:
        """The hours billable and not on an invoice, valued at their own rates: the contract
        days of `days` are not this row's and are left out of the value; the approved brief has
        no row for them, as a company space keeps `days` off."""
        backlog = AnalyticsService(self.session).unbilled_backlog(actor, None, {"time"})
        if backlog.billable_uninvoiced_hours is None:
            return None
        return UnbilledHours(hours=backlog.billable_uninvoiced_hours, value=backlog.accrued_value)

    def _reports_to_invoice(self, actor: Actor, today: date) -> ReportsToInvoiceRow:
        actor.require_admin("read_engagements")
        found = reports_to_invoice(
            self.session,
            self.settings,
            actor,
            today,
            space_slug=self.space_slug,
            registry_engine=self.registry_engine,
        )
        return ReportsToInvoiceRow(count=found.count, amount=found.amount, unpriced=found.unpriced)

    # ---- «Vendite» --------------------------------------------------------------------------

    def _sales(self, today: date) -> SalesBlock:
        deals = DealRepository(self.session)
        first, last = month_bounds(today.year, today.month)
        open_count, open_value = deals.open_totals()
        closing_count, closing_value = deals.open_totals(first, last)
        won = deals.closed_in_period(first, last).model_dump()
        # The space's own ladder for `deal_stale` (its reminder preferences), else the catalogue's:
        # the first rung is the age at which the reminder fires.
        ladder = ReminderSettings.load(self.session).space().type("deal_stale").ladder
        stale_after = min(ladder.values())
        return SalesBlock(
            open_pipeline=CountAmount(count=open_count, amount=open_value),
            closing_this_month=CountAmount(count=closing_count, amount=closing_value),
            stale=count_stale(self.session, self.settings.timezone, today, stale_after),
            stale_after_days=stale_after,
            won_this_month=CountAmount(count=won["won"], amount=won["won_value"]),
        )
