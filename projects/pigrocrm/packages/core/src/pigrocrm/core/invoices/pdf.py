"""From a frozen `InvoiceForExport` to PDF bytes, through slice 2's pipeline unchanged.

Separate from `render/pdf.py` on purpose: that module is the generic Pandoc/Typst
runner and the only place in the codebase that spawns a process, and it must stay
ignorant of invoices. This module knows about invoices and nothing about subprocesses.

Every value in the scope is a **string already formatted for display**. Amounts are
never handed to the template as `Decimal` for the template to format, and never
re-parsed from text: the previous system applied a percentage to a total it had read
back out of a formatted string, and that is the class of defect this separation removes.

The layout is the one approved on 2026-12-01 (REB-1186, `docs/design/DECISIONS.md`), which
replaced the inherited register's (ORB-102): the emitter block top left, the document's
kind and number top right, a band with the amount to pay, the dates and the IBAN, the
customer and the payment details side by side, a five-column detail table, the totals,
and the declarations at the foot. `1.760,00 €` and `dd/mm/yyyy` throughout.
"""

from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from typing import Any

from pigrocrm.core.config import Settings
from pigrocrm.core.invoices.naming import number_complete
from pigrocrm.core.invoices.schemas import InvoiceForExport, InvoiceLineRead
from pigrocrm.core.legal_entities.assets import logo_file_in
from pigrocrm.core.money import round_money
from pigrocrm.core.render.pdf import ASSETS_DIR, logo_flags, render_pdf
from pigrocrm.core.templates.renderer import render_template
from pigrocrm.core.templates.scope import CUSTOMER_KEYS, LEGAL_ENTITY_KEYS, TAX_KEYS, italian_keys

# One template for the fattura and the proforma, with the declaration under a
# condition: two files that were meant to stay identical drifted once (ORB-102), and a
# condition cannot drift.
INVOICE_TEMPLATE = ASSETS_DIR / "template-invoice.md"
# The invoice's own page and emitter block, not `render/pdf.py`'s `build_header`: offers
# and time reports keep the shared two-line header and the contacts footer, an invoice
# prints the emitter's whole fiscal identity at the top of its first page. The
# collaborators' letters include the same file, so a contract and a proforma of one legal
# entity share their palette, emitter block and footer.
INVOICE_HEADER_TEMPLATE = ASSETS_DIR / "header-invoice.typ.template"

# In the body of the document, not a watermark: a watermark is a thing a print can
# lose, and this is one of four independent mechanisms keeping a proforma from being
# paid as an invoice. It sits beside the number, under «Fattura proforma». Asserted
# verbatim by the tests, so it is a constant rather than a string typed twice.
PROFORMA_DECLARATION = "NON COSTITUISCE FATTURA"

# A draft fattura's live preview (REB-1188): it has no number until `issue` consumes one,
# so the number slot names the state, and the box beside it says the page is not a
# document anyone may book. Never stored: only `preview_pdf` renders a draft.
DRAFT_NUMBER = "Bozza"
DRAFT_DECLARATION = "NON ANCORA EMESSA"

# The line at the foot of a fiscal document's PDF: the PDF is a copy, the XML through the
# SdI is the invoice. No rule asks for these words on a sale to a VAT payer; they keep a
# customer from booking the PDF as the original (Lorenzo's call, 2026-12-01, REB-1186).
COURTESY_COPY_DECLARATION = (
    "Copia di cortesia. Il documento fiscalmente valido è la fattura elettronica "
    "trasmessa tramite il Sistema di Interscambio."
)

CODE_RECIPIENT_FALLBACK = "0000000"
_EMPTY = ""

