"""`HomeOverview`: the three blocks of the company Home's «Panoramica» tab.

A block or a row is `None` when its module is off or the caller may not read it, never an error
for the whole read; the page draws what is present. The money figures of the Home are not here:
they come from `/api/cash/summary`.
"""

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field


class CountAmount(BaseModel):
    count: int
    amount: Decimal = Field(max_digits=12, decimal_places=2)


class CountOptionalAmount(BaseModel):
    count: int
    amount: Decimal | None = Field(
        description="`null` when no occurrence of the row has a price",
        max_digits=12,
        decimal_places=2,
    )


class UnbilledHours(BaseModel):
    hours: Decimal = Field(max_digits=8, decimal_places=2)
    value: Decimal = Field(max_digits=12, decimal_places=2)


class ReportsToInvoiceRow(BaseModel):
    count: int
    amount: Decimal | None = Field(
        description=(
            "Days times the daily rate in force over the months a daily rate prices; `null` "
            "when none is priced"
        ),
        max_digits=12,
        decimal_places=2,
    )
    unpriced: int = Field(
        description=(
            "Months with no price: no contract, no daily rate in force, an hourly or flat letter"
        )
    )


class ToDo(BaseModel):
    monthly_reports_to_approve: int | None = Field(
        description="The engagements waiting for a person (`/api/engagements/counts` `todo`)"
    )
    inbox_waiting: int | None = Field(description="Inbox items new or proposed: the sidebar count")
    proposals_pending: int | None
    expense_notes_waiting: int | None = Field(description="Notes to approve: the sidebar count")


class ToInvoice(BaseModel):
    confirmed_proformas: CountAmount | None
    closed_period_fees: CountOptionalAmount | None
    unbilled_hours: UnbilledHours | None
    reports_to_invoice: ReportsToInvoiceRow | None


class SalesBlock(BaseModel):
    open_pipeline: CountAmount
    closing_this_month: CountAmount
    stale: int = Field(description="Open deals with nothing on them for `stale_after_days` days")
    stale_after_days: int = Field(
        description="The age in days at which a deal is stale: the space's `deal_stale` reminder"
    )
    won_this_month: CountAmount


class HomeOverview(BaseModel):
    to_do: ToDo
    to_invoice: ToInvoice
    sales: SalesBlock | None = Field(description="`null` when the `deals` module is off")
    calculated_at: datetime
