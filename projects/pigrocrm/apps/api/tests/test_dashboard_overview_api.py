"""`GET /api/dashboard/overview`: the three blocks of the company Home (REB-1181, brief
`docs/design/2026-11-30-company-home-brief.md`).

The route takes `SnapshotSessionDep` like every dashboard; these tests drive it on the suite's own
rolled-back session (so the corpus can stay uncommitted) and replace only the step that asks
Postgres for `REPEATABLE READ`, which `test_dashboard_api.py` already pins for the dashboards and
which cannot start on a session whose transaction has begun. `test_the_overview_runs_in_a_snapshot
_transaction_of_its_own` runs the real thing on an empty space.
"""

import datetime as dt
from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session
from test_analytics_api import _log_hours, _seed_deal_and_user
from test_collaborators_api import _activate, _create, _freelancer
from test_inbox_api import INVOICE, _upload
from test_proposals_api import _contract, _customer, _document, _work_unit_body

from pigrocrm.core.actor import Actor
from pigrocrm.core.auth.schemas import UserCreate
from pigrocrm.core.auth.service import UserService
from pigrocrm.core.collaborators.models import MonthlyReport
from pigrocrm.core.db import session_factory, today_local
from pigrocrm.core.invoices.models import Invoice
from pigrocrm.core.legal_entities.repository import LegalEntityRepository
from pigrocrm.core.overview import service as overview_service
from pigrocrm.core.reminders.models import ReminderPreference
from pigrocrm.core.space_settings import SpaceSetting
from pigrocrm_api.deps import get_snapshot_session, invalidate_space_settings

PASSWORD = "supersegreta1"