# The words for FPR12's `RegimeFiscaleType`, as the emitter block prints them after the
# code (`Regime fiscale RF19 Regime forfettario`). A code this table does not know prints
# alone rather than failing the render: the profile validates the code, not this file.
Regimes: dict[str, str] = {
    "RF01": "Regime ordinario",
    "RF02": "Contribuenti minimi",
    "RF04": "Agricoltura e attività connesse e pesca",
    "RF05": "Vendita sali e tabacchi",
    "RF06": "Commercio fiammiferi",
    "RF07": "Editoria",
    "RF08": "Gestione servizi telefonia pubblica",
    "RF09": "Rivendita documenti di trasporto pubblico e di sosta",
    "RF10": "Intrattenimenti, giochi e altre attività",
    "RF11": "Agenzie viaggi e turismo",
    "RF12": "Agriturismo",
    "RF13": "Vendite a domicilio",
    "RF14": "Rivendita beni usati, oggetti d'arte, d'antiquariato o da collezione",
    "RF15": "Agenzie di vendite all'asta",
    "RF16": "IVA per cassa P.A.",
    "RF17": "IVA per cassa",
    "RF18": "Altro",
    "RF19": "Regime forfettario",
}

# The word after the `TipoDocumento` code above the number (`TD01 fattura`). The
# product issues `TD01` and nothing else today (`invoices/models.py`); a code this table
# does not know prints alone rather than as "fattura" by default.
SDI_DOCUMENT_TYPE_LABELS: dict[str, str] = {"TD01": "fattura"}

# The words for FPR12's `ModalitaPagamentoType`, printed with the code in the details
# block (`Bonifico (MP05)`). Same fallback rule.
PAYMENT_METHOD: dict[str, str] = {
    "MP01": "Contanti",
    "MP02": "Assegno",
    "MP03": "Assegno circolare",
    "MP04": "Contanti presso Tesoreria",
    "MP05": "Bonifico",
    "MP06": "Vaglia cambiario",
    "MP07": "Bollettino bancario",
    "MP08": "Carta di pagamento",
    "MP09": "RID",
    "MP10": "RID utenze",
    "MP11": "RID veloce",
    "MP12": "RIBA",
    "MP13": "MAV",
    "MP14": "Quietanza erario",
    "MP15": "Giroconto su conti di contabilità speciale",
    "MP16": "Domiciliazione bancaria",
    "MP17": "Domiciliazione postale",
    "MP18": "Bollettino di c/c postale",
    "MP19": "SEPA Direct Debit",
    "MP20": "SEPA Direct Debit CORE",
    "MP21": "SEPA Direct Debit B2B",
    "MP22": "Trattenuta su somme già riscosse",
    "MP23": "PagoPA",
}


def format_euro(value: Decimal) -> str:
    """`1.760,00 €`: thousands with a point, decimals with a comma, the currency after
    a space. The display form, as distinct from `totals.format_amount_2`, which is
    FPR12's `1760.00` for the XML. Two audiences, two formatters, one stored value."""
    grouped = f"{round_money(value):,.2f}"
    return grouped.replace(",", "\x00").replace(".", ",").replace("\x00", ".") + " €"


def stamp_duty_declaration_virtual(stamp_duty: Decimal) -> str | None:
    """The sentence an invoice prints for its stamp duty, or `None` when it owes none.
    One definition, because the year register shows the same words the document does."""
    if stamp_duty <= Decimal("0.00"):
        return None
    return (
        f"Imposta di bollo di {format_euro(stamp_duty)} assolta in modo virtuale a carico "
        "dell'emittente."
    )


def format_data(value: date) -> str:
    """`dd/mm/yyyy` on every date the document prints: emission, deadline, the accrual
    period and the order's date."""
    return f"{value:%d/%m/%Y}"


def format_quantity(quantity: Decimal, unit_of_measure: str | None) -> str:
    """`16 gg`, `1`, `2,5 ore`: the stored quantity without its trailing zeros, a decimal
    comma, and the line's unit after it when it has one."""
    number = f"{quantity.normalize():f}".replace(".", ",")
    unit = (unit_of_measure or "").strip()
    return f"{number} {unit}" if unit else number


