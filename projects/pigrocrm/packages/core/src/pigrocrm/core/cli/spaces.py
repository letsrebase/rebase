"""The commands that act on the registry's spaces as a whole: `ensure-space-defaults`,
`rebuild-identity-index` and `seed-templates`."""

import sys

from sqlalchemy import Engine, select, text
from sqlalchemy.exc import ProgrammingError

from pigrocrm.core.actor import Actor
from pigrocrm.core.auth.models import User
from pigrocrm.core.cli.spaces_walk import disposed, read_spaces, report_unreadable, space_engine
from pigrocrm.core.collaborators.forecast import EngagementForecastService
from pigrocrm.core.config import Settings
from pigrocrm.core.db import create_engine_from_settings, session_factory
from pigrocrm.core.db.role import ensure_application_role
from pigrocrm.core.db.scope import bind_scope
from pigrocrm.core.due_items.reconcile import reconcile_sales_invoices
from pigrocrm.core.engagements.models import RebaseEngagement
from pigrocrm.core.identity.models import Identity
from pigrocrm.core.identity.service import IdentityService
from pigrocrm.core.modules.registry import ModuleKey, Profile
from pigrocrm.core.modules.service import SpaceModulesService
from pigrocrm.core.organizations.duplicates import ensure_vat_index
from pigrocrm.core.reminders.run import ROOT_LABEL
from pigrocrm.core.templates.service import TemplateService
from pigrocrm.core.tenants import (
    Tenant,
    ensure_defaults,
    ensure_tenants_database,
    space_base_settings,
)
from pigrocrm.core.tenants.database import tenant_database_url, tenant_owner_database_url
from pigrocrm.core.tenants.service import migrate_to_head


def seed_templates(settings: Settings) -> int:
    """`pigrocrm seed-templates`. Idempotent, so it is safe on every deploy -- which is
    the point: the timesheet template has to exist before anyone presses Scarica, and
    requiring a manual step there is how a feature ships broken."""
    with (
        disposed(create_engine_from_settings(settings)) as engine,
        session_factory(engine)() as session,
    ):
        created = TemplateService(session).seed_defaults(Actor.system())
    for template in created:
        print(f"created: {template.name} ({template.type})")
    if not created:
        print("no template to create: they are already there")
    return 0


def _schema_revision(engine: Engine) -> str | None:
    """The Alembic revision a space's database is at, `None` before its first migration
    (no `alembic_version` table yet). A database that cannot be reached raises: that is
    the caller's line on stderr, not a missing table."""
    try:
        with engine.connect() as connection:
            return connection.execute(text("select version_num from alembic_version")).scalar()
    except ProgrammingError:
        return None


def ensure_space_defaults(settings: Settings) -> int:
    """`pigrocrm ensure-space-defaults`: every space in the registry is brought to the
    image's schema, then gets the stages, templates and categories it lacks, table by
    table, only where the table is empty (spec 2026-09-12 §6.5). Runs in the API
    image's CMD after the root's own `alembic upgrade head`.

    **The migration comes first, and it is the reason this command visits every space
    at all** (ORB-189). A space's database is migrated once, when the space is
    provisioned, and `alembic upgrade head` in the CMD knows only the root database. So
    each registry row is upgraded here with the same `migrate_to_head` provisioning
    uses, one line per space saying from which revision to which, and only then
    furnished. This is the only migrator: the cron commands migrate nothing.

    Answers 0 whatever happens to a space or to the registry, since it runs before
    uvicorn and a problem in one space must never keep the API down for the others: that
    is one line on stderr with the exception's type and never its text. The one failure
    that does answer 1 is the application role on the root, which cannot be created:
    uvicorn would start with a URL that cannot log in. The root installation is not in
    the registry: it is migrated by the CMD and visited here only for its profile.

    Then each space (and the root) keeps on every module that holds records and has no row of
    its own, whatever its profile (`days`, split from `contracts`, must not hide the work days
    of a company space).

    A last step gives each space the profile it has no row for (spec 2026-11-09 B7, REB-955):
    `company` for the one `PIGROCRM_LEADS_SPACE` names, wherever it lives (a registry
    space or the root), `solo` with `deals` on for a space a hub match opened
    (`rebase_engagements.space_created`), and nothing for the rest, who see the onboarding.
    It writes only where no profile is stored and never touches a module row that exists,
    so a second boot changes nothing, and it says per space what it decided."""
    # The application role first, on the root (REB-634, spec 2026-10-03 §4 «The role»):
    # the CMD has just migrated the root as the owner, and every request from here on
    # connects as the role `PIGROCRM_DATABASE_URL` names, which must exist and be
    # granted before uvicorn answers. One URL means no role, and one line that says so.
    try:
        if ensure_application_role(settings.owner_database_url, settings.database_url):
            print(f"{ROOT_LABEL}: application role ready")
        else:
            print(f"{ROOT_LABEL}: a single URL, no application role to create")
    except Exception as exc:  # noqa: BLE001 - reported, then the boot stops
        # The CMD chains on this exit code, so the container restarts and says why.
        print(f"{ROOT_LABEL}: application role not created ({type(exc).__name__})", file=sys.stderr)
        return 1
    _furnish_registry(settings)
    _profile_root(settings)
    _reconcile_root(settings)
    _vat_index_root(settings)
    return 0


