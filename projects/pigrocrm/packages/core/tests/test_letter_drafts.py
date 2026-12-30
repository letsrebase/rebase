"""Retainer contracts, the flat-rate regime, the unsigned signature block and letter drafts: a
framework agreement written with its own terms (`collaborators/terms.py`), a freelancer on the
flat-rate regime who is charged neither VAT nor withholding, previews and stored letters that
print no signature, and `create_document_from_template` on a letter template, which writes an
unsigned draft that never leaves for signature and stands in no letter's way.
"""

import datetime as dt
from decimal import Decimal
from io import BytesIO
from pathlib import Path

import pytest
from fakes.letter_world import ADMIN, COLLABORATOR, World, needs_binaries
from pypdf import PdfReader
from sqlalchemy import select
from sqlalchemy.orm import Session

from pigrocrm.core.actor import Actor
from pigrocrm.core.collaborators import terms as T
from pigrocrm.core.collaborators.signing import SigningService
from pigrocrm.core.db import today_local
from pigrocrm.core.documents.models import Document, DocumentVersion
from pigrocrm.core.documents.schemas import DocumentFromTemplate
from pigrocrm.core.documents.service import DocumentService
from pigrocrm.core.errors import AgentForbidden, Conflict, PermissionDenied, ValidationFailed
from pigrocrm.core.templates.models import Template
from pigrocrm.core.templates.schemas import TemplateUpdate
from pigrocrm.core.templates.service import TemplateService

AGENT = Actor(id=None, type="mcp", role="admin")  # type: ignore[arg-type]
RETAINER = T.ContractTerms(
    monthly_fee=Decimal("7080.00"),
    months=12,
    starts_on=dt.date(2027, 1, 1),
    ends_on=dt.date(2027, 12, 31),
    auto_renewal=False,
    notice_months=1,
    payment_days=60,
    payment_end_of_month=True,
    scope="attività per Acme e altri clienti di rebase",
)
# A letter's retainer: no dates (they are the engagement's) and no renewal.
LETTER_RETAINER = T.ContractTerms(
    monthly_fee=Decimal("7080.00"),
    months=12,
    notice_months=1,
    payment_days=60,
    payment_end_of_month=True,
    scope="attività per Acme e altri clienti di rebase",
)
YEAR_2027 = {"deal_id": None, "starts_on": dt.date(2027, 1, 1), "ends_on": dt.date(2027, 12, 31)}
SIGNATURE_WORDS = ("firmato elettronicamente", "Documento emesso da")


@pytest.fixture
def world(db_session: Session, tmp_path: Path) -> World:
    return World(db_session, tmp_path)


def _plain(text: str) -> str:
    return " ".join(text.replace("\\", "").split())


def _words(pdf: bytes) -> str:
    return " ".join(" ".join(page.extract_text() for page in PdfReader(BytesIO(pdf)).pages).split())


def _documents(world: World) -> DocumentService:
    return DocumentService(world.session, world.storage)


def _first_version(session: Session, document_id: object) -> DocumentVersion:
    return session.scalars(
        select(DocumentVersion)
        .where(DocumentVersion.document_id == document_id)
        .order_by(DocumentVersion.number)
        .limit(1)
    ).one()


def _named(session: Session, name: str) -> Template:
    return session.scalars(select(Template).where(Template.name == name)).one()


# ---- a retainer and the flat-rate regime --------------------------------------------------------


@needs_binaries
def test_a_retainer_preview_for_a_flat_rate_freelancer_prints_its_terms_and_no_signature(
    world: World,
) -> None:
    who = world.freelancer(supplier_kind="flat_rate")
    preview = world.letters.preview_framework_agreement(who.id, None, ADMIN, RETAINER)
    assert (preview.kind, preview.letter_type, preview.text_version) == (
        "framework_agreement",
        "ordinary",
        "1.2",
    )
    text = _plain(preview.markdown)
    words = _words(preview.pdf)
    for printed in (
        "7.080,00 € al mese, per 12 mesi, pari a 84.960,00 € in tutto",
        "dal 01/01/2027 al 31/12/2027",
        "non si rinnova automaticamente",
        "con un preavviso di 1 mese",
        "in proporzione ai giorni di calendario",
        "60 giorni data fattura fine mese.",
        "L'Ambito della collaborazione è: attività per Acme e altri clienti di rebase.",
        "art. 1, commi 54-89, L. 190/2014 e s.m.i., non soggetta a IVA né a ritenuta d'acconto",
    ):
        assert printed in text, printed
    for absent in ("tariffa giornaliera", "al netto dell'IVA", "entro 60 giorni dal ricevimento"):
        assert absent not in text, absent
    # Nobody signed or issued a preview: the issuer's block is a pair of blank lines.
    for signature in SIGNATURE_WORDS:
        assert signature not in text and signature not in words
    assert {"luogo firma", "firma rebase", "firma professionista"} <= set(preview.blank)


