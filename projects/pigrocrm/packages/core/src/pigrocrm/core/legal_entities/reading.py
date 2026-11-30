"""A legal entity as it is read: the row and the two facts its fiscal pack adds, which live in
`fiscal_profiles` and not on the row (`LegalEntityRead.pack_id`, `.social_security_surcharge`).
Every read goes through here, so the list costs one query for the packs and not one per row."""

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from pigrocrm.core.fiscal.models import FiscalProfile
from pigrocrm.core.fiscal.pack import SOCIAL_SECURITY_SURCHARGE_INPS, resolve_pack
from pigrocrm.core.legal_entities.models import LegalEntity
from pigrocrm.core.legal_entities.schemas import LegalEntityRead

# The two fields of `LegalEntityRead` that are not columns of the row.
_PACK_FIELDS = frozenset({"pack_id", "social_security_surcharge"})


def _surcharge(pack_id: str, pack_version: str) -> bool:
    try:
        pack = resolve_pack(pack_id, pack_version)
    except KeyError:
        return False  # a version this build does not ship charges nothing it can show
    return any(charge.id == SOCIAL_SECURITY_SURCHARGE_INPS.id for charge in pack.charges)


def read_rows(session: Session, rows: Sequence[LegalEntity]) -> list[LegalEntityRead]:
    """`rows` as `LegalEntityRead`, in order, with one query for their fiscal profiles."""
    if not rows:
        return []
    profiles = {
        legal_entity_id: (pack_id, pack_version)
        for legal_entity_id, pack_id, pack_version in session.execute(
            select(
                FiscalProfile.legal_entity_id, FiscalProfile.pack_id, FiscalProfile.pack_version
            ).where(FiscalProfile.legal_entity_id.in_([row.id for row in rows]))
        )
    }
    columns = [name for name in LegalEntityRead.model_fields if name not in _PACK_FIELDS]
    reads: list[LegalEntityRead] = []
    for row in rows:
        pack = profiles.get(row.id)
        reads.append(
            LegalEntityRead.model_validate(
                {
                    **{name: getattr(row, name) for name in columns},
                    "pack_id": None if pack is None else pack[0],
                    "social_security_surcharge": pack is not None and _surcharge(*pack),
                }
            )
        )
    return reads


def read_row(session: Session, row: LegalEntity) -> LegalEntityRead:
    return read_rows(session, [row])[0]
