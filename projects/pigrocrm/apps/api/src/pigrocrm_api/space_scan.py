"""One question asked of every space's own database, for the two callers that know a person
only by an address: the chooser (`routers/identity.py`) and the login link asked at the
root (`routers/auth.py`). Who belongs to a space is written in that space and nowhere
else: the registry knows who opened it, never who was invited in.
"""

from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from pigrocrm.core.config import Settings
from pigrocrm.core.db.session import session_factory
from pigrocrm.core.tenants import TenantService
from pigrocrm.core.tenants.database import tenant_database_name, tenant_database_url
from pigrocrm_api.tenancy import is_root_name

# A network partition to one space's database must not hold the whole scan hostage for
# libpq's default connect timeout (design 2026-09-23 §7 decision B1), nor may one locked
# table keep a worker every other scan needs.
_CONNECT_ARGS = {"connect_timeout": 2, "options": "-c statement_timeout=5000"}
# One pool for the process, not one per scan: anybody can ask for a login link, so this is
# also the most connections all the scans in flight may hold together.
_WORKERS = ThreadPoolExecutor(max_workers=8, thread_name_prefix="space-scan")


def space_slugs(registry: Session, settings: Settings) -> list[str]:
    """Every space of the registry, newest first. A row that wears the root's own name is
    left out: that name is routed to the root, never to a space (`is_root_name`)."""
    return [
        tenant.slug
        for tenant in TenantService(registry, settings).list()
        if not is_root_name(settings.root_slug, tenant.slug)
    ]


def scan_spaces[T](
    settings: Settings, slugs: Sequence[str], ask: Callable[[str, Session], T | None]
) -> list[T]:
    """What `ask` answers in each space, in the order of `slugs`, without the `None`s. A
    space whose database cannot be reached is left out rather than failing the others.

    An engine of its own per space, not the pooled one: the pooled engine has no connect
    timeout, and a scan through it would push the spaces in use out of the few engines
    `SpaceRegistry` keeps open. `NullPool` closes each connection with its question."""

    def ask_one(slug: str) -> T | None:
        engine = create_engine(
            tenant_database_url(settings, tenant_database_name(slug)),
            future=True,
            poolclass=NullPool,
            connect_args=_CONNECT_ARGS,
        )
        try:
            with session_factory(engine)() as space:
                return ask(slug, space)
        except SQLAlchemyError:
            return None
        finally:
            engine.dispose()

    return [answer for answer in _WORKERS.map(ask_one, slugs) if answer is not None]