def format_iban(iban: str) -> str:
    """`IT60 X054 2811 1010 0000 0123 456`: the IBAN in groups of four, the way a bank
    prints it, so the reader can copy it by eye."""
    compact = "".join(iban.split()).upper()
    return " ".join(compact[index : index + 4] for index in range(0, len(compact), 4))


def format_vat(rate: Decimal, vat_nature: str | None) -> str:
    """What the %IVA column shows for a line: the VAT nature when the line carries one
    (`N2.2` on a flat-rate regime line, the way the register always printed it), the rate
    otherwise (`22%`, `4,5%`). A rate of zero with no VAT nature is not a line FPR12 lets
    through, so `0%` is printed rather than guessed at."""
    if vat_nature:
        return vat_nature
    return f"{rate.normalize():f}".replace(".", ",") + "%"


def address_display(party: dict[str, Any]) -> str:
    """The customer's address as one line, the way the country writes it (ORB-55).

    Computed here rather than assembled in the template, which is the direction this
    module already leans: every other value the template reads is a string this file
    formatted, and `template-invoice.md` hard-coded `({{cliente.provincia}})` -- so a
    London customer read `1 Old Street, EC1V 9HL London () GB` on the document, empty
    parentheses and all. A template cannot make that decision well: the province is a
    field of an Italian address and the parentheses are punctuation that belongs to it,
    and `{{#if}}` around the pair would have to be repeated in every template that ever
    prints an address.

    Italy keeps the shape it always had, `CAP Comune (PR)`. Outside it, the postcode is
    printed as the record holds it (`EC1V 9HL`, not the `00000` the XML carries -- see
    `fatturapa.constants.POSTAL_CODE_FOREIGN`) and the province is not printed at all. An Italian
    record
    with no province yet, which a proforma may well have, loses the parentheses rather
    than printing them empty: the same defect in the domestic case.
    """
    country = (party.get("country") or "").strip().upper()
    pieces = [
        piece
        for piece in ((party.get("postal_code") or "").strip(), (party.get("city") or "").strip())
        if piece
    ]
    province = (party.get("province") or "").strip().upper()
    if country == "IT" and province:
        pieces.append(f"({province})")
    if country:
        pieces.append(country)
    address = (party.get("address") or "").strip()
    rest = " ".join(pieces)
    if address and rest:
        return f"{address}, {rest}"
    return address or rest


def identifier_vat(party: dict[str, Any]) -> str:
    """`IT01234567890`: the country before the number, the way `IdPaese` precedes
    `IdCodice` in the XML, or `""` for a party with no VAT id. The previous system
    printed `IT` in front of a London customer's number; the country is the party's,
    and an empty `country` falls back to `IT` exactly as `fatturapa/exporter.py` does, so the
    PDF and the XML of one invoice never disagree on the prefix."""
    vat_number = (party.get("vat_number") or "").strip()
    if not vat_number:
        return _EMPTY
    return f"{(party.get('country') or 'IT').strip().upper()}{vat_number}"


def _dots(*segments: str) -> str:
    """Segments joined with ` · `, the empty ones dropped: a customer with no PEC loses
    the segment, never keeps a `PEC` in front of nothing."""
    return " · ".join(segment for segment in segments if segment)


def _spaced(*segments: str) -> str:
    """Segments joined with a space, the empty ones dropped: `RF19 Regime forfettario`."""
    return " ".join(segment for segment in segments if segment)


def _labelled(label: str, value: str) -> str:
    return f"{label} {value}" if value else _EMPTY


def regime_display(regime: str) -> str:
    """`RF19 Regime forfettario`: a regime code with its words, or the text alone when it is
    not a code this file knows (a legal entity's own `tax_regime` is free text)."""
    regime = regime.strip()
    return _spaced(regime, Regimes.get(regime, _EMPTY))