def _furnish_registry(settings: Settings) -> None:
    walk = read_spaces(settings, include_root=False)
    if report_unreadable(walk):
        return
    if not walk.targets:
        print("no space in the registry")
        return
    hub_opened = _hub_opened_slugs(settings)
    for target in walk.targets:
        slug, db_name = target.label, target.db_name
        assert db_name is not None  # a registry row, not the root
        # As the owner: the migration, the grants and the furnishing are the owner's
        # work, and the furnished rows (`FORCE ROW LEVEL SECURITY` binds the owner too)
        # go in under the system actor's scope.
        url = tenant_owner_database_url(settings, db_name)
        with space_engine(url) as engine:
            try:
                before = _schema_revision(engine)
                migrate_to_head(settings, url.render_as_string(hide_password=False))
                after = _schema_revision(engine)
                ensure_application_role(url, tenant_database_url(settings, db_name))
            except Exception as exc:  # noqa: BLE001 - one space must not stop the others
                print(f"{slug}: not migrated ({type(exc).__name__})", file=sys.stderr)
                continue
            if before == after:
                print(f"{slug}: schema already at {after}")
            else:
                print(f"{slug}: schema migrated from {before or 'zero'} to {after}")
            _ensure_profile(engine, slug, settings, _inferred_profile(settings, slug, hub_opened))
            _keep_modules_on(engine, slug, settings)
            _reconcile_due_items(engine, slug)
            try:
                with session_factory(engine)() as space:
                    bind_scope(space, Actor.system())
                    report = ensure_defaults(space, name=slug)
                    vat_index = ensure_vat_index(space)
            except Exception as exc:  # noqa: BLE001 - one space must not stop the others
                print(f"{slug}: not furnished ({type(exc).__name__})", file=sys.stderr)
                continue
        _say_vat_index(slug, vat_index)
        if report.seeded:
            seeded = (
                f"{slug}: statuses {report.stages}, templates {report.templates}, "
                f"categories {report.categories}, legal entities {report.legal_entities}"
            )
            if report.collaborator_templates:
                seeded += f", collaborator templates {report.collaborator_templates}"
            print(seeded)
        else:
            print(f"{slug}: already in place")


def _say_vat_index(label: str, state: str) -> None:
    if state == "created":
        print(f"{label}: unique VAT number index built")
    elif state == "blocked":
        # Never a failure: the service refuses a duplicate itself until the index exists.
        print(
            f"{label}: unique VAT number index waiting for duplicates to be resolved "
            f"(pigrocrm duplicate-organizations --slug {label})",
            file=sys.stderr,
        )


def _vat_index_root(settings: Settings) -> None:
    """The root installation's unique VAT number index, which no registry row visits: built
    once its duplicates are gone (REB-970)."""
    try:
        with space_engine(settings.owner_database_url) as engine, session_factory(engine)() as root:
            bind_scope(root, Actor.system())
            _say_vat_index(ROOT_LABEL, ensure_vat_index(root))
    except Exception as exc:  # noqa: BLE001 - the boot must not stop here
        print(f"{ROOT_LABEL}: VAT number index not checked ({type(exc).__name__})", file=sys.stderr)