@needs_binaries
def test_the_default_texts_keep_the_ordinary_regime_and_a_flat_rate_letter_drops_the_vat(
    world: World,
) -> None:
    ordinary = world.freelancer()
    agreement = _plain(world.letters.preview_framework_agreement(ordinary.id, None, ADMIN).markdown)
    assert "Il Contratto dura 12 mesi dalla firma e si rinnova automaticamente" in agreement
    assert "30 giorni data fattura fine mese, salvo che la Lettera di incarico" in agreement
    assert "Il Compenso è al netto dell'IVA, se dovuta." in agreement
    assert "rebase opera la ritenuta d'acconto quando la legge la prevede." in agreement
    assert "forfettario" not in agreement
    letter = world.letters.preview_letter(world.engagement(ordinary).id, {}, ADMIN)
    assert "Compenso, IVA esclusa" in letter.markdown and "forfettario" not in letter.markdown
    assert "luogo firma" in letter.blank and "firma rebase" in letter.blank

    flat = world.freelancer(supplier_kind="flat_rate")
    flat_letter = _plain(
        world.letters.preview_letter(world.engagement(flat).id, {}, ADMIN).markdown
    )
    assert "Compenso, IVA esclusa" not in flat_letter
    assert "**Regime forfettario.**" in flat_letter
    assert "non soggetta a IVA né a ritenuta d'acconto" in flat_letter
    flat_agreement = _plain(
        world.letters.preview_framework_agreement(flat.id, None, ADMIN).markdown
    )
    # Flat rate without a retainer: the agreement paid letter by letter, with no VAT.
    assert "la tariffa giornaliera che chiede" in flat_agreement
    assert "al netto dell'IVA" not in flat_agreement
    assert "rebase opera la ritenuta d'acconto" not in flat_agreement


@needs_binaries
def test_a_stored_retainer_prints_no_signature_and_its_signing_copy_does(
    db_session: Session, world: World
) -> None:
    who = world.freelancer(supplier_kind="flat_rate")
    stored = world.letters.create_framework_agreement(who.id, None, ADMIN, RETAINER)
    document = db_session.get(Document, stored.document.id)
    assert document is not None
    assert document.title.startswith("Contratto di collaborazione · ")
    assert document.signature_state == "generated"
    version = _first_version(db_session, document.id)
    assert version.variables is not None
    assert version.variables[T.TERMS_KEY]["monthly_fee"] == "7080.00"
    assert "contratto" not in version.variables
    assert version.markdown_source is not None
    for signature in SIGNATURE_WORDS:
        assert signature not in _plain(version.markdown_source)

    # The copy that leaves reads the terms back and is the only one the issuer signs.
    copy = world.letters.render_for_signing(document, ADMIN, framework_signed_on=None)
    signing_text = _plain(copy.rendered.markdown)
    assert "firmato elettronicamente" in signing_text
    assert "Documento emesso da rebase S.r.l. il" in signing_text
    assert "7.080,00 € al mese" in signing_text and "dal 01/01/2027 al 31/12/2027" in signing_text
    assert copy.variables[T.TERMS_KEY] == version.variables[T.TERMS_KEY]
    # The freelancer still has the agreement: a second of the regime is refused, terms or not.
    with pytest.raises(Conflict, match="contratto quadro"):
        world.letters.create_framework_agreement(who.id, None, ADMIN, RETAINER)


