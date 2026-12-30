"""Framework agreements and engagement letters, written from the space's templates
(collaborators design § 1, «The documents»).

A letter is rendered from the active template of its kind and regime (`framework_agreement` or
`engagement_letter`, `ordinary` or `occasional`), with a scope the engagement and its parties fill:
the legal entity of the space as `emittente`, the freelancer as `professionista`, the client as
`cliente`, the engagement as `incarico`, and the signature blocks as `firma`. The free-text fields
the text declares (`attivita`, `risultati`, `luogo`, ...) are the administrator's, by name, and can
never shadow what a record says. **The client's price and the company's daily budget are not in the
scope at all**: the engagement holds the freelancer's fee and nothing of what rebase agreed with
the client (matches design § 1h), so no template can print them.

A **preview** is rendered and not stored, and may be of a text that is still a draft (the page says
so); a **stored** letter is a `documents` row owned by the freelancer's organization, written from
a final text only and from the freelancer's complete tax data. Sending for signature, Documenso and
the lifecycle of a signed letter are the next card.

A framework agreement may set **its own terms** (`terms.py`: a fixed monthly retainer, its term and
whether it renews, the notice, the payment term, the scope), which the text reads under `contratto`
and which are stored with the version they were printed in; a text that does not read a term it is
given is refused rather than silently printing its default. An **engagement letter** takes the same
terms for one case only, a **fixed monthly retainer** (`_letter_terms`): the monthly fee and its
months, with the notice, the payment term and the scope if they differ from the engagement's. Its
dates are the engagement's, so the months must match them, and its only committente is rebase, so
the engagement names no client (the clients are the scope). The engagement's own fee unit is still
a day, an hour or a lump sum: what the CRM bills and forecasts does not know the retainer yet.
`professionista.forfettario` tells a text the freelancer is on the flat-rate regime, so it prints
neither VAT nor withholding.

Only the copy that leaves for signature (`render_for_signing`) fills the issuer's signature block
(«firmato elettronicamente», «Documento emesso da ... il ...»): a preview, a stored letter and a
**draft** print the block as clean blank lines, since nobody has signed or issued them; no copy
prints a field's name on a blank. The issuer's representative is the legal entity's
`legal_representative` (`emittente.rappresentante`), and a blank line when it holds none. A draft
(`create_draft`, behind `create_document_from_template` on a letter template) is a letter written
to be read: it may come from a text still in draft and leave blanks, it is never sent for
signature, and it stands in no live letter's way (`signature_state = 'draft'`).
"""

import datetime as dt
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from pigrocrm.core.actor import Actor
from pigrocrm.core.collaborators import letters, rules
from pigrocrm.core.collaborators.hub_notices import HubLink
from pigrocrm.core.collaborators.letter_pdf import (
    RenderedLetter,
    SignatureBlank,
    compile_text,
    signature_blanks,
    typeset,
)
from pigrocrm.core.collaborators.letter_templates import SCOPE_ROOTS
from pigrocrm.core.collaborators.models import Engagement
from pigrocrm.core.collaborators.outbox import hub_company_of
from pigrocrm.core.collaborators.repository import EngagementRepository
from pigrocrm.core.collaborators.schemas import (
    LETTER_VARIABLE_MAX_LENGTH,
    LETTER_VARIABLES_MAX,
    LetterPreview,
    LetterRead,
)
from pigrocrm.core.collaborators.terms import (
    PAYMENT_DAYS_MAX,
    SCOPE_ROOT,
    TERMS_KEY,
    ContractTerms,
    as_stored,
    check_terms,
    contract_scope,
    paths_read_for,
    stored_terms,
)
from pigrocrm.core.config import Settings
from pigrocrm.core.db import today_local
from pigrocrm.core.deals.models import Deal
from pigrocrm.core.documents.context import DocumentContext
from pigrocrm.core.documents.models import Document, DocumentVersion
from pigrocrm.core.documents.schemas import DocumentFromTemplate, DocumentRead
from pigrocrm.core.documents.uploads import DocumentUploads
from pigrocrm.core.errors import Conflict, NotFound, ValidationFailed
from pigrocrm.core.organizations.models import Organization
from pigrocrm.core.organizations.schemas import OrganizationRead
from pigrocrm.core.storage.base import DocumentStorage
from pigrocrm.core.templates.models import Template
from pigrocrm.core.templates.parser import declared_paths, parse_template
from pigrocrm.core.templates.repository import TemplateRepository
from pigrocrm.core.templates.scope import seat