@pytest.fixture
def overview(
    logged_in: TestClient, api_session: Session, monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    """The admin's client, with the overview reading the test's own session."""
    monkeypatch.setattr(overview_service, "open_snapshot", lambda _session: datetime.now(UTC))
    logged_in.app.dependency_overrides[get_snapshot_session] = lambda: api_session
    api_session.add(SpaceSetting(key="module_collaborators", value="true"))
    api_session.commit()
    invalidate_space_settings(None)
    try:
        yield logged_in
    finally:
        logged_in.app.dependency_overrides.pop(get_snapshot_session, None)
        invalidate_space_settings(None)


def _populate(client: TestClient, session: Session) -> dict[str, Any]:
    """Something behind every figure that a test can fill from here."""
    deal_id, user_id = _seed_deal_and_user(client)  # also seeds the pipeline stages
    _log_hours(client, deal_id, user_id)  # 4 h at 100: 400.00 billable and unbilled
    today = today_local()
    stages = {s["code"]: s["id"] for s in client.get("/api/pipeline-stages").json() if s["code"]}
    deal = client.patch(
        f"/api/deals/{deal_id}",
        json={
            "value_lines": [
                {"unit": "flat", "delivery_period": "one_off", "unit_price": "1000.00"}
            ],
            "expected_close_date": today.isoformat(),
        },
    )
    assert deal.status_code == 200, deal.text
    customer_id = deal.json()["customer_id"]
    won = client.post(
        "/api/deals",
        json={
            "name": "Vinto",
            "customer_id": customer_id,
            "value_lines": [{"unit": "flat", "delivery_period": "one_off", "unit_price": "250.00"}],
        },
    ).json()
    assert (
        client.patch(f"/api/deals/{won['id']}/stage", json={"stage_id": stages["won"]}).status_code
        == 200
    )

    # A confirmed proforma.
    entity = LegalEntityRepository(session).default()
    assert entity is not None
    session.add(
        Invoice(
            legal_entity_id=entity.id,
            customer_id=customer_id,
            type="proforma",
            status="confirmed",
            payment_status="unpaid",
            taxable_amount=Decimal("300.00"),
            vat_amount=Decimal("66.00"),
            stamp_duty=Decimal("0.00"),
            total=Decimal("366.00"),
            issue_date=today,
            memo="proforma",
            currency="EUR",
            custom_fields={},
        )
    )

    # One inbox item and one pending proposal.
    _upload(client, ("fattura.xml", INVOICE))
    contract_id = _contract(client, _customer(client))
    document_id = _document(client, contract_id=contract_id)
    proposed = client.post("/api/proposals", json=_work_unit_body(document_id, contract_id))
    assert proposed.status_code == 201, proposed.text

    # A draft engagement waiting for a person, and an approved report of last month nobody
    # invoiced yet.
    freelancer = _freelancer(session)
    first_of_month = today.replace(day=1)
    last_month = (first_of_month - dt.timedelta(days=1)).replace(day=1)
    made = _create(
        client,
        freelancer,
        starts_on=last_month.isoformat(),
        ends_on=(first_of_month - dt.timedelta(days=1)).isoformat(),
        deal_id=deal_id,
        payment_rule="fixed_term",
    )
    _activate(client, made["id"])
    session.add(
        MonthlyReport(
            engagement_id=made["id"],
            freelancer_id=freelancer.id,
            month=last_month,
            state="approved",
            received_on=first_of_month,
            tacit_on=first_of_month + dt.timedelta(days=9),
            decided_on=today,
            held_dates=[],
        )
    )
    # A report another freelancer sent this month, still waiting for a decision.
    other = _freelancer(session)
    waiting = _create(
        client,
        other,
        starts_on=last_month.isoformat(),
        ends_on=(first_of_month - dt.timedelta(days=1)).isoformat(),
        deal_id=deal_id,
        payment_rule="fixed_term",
    )
    _activate(client, waiting["id"])
    session.add(
        MonthlyReport(
            engagement_id=waiting["id"],
            freelancer_id=other.id,
            month=last_month,
            state="requested",
            received_on=first_of_month,
            tacit_on=today + dt.timedelta(days=5),
            held_dates=[],
        )
    )
    session.commit()
    return {"deal_id": deal_id}


def _get(client: TestClient) -> dict[str, Any]:
    response = client.get("/api/dashboard/overview")
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def test_every_block_is_filled_for_an_admin_of_a_company_space(
    overview: TestClient, api_session: Session
) -> None:
    _populate(overview, api_session)
    body = _get(overview)

    assert set(body) == {"to_do", "to_invoice", "sales", "calculated_at"}
    to_do, to_invoice, sales = body["to_do"], body["to_invoice"], body["sales"]
    # The reports waiting for a decision, not the engagements waiting for a person.
    assert to_do["monthly_reports_to_approve"] == 1
    assert to_do["inbox_waiting"] == 1
    assert to_do["proposals_pending"] == 1
    assert to_do["expense_notes_waiting"] == 0

    assert to_invoice["confirmed_proformas"] == {"count": 1, "amount": "366.00"}
    assert to_invoice["closed_period_fees"] == {"count": 0, "amount": None}
    assert to_invoice["unbilled_hours"] == {"hours": "4.00", "value": "400.00"}
    assert to_invoice["reports_to_invoice"] == {"count": 1, "amount": None, "unpriced": 1}

    assert sales["open_pipeline"] == {"count": 1, "amount": "1000.00"}
    assert sales["closing_this_month"] == {"count": 1, "amount": "1000.00"}
    assert sales["stale"] == 0
    assert sales["stale_after_days"] == 21  # the catalogue default: no space preference
    assert sales["won_this_month"] == {"count": 1, "amount": "250.00"}
    # Money is the server's string, never a number.
    assert isinstance(sales["open_pipeline"]["amount"], str)


def test_a_draft_proforma_counts_to_invoice_only_for_a_legal_entity_issued_elsewhere(
    overview: TestClient, api_session: Session
) -> None:
    """REB-1195: the reminder's own predicate, so the Home and «Proforma non fatturata» agree."""
    seeded = _populate(overview, api_session)
    entity = LegalEntityRepository(api_session).default()
    assert entity is not None
    customer_id = overview.get(f"/api/deals/{seeded['deal_id']}").json()["customer_id"]
    api_session.add(
        Invoice(
            legal_entity_id=entity.id,
            customer_id=customer_id,
            type="proforma",
            status="draft",
            payment_status="unpaid",
            taxable_amount=Decimal("100.00"),
            vat_amount=Decimal("0.00"),
            stamp_duty=Decimal("0.00"),
            total=Decimal("100.00"),
            currency="EUR",
            custom_fields={},
        )
    )
    api_session.commit()
    assert _get(overview)["to_invoice"]["confirmed_proformas"] == {"count": 1, "amount": "366.00"}

    entity.invoice_issuer = "external"
    api_session.commit()
    assert _get(overview)["to_invoice"]["confirmed_proformas"] == {"count": 2, "amount": "466.00"}


def test_sales_is_null_while_deals_is_off_and_the_rest_stays(
    overview: TestClient, api_session: Session
) -> None:
    _populate(overview, api_session)
    off = overview.put(
        "/api/settings/modules", json={"off": ["deals", "time"], "confirm_off": ["deals", "time"]}
    )
    assert off.status_code == 200, off.text
    body = _get(overview)
    assert body["sales"] is None
    assert body["to_invoice"]["confirmed_proformas"]["count"] == 1
    assert body["to_invoice"]["unbilled_hours"] is None
    assert body["to_do"]["inbox_waiting"] == 1


def test_the_collaborators_rows_are_null_while_the_module_is_off(
    overview: TestClient, api_session: Session
) -> None:
    _populate(overview, api_session)
    off = overview.put(
        "/api/settings/modules", json={"off": ["collaborators"], "confirm_off": ["collaborators"]}
    )
    assert off.status_code == 200, off.text
    body = _get(overview)
    assert body["to_do"]["monthly_reports_to_approve"] is None
    assert body["to_invoice"]["reports_to_invoice"] is None
    assert body["to_do"]["proposals_pending"] == 1
    assert body["sales"] is not None


def test_a_collaborator_reads_the_overview_with_the_admin_only_rows_null(
    overview: TestClient, api_session: Session
) -> None:
    _populate(overview, api_session)
    UserService(api_session).create(
        UserCreate(email="collab@pigro.it", password=PASSWORD, name="Collab", role="collaborator"),
        Actor.system(),
    )
    api_session.commit()
    login = overview.post(
        "/api/auth/login", json={"email": "collab@pigro.it", "password": PASSWORD}
    )
    assert login.status_code == 200, login.text
    body = _get(overview)
    assert body["to_do"]["monthly_reports_to_approve"] is None
    assert body["to_do"]["expense_notes_waiting"] is None
    assert body["to_invoice"]["reports_to_invoice"] is None
    # What a collaborator may read stays.
    assert body["to_invoice"]["confirmed_proformas"]["count"] == 1
    assert body["sales"]["open_pipeline"]["count"] == 1


def test_the_overview_runs_in_a_snapshot_transaction_of_its_own(
    logged_in: TestClient, api_engine: Engine
) -> None:
    """The real `REPEATABLE READ` session, on a space with nothing in it: every count is zero
    and every block is there."""
    factory = session_factory(api_engine)

    def snapshot() -> Iterator[Session]:
        with factory() as session:
            yield session

    logged_in.app.dependency_overrides[get_snapshot_session] = snapshot
    try:
        body = _get(logged_in)
    finally:
        logged_in.app.dependency_overrides.pop(get_snapshot_session, None)
    assert body["calculated_at"]
    assert body["to_invoice"]["confirmed_proformas"]["count"] == 0
    assert body["sales"]["won_this_month"]["count"] == 0


def test_stale_deals_are_counted_with_the_age_the_space_set_for_its_reminder(
    overview: TestClient, api_session: Session
) -> None:
    """The row says the age it counted with, so the page never guesses it."""
    _populate(overview, api_session)
    api_session.add(ReminderPreference(user_id=None, type="deal_stale", ladder={"warning": 7}))
    api_session.commit()
    sales = _get(overview)["sales"]
    assert sales["stale_after_days"] == 7