def emitter_lines(legal_entity: Mapping[str, Any], *, regime: str) -> dict[str, str]:
    """The lines of the emitter block under the name, from a legal entity's fields as the
    schemas name them: the address, the fiscal identity, the regime with the code the emitter
    receives on, the contacts. Each line is dropped when empty. Shared by the invoice, the
    proforma and the collaborators' letters (`collaborators/letter_pdf.py`), so every
    document a legal entity issues opens on the same block."""
    party = dict(legal_entity)
    return {
        "identificativo_iva": identifier_vat(party),
        "indirizzo_display": address_display(party),
        "riga_fiscale": _dots(
            _labelled("P.IVA", identifier_vat(party)),
            _labelled("CF", (party.get("tax_code") or "").strip()),
        ),
        "riga_sdi": _dots(
            _labelled("Regime fiscale", regime_display(regime)),
            _labelled("Codice destinatario", (party.get("sdi_code") or "").strip()),
        ),
        "riga_contatti": _dots(
            _labelled("PEC", (party.get("certified_email") or "").strip()),
            (party.get("email") or "").strip(),
            (party.get("phone") or "").strip(),
            (party.get("website") or "").strip(),
        ),
    }


def _discount(line: InvoiceLineRead) -> str:
    """`Sconto 10%` or `Sconto 50,00 €` under a discounted line, so its price times its
    quantity reading more than its amount has a reason on the page; `""` otherwise."""
    if line.discount_percentage:
        return f"Sconto {f'{line.discount_percentage.normalize():f}'.replace('.', ',')}%"
    if line.discount_amount:
        return f"Sconto {format_euro(line.discount_amount)}"
    return _EMPTY