ENTITY = "letter"
NOT_INDICATED = "non indicata"
FLAGGED_NONE = "nessuno"
# The two fields a letter prints about who referred the parties: the freelancer's (the framework
# agreement) and the company's (the letter). They come from the hub and from nowhere else, so an
# administrator cannot type them (`_variables`), and the value printed is stored with the document.
REFERRER_FREELANCER = "segnalato_da"
REFERRER_COMPANY = "azienda_segnalata_da"
REFERRER_FIELDS = (REFERRER_FREELANCER, REFERRER_COMPANY)
SIGNED_ELECTRONICALLY = "firmato elettronicamente"
# The fiscal kind of a freelancer on the flat-rate regime (regime forfettario): no VAT on the
# invoice and no withholding by rebase.
FLAT_RATE = "flat_rate"
# A letter written to be read and never sent (`create_draft`).
DRAFT_STATE = "draft"
_VARIABLE_NAME = re.compile(r"[a-z][a-z0-9_]{0,59}")


def _issued_by(issuer: str, day: str) -> str:
    """What the issuer's signature blank prints, since the issuer does not sign: the legal entity
    that issued the document, and when."""
    return f"Documento emesso da {issuer} il {day}"


@dataclass(frozen=True)
class SigningCopy:
    """What `render_for_signing` answers: the text it came from, the typeset copy, where the
    signing blanks sit, and the values it printed (the new version's `variables`)."""

    template: Template
    rendered: RenderedLetter
    blanks: list[SignatureBlank]
    variables: dict[str, Any]
    legal_entity_id: UUID