@needs_binaries
def test_a_signed_retainer_that_does_not_renew_has_no_renewal_and_a_renewing_one_its_own(
    db_session: Session, world: World
) -> None:
    signed_at = dt.datetime(2026, 12, 20, 10, 0, tzinfo=dt.UTC)
    reads = {}
    for name, terms in (
        ("fixed", RETAINER),
        ("renewing", T.ContractTerms(starts_on=dt.date(2027, 1, 1), notice_months=2)),
    ):
        who = world.freelancer(legal_name=f"Freelance {name}")
        stored = world.letters.create_framework_agreement(who.id, None, ADMIN, terms)
        document = db_session.get(Document, stored.document.id)
        assert document is not None
        document.signature_state, document.signed_at = "signed", signed_at
        db_session.commit()
        signing = SigningService(db_session, world.storage, documenso=None, sender=None)
        reads[name] = signing.read(document.id)
    assert reads["fixed"].active and reads["fixed"].renewal is None
    assert reads["fixed"].last_notice_day is None
    renewing = T.ContractTerms(starts_on=dt.date(2027, 1, 1), notice_months=2)
    renewal = T.next_renewal(renewing, signed_at.date(), today_local())
    assert renewal is not None and reads["renewing"].renewal == renewal
    assert reads["renewing"].last_notice_day == T.last_notice_day(renewing, renewal)


def test_terms_are_refused_by_a_text_that_cannot_print_them(
    db_session: Session, world: World
) -> None:
    occasional = world.freelancer(supplier_kind="occasional", vat_number=None)
    with pytest.raises(ValidationFailed, match="non legge"):
        world.letters.preview_framework_agreement(occasional.id, None, ADMIN, RETAINER)
    with pytest.raises(ValidationFailed, match="mesi"):
        world.letters.preview_framework_agreement(
            world.freelancer().id, None, ADMIN, T.ContractTerms(monthly_fee=Decimal("100"))
        )
    # A space still on a text written before the terms gets told to update it, not a contract
    # that silently says thirty days.
    template = world.final_template("framework_agreement", "ordinary")
    old = (
        '---\ntitle: Contratto quadro\nversion: "1.1"\nstatus: final\n---\n\n'
        "{{professionista.nome}}"
    )
    TemplateService(db_session).update(template.id, TemplateUpdate(body_markdown=old), ADMIN)
    who = world.freelancer()
    with pytest.raises(ValidationFailed, match="aggiorna il template"):
        world.letters.create_framework_agreement(
            who.id, None, ADMIN, T.ContractTerms(notice_days=60)
        )
    assert db_session.scalars(select(Document).where(Document.customer_id == who.id)).all() == []


# ---- a letter's retainer -------------------------------------------------------------------------


@needs_binaries
def test_a_retainer_letter_is_written_read_back_and_signed_with_its_terms(
    db_session: Session, world: World
) -> None:
    who = world.freelancer(supplier_kind="flat_rate")
    engagement = world.engagement(who, **YEAR_2027)
    preview = world.letters.preview_letter(
        engagement.id, {"attivita": "Sviluppo"}, ADMIN, LETTER_RETAINER
    )
    assert (preview.kind, preview.text_version) == ("engagement_letter", "1.4")
    text = _plain(preview.markdown)
    for printed in (
        "affidato e pagato da rebase, che ne è il solo committente",
        "**Ambito e Clienti:** attività per Acme e altri clienti di rebase.",
        "7.080,00 € al mese, per 12 mesi: 84.960,00 € in tutto",
        "60 giorni data fattura fine mese",
        "con 1 mese di preavviso",
        "**Regime forfettario.**",
        "- **Inizio:** 1° gennaio 2027.",
        "- **Fine:** 31 dicembre 2027.",
    ):
        assert printed in text, printed
    for absent in ("450,00 €", "Consuntivazione", "Rendiconto e", *SIGNATURE_WORDS):
        assert absent not in text, absent

    stored = world.letters.create_letter(engagement.id, {}, ADMIN, LETTER_RETAINER)
    document = db_session.get(Document, stored.document.id)
    assert document is not None
    version = _first_version(db_session, document.id)
    assert version.variables is not None
    assert T.stored_terms(version.variables) == LETTER_RETAINER
    # The copy that leaves reads the retainer back from the letter it was written as.
    copy = world.letters.render_for_signing(
        document, ADMIN, framework_signed_on=dt.date(2026, 12, 30)
    )
    signing_text = _plain(copy.rendered.markdown)
    assert "7.080,00 € al mese" in signing_text and "firmato elettronicamente" in signing_text
    assert T.stored_terms(copy.variables) == LETTER_RETAINER


