"""One endpoint per dashboard. Sub-plan 6C adds two more to this file.

Each one is a single request served by a single read-only `REPEATABLE READ` transaction,
so that every figure on the page was true at one instant (§7.1). That property lives on
the *session*: Postgres refuses to change the isolation level once a transaction has
begun, and `DashboardService._open_snapshot` raises rather than degrading silently to
`READ COMMITTED`, where a card and its own drill-through can disagree.

Which is why this router takes `SnapshotSessionDep` and not the ordinary `SessionDep`.
`ActorDep` authenticates by reading `users`, and that read autobegins a transaction on
whatever session it was given -- so a dashboard sharing it would raise on every request.
The MCP adapter solves the same problem the same way and has since Task 4A-1:
`__main__.py` resolves the PAT in its own short-lived session, leaving the tool's session
untouched. See `deps.get_snapshot_session`.
"""

from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import Engine

from pigrocrm.core.dashboard.schemas import (
    CommercialDashboard,
    EconomicDashboard,
    OperationalDashboard,
    PeriodQuery,
    ReceivablesDashboard,
)
from pigrocrm.core.dashboard.service import DashboardService
from pigrocrm.core.modules import enabled_modules
from pigrocrm.core.overview.schemas import HomeOverview
from pigrocrm.core.overview.service import HomeOverviewService
from pigrocrm_api.deps import (
    ActorDep,
    SettingsDep,
    SnapshotSessionDep,
    TenantsRegistryDep,
    get_actor,
    module_guard,
)
from pigrocrm_api.errors import PROBLEM_RESPONSES
from pigrocrm_api.tenancy import tenant_slug

router = APIRouter(
    prefix="/api/dashboard",
    tags=["dashboard"],
    responses=PROBLEM_RESPONSES,
    dependencies=[Depends(get_actor)],
)

# The sidebar's legal entity (REB-630, spec 2026-10-03 §1.9): one more predicate on every
# figure, never a change in its arithmetic. Omitted, the figures of every legal entity add up,
# which is what «tutte» shows; the answer echoes it, `null` for «tutte».
LegalEntityQuery = Annotated[
    UUID | None,
    Query(
        description=(
            "Limits every figure to one legal entity of the space; omitted, the figures of all "
            "legal entities summed. The response reports it in `legal_entity_id`."
        )
    ),
]


@router.get("/sales", response_model=CommercialDashboard, dependencies=[module_guard("deals")])
def commercial(
    session: SnapshotSessionDep,
    actor: ActorDep,
    # Both or neither: `PeriodQuery.resolve` refuses one alone rather than guessing the
    # other, because guessing would silently answer a different question. The default is
    # the current month, and the response always echoes the period back -- a screenshot of
    # a dashboard with no explicit period is a number with no unit (§4).
    date_from: Annotated[date | None, Query(alias="from")] = None,
    date_to: Annotated[date | None, Query(alias="to")] = None,
    legal_entity_id: LegalEntityQuery = None,
) -> CommercialDashboard:
    return DashboardService(session).get_commercial_dashboard(
        PeriodQuery(date_from=date_from, date_to=date_to, legal_entity_id=legal_entity_id), actor
    )


@router.get("/economic", response_model=EconomicDashboard)
def economic(
    session: SnapshotSessionDep,
    actor: ActorDep,
    settings: SettingsDep,
    # The same both-or-neither period as `commercial`, resolved by the same
    # `PeriodQuery.resolve`: the route adds no validation of its own and must not lose the
    # one the service performs, because `field` is what the web client's `fieldErrorFrom`
    # reads to put the message under the right input.
    date_from: Annotated[date | None, Query(alias="from")] = None,
    date_to: Annotated[date | None, Query(alias="to")] = None,
    legal_entity_id: LegalEntityQuery = None,
) -> EconomicDashboard:
    return DashboardService(session).get_economic_dashboard(
        PeriodQuery(date_from=date_from, date_to=date_to, legal_entity_id=legal_entity_id),
        actor,
        enabled_modules(settings),
    )


@router.get("/operational", response_model=OperationalDashboard)
def operational(
    session: SnapshotSessionDep,
    actor: ActorDep,
    settings: SettingsDep,
    legal_entity_id: LegalEntityQuery = None,
) -> OperationalDashboard:
    """No period parameter, and not an optional one either.

    §6: its figures are the current week and a backlog, which are the two things that make
    no sense in the past. An optional `from`/`to` that the service ignored would be a
    parameter the API advertises and does not honour -- worse than not having it, because
    the generated client would offer it and a caller would believe it worked. FastAPI
    ignores undeclared query parameters, so `?from=2020-01-01` is answered with the current
    week rather than with a period nobody can supply.

    `settings` is this request's own effective `Settings` -- the environment with any
    `space_settings` rows already laid over it, the same value `ActorDep` itself already
    resolved to authenticate this request -- so the concentration signal (REB-371) reads
    the threshold a space actually configured, not the process's bare environment.
    """
    return DashboardService(session, settings).get_operational_dashboard(
        actor, legal_entity_id, modules=enabled_modules(settings)
    )


@router.get("/receivables", response_model=ReceivablesDashboard)
def receivables(
    session: SnapshotSessionDep, actor: ActorDep, legal_entity_id: LegalEntityQuery = None
) -> ReceivablesDashboard:
    """Slice 8 part A (REB-329). No period parameter, for `operational`'s reason: what is
    owed is owed today, and a `da`/`a` the service ignored would be a parameter the API
    advertises and does not honour."""
    return DashboardService(session).get_receivables_dashboard(actor, legal_entity_id)


@router.get("/overview", response_model=HomeOverview)
def overview(
    request: Request,
    session: SnapshotSessionDep,
    actor: ActorDep,
    settings: SettingsDep,
    registry: TenantsRegistryDep,
) -> HomeOverview:
    """The three blocks of the company Home («Panoramica», REB-1181): what waits for a person,
    what can be invoiced, how the pipeline stands. No module guard of its own: each block follows
    its module and is `null` when the module is off, and a row the caller may not read is `null`
    too, never a 403 for the whole read. No period: every figure is today's, and the money
    figures are `/api/cash/summary`'s."""
    bind = registry.get_bind()
    return HomeOverviewService(
        session,
        settings,
        enabled_modules(settings),
        space_slug=tenant_slug(request),
        registry_engine=bind if isinstance(bind, Engine) else None,
    ).get_home_overview(actor)