class LetterService:
    def __init__(
        self, session: Session, storage: DocumentStorage, settings: Settings | None = None
    ) -> None:
        self.session = session
        self.ctx = DocumentContext(session, storage, settings)
        self.uploads = DocumentUploads(self.ctx)
        self.engagements = EngagementRepository(session)
        self.templates = TemplateRepository(session)

    # ---- previews ---------------------------------------------------------------------------

    def preview_letter(
        self,
        engagement_id: UUID,
        variables: Mapping[str, str | None],
        actor: Actor,
        terms: ContractTerms | None = None,
    ) -> LetterPreview:
        """The engagement's letter as it would be written now, from the space's active template
        of its regime, with the retainer `terms` it would carry. Not stored; blank where the
        engagement or the freelancer lack a fact."""
        actor.require_admin("preview_engagement")
        engagement, freelancer = self._engagement(engagement_id)
        template = self._template(letters.ENGAGEMENT_LETTER, engagement.letter_type)
        terms = self._checked_terms(template, engagement, terms)
        return self._preview(
            template, engagement.letter_type, freelancer, engagement, variables, actor, terms
        )

    def preview_framework_agreement(
        self,
        freelancer_id: UUID,
        letter_type: str | None,
        actor: Actor,
        terms: ContractTerms | None = None,
    ) -> LetterPreview:
        """The framework agreement of a freelancer, `letter_type` omitted following the kind the
        freelancer was classified as (`occasional` for an occasional one, `ordinary` otherwise),
        with the `terms` it would be written with."""
        actor.require_admin("preview_engagement")
        freelancer = self._freelancer(freelancer_id)
        regime = self._regime(letter_type, freelancer)
        template = self._template(letters.FRAMEWORK_AGREEMENT, regime)
        terms = self._terms_for(template, terms)
        return self._preview(template, regime, freelancer, None, {}, actor, terms)

    # ---- stored letters -----------------------------------------------------------------------

    def create_letter(
        self,
        engagement_id: UUID,
        variables: Mapping[str, str | None],
        actor: Actor,
        terms: ContractTerms | None = None,
    ) -> LetterRead:
        """Writes the engagement's letter as a document of its freelancer: from a final text, the
        freelancer's tax data complete, and once (a second letter for an engagement is refused).
        `terms` makes it a fixed monthly retainer (`_letter_terms`)."""
        actor.require_admin("create_engagement_letter")
        engagement, freelancer = self._engagement(engagement_id, lock=True)
        if engagement.state != "draft":
            raise Conflict(
                ENTITY,
                "la lettera si scrive finché l'incarico è in bozza",
                state=engagement.state,
            )
        if self._existing(freelancer.id, letters.ENGAGEMENT_LETTER, engagement.id):
            raise Conflict(
                ENTITY, "questo incarico ha già la sua lettera", engagement_id=str(engagement.id)
            )
        return self._store(
            letters.ENGAGEMENT_LETTER,
            engagement.letter_type,
            freelancer,
            engagement,
            variables,
            actor,
            terms,
        )

    def create_framework_agreement(
        self,
        freelancer_id: UUID,
        letter_type: str | None,
        actor: Actor,
        terms: ContractTerms | None = None,
    ) -> LetterRead:
        """Writes a freelancer's framework agreement, with the `terms` it sets for itself. It
        belongs to the freelancer and hangs on no engagement; a freelancer holds one of each
        regime, and a second of the same is refused."""
        actor.require_admin("create_framework_agreement")
        freelancer = self._freelancer(freelancer_id)
        regime = self._regime(letter_type, freelancer)
        if self._existing(freelancer.id, letters.FRAMEWORK_AGREEMENT, None, regime):
            raise Conflict(
                ENTITY,
                "questo freelance ha già un contratto quadro di questo regime",
                freelancer_id=str(freelancer.id),
                letter_type=regime,
            )
        return self._store(letters.FRAMEWORK_AGREEMENT, regime, freelancer, None, {}, actor, terms)

    # ---- drafts ---------------------------------------------------------------------------------

    def create_draft(
        self, data: DocumentFromTemplate, template: Template, actor: Actor
    ) -> DocumentRead:
        """A framework agreement, a retainer contract or an engagement letter written from
        `template` as an unsigned draft of the freelancer: `create_document_from_template` on a
        letter template. The text may still be a draft (the page says so) and a missing fact
        prints as a blank, as in a preview; the signature block prints as blank lines. A draft
        is never sent for signature and stands in no live letter's way, so the freelancer's real
        framework agreement and the engagement's real letter are written as before.

        A framework agreement is the freelancer's (`customer_id`) and reads `contract_terms`; an
        engagement letter is written for `engagement_id`, whose freelancer owns it, reads
        `contract_terms` only as a fixed monthly retainer (`_letter_terms`), and the draft itself
        never carries the engagement (a letter that does is the one that leaves)."""
        actor.require_admin("create_letter_draft")
        kind = template.type
        if data.deal_id is not None or data.legal_entity_id is not None:
            raise ValidationFailed(
                ENTITY,
                "deal_id" if data.deal_id is not None else "legal_entity_id",
                "un contratto o una lettera è del freelance: indica customer_id, o engagement_id "
                "per una lettera di incarico",
                expected="customer_id del freelance",
            )
        engagement: Engagement | None = None
        if kind == letters.ENGAGEMENT_LETTER:
            if data.engagement_id is None:
                raise ValidationFailed(
                    ENTITY,
                    "engagement_id",
                    "una lettera di incarico si scrive per un incarico",
                    expected="engagement_id",
                )
            engagement, freelancer = self._engagement(data.engagement_id)
            if data.customer_id is not None and data.customer_id != freelancer.id:
                raise ValidationFailed(
                    ENTITY,
                    "customer_id",
                    "la lettera è del freelance dell'incarico",
                    expected=str(freelancer.id),
                )
            regime = engagement.letter_type
        else:
            if data.engagement_id is not None:
                raise ValidationFailed(
                    ENTITY,
                    "engagement_id",
                    "un contratto quadro è del freelance e non di un incarico",
                    expected="customer_id del freelance",
                )
            if data.customer_id is None:
                raise ValidationFailed(
                    ENTITY,
                    "customer_id",
                    "indica il freelance del contratto",
                    expected="customer_id del freelance",
                )
            freelancer = self._freelancer(data.customer_id)
            regime = self._regime(template.letter_type, freelancer)
        if template.letter_type is not None and template.letter_type != regime:
            raise ValidationFailed(
                ENTITY,
                "template_id",
                f"il template «{template.name}» è del regime «{template.letter_type}», "
                f"questo documento del regime «{regime}»",
                expected=f"un template del regime {regime}",
            )
        terms = self._checked_terms(template, engagement, data.contract_terms)
        variables = self._text_values(data.variables)
        custom_fields = self.ctx.validated_custom(data.custom_fields or {})
        freelancer_id, engagement_id = freelancer.id, (engagement.id if engagement else None)
        title = data.title
        template_id, template_name = template.id, template.name
        _, rendered, scope, legal_entity_id = self._render(
            template, regime, freelancer, engagement, variables, actor, terms
        )
        document = self.ctx.repo.add(
            Document(
                customer_id=freelancer_id,
                legal_entity_id=UUID(legal_entity_id),
                type=kind,
                title=title,
                letter_type=regime,
                text_version=rendered.version,
                signature_state=DRAFT_STATE,
                custom_fields=custom_fields,
            )
        )
        self.uploads.add_version_row(
            document,
            rendered.pdf,
            "application/pdf",
            actor,
            markdown_source=rendered.markdown,
            template_id=template_id,
            variables=self._stored_variables(scope, terms),
        )
        self.ctx.activities.record(
            "document",
            document.id,
            "created_from_template",
            actor,
            {
                "template": template_name,
                "kind": kind,
                "letter_type": regime,
                "text_version": rendered.version,
                "draft": True,
                "engagement_id": str(engagement_id) if engagement_id else None,
            },
        )
        self.session.commit()
        return DocumentRead.model_validate(document)

    # ---- the copy that leaves for signature -----------------------------------------------------

    def render_for_signing(
        self, document: Document, actor: Actor, *, framework_signed_on: dt.date | None
    ) -> "SigningCopy":
        """The document as it leaves for signature (`SigningService.dispatch`): written again from
        the space's active text of its kind and regime with the parties as they are today and the
        day it leaves in the issuer's blank (`Documento emesso da ... il ...`). The fields the
        administrator wrote when the letter was stored, and the terms the document was written
        with, are read back from its first version. A text still in draft never leaves, and
        neither does a draft document. Nothing is stored and nothing commits: the caller holds the
        row locks and keeps them until the envelope exists.

        `framework_signed_on` is the day the agreement the letter stands on was signed, printed in
        the letter's subtitle; a framework agreement has none."""
        if document.customer_id is None:
            raise NotFound("document", document.id)
        if document.signature_state == DRAFT_STATE:
            raise Conflict(
                ENTITY,
                "una bozza non parte per la firma: scrivi il documento da firmare",
                state=document.signature_state,
            )
        freelancer = self._freelancer(document.customer_id)
        engagement = (
            self.engagements.get(document.engagement_id) if document.engagement_id else None
        )
        if document.engagement_id is not None and engagement is None:
            raise NotFound("engagement", document.engagement_id)
        regime = document.letter_type or "ordinary"
        template = self._template(document.type, regime)
        letters.refuse_draft(template.body_markdown, template.name)
        written = self.session.scalars(
            select(DocumentVersion.variables)
            .where(DocumentVersion.document_id == document.id)
            .order_by(DocumentVersion.number)
            .limit(1)
        ).first()
        variables = {
            key: value
            for key, value in (written or {}).items()
            if key not in SCOPE_ROOTS and key not in REFERRER_FIELDS and isinstance(value, str)
        }
        # A letter keeps the referrer it was written with; only a «nessuno» is asked again, since
        # the referral may have been verified since.
        stored = {
            key: value
            for key in REFERRER_FIELDS
            if isinstance(value := (written or {}).get(key), str)
        }
        # The terms the document was written with, which the text that leaves must still read.
        terms = self._checked_terms(template, engagement, stored_terms(written))
        scope, legal_entity_id = self._scope(
            freelancer,
            engagement,
            variables,
            actor,
            framework_signed_on,
            stored,
            terms=terms,
            regime=regime,
            signing=True,
        )
        compiled = compile_text(template.body_markdown, scope)
        emitter = scope["emittente"]
        issuer = emitter.get("ragione_sociale") or ""
        return SigningCopy(
            template=template,
            rendered=typeset(compiled, issuer, self.ctx.settings, emitter=emitter),
            blanks=signature_blanks(compiled, issuer, self.ctx.settings, emitter=emitter),
            variables=self._stored_variables(scope, terms),
            legal_entity_id=UUID(legal_entity_id),
        )

    # ---- the work ---------------------------------------------------------------------------

    def _engagement(
        self, engagement_id: UUID, *, lock: bool = False
    ) -> tuple[Engagement, Organization]:
        engagement = self.engagements.get(engagement_id, lock=lock)
        if engagement is None:
            raise NotFound("engagement", engagement_id)
        if engagement.client_organization_id is not None and (
            self.engagements.visible_organization(engagement.client_organization_id) is None
        ):
            # The fee and the role are the client's business: a reader who cannot see the client
            # cannot see the engagement either (`EngagementService._read` redacts them).
            raise NotFound("engagement", engagement_id)
        return engagement, self._freelancer(engagement.freelancer_id)

    # ---- for the signing service: what it reads of the letters' own rules --------------------

    def freelancer(self, freelancer_id: UUID) -> Organization:
        """The live organization with the role `freelancer`."""
        return self._freelancer(freelancer_id)

    def template(self, kind: str, regime: str) -> Template:
        """The space's active text of `kind` and `regime`."""
        return self._template(kind, regime)

    def require_party_data(self, freelancer: Organization, regime: str) -> None:
        """The tax data a stored letter prints, or a refusal that names what is missing."""
        self._require_party_data(freelancer, regime)

    def _freelancer(self, freelancer_id: UUID) -> Organization:
        freelancer = self.engagements.organization(freelancer_id)
        if freelancer is None:
            raise NotFound("organization", freelancer_id)
        if "freelancer" not in freelancer.roles:
            raise ValidationFailed(
                ENTITY,
                "freelancer_id",
                "l'anagrafica non ha il ruolo di freelance: aggiungilo prima",
                expected="roles con freelancer",
            )
        return freelancer

    @staticmethod
    def _regime(letter_type: str | None, freelancer: Organization) -> str:
        regime = letter_type or rules.default_letter_type(freelancer.supplier_kind)
        return rules.check_letter_type(regime, freelancer.supplier_kind)

    def _template(self, kind: str, regime: str) -> Template:
        template = self.templates.active_letter(kind, regime)
        if template is None:
            raise NotFound("template", f"{kind}/{regime}")
        return template

    def _existing(
        self, freelancer_id: UUID, kind: str, engagement_id: UUID | None, regime: str | None = None
    ) -> Document | None:
        stmt = select(Document).where(
            Document.customer_id == freelancer_id,
            Document.type == kind,
            Document.deleted_at.is_(None),
            # A draft is written to be read: it stands in no letter's way.
            Document.signature_state.is_distinct_from(DRAFT_STATE),
        )
        if engagement_id is not None:
            stmt = stmt.where(Document.engagement_id == engagement_id)
        else:
            stmt = stmt.where(Document.engagement_id.is_(None))
        if regime is not None:
            stmt = stmt.where(Document.letter_type == regime)
        if kind == letters.FRAMEWORK_AGREEMENT:
            # A cancelled agreement, or one a notice ended, does not stand in a new one's way.
            stmt = stmt.where(
                or_(
                    Document.signature_state.is_(None),
                    Document.signature_state.not_in(("cancelled", "notice_served")),
                )
            )
        return self.session.execute(stmt).scalars().first()

    def _variables(self, variables: Mapping[str, str | None]) -> dict[str, Any]:
        """The administrator's own fields: lowercase words with underscores, none of the roots the
        records fill, and text of a sane length. What they say is printed as given."""
        if len(variables) > LETTER_VARIABLES_MAX:
            raise ValidationFailed(
                ENTITY, "variables", "troppi campi", expected=f"al massimo {LETTER_VARIABLES_MAX}"
            )
        checked: dict[str, Any] = {}
        for name, value in variables.items():
            if not _VARIABLE_NAME.fullmatch(name):
                raise ValidationFailed(
                    ENTITY,
                    name,
                    "il nome del campo e' parole minuscole con underscore",
                    expected="per esempio periodo_verifica",
                )
            if name in REFERRER_FIELDS:
                raise ValidationFailed(
                    ENTITY,
                    name,
                    "il nome di chi ha segnalato viene dall'hub: non si scrive qui",
                    expected="un campo che il testo dichiara",
                )
            if name in SCOPE_ROOTS:
                raise ValidationFailed(
                    ENTITY,
                    name,
                    "questo dato viene dall'incarico e dalle anagrafiche: non si scrive qui",
                    expected="un campo che il testo dichiara",
                )
            if name == TERMS_KEY:
                raise ValidationFailed(
                    ENTITY,
                    name,
                    "i termini del contratto si danno a parte, non come campo del testo",
                    expected="contract_terms",
                )
            if value is not None and "\x00" in value:
                raise ValidationFailed(ENTITY, name, "il campo ha caratteri non ammessi")
            if value is not None and len(value) > LETTER_VARIABLE_MAX_LENGTH:
                raise ValidationFailed(
                    ENTITY,
                    name,
                    f"il campo supera i {LETTER_VARIABLE_MAX_LENGTH} caratteri",
                    expected=f"al massimo {LETTER_VARIABLE_MAX_LENGTH} caratteri",
                )
            checked[name] = value
        return checked

    @staticmethod
    def _text_values(variables: Mapping[str, Any]) -> dict[str, str | None]:
        """The free-text fields of a draft as `_variables` checks them: a letter's fields are text
        (`create_document_from_template` takes values of any JSON type for other templates)."""
        for name, value in variables.items():
            if value is not None and not isinstance(value, str):
                raise ValidationFailed(
                    ENTITY,
                    name,
                    "i campi di un contratto o di una lettera sono testo",
                    expected="testo",
                )
        return dict(variables)

    @classmethod
    def _checked_terms(
        cls, template: Template, engagement: Engagement | None, terms: ContractTerms | None
    ) -> ContractTerms | None:
        """`terms` as `template` can print them: an engagement letter's checked against its
        engagement first (`_letter_terms`), then every kind's against what the text reads."""
        if terms is not None and template.type == letters.ENGAGEMENT_LETTER:
            terms = cls._letter_terms(engagement, terms)
        return cls._terms_for(template, terms)

    @staticmethod
    def _letter_terms(engagement: Engagement | None, terms: ContractTerms) -> ContractTerms:
        """The terms an engagement letter accepts: a fixed monthly retainer and nothing else. The
        monthly fee and its months are required; the notice, the payment term and the scope may
        replace the engagement's. The dates are the engagement's and a letter does not renew, so
        the months must match the engagement's dates when both ends are known. The committente of
        a retainer is rebase alone: an engagement that names a client is refused, since the
        letter would not print it, and the clients go in the scope instead."""
        if engagement is None:
            raise ValidationFailed(
                "contract_terms",
                "engagement_id",
                "i termini di una lettera valgono per il suo incarico",
                expected="engagement_id",
            )
        if terms.monthly_fee is None:
            raise ValidationFailed(
                "contract_terms",
                "monthly_fee",
                "una lettera di incarico prende i termini solo per un compenso fisso mensile: "
                "compenso, preavviso e pagamento di un incarico a giornata, a ore o a corpo sono "
                "quelli dell'incarico e i campi del testo",
                expected="monthly_fee e months",
            )
        if terms.starts_on is not None or terms.ends_on is not None:
            raise ValidationFailed(
                "contract_terms",
                "starts_on" if terms.starts_on is not None else "ends_on",
                "le date di una lettera sono quelle del suo incarico: cambiale sull'incarico",
                expected="nessuna data nei termini della lettera",
            )
        if not terms.auto_renewal:
            raise ValidationFailed(
                "contract_terms",
                "auto_renewal",
                "una lettera di incarico non si rinnova: finisce alla data di fine dell'incarico",
                expected="auto_renewal omesso",
            )
        if engagement.client_organization_id is not None:
            raise ValidationFailed(
                "contract_terms",
                "client_organization_id",
                "un incarico a compenso fisso mensile è affidato e pagato da rebase: l'incarico "
                "non ha un cliente, né un deal o un contratto che lo indichi, e i clienti si "
                "scrivono nell'ambito (scope)",
                expected="un incarico senza cliente",
            )
        if terms.payment_days is None and engagement.collection_days is not None:
            # The letter's retainer does not wait for the clients (its section 1), so it prints
            # neither the engagement's pay-on-collection term nor its clause.
            raise ValidationFailed(
                "contract_terms",
                "payment_days",
                "un compenso fisso mensile non aspetta il pagamento dei Clienti: indica il "
                "termine di pagamento della lettera",
                expected=f"1..{PAYMENT_DAYS_MAX}",
            )
        # The engagement's dates checked with the fee's months, then left out again: the text
        # prints the engagement's own.
        check_terms(
            terms.model_copy(
                update={"starts_on": engagement.starts_on, "ends_on": engagement.ends_on}
            )
        )
        return terms

    @staticmethod
    def _terms_for(template: Template, terms: ContractTerms | None) -> ContractTerms | None:
        """`terms`, checked, when `template` reads every one of them; a text that does not (one
        written before the terms existed, an occasional one) would print its own defaults
        instead, so it is refused and names the term it cannot print."""
        if terms is None:
            return None
        check_terms(terms)
        read = {
            path[1]
            for path in declared_paths(parse_template(template.body_markdown)).root
            if len(path) == 2 and path[0] == SCOPE_ROOT
        }
        for field, paths in paths_read_for(terms).items():
            if not set(paths) <= read:
                raise ValidationFailed(
                    "contract_terms",
                    field,
                    f"il testo «{template.name}» non legge questo termine del contratto e "
                    "stamperebbe il suo testo standard: aggiorna il template",
                    expected=", ".join(f"{SCOPE_ROOT}.{path}" for path in paths),
                )
        return terms

    @staticmethod
    def _stored_variables(scope: Mapping[str, Any], terms: ContractTerms | None) -> dict[str, Any]:
        """What a version keeps of its scope: the fields it printed that no record fills, and the
        terms it was written with (`TERMS_KEY`), which a later copy reads back."""
        variables = {key: value for key, value in scope.items() if key not in SCOPE_ROOTS}
        if terms is not None:
            variables[TERMS_KEY] = as_stored(terms)
        return variables

    def _scope(
        self,
        freelancer: Organization,
        engagement: Engagement | None,
        variables: Mapping[str, str | None],
        actor: Actor,
        framework_signed_on: dt.date | None = None,
        stored_referrers: Mapping[str, str] | None = None,
        *,
        terms: ContractTerms | None = None,
        regime: str | None = None,
        signing: bool = False,
    ) -> tuple[dict[str, Any], str]:
        """What the text reads, and the legal entity that issues it. The administrator's fields
        go in first and the records' own second, so a field cannot shadow `emittente`,
        `professionista`, `cliente`, `incarico`, `contratto` or `firma`.

        The issuer's signature block («firmato elettronicamente», «Documento emesso da ... il
        ...») is filled only for the copy that leaves for signature (`signing`): every other copy
        is unsigned and prints the block as blank lines."""
        legal_entity_id = self.ctx.legal_entity_of(freelancer)
        issuer_values = self.ctx.legal_entity.as_template_values(actor, legal_entity_id)[
            "emittente"
        ]
        party = OrganizationRead.model_validate(freelancer)
        today = today_local()
        issuer = issuer_values.get("ragione_sociale") or issuer_values.get("nome") or ""
        scope: dict[str, Any] = dict(self._variables(variables))
        scope["emittente"] = issuer_values
        scope["professionista"] = {
            "nome": party.legal_name,
            "partita_iva": party.vat_number,
            "codice_fiscale": party.tax_code,
            "email": party.email,
            "pec": party.certified_email or NOT_INDICATED,
            "domicilio": seat(party.address, party.postal_code, party.city, party.province),
            # A flag, never the value a text prints: it chooses the flat-rate clauses.
            "forfettario": freelancer.supplier_kind == FLAT_RATE,
        }
        scope["cliente"] = self._client(engagement)
        scope["incarico"] = (
            self._engagement_values(engagement, framework_signed_on) if engagement else {}
        )
        scope["contratto"] = contract_scope(terms, receipt=regime == "occasional")
        scope["firma"] = {
            "luogo": SIGNED_ELECTRONICALLY if signing else None,
            "data": None,
            "rebase": _issued_by(issuer, letters.italian_date(today)) if signing else None,
            "professionista": None,
            "cliente": None,
        }
        scope["oggi"] = today.isoformat()
        scope.update(self._referrers(freelancer, engagement, stored_referrers or {}))
        if engagement is not None and not scope.get("impegno") and engagement.days_per_week:
            scope["impegno"] = letters.days_per_week_words(engagement.days_per_week)
        return scope, str(legal_entity_id)

    def _referrers(
        self, freelancer: Organization, engagement: Engagement | None, stored: Mapping[str, str]
    ) -> dict[str, str]:
        """Who referred the freelancer and the company, as the hub names them for a verified
        referral (collaborators design § 5, «What the CRM reads from the hub»), asked at render
        and at send. A value already stored with the letter is kept; «nessuno» is printed when the
        referral is unverified, when the party has no hub id and when the call fails, since a
        letter must never say what nobody proved. The company is the one behind the engagement's
        deal (`rebase:request=<hub company id>`): a framework agreement, which has no engagement,
        asks only for the freelancer's."""
        out = {
            key: stored[key] if stored.get(key, FLAGGED_NONE) != FLAGGED_NONE else FLAGGED_NONE
            for key in REFERRER_FIELDS
        }
        asking = [key for key in REFERRER_FIELDS if out[key] == FLAGGED_NONE]
        company: UUID | None = None
        if engagement is not None and engagement.deal_id is not None:
            company = hub_company_of(
                self.session.scalar(select(Deal.rebase_refs).where(Deal.id == engagement.deal_id))
                or []
            )
        freelancer_id = freelancer.hub_freelancer_id if REFERRER_FREELANCER in asking else None
        company_id = company if REFERRER_COMPANY in asking else None
        if freelancer_id is None and company_id is None:
            return out
        answer = HubLink(self.ctx.settings).referrer_names(freelancer_id, company_id)
        out[REFERRER_FREELANCER] = (
            answer.freelancer
            if freelancer_id is not None and answer.freelancer
            else out[REFERRER_FREELANCER]
        )
        out[REFERRER_COMPANY] = (
            answer.company if company_id is not None and answer.company else out[REFERRER_COMPANY]
        )
        return out

    def _client(self, engagement: Engagement | None) -> dict[str, Any]:
        if engagement is None or engagement.client_organization_id is None:
            return {}
        client = self.engagements.visible_organization(engagement.client_organization_id)
        if client is None:
            return {}
        return {
            "ragione_sociale": client.legal_name,
            "partita_iva": client.vat_number,
            "sede": seat(client.address, client.postal_code, client.city, client.province),
            "pec": client.certified_email,
            "codice_sdi": client.sdi_code,
        }

    @staticmethod
    def _engagement_values(
        engagement: Engagement, framework_signed_on: dt.date | None = None
    ) -> dict[str, Any]:
        """What the engagement says, checked again by the rules that refused it when it was
        written: a fee above zero, ordered dates and a payment term within the law. A value the
        engagement does not hold is `None`, which prints as a blank line."""
        rules.check_fee(engagement.fee, engagement.fee_unit)
        rules.check_dates(engagement.starts_on, engagement.ends_on)
        receipt = engagement.letter_type == "occasional"
        term = letters.payment_term(
            engagement.payment_rule,
            engagement.payment_days,
            engagement.payment_end_of_month,
            engagement.collection_days,
            receipt=receipt,
        )
        return {
            "numero": engagement.letter_number,
            "data_contratto_quadro": (
                letters.italian_date(framework_signed_on) if framework_signed_on else None
            ),
            "ruolo": engagement.role,
            "data_inizio": letters.italian_date(engagement.starts_on),
            "data_fine": letters.italian_date(engagement.ends_on) if engagement.ends_on else None,
            "modalita": letters.FEE_MODE_PHRASE[engagement.fee_unit],
            "compenso": letters.italian_money(engagement.fee),
            "unita": letters.FEE_UNIT_PHRASE[engagement.fee_unit],
            "termine_pagamento": term,
            "giorni_incasso": engagement.collection_days,
        }

    def _render(
        self,
        template: Template,
        regime: str,
        freelancer: Organization,
        engagement: Engagement | None,
        variables: Mapping[str, str | None],
        actor: Actor,
        terms: ContractTerms | None = None,
    ) -> tuple[Template, RenderedLetter, dict[str, Any], str]:
        """An unsigned copy of `template`: the issuer's signature block prints as blanks."""
        scope, legal_entity_id = self._scope(
            freelancer, engagement, variables, actor, terms=terms, regime=regime
        )
        compiled = compile_text(template.body_markdown, scope)
        emitter = scope["emittente"]
        issuer = emitter.get("ragione_sociale") or ""
        # Everything the render reads is read; end the transaction before the compile, which takes
        # seconds and must not hold a pooled connection while it does.
        self.session.commit()
        rendered = typeset(compiled, issuer, self.ctx.settings, emitter=emitter)
        return template, rendered, scope, legal_entity_id

    def _preview(
        self,
        template: Template,
        regime: str,
        freelancer: Organization,
        engagement: Engagement | None,
        variables: Mapping[str, str | None],
        actor: Actor,
        terms: ContractTerms | None = None,
    ) -> LetterPreview:
        kind = template.type
        template, rendered, scope, _ = self._render(
            template, regime, freelancer, engagement, variables, actor, terms
        )
        return LetterPreview(
            kind=kind,
            letter_type=regime,
            template_id=template.id,
            text_version=rendered.version,
            draft=rendered.draft,
            number=scope["incarico"].get("numero") if engagement else None,
            blank=rendered.blank,
            markdown=rendered.markdown,
            pdf=rendered.pdf,
        )

    def _require_party_data(self, freelancer: Organization, regime: str) -> None:
        """A stored letter names its freelancer: the tax code and the address always, and the VAT
        number on an ordinary letter (an occasional one is paid on a receipt and prints none)."""
        missing = [
            name
            for name, value in (
                ("tax_code", freelancer.tax_code),
                ("address", freelancer.address),
                ("vat_number", freelancer.vat_number if regime == "ordinary" else "-"),
            )
            if not value
        ]
        if missing:
            raise ValidationFailed(
                ENTITY,
                missing[0],
                "mancano i dati fiscali del freelance che la lettera stampa: " + ", ".join(missing),
                expected="codice fiscale e indirizzo, e la partita IVA su una lettera ordinaria",
            )

    def _store(
        self,
        kind: str,
        regime: str,
        freelancer: Organization,
        engagement: Engagement | None,
        variables: Mapping[str, str | None],
        actor: Actor,
        terms: ContractTerms | None = None,
    ) -> LetterRead:
        self._require_party_data(freelancer, regime)
        # A text still in draft is never written as a letter that could go out: refused before the
        # compile, not after it.
        text = self._template(kind, regime)
        letters.refuse_draft(text.body_markdown, text.name)
        terms = self._checked_terms(text, engagement, terms)
        engagement_id = engagement.id if engagement else None
        freelancer_id, number = freelancer.id, (engagement.letter_number if engagement else None)
        template, rendered, scope, legal_entity_id = self._render(
            text, regime, freelancer, engagement, variables, actor, terms
        )
        if engagement is not None:
            # The render released the row lock: the engagement may have left draft meanwhile.
            self.session.refresh(engagement)
            if engagement.state != "draft":
                raise Conflict(ENTITY, "l'incarico non è più in bozza", state=engagement.state)
        try:
            document = self.ctx.repo.add(
                Document(
                    customer_id=freelancer_id,
                    engagement_id=engagement_id,
                    legal_entity_id=UUID(legal_entity_id),
                    type=kind,
                    title=self._title(kind, scope, number),
                    letter_type=regime,
                    text_version=rendered.version,
                    signature_state="generated",
                )
            )
        except IntegrityError as exc:
            # Two requests wrote the same letter at once: the partial unique indexes of
            # `documents` let one through.
            self.session.rollback()
            raise Conflict(
                ENTITY, "questa lettera è già stata scritta", kind=kind, letter_type=regime
            ) from exc
        self.uploads.add_version_row(
            document,
            rendered.pdf,
            "application/pdf",
            actor,
            markdown_source=rendered.markdown,
            template_id=template.id,
            variables=self._stored_variables(scope, terms),
        )
        self.ctx.activities.record(
            "document",
            document.id,
            "letter_created",
            actor,
            {"kind": kind, "letter_type": regime, "text_version": rendered.version},
        )
        self.session.commit()
        return LetterRead(
            document=DocumentRead.model_validate(document),
            engagement_id=engagement_id,
            letter_type=regime,
            text_version=rendered.version,
            number=number,
            blank=rendered.blank,
        )

    @staticmethod
    def _title(kind: str, scope: Mapping[str, Any], number: str | None) -> str:
        name = scope["professionista"]["nome"]
        if kind == letters.ENGAGEMENT_LETTER:
            return f"Lettera di incarico n. {number or '?'} · {name}"[:200]
        if scope["contratto"]["a_canone"]:
            return f"Contratto di collaborazione · {name}"[:200]
        return f"Contratto quadro · {name}"[:200]
