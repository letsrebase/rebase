"""The approved monthly reports a client has not been invoiced for (company Home brief
2026-11-30, decision 4, REB-1181): `collaborators.invoicing.reports_to_invoice`.

A report counts when a person approved it or its tacit date has passed; it leaves the count when
an issued sales invoice of the engagement's deal or contract covers its month (accrual period, or
no period and issued in the month after); it is priced only by a daily rate in force on a daily
letter's contract.
"""

import datetime as dt
from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_engagement_forecasts import World
from test_engagement_monthly_reports import ADMIN, FakeDoor, _answer, _settings, _unit

from pigrocrm.core.collaborators import days_report
from pigrocrm.core.collaborators.days_report import DaysReportService
from pigrocrm.core.collaborators.invoicing import (
    LOOKBACK_MONTHS,
    ReportsToInvoice,
    reports_to_invoice,
)
from pigrocrm.core.collaborators.models import MonthlyReport
from pigrocrm.core.contracts.models import Contract, RateCard
from pigrocrm.core.engagements.service import SpaceUnreachable
from pigrocrm.core.invoices.models import InvoiceLine


@pytest.fixture(autouse=True)
def door(monkeypatch: pytest.MonkeyPatch) -> type[FakeDoor]:
    """The freelancer's space, answering what the test sets in `door.answer`."""
    FakeDoor.calls = []
    FakeDoor.answer = _answer()
    monkeypatch.setattr(days_report, "EngagementService", FakeDoor)
    monkeypatch.setattr(DaysReportService, "_check_owner", lambda *_: None)
    return FakeDoor


@pytest.fixture
def world(db_session: Session, seeded_deal_id: UUID) -> World:
    return World(db_session, seeded_deal_id)


def _report(
    world: World,
    engagement_id: UUID,
    *,
    state: str = "approved",
    tacit_offset: int = 7,
    month: dt.date | None = None,
) -> MonthlyReport:
    """The report of the world's billing month: `state`, and a tacit date `tacit_offset` days
    from today."""
    engagement = world.engagements.repo.get(engagement_id)
    assert engagement is not None
    decided = state == "approved"
    row = MonthlyReport(
        engagement_id=engagement_id,
        freelancer_id=engagement.freelancer_id,
        month=month or world.period_start,
        state=state,
        received_on=world.today - dt.timedelta(days=3),
        tacit_on=world.today + dt.timedelta(days=tacit_offset),
        decided_on=world.today if decided else None,
        held_dates=[],
    )
    world.session.add(row)
    world.session.flush()
    return row


def _contract(world: World, *, daily: str | None) -> Contract:
    contract = Contract(
        customer_id=world.client_id,
        title="Consulenza",
        start=world.period_start,
        renewal_type="none",
        termination_notice_days=30,
        billing_cadence="monthly",
        expense_policy={"kind": "not_reimbursable"},
        requires_prior_approval=False,
    )
    world.session.add(contract)
    world.session.flush()
    if daily is not None:
        world.session.add(
            RateCard(
                contract_id=contract.id,
                valid_from=world.period_start - dt.timedelta(days=62),
                type="daily",
                amount=Decimal(daily),
                unit="day",
            )
        )
        world.session.flush()
    return contract


def _read(world: World) -> ReportsToInvoice:
    return reports_to_invoice(
        world.session,
        _settings(),
        ADMIN,
        world.today,
        space_slug=None,
        registry_engine=object(),  # type: ignore[arg-type]
    )


def test_a_report_approved_by_a_person_counts(world: World) -> None:
    _report(world, world.engagement().id)
    assert _read(world) == ReportsToInvoice(count=1, amount=None, unpriced=1)


def test_a_report_counts_the_day_after_its_tacit_date_and_not_before(world: World) -> None:
    on_the_day = world.engagement()
    _report(world, on_the_day.id, state="requested", tacit_offset=0)
    assert _read(world).count == 0
    after = world.engagement()
    _report(world, after.id, state="requested", tacit_offset=-1)
    assert _read(world).count == 1