def build_scope(
    export: InvoiceForExport, *, reference: str | None, draft: bool = False
) -> dict[str, Any]:
    """What the template can read.

    Built entirely from the snapshot and the stored totals. The live `legal_entities`
    and `fiscal_profile` are not consulted, which is what makes a re-render a year
    later produce the same bytes (criterion 6) rather than a document that quietly
    reflects whatever the configuration says today.

    `draft` is a fattura not issued yet, rendered as a preview: no number, the draft
    declaration in its place, and no courtesy-copy line, since nothing was transmitted.
    """
    snapshot = export.snapshot
    legal_entity = snapshot.legal_entity.model_dump(mode="json")
    customer = snapshot.customer.model_dump(mode="json")
    tax = snapshot.tax.model_dump(mode="json")
    code_recipient = (customer.get("sdi_code") or "").strip() or (
        CODE_RECIPIENT_FALLBACK if (customer.get("certified_email") or "").strip() else _EMPTY
    )
    customer_address = address_display(customer)
    stamp_duty_declaration = stamp_duty_declaration_virtual(export.stamp_duty) or _EMPTY
    proforma = reference is not None
    regime_code = (tax.get("regime_code") or "").strip()
    code_payment = (tax.get("payment_method") or "").strip()
    iban = (tax.get("iban") or "").strip()
    payment_words = PAYMENT_METHOD.get(code_payment, _EMPTY)
    return {
        "emittente": {
            **italian_keys(legal_entity, LEGAL_ENTITY_KEYS),
            # The regime of an invoice is the fiscal profile's, frozen in the snapshot.
            **emitter_lines(legal_entity, regime=regime_code),
        },
        "cliente": {
            **italian_keys(customer, CUSTOMER_KEYS),
            "codice_destinatario": code_recipient,
            "indirizzo_display": customer_address,
            # The customer block's lines under the name, each dropped when empty.
            "riga_fiscale": _dots(
                _labelled("P.IVA", identifier_vat(customer)),
                _labelled("CF", (customer.get("tax_code") or "").strip()),
            ),
            "riga_recapiti": _dots(
                _labelled("Codice destinatario", code_recipient),
                _labelled("PEC", (customer.get("certified_email") or "").strip()),
            ),
        },
        "fiscale": {
            **italian_keys(tax, TAX_KEYS),
            "regime_display": regime_display(regime_code),
        },
        "pagamento": {
            # `Bonifico (MP05)` in the details block; the code alone for one this file
            # has no words for.
            "descrizione": (f"{payment_words} ({code_payment})" if payment_words else code_payment),
            # The band's last cell: the IBAN when there is one, otherwise the method.
            "titolo_banda": "IBAN" if iban else "Pagamento",
            "valore_banda": format_iban(iban) if iban else (payment_words or code_payment),
        },
        "fattura": {
            # `TD01 fattura` for a fiscal document. A proforma is not one, so it names
            # no TD code: printing one would claim a status the row does not have.
            "etichetta": (
                "Fattura proforma"
                if proforma
                else _spaced(
                    export.sdi_document_type,
                    SDI_DOCUMENT_TYPE_LABELS.get(export.sdi_document_type, _EMPTY),
                )
            ),
            "numero": (
                DRAFT_NUMBER
                if draft
                else reference
                if reference is not None
                else number_complete(export.year, export.number)
            ),
            "data": format_data(export.issue_date),
            "data_scadenza": (format_data(export.due_date) if export.due_date else _EMPTY),
            "causale": export.memo or _EMPTY,
            # The whole line, or nothing: the template wraps it in `{{#if}}`, so a
            # document with no period prints no label with an empty value after it.
            "periodo_competenza": _period_accrual(export),
            # The same rule as the period: the whole line or nothing (REB-693).
            "riferimento_ordine": _reference_order(export),
            "imponibile": format_euro(export.taxable_amount),
            "imposta": format_euro(export.vat_amount),
            "totale": format_euro(export.total),
            # The taxable amount and VAT rows print only when there is something the total
            # does not say, VAT or a withholding, so a flat-rate regime invoice shows its
            # total alone and an ordinary one still shows its tax. The stamp is never a row
            # here: the total does not include it (`totals.py`) and the emitter bears it,
            # so a `2,00 €` line under the VAT row would read as charged to the customer;
            # the declaration at the foot is where it is stated. `mostra_totali` and
            # `mostra_netto` are `bool`s, the only non-strings in this scope, because only
            # `{{#if}}` reads them.
            "mostra_totali": (
                export.vat_amount > Decimal("0.00") or export.withholding_amount > Decimal("0.00")
            ),
            # What the document withholds beyond its lines (REB-994): each the whole figure or
            # nothing, so the template prints a row only when there is one.
            "ritenuta": (
                format_euro(export.withholding_amount)
                if export.withholding_amount > Decimal("0.00")
                else _EMPTY
            ),
            "iva_scissione": (format_euro(export.vat_amount) if export.split_payment else _EMPTY),
            "netto": format_euro(export.net_receivable),
            "mostra_netto": export.net_receivable != export.total,
            "dichiarazione_bollo": stamp_duty_declaration,
            "dichiarazione_regime": _declaration_regime(export),
            # The box beside the number: what the page is not.
            "dichiarazione_documento": (
                PROFORMA_DECLARATION if proforma else DRAFT_DECLARATION if draft else _EMPTY
            ),
            "dichiarazione_copia": _EMPTY if proforma or draft else COURTESY_COPY_DECLARATION,
        },
        "righe": [
            {
                "numero_linea": str(line.line_number),
                "descrizione": line.description,
                "quantita": format_quantity(line.quantity, line.unit_of_measure),
                "prezzo_unitario": format_euro(line.unit_price),
                "sconto": _discount(line),
                "iva": format_vat(line.vat_rate, line.vat_nature),
                "prezzo_totale": format_euro(line.total_price),
            }
            for line in export.lines
        ],
    }