@needs_binaries
def test_a_retainer_letter_draft_comes_from_create_document_from_template(
    db_session: Session, world: World
) -> None:
    who = world.freelancer()
    engagement = world.engagement(who, **YEAR_2027)
    template = world.final_template("engagement_letter", "ordinary")
    read = _documents(world).create_from_template(
        DocumentFromTemplate(
            template_id=template.id,
            engagement_id=engagement.id,
            title="Lettera 2027 (bozza)",
            contract_terms=LETTER_RETAINER,
        ),
        ADMIN,
    )
    version = _first_version(db_session, read.id)
    assert T.stored_terms(version.variables) == LETTER_RETAINER
    text = _plain(version.markdown_source or "")
    assert "Compenso, IVA esclusa | 7.080,00 € al mese" in text


def test_a_letter_takes_terms_only_as_a_retainer_that_fits_its_engagement(world: World) -> None:
    who = world.freelancer()
    fitting = world.engagement(who, **YEAR_2027)

    def refused(match: str, engagement_id: object, terms: T.ContractTerms) -> None:
        with pytest.raises(ValidationFailed, match=match):
            world.letters.preview_letter(engagement_id, {}, ADMIN, terms)  # type: ignore[arg-type]

    refused("solo per un compenso fisso mensile", fitting.id, T.ContractTerms(notice_months=1))
    refused(
        "date di una lettera",
        fitting.id,
        LETTER_RETAINER.model_copy(update={"starts_on": dt.date(2027, 1, 1)}),
    )
    refused(
        "non si rinnova", fitting.id, LETTER_RETAINER.model_copy(update={"auto_renewal": False})
    )
    refused("coprono 12 mesi", fitting.id, LETTER_RETAINER.model_copy(update={"months": 6}))
    # The committente of a retainer is rebase: an engagement that names a client is refused.
    with_client = world.engagement(
        who, starts_on=dt.date(2027, 1, 1), ends_on=dt.date(2027, 12, 31)
    )
    refused("affidato e pagato da rebase", with_client.id, LETTER_RETAINER)
    # It never waits for the clients' payment.
    on_collection = world.engagement(
        who,
        **YEAR_2027,
        payment_rule="on_collection",
        payment_days=None,
        payment_end_of_month=False,
        collection_days=15,
    )
    refused(
        "non aspetta il pagamento",
        on_collection.id,
        LETTER_RETAINER.model_copy(update={"payment_days": None, "payment_end_of_month": False}),
    )
    world.letters.preview_letter(on_collection.id, {}, ADMIN, LETTER_RETAINER)


# ---- drafts through create_document_from_template ----------------------------------------------


@needs_binaries
def test_a_draft_from_a_template_is_unsigned_never_sent_and_blocks_nothing(
    db_session: Session, world: World
) -> None:
    who = world.freelancer(supplier_kind="flat_rate")
    template = world.final_template("framework_agreement", "ordinary")
    read = _documents(world).create_from_template(
        DocumentFromTemplate(
            template_id=template.id,
            customer_id=who.id,
            title="Contratto di collaborazione 2027 (bozza)",
            contract_terms=RETAINER,
        ),
        ADMIN,
    )
    document = db_session.get(Document, read.id)
    assert document is not None
    assert (document.type, document.customer_id, document.engagement_id) == (
        "framework_agreement",
        who.id,
        None,
    )
    assert (document.signature_state, document.letter_type, document.text_version) == (
        "draft",
        "ordinary",
        "1.2",
    )
    assert document.title == "Contratto di collaborazione 2027 (bozza)"
    assert document.envelope_id is None and document.sent_at is None
    version = _first_version(db_session, document.id)
    assert version.template_id == template.id and version.variables is not None
    assert T.stored_terms(version.variables) == RETAINER
    pdf = world.storage.get(version.storage_key)
    assert pdf.startswith(b"%PDF-")
    assert version.markdown_source is not None
    text = _plain(version.markdown_source)
    assert "7.080,00 € al mese" in text and "non soggetta a IVA né a ritenuta d'acconto" in text
    for signature in SIGNATURE_WORDS:
        assert signature not in text and signature not in _words(pdf)

    # Never sent, and the real agreement is written as if the draft were not there.
    with pytest.raises(Conflict, match="bozza"):
        world.letters.render_for_signing(document, ADMIN, framework_signed_on=None)
    real = world.letters.create_framework_agreement(who.id, None, ADMIN, RETAINER)
    assert real.document.id != document.id
    again = _documents(world).create_from_template(
        DocumentFromTemplate(template_id=template.id, customer_id=who.id, title="Altra bozza"),
        ADMIN,
    )
    assert again.id not in (document.id, real.document.id)