def test_a_report_nobody_approved_yet_is_left_out(world: World) -> None:
    _report(world, world.engagement().id, state="requested", tacit_offset=5)
    assert _read(world) == ReportsToInvoice(count=0, amount=None, unpriced=0)


def test_an_invoice_with_an_accrual_period_covering_the_month_takes_it_out(world: World) -> None:
    _report(world, world.engagement().id)
    world.client_invoice(period_covered=True)
    assert _read(world).count == 0


def test_an_invoice_of_the_next_month_with_no_period_takes_it_out(world: World) -> None:
    _report(world, world.engagement().id)
    invoice = world.client_invoice(period_covered=False)
    invoice.issue_date = world.period_end + dt.timedelta(days=1)
    world.session.flush()
    assert _read(world).count == 0


def test_an_invoice_of_another_client_leaves_it_in(world: World) -> None:
    from fakes.customer_fixtures import make_customer
    from fakes.invoice_fixtures import unpaid_invoice

    _report(world, world.engagement().id)
    other = unpaid_invoice(
        world.session,
        due=world.today,
        total=Decimal("100.00"),
        customer=make_customer(world.session),
    )
    other.deal_id = world.deal_id
    other.accrual_from, other.accrual_to = world.period_start, world.period_end
    world.session.flush()
    assert _read(world).count == 1


def _contract_engagement(world: World, contract: Contract, **overrides: Any) -> UUID:
    return world.engagement(deal_id=None, contract_id=contract.id, **overrides).id


def _worked(world: World, *quantities: str) -> list[Any]:
    """Work units on the first days of the billing month, one for each quantity."""
    return [
        _unit(world.period_start + dt.timedelta(days=index), quantity)
        for index, quantity in enumerate(quantities)
    ]


def test_a_month_is_priced_by_the_days_the_report_makes_payable_times_the_daily_rate(
    world: World, door: type[FakeDoor]
) -> None:
    door.answer = _answer(days=_worked(world, "1", "0.5"))
    engagement_id = _contract_engagement(world, _contract(world, daily="600.00"))
    _report(world, engagement_id)
    # Not the letter's planned days: what the freelancer worked and the report approved.
    assert _read(world) == ReportsToInvoice(count=1, amount=Decimal("900.00"), unpriced=0)


def test_a_held_day_is_not_priced(world: World, door: type[FakeDoor]) -> None:
    door.answer = _answer(days=_worked(world, "1", "1"))
    engagement_id = _contract_engagement(world, _contract(world, daily="600.00"))
    row = _report(world, engagement_id)
    row.held_dates = [world.period_start.isoformat()]
    row.objection = "Assente"
    world.session.flush()
    assert _read(world) == ReportsToInvoice(count=1, amount=Decimal("600.00"), unpriced=0)


def test_a_failing_live_read_leaves_the_month_unpriced_and_the_read_alive(
    world: World, door: type[FakeDoor]
) -> None:
    door.answer = SpaceUnreachable("down")
    _report(world, _contract_engagement(world, _contract(world, daily="600.00")))
    assert _read(world) == ReportsToInvoice(count=1, amount=None, unpriced=1)


def test_a_space_that_is_not_the_leads_space_prices_nothing(
    world: World, door: type[FakeDoor]
) -> None:
    door.answer = _answer(days=_worked(world, "1"))
    _report(world, _contract_engagement(world, _contract(world, daily="600.00")))
    found = reports_to_invoice(
        world.session,
        _settings(leads_space="elsewhere"),
        ADMIN,
        world.today,
        space_slug=None,
        registry_engine=object(),  # type: ignore[arg-type]
    )
    assert found == ReportsToInvoice(count=1, amount=None, unpriced=1)