def _hub_opened_slugs(settings: Settings) -> set[str]:
    """The registry spaces a hub match opened. An unreadable registry or table is one line
    on stderr and an empty set: no space is then called `solo` on a guess."""
    try:
        registry = ensure_tenants_database(settings)
        try:
            with session_factory(registry)() as session:
                return set(
                    session.scalars(
                        select(Tenant.slug)
                        .join(RebaseEngagement, RebaseEngagement.tenant_id == Tenant.id)
                        .where(RebaseEngagement.space_created.is_(True))
                    )
                )
        finally:
            registry.dispose()
    except Exception as exc:  # noqa: BLE001 - the boot goes on without the profiles
        print(f"engagements unreadable ({type(exc).__name__})", file=sys.stderr)
        return set()


def _inferred_profile(
    settings: Settings, slug: str, hub_opened: set[str]
) -> tuple[Profile, str] | None:
    """The profile the frame design (B7) infers for a registry space and why, `None` for
    a space that gets the onboarding."""
    leads = settings.leads_space.strip()
    if leads and slug == leads:
        return "company", "rebase's own space"
    if slug in hub_opened:
        return "solo", "opened by a hub match"
    return None


def _ensure_profile(
    engine: Engine, label: str, settings: Settings, inferred: tuple[Profile, str] | None
) -> None:
    """One space's profile step, on its owner engine. Never raises, says what it did."""
    if inferred is None:
        print(f"{label}: nothing inferred, the onboarding or the admin decides")
        return
    profile, reason = inferred
    slug = None if label == ROOT_LABEL else label
    # A hub match made a deal in the space, and nobody loses it (B7).
    keeps: tuple[ModuleKey, ...] = ("deals",) if profile == "solo" else ()
    try:
        with session_factory(engine)() as space:
            bind_scope(space, Actor.system())
            written = SpaceModulesService(
                space, space_base_settings(settings, slug)
            ).ensure_profile(profile, Actor.system(), keep_on=keeps)
    except Exception as exc:  # noqa: BLE001 - one space must not stop the others
        print(f"{label}: profile not written ({type(exc).__name__})", file=sys.stderr)
        return
    if written:
        print(f"{label}: profile {profile} inferred ({reason})")
    else:
        print(f"{label}: profile already set, left as it is")


def _keep_modules_on(engine: Engine, label: str, settings: Settings) -> None:
    """One space's step that keeps a module on while it holds records and has no row of its own
    (`days`, split from `contracts`), whatever the profile. Never raises, says what it did."""
    slug = None if label == ROOT_LABEL else label
    try:
        with session_factory(engine)() as space:
            bind_scope(space, Actor.system())
            written = SpaceModulesService(
                space, space_base_settings(settings, slug)
            ).keep_on_with_data(Actor.system())
    except Exception as exc:  # noqa: BLE001 - one space must not stop the others
        print(f"{label}: modules with data not kept on ({type(exc).__name__})", file=sys.stderr)
        return
    if written:
        print(f"{label}: kept on because they hold records: {', '.join(written)}")


def _reconcile_due_items(engine: Engine, label: str) -> bool:
    """One installation's due-item step, on the engine it is given: every invoice written by
    the previous release gets its due item or is brought back in step with it (spec
    2026-11-09, due items, § 1.1). Idempotent, says what it did, and answers whether it
    worked. Never raises: the boot's convention is a line on stderr, so one space cannot keep
    the API down for the others."""
    try:
        with session_factory(engine)() as space:
            bind_scope(space, Actor.system())
            done = reconcile_sales_invoices(space)
            # What active engagements pay their freelancers: the horizon of an open-ended one
            # moves forward here, and a client invoice written elsewhere gets paired (REB-1003).
            forecasts = EngagementForecastService(space).refresh_all()
            space.commit()
    except Exception as exc:  # noqa: BLE001 - one space must not stop the others
        print(f"{label}: due items not reconciled ({type(exc).__name__})", file=sys.stderr)
        return False
    if done.created or done.repaired:
        print(
            f"{label}: due items created for {done.created} invoices, repaired for {done.repaired}"
        )
    else:
        print(f"{label}: due items already in place")
    if forecasts:
        print(
            f"{label}: engagement forecasts {forecasts.created} written, "
            f"{forecasts.dropped} dropped, {forecasts.paired} paired"
        )
    if forecasts.failed:
        print(f"{label}: {forecasts.failed} engagements' forecasts not synced", file=sys.stderr)
        return False
    return True


def _reconcile_root(settings: Settings) -> None:
    """The root installation, which no registry row names and `ensure_defaults` never reaches."""
    try:
        with space_engine(settings.owner_database_url) as engine:
            _reconcile_due_items(engine, ROOT_LABEL)
    except Exception as exc:  # noqa: BLE001 - the boot must not stop here
        print(f"{ROOT_LABEL}: due items not reconciled ({type(exc).__name__})", file=sys.stderr)