@needs_binaries
def test_an_engagement_letter_draft_hangs_on_no_engagement_and_the_letter_is_still_written(
    db_session: Session, world: World
) -> None:
    who = world.freelancer()
    engagement = world.engagement(who)
    template = world.final_template("engagement_letter", "ordinary")
    read = _documents(world).create_from_template(
        DocumentFromTemplate(
            template_id=template.id,
            engagement_id=engagement.id,
            title="Lettera (bozza)",
            variables={"attivita": "Sviluppo del backend"},
        ),
        ADMIN,
    )
    document = db_session.get(Document, read.id)
    assert document is not None
    assert (document.type, document.customer_id, document.engagement_id) == (
        "engagement_letter",
        who.id,
        None,
    )
    assert document.signature_state == "draft"
    text = _plain(_first_version(db_session, document.id).markdown_source or "")
    assert "Sviluppo del backend" in text and "450,00 €" in text
    stored = world.letters.create_letter(engagement.id, {}, ADMIN)
    assert stored.document.id != document.id and stored.engagement_id == engagement.id


@needs_binaries
def test_a_draft_may_come_from_a_text_in_draft_and_a_freelancer_without_tax_data(
    db_session: Session, world: World
) -> None:
    template = world.final_template("framework_agreement", "ordinary")
    body = template.body_markdown.replace("status: final", "status: draft", 1)
    TemplateService(db_session).update(template.id, TemplateUpdate(body_markdown=body), ADMIN)
    who = world.freelancer(tax_code=None, vat_number=None, address=None)
    read = _documents(world).create_from_template(
        DocumentFromTemplate(template_id=template.id, customer_id=who.id, title="Bozza"), ADMIN
    )
    document = db_session.get(Document, read.id)
    assert document is not None and document.signature_state == "draft"


@needs_binaries
def test_an_agent_writes_a_draft_but_never_the_agreement_itself(world: World) -> None:
    who = world.freelancer(supplier_kind="flat_rate")
    template = world.final_template("framework_agreement", "ordinary")
    read = _documents(world).create_from_template(
        DocumentFromTemplate(
            template_id=template.id, customer_id=who.id, title="Bozza", contract_terms=RETAINER
        ),
        AGENT,
    )
    assert read.type == "framework_agreement"
    with pytest.raises(AgentForbidden):
        world.letters.create_framework_agreement(who.id, None, AGENT, RETAINER)


def test_a_draft_refuses_what_does_not_fit_its_template(db_session: Session, world: World) -> None:
    who = world.freelancer()
    engagement = world.engagement(who)
    framework = world.final_template("framework_agreement", "ordinary")
    letter = world.final_template("engagement_letter", "ordinary")
    nda = _named(db_session, "Accordo di riservatezza")
    documents = _documents(world)

    def refused(match: str, actor: Actor = ADMIN, **fields: object) -> None:
        with pytest.raises(ValidationFailed, match=match):
            documents.create_from_template(
                DocumentFromTemplate(title="Bozza", **fields),  # type: ignore[arg-type]
                actor,
            )

    refused("engagement_id", template_id=framework.id, engagement_id=engagement.id)
    refused("customer_id", template_id=framework.id)
    refused("deal_id", template_id=framework.id, customer_id=who.id, deal_id=world.deal_id)
    # A letter's dates are its engagement's: the agreement's term is not a letter's.
    refused(
        "date di una lettera",
        template_id=letter.id,
        engagement_id=engagement.id,
        contract_terms=RETAINER,
    )
    refused("engagement_id", template_id=letter.id, customer_id=who.id)
    refused(
        "customer_id",
        template_id=letter.id,
        engagement_id=engagement.id,
        customer_id=world.freelancer().id,
    )
    refused("testo", template_id=framework.id, customer_id=who.id, variables={"attivita": 3})
    refused("vale solo", template_id=nda.id, customer_id=who.id, contract_terms=RETAINER)
    refused("vale solo", template_id=nda.id, customer_id=who.id, engagement_id=engagement.id)
    with pytest.raises(PermissionDenied):
        documents.create_from_template(
            DocumentFromTemplate(template_id=framework.id, customer_id=who.id, title="Bozza"),
            COLLABORATOR,
        )
    assert (
        db_session.scalars(select(Document).where(Document.signature_state == "draft")).all() == []
    )