def test_an_engagement_with_two_months_is_read_once(world: World, door: type[FakeDoor]) -> None:
    earlier = (world.period_start - dt.timedelta(days=1)).replace(day=1)
    door.answer = _answer(days=[*_worked(world, "1"), _unit(earlier, "2")])
    engagement_id = _contract_engagement(world, _contract(world, daily="600.00"), starts_on=earlier)
    _report(world, engagement_id)
    _report(world, engagement_id, month=earlier)
    assert _read(world) == ReportsToInvoice(count=2, amount=Decimal("1800.00"), unpriced=0)
    assert len(door.calls) == 1


def test_priced_and_unpriced_months_are_told_apart(world: World, door: type[FakeDoor]) -> None:
    door.answer = _answer(days=_worked(world, "1"))
    _report(world, _contract_engagement(world, _contract(world, daily="600.00")))
    _report(world, _contract_engagement(world, _contract(world, daily=None)))
    _report(world, world.engagement().id)
    assert _read(world) == ReportsToInvoice(count=3, amount=Decimal("600.00"), unpriced=2)


def test_an_hourly_letter_is_unpriced_even_with_a_daily_rate(
    world: World, door: type[FakeDoor]
) -> None:
    contract = _contract(world, daily="600.00")
    _report(world, _contract_engagement(world, contract, fee_unit="hour", fee=Decimal("60.00")))
    assert _read(world) == ReportsToInvoice(count=1, amount=None, unpriced=1)


def _fee_card(world: World, contract: Contract) -> RateCard:
    card = RateCard(
        contract_id=contract.id,
        valid_from=world.period_start - dt.timedelta(days=62),
        type="fixed_recurring",
        amount=Decimal("1000.00"),
        unit="month",
        delivery_period="monthly",
    )
    world.session.add(card)
    world.session.flush()
    return card


def _billed_on(world: World, card: RateCard) -> None:
    """An issued client invoice over the billing month, with no deal, whose one line is priced
    on `card`."""
    invoice = world.client_invoice(period_covered=True)
    invoice.deal_id = None
    world.session.add(
        InvoiceLine(
            invoice_id=invoice.id,
            line_number=1,
            description="Consulenza",
            quantity=Decimal("1"),
            unit_price=card.amount,
            total_price=card.amount,
            vat_rate=Decimal("22.00"),
            rate_card_id=card.id,
            period_start=world.period_start,
        )
    )
    world.session.flush()


def test_a_daily_rate_line_on_the_contract_takes_a_contract_only_month_out(world: World) -> None:
    """A space with no work days bills the client with the contract's own cards: an invoice line
    on its daily rate, over the month, is the invoice the month is billed on."""
    contract = _contract(world, daily="600.00")
    _report(world, _contract_engagement(world, contract))
    assert _read(world).count == 1
    card = world.session.scalars(select(RateCard).where(RateCard.contract_id == contract.id)).one()
    _billed_on(world, card)
    assert _read(world).count == 0


def test_a_fee_invoice_leaves_the_days_of_a_contract_priced_by_the_day(world: World) -> None:
    """The client pays the month's days on the daily rate and a fee on top: the fee's invoice
    does not bill the days."""
    contract = _contract(world, daily="600.00")
    _report(world, _contract_engagement(world, contract))
    _billed_on(world, _fee_card(world, contract))
    assert _read(world).count == 1


def test_a_fee_invoice_bills_the_month_of_a_contract_priced_by_fees_alone(world: World) -> None:
    contract = _contract(world, daily=None)
    _report(world, _contract_engagement(world, contract))
    _billed_on(world, _fee_card(world, contract))
    assert _read(world).count == 0


def test_an_engagement_no_invoice_could_pair_is_left_out(world: World) -> None:
    _report(world, world.engagement(deal_id=None, client_organization_id=world.client_id).id)
    assert _read(world) == ReportsToInvoice(count=0, amount=None, unpriced=0)


def test_a_month_older_than_the_lookback_is_left_out(world: World) -> None:
    old = world.period_start
    for _ in range(LOOKBACK_MONTHS):
        old = (old - dt.timedelta(days=1)).replace(day=1)
    _report(world, world.engagement(starts_on=old).id, month=old)
    assert _read(world).count == 0
