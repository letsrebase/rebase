from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, computed_field

from pigrocrm.core.fiscal.schemas import FiscalProfileUpsert
from pigrocrm.core.places.locate import Place, locate
from pigrocrm.core.validation import SafeStr

# Mirror LegalEntity's column widths exactly (emitter/models.py). Without these an
# over-long value reaches Postgres and raises sqlalchemy.exc.DataError, which is not
# an IntegrityError subclass, so no handler catches it and the session is poisoned.
NAME_MAX_LENGTH = 80
LEGAL_NAME_MAX_LENGTH = 255
TAX_CODE_MAX_LENGTH = 16
ADDRESS_MAX_LENGTH = 255
POSTAL_CODE_MAX_LENGTH = 10
CITY_MAX_LENGTH = 120
PROVINCE_MAX_LENGTH = 2
COUNTRY_MAX_LENGTH = 2
CERTIFIED_EMAIL_MAX_LENGTH = 320
PHONE_MAX_LENGTH = 40
EMAIL_MAX_LENGTH = 320
WEBSITE_MAX_LENGTH = 255
STORAGE_KEY_MAX_LENGTH = 255
TAX_REGIME_MAX_LENGTH = 200
# `email_signature` is a `Text` column, so it has no width for this to mirror and nothing
# above breaks if it is exceeded. Bounded anyway, on `templates/schemas.py`'s own
# reasoning about a string nested in JSONB: an unbounded text field on a signature
# block is still an unbounded text field, and a signature has no more use for 100 000
# characters than a template variable name does.
EMAIL_SIGNATURE_MAX_LENGTH = 2_000
LEGAL_REPRESENTATIVE_MAX_LENGTH = 160


InvoiceIssuer = Literal["crm", "external"]


class LegalEntityFields(BaseModel):
    """The fields a write names: the body of `LegalEntityUpsert` minus the version it
    carries since REB-622, and the body `LegalEntityCreate` extends, since a row being
    created has no version to have been built on.

    `name` is optional on purpose: a space with one legal entity never typed one, and the
    service derives it from `legal_name` (cut to the column width) when it is
    missing, which is also what the migration did for the row every space already had.

    `vat_number` and `sdi_code` carry no `max_length`, exactly as `OrganizationCreate`
    does: the service's `_check_fiscal` already requires an exact 11-digit / 7-character
    match, which is stricter, and adding a Pydantic bound would make a 12-digit input
    raise pydantic's own `ValidationError` instead of this project's `ValidationFailed`
    -- a regression, not a fix.
    """

    model_config = ConfigDict(extra="forbid")

    name: SafeStr | None = Field(default=None, max_length=NAME_MAX_LENGTH)
    legal_name: SafeStr = Field(max_length=LEGAL_NAME_MAX_LENGTH)
    vat_number: SafeStr | None = None
    tax_code: SafeStr | None = Field(default=None, max_length=TAX_CODE_MAX_LENGTH)
    address: SafeStr | None = Field(default=None, max_length=ADDRESS_MAX_LENGTH)
    postal_code: SafeStr | None = Field(default=None, max_length=POSTAL_CODE_MAX_LENGTH)
    city: SafeStr | None = Field(default=None, max_length=CITY_MAX_LENGTH)
    province: SafeStr | None = Field(default=None, max_length=PROVINCE_MAX_LENGTH)
    country: SafeStr = Field(default="IT", max_length=COUNTRY_MAX_LENGTH)
    certified_email: SafeStr | None = Field(default=None, max_length=CERTIFIED_EMAIL_MAX_LENGTH)
    sdi_code: SafeStr | None = None
    phone: SafeStr | None = Field(default=None, max_length=PHONE_MAX_LENGTH)
    email: SafeStr | None = Field(default=None, max_length=EMAIL_MAX_LENGTH)
    website: SafeStr | None = Field(default=None, max_length=WEBSITE_MAX_LENGTH)
    # No `logo_key` and no `signature_key` since REB-627: the two images are written by
    # `LegalEntityAssets` under keys the server chooses, so a whole-row `PUT` can neither
    # clear them nor point them at somebody else's file. `update` leaves them as they are.
    email_signature: SafeStr | None = Field(default=None, max_length=EMAIL_SIGNATURE_MAX_LENGTH)
    tax_regime: SafeStr | None = Field(default=None, max_length=TAX_REGIME_MAX_LENGTH)
    legal_representative: SafeStr | None = Field(
        default=None,
        max_length=LEGAL_REPRESENTATIVE_MAX_LENGTH,
        description="Who signs for the entity: printed as the representative on its contracts",
    )
    # REB-974: the last day of the fiscal year (31 December by default). Unlike the rest of the
    # row they are not replaced by a write that leaves them out: the two are a pair, a write
    # that names them sets both, and `null` or an omission keeps what the row holds (a new
    # row takes 31 December). Nothing in the web app sends them yet.
    fiscal_year_end_month: int | None = Field(default=None, ge=1, le=12)
    fiscal_year_end_day: int | None = Field(default=None, ge=1, le=31)
    registration_date: date | None = Field(
        default=None,
        description=(
            "The day the company applied for registration in the companies register (REB-1100). "
            "The chamber of commerce fee of that year is the fixed first-year amount, due within "
            "30 days of this date. Empty when unknown: the company is then read as an older one."
        ),
    )
    invoice_issuer: InvoiceIssuer | None = Field(
        default=None,
        description=(
            "Which system issues this legal entity's invoices (REB-1195): `crm` numbers them and "
            "prepares the FatturaPA XML, `external` means an accountant's or an invoicing "
            "software issues them, so the CRM never issues natively and a proforma becomes an "
            "invoice only by marking it as issued elsewhere. Omitted or null keeps the row's own "
            "value (a new row takes `crm`)."
        ),
    )


