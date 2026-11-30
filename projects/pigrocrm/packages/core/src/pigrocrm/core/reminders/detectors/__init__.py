"""Every detector, in the order the catalogue lists its types.

A card that adds a group of types adds its module here and its rows to
`reminders/catalogue.py`; `test_reminders_detectors.py` fails when the two do not name the
same types, so a catalogue row without a detector, or a detector the settings cannot see,
is a red test and not a silent type.
"""

from collections.abc import Iterable
from collections.abc import Set as AbstractSet
from dataclasses import replace

from pigrocrm.core.modules import ModuleKey
from pigrocrm.core.reminders.detect import Detector
from pigrocrm.core.reminders.detectors import (
    billing,
    billing_contracts,
    contracts,
    days,
    deals,
    space,
    space_fiscal,
    tasks,
    tax_dates,
    timers,
)
from pigrocrm.core.reminders.detectors.space_fiscal import CEILING_TYPES


def _of(modules: tuple[ModuleKey, ...], detectors: Iterable[Detector]) -> tuple[Detector, ...]:
    """`detectors`, each tied to the modules it reads: the engine skips it where one is off."""
    return tuple(replace(detector, modules=modules) for detector in detectors)


# What each contract-billing detector reads: the days (`work_units`) of a contract are `days`'s,
# so a type about them goes with that module. `fixed_fee_period_unbilled` and
# `on_completion_unbilled` are about fees and completion and stay `contracts`: the fee detector
# reads a day only to tell which invoices cover a fee, and the completion one also reports a
# one-off fee that a space without `days` still bills.
_BILLING_CONTRACTS_MODULES: dict[str, tuple[ModuleKey, ...]] = {
    "billable_period_closed": ("days",),
    "fixed_fee_period_unbilled": ("contracts",),
    "on_completion_unbilled": ("contracts",),
    "invoice_days_unlinked": ("days",),
}

DETECTORS: tuple[Detector, ...] = (
    *tasks.DETECTORS,
    *_of(("deals",), deals.DETECTORS),
    *_of(("time",), timers.DETECTORS),
    *(
        replace(detector, modules=("time",)) if detector.kind.key == "hours_unbilled" else detector
        for detector in billing.DETECTORS
    ),
    *(
        replace(detector, modules=_BILLING_CONTRACTS_MODULES[detector.kind.key])
        for detector in billing_contracts.DETECTORS
    ),
    *_of(("contracts",), contracts.DETECTORS),
    *_of(("days",), days.DETECTORS),
    *_of(("taxes",), space_fiscal.DETECTORS),
    *_of(("taxes",), tax_dates.DETECTORS),
    *space.DETECTORS,
)


def off_types(modules: AbstractSet[str] | None, *, ceilings: bool = True) -> frozenset[str]:
    """The type keys a space with `modules` on does not have: the ones whose detector reads a
    module that is off (`None`: everything is on), and the ceiling types when the space has no
    legal entity whose fiscal pack has ceilings (`ceilings`, from `space_has_ceilings`). The
    engine skips those detectors, and the catalogue and the preferences leave the same types
    out, so what a person can tune is what can reach them."""
    off = (
        frozenset()
        if modules is None
        else frozenset(
            detector.kind.key for detector in DETECTORS if not set(detector.modules) <= modules
        )
    )
    return off if ceilings else off | CEILING_TYPES
