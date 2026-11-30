"""The modules a space can switch (spec 2026-11-09, A2 and B2): which exist, what each one
needs, what a profile switches on by default, and what a `Settings` says is on right now.

A module is a group of features that is on or off for the whole space. Off means gone from
every surface (REST answers 404 with a sentence, the MCP tools are not registered, the
navigation and the jobs skip it) and the data stays where it is. This file is the one
place that decides *whether* a module is on; each surface asks it and never reads the
settings keys itself. Which routes, tools, tabs and jobs belong to a module is each
surface's own table, in the adapter that owns the surface, since core knows no adapter.

A module that is not built is not listed here.
"""

from collections.abc import Iterable, Mapping
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from typing import Literal, Protocol

from pigrocrm.core.errors import ModuleOff

ModuleKey = Literal[
    "deals", "contracts", "days", "time", "purchases", "taxes", "staff", "collaborators", "cash"
]
Profile = Literal["solo", "company"]

PROFILES: tuple[Profile, ...] = ("solo", "company")

# Where a space is in the onboarding (B3): `pending` until the profile is chosen or the first
# step is skipped, `skipped` after «Decido dopo», `done` once there is a profile.
OnboardingState = Literal["pending", "skipped", "done"]


def onboarding_state(profile: Profile | None, skipped: bool | None) -> OnboardingState:
    if profile is not None:
        return "done"
    return "skipped" if skipped else "pending"


@dataclass(frozen=True)
class Module:
    key: ModuleKey
    # The words a person reads (Italian, like every user-facing string).
    label: str
    description: str
    # A module cannot be on while one it needs is off.
    requires: tuple[ModuleKey, ...]
    # What each profile switches on when the space has no row for the module.
    default: Mapping[Profile, bool]
    # The default is an onboarding answer and the onboarding does not ask it yet: with no profile
    # at all the module reads as off, where every other module reads as on (B2).
    asks_onboarding: bool = False


MODULES: tuple[Module, ...] = (
    Module(
        "deals",
        "Deal",
        "Pipeline, deal, righe di valore e offerte.",
        (),
        {"solo": False, "company": True},
    ),
    Module(
        "contracts",
        "Contratti",
        "Contratti, listini, rinnovi, canoni ricorrenti, spese e tetti sulla quota del cliente.",
        (),
        {"solo": True, "company": True},
    ),
    Module(
        "days",
        "Giornate",
        "Giornate lavorate sui contratti, approvazioni del cliente e registro delle giornate.",
        ("contracts",),
        {"solo": True, "company": False},
    ),
    Module(
        "time",
        "Ore",
        "Ore registrate sui deal, timer e tariffe.",
        ("deals",),
        {"solo": False, "company": True},
    ),
    Module(
        "purchases",
        "Acquisti",
        "Acquisti di ogni tipo con il loro fornitore: fatture, note di credito, ricevute e "
        "spese, e le categorie di costo.",
        (),
        {"solo": True, "company": True},
    ),
    Module(
        "taxes",
        "Tasse",
        "Stima fiscale, soglie di fatturato e riepilogo dell'anno.",
        (),
        {"solo": True, "company": True},
    ),
    Module(
        "staff",
        "Persone dell'azienda",
        "Dipendenti e amministratori con il loro compenso, visibili solo agli amministratori.",
        # Its time-tracking link needs `time` and its expense notes need `purchases`; the
        # features that use them are not built, so nothing is required yet.
        (),
        # «On when the onboarding says so»: the answer is not asked yet, and an answer that
        # was skipped reads as off (frame B2).
        {"solo": False, "company": False},
    ),
    Module(
        "collaborators",
        "Collaboratori",
        "Incarichi con freelance, giorni a settimana e disponibilita'.",
        (),
        # `company` on when the onboarding says so, and the onboarding does not ask yet: a
        # space gets it by switching it on, or because it already holds engagements.
        {"solo": False, "company": False},
        asks_onboarding=True,
    ),
    Module(
        "cash",
        "Cassa",
        "Conti correnti, estratti conto e movimenti, con il saldo nello scadenzario.",
        (),
        {"solo": True, "company": True},
    ),
)
MODULES_BY_KEY: Mapping[str, Module] = {module.key: module for module in MODULES}
MODULE_KEYS: tuple[ModuleKey, ...] = tuple(module.key for module in MODULES)

PROFILE_KEY = "space_profile"
# Set by `skip_space_onboarding` when an admin answers «Decido dopo» on the first step: the
# onboarding then stays in «Primi passi» instead of covering the screen at every login (B3).
ONBOARDING_SKIPPED_KEY = "onboarding_skipped"


def setting_key(module: str) -> str:
    """The `Settings` field and `space_settings` row of a module's switch."""
    return f"module_{module}"


MODULE_SETTING_KEYS: tuple[str, ...] = tuple(setting_key(key) for key in MODULE_KEYS)
# What only the two actions write: never `SpaceSettingsUpdate` (`space_settings/schemas.py`).
SHAPE_KEYS: tuple[str, ...] = (PROFILE_KEY, ONBOARDING_SKIPPED_KEY, *MODULE_SETTING_KEYS)


class _Shaped(Protocol):
    space_profile: Profile | None
    onboarding_skipped: bool | None
    module_deals: bool | None
    module_contracts: bool | None
    module_days: bool | None
    module_time: bool | None
    module_purchases: bool | None
    module_taxes: bool | None
    module_staff: bool | None
    module_collaborators: bool | None
    module_cash: bool | None


def profile_default(profile: Profile | None, module: ModuleKey) -> bool:
    """What a module reads as with no row of its own: the profile's default, and on while
    the space has no profile (everything stays on until somebody chooses, B3), except a module
    whose default is an onboarding answer, which reads as off until it is given."""
    if profile is None:
        return not MODULES_BY_KEY[module].asks_onboarding
    return MODULES_BY_KEY[module].default[profile]


def stored_switch(settings: _Shaped, module: ModuleKey) -> bool | None:
    """The row the space wrote for `module`, `None` when it has none."""
    value: bool | None = getattr(settings, setting_key(module))
    return value


def enabled_modules(settings: _Shaped) -> frozenset[ModuleKey]:
    """The modules that are on: a stored switch over the profile's default, then the
    dependencies, so a module whose requirement is off reads as off whatever its own row
    says (the actions never write such a state, a hand-edited row could)."""
    on: set[ModuleKey] = set()
    for module in MODULES:  # `MODULES` lists a requirement before what needs it
        stored = stored_switch(settings, module.key)
        default = profile_default(settings.space_profile, module.key)
        wanted = default if stored is None else stored
        if wanted and all(need in on for need in module.requires):
            on.add(module.key)
    return frozenset(on)


def module_enabled(settings: _Shaped, module: ModuleKey) -> bool:
    return module in enabled_modules(settings)


def missing_modules(settings: _Shaped, needed: Iterable[ModuleKey]) -> list[ModuleKey]:
    """Which of `needed` are off: a surface that spans several modules exists only when
    this is empty."""
    on = enabled_modules(settings)
    return [module for module in needed if module not in on]


def require_modules(settings: _Shaped, *needed: ModuleKey) -> None:
    """Raises `ModuleOff` naming the first of `needed` that is off."""
    require_in(enabled_modules(settings), *needed)


def require_in(on: AbstractSet[str], *needed: ModuleKey) -> None:
    """The same, for a surface that already holds the set of modules that are on (the MCP
    context fixes it when the server is built)."""
    missing = [module for module in needed if module not in on]
    if missing:
        raise ModuleOff(missing[0], MODULES_BY_KEY[missing[0]].label)