def reconcile_due_items(settings: Settings, *, slug: str | None = None) -> int:
    """`pigrocrm reconcile-due-items`: the due-item step alone, over the root and every space
    (or one), with the application role the cron commands use. The api container runs it as
    it starts, which closes the window in which the old API kept writing invoices after the
    boot step had run. It migrates nothing. Answers 1 when the registry cannot be read or any
    installation failed, so a caller that chains on the status sees it; the api container
    starts anyway."""
    walk = read_spaces(settings, slug=slug)
    failed = report_unreadable(walk)
    for target in walk.targets:
        try:
            with space_engine(target.url) as engine:
                if not _reconcile_due_items(engine, target.label):
                    failed = True
        except Exception as exc:  # noqa: BLE001 - one space must not stop the others
            print(
                f"{target.label}: due items not reconciled ({type(exc).__name__})", file=sys.stderr
            )
            failed = True
    return 1 if failed else 0


def _profile_root(settings: Settings) -> None:
    """The root installation, which no registry row names: `company` when it is rebase's own
    space, that is `PIGROCRM_LEADS_SPACE` is the root's own name."""
    leads = settings.leads_space.strip()
    inferred: tuple[Profile, str] | None = None
    if leads and settings.root_slug and leads == settings.root_slug:
        inferred = ("company", "rebase's own space")
    try:
        with space_engine(settings.owner_database_url) as engine:
            if inferred is not None:
                _ensure_profile(engine, ROOT_LABEL, settings, inferred)
            _keep_modules_on(engine, ROOT_LABEL, settings)
    except Exception as exc:  # noqa: BLE001 - the boot must not stop here
        print(f"{ROOT_LABEL}: profile not written ({type(exc).__name__})", file=sys.stderr)


def rebuild_identity_index(settings: Settings) -> int:
    """`pigrocrm rebuild-identity-index`: a day-one backfill for an installation that
    wants "my spaces" complete immediately, never a correctness requirement --
    `identities` already grows to completeness on its own as people log back in
    (`IdentityService.upsert_and_issue`, called from `login`, `enter_with_link` and
    `accept_invite`). Reads every `users` row of every space -- not only `owner_email`,
    since a space may already hold people invited after it was created -- and upserts one
    `identities` row per distinct address found, through `IdentityService.get_or_create`,
    which never mints a session or a token: a backfill records that an address exists, it
    does not pretend anyone has just logged in.

    Answers 0 whatever happens, as `ensure_space_defaults` does: a registry that cannot be
    reached, a space that cannot be read or whose identities fail to write is one line on
    stderr with the exception's type, never its text, and never the whole command."""
    try:
        registry = ensure_tenants_database(settings)
    except Exception as exc:  # noqa: BLE001 - never fails the whole command
        print(f"space registry unreachable ({type(exc).__name__})", file=sys.stderr)
        return 0
    try:
        walk = read_spaces(settings, include_root=False)
        if report_unreadable(walk):
            return 0
        if not walk.targets:
            print("no space in the registry")
            return 0
        for target in walk.targets:
            slug = target.label
            try:
                with (
                    space_engine(target.url) as engine,
                    session_factory(engine)() as space,
                ):
                    emails = sorted(
                        {row.strip().lower() for row in space.scalars(select(User.email)).all()}
                        - {""}
                    )
            except Exception as exc:  # noqa: BLE001 - one space must not stop the others
                print(f"{slug}: unreachable ({type(exc).__name__})", file=sys.stderr)
                continue
            if not emails:
                print(f"{slug}: no users")
                continue
            try:
                with session_factory(registry)() as registry_session:
                    existing = set(
                        registry_session.scalars(
                            select(Identity.email).where(Identity.email.in_(emails))
                        ).all()
                    )
                    service = IdentityService(registry_session, settings)
                    for email in emails:
                        service.get_or_create(email)
            except Exception as exc:  # noqa: BLE001 - one space must not stop the others
                print(f"{slug}: identities not updated ({type(exc).__name__})", file=sys.stderr)
                continue
            new_count = len(emails) - len(existing)
            if new_count:
                print(f"{slug}: {len(emails)} addresses, {new_count} new identities")
            else:
                print(f"{slug}: {len(emails)} addresses, already indexed")
    finally:
        registry.dispose()
    return 0