def _period_accrual(export: InvoiceForExport) -> str:
    """`dal dd/mm/yyyy al dd/mm/yyyy`, or `""` when the document has no period
    (ORB-61). Both ends or neither is the row's own CHECK, so a half period cannot
    reach this function."""
    if export.accrual_from is None or export.accrual_to is None:
        return _EMPTY
    return f"dal {format_data(export.accrual_from)} al {format_data(export.accrual_to)}"


def _reference_order(export: InvoiceForExport) -> str:
    """`n. <numero> del dd/mm/yyyy, CIG <cig>, CUP <cup>`, each part only when the
    order has it, or `""` without an order number (REB-693). The date goes through
    `format_data` like every other date the document prints."""
    if not export.purchase_order_number:
        return _EMPTY
    number = f"n. {export.purchase_order_number}"
    if export.purchase_order_date is not None:
        number = f"{number} del {format_data(export.purchase_order_date)}"
    parts = [number]
    if export.purchase_order_tender_code:
        parts.append(f"CIG {export.purchase_order_tender_code}")
    if export.purchase_order_project_code:
        parts.append(f"CUP {export.purchase_order_project_code}")
    return ", ".join(parts)


def _declaration_regime(export: InvoiceForExport) -> str:
    """The normative declaration the foot prints: the one the lines carry.

    Until ORB-32 the footer read `tax.legal_reference` straight from the
    snapshot, which is the profile's *domestic* text; a non-resident customer's lines
    carry `N2.1` and the art. 7-ter reference instead, and a PDF that contradicted its
    own XML is what that produced. The distinct references are kept in line order and
    joined with a space, so an invoice whose lines ever carried two different ones
    shows both rather than the first. The profile text remains the fallback for lines
    with no reference at all, which is what an `RF01` invoice has.

    The register this layout follows printed no declaration at all. This one stays,
    small and under the rule: a flat-rate regime invoice has to say why it carries no VAT.
    """
    distinct: list[str] = []
    for line in export.lines:
        if line.legal_reference and line.legal_reference not in distinct:
            distinct.append(line.legal_reference)
    if distinct:
        return " ".join(distinct)
    return export.snapshot.tax.legal_reference or _EMPTY


def build_invoice_header(scope: dict[str, Any], *, logo: str | None = None) -> str:
    """The invoice's page and emitter block, from the same scope the body reads, through
    the same engine and therefore the same escaping (`@` in an email is a Typst reference;
    see `render/pdf.py::build_header`, whose reasoning this shares and whose template it
    does not). `logo` is the media file the job carries, drawn above the name, or `None`."""
    return render_template(
        INVOICE_HEADER_TEMPLATE.read_text(encoding="utf-8"),
        {"emittente": scope["emittente"], "logo": logo_flags(logo)},
    )


def render_invoice_pdf(
    export: InvoiceForExport,
    *,
    reference: str | None,
    settings: Settings,
    media: Mapping[str, bytes] | None = None,
    draft: bool = False,
) -> tuple[str, bytes]:
    """`(compiled_markdown, pdf_bytes)`.

    `reference is None` renders a fiscal document; a reference string renders a
    proforma, which is the same template with `PROFORMA_DECLARATION` in its body and no
    TD code on its first line. `draft` renders an invoice not issued yet, for the preview
    alone (`DRAFT_DECLARATION`, no number). Callers pass both from the row's own type and
    state, never from a choice of the person asking.
    """
    scope = build_scope(export, reference=reference, draft=draft)
    markdown = render_template(INVOICE_TEMPLATE.read_text(encoding="utf-8"), scope)
    # The identity in the header is the frozen snapshot's; the logo is the legal entity's
    # live one (REB-627, spec §1.8), the way `regenerate` re-reads a live profile: a logo
    # is not a fiscal fact, and a re-render after a rebrand should carry the new mark.
    header = build_invoice_header(scope, logo=logo_file_in(dict(media or {})))
    return markdown, render_pdf(markdown, header_typst=header, settings=settings, media=media)