class LegalEntityUpsert(LegalEntityFields):
    """One shape for the first save and for every update, plus the version check of
    REB-622 (spec 2026-10-03 §11): `updated_at` is the row the caller built its draft
    on, read off `LegalEntityRead`, and a save whose value is not the row's own is
    refused with `StaleRow` (409) instead of overwriting another admin's fields. Left
    out, nothing is checked: the MCP tools read right before they write. Sent as
    `null` it is a draft built on no row, which this table, where the row always
    exists, refuses."""

    updated_at: datetime | None = Field(
        default=None,
        description=(
            "The `updated_at` read on the row this change starts from: if someone else saved in "
            "the meantime, the request is rejected with 409 `stale_row`. Omitted, no check."
        ),
    )


class LegalEntityCreate(LegalEntityFields):
    """A second legal entity, born with its fiscal profile (spec 2026-10-03 §1.2, §3, §9
    milestone 5): the upsert's fields, a required short name, and the profile body
    `PUT /api/aziende/{id}/fiscal-profile` takes. One request, one transaction, so no
    legal entity ever exists that `issue` would refuse with `NotFound("fiscal_profile")`.

    `name` is required here where the whole-row upsert derives it: the first legal entity of a
    space was never named, but the second is created to be told apart from the first,
    in the sidebar and on every list, and a derived name is a legal name cut to
    eighty characters."""

    name: SafeStr = Field(max_length=NAME_MAX_LENGTH)
    fiscal_profile: FiscalProfileUpsert


class LegalEntityRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    is_default: bool
    active: bool
    legal_name: str
    vat_number: str | None
    tax_code: str | None
    address: str | None
    postal_code: str | None
    city: str | None
    province: str | None
    country: str
    certified_email: str | None
    sdi_code: str | None
    phone: str | None
    email: str | None
    website: str | None
    logo_key: str | None
    signature_key: str | None
    email_signature: str | None
    tax_regime: str | None
    legal_representative: str | None
    fiscal_year_end_month: int
    fiscal_year_end_day: int
    registration_date: date | None
    invoice_issuer: InvoiceIssuer = Field(
        description=(
            "Which system issues this legal entity's invoices: `crm` (the CRM numbers and issues "
            "them) or `external` (another system does; proformas are marked as issued elsewhere)."
        ),
    )
    created_at: datetime
    updated_at: datetime
    pack_id: str | None = Field(
        description=(
            "The fiscal pack the legal entity's fiscal profile follows (`it-flat-rate`, "
            "`it-company`, ...); null while it has no fiscal profile. Read-only: it is set "
            "through the fiscal profile."
        ),
    )
    social_security_surcharge: bool = Field(
        description=(
            "Whether that pack charges the INPS surcharge (rivalsa INPS) on invoices, so a "
            "screen shows the line only where it exists. False without a fiscal profile. "
            "Read-only."
        ),
    )

    @computed_field(  # type: ignore[prop-decorator]
        description=(
            "Where the address is, read from ISTAT's list of municipalities (REB-1069): the "
            "municipality's codes and the region, or `unknown` when the city is not a "
            "municipality of the province. Never stored and never sent back on a write."
        )
    )
    @property
    def place(self) -> Place:
        return locate(self.city, self.province, self.country)


class LegalEntityDeactivated(LegalEntityRead):
    """What `DELETE /api/aziende/{id}` answers (spec §3): the row, switched off, and
    how many live organizations still point at it. Nothing new is born under such a
    customer until it is moved («sposta prima il cliente su un'azienda attiva»), so the
    count is the work the person has left to do, said once, in the same answer."""

    linked_organizations: int


# The fields `as_template_values` and the MCP `describe` leave out: identity, state and
# timestamps are facts about the row, not about the business a template prints.
TEMPLATE_EXCLUDED_FIELDS: frozenset[str] = frozenset(
    {
        "id",
        "is_default",
        "active",
        "fiscal_year_end_month",
        "fiscal_year_end_day",
        "registration_date",
        "invoice_issuer",
        "created_at",
        "updated_at",
    }
)
