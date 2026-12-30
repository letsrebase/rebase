"""A framework agreement's own terms, as pure functions (`collaborators/terms.py`): what they
refuse, what the text prints for them, and the agreement's own calendar. Nothing here reads a
database or typesets a page; `test_letter_drafts.py` renders them."""

import datetime as dt
from decimal import Decimal

import pytest

from pigrocrm.core.collaborators import terms as T
from pigrocrm.core.collaborators.letter_pdf import compile_text
from pigrocrm.core.collaborators.letter_templates import SEEDS, seed_body
from pigrocrm.core.errors import ValidationFailed

RETAINER = T.ContractTerms(
    monthly_fee=Decimal("7080.00"),
    months=12,
    starts_on=dt.date(2027, 1, 1),
    ends_on=dt.date(2027, 12, 31),
    auto_renewal=False,
    notice_months=1,
    payment_days=60,
    payment_end_of_month=True,
    scope="attività per due clienti.",
)


def _framework_text() -> str:
    (seed,) = [seed for seed in SEEDS if seed.file == "framework-agreement"]
    return seed_body(seed)


def _plain(markdown: str) -> str:
    return " ".join(markdown.replace("\\", "").split())


def test_without_terms_the_scope_says_what_the_text_always_said() -> None:
    scope = T.contract_scope(None)
    assert scope["a_canone"] is False and scope["compenso_mensile"] is None
    assert scope["durata"] == "12 mesi dalla firma"
    assert scope["rinnovo_automatico"] is True
    assert scope["preavviso"] == "30 giorni"
    assert scope["termine_pagamento"] == "30 giorni data fattura fine mese"
    assert scope["termine_concordato"] is False and scope["con_ambito"] is False
    assert scope["con_preavviso"] is False
    assert T.contract_scope(None, receipt=True)["termine_pagamento"] == (
        "30 giorni data ricevuta fine mese"
    )


def test_a_retainer_prints_its_fee_term_notice_payment_and_scope() -> None:
    scope = T.contract_scope(RETAINER)
    assert scope["a_canone"] is True
    assert scope["compenso_mensile"] == "7.080,00 €"
    assert scope["mesi"] == "12 mesi"
    assert scope["compenso_totale"] == "84.960,00 €"
    assert scope["durata"] == "dal 01/01/2027 al 31/12/2027"
    assert (scope["data_inizio"], scope["data_fine"]) == ("01/01/2027", "31/12/2027")
    assert scope["rinnovo_automatico"] is False
    assert scope["preavviso"] == "1 mese" and scope["con_preavviso"] is True
    assert scope["termine_pagamento"] == "60 giorni data fattura fine mese"
    assert scope["termine_concordato"] is True
    # The text closes the sentence itself: the scope's own last period is dropped.
    assert scope["ambito"] == "attività per due clienti" and scope["con_ambito"] is True


@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"monthly_fee": Decimal("0"), "months": 12}, "monthly_fee"),
        ({"monthly_fee": Decimal("10.005"), "months": 12}, "monthly_fee"),
        ({"monthly_fee": Decimal("100")}, "months"),
        ({"months": 12}, "months"),
        ({"monthly_fee": Decimal("100"), "months": 61}, "months"),
        ({"starts_on": dt.date(2027, 2, 1), "ends_on": dt.date(2027, 1, 1)}, "ends_on"),
        (
            {
                "monthly_fee": Decimal("100"),
                "months": 6,
                "starts_on": dt.date(2027, 1, 1),
                "ends_on": dt.date(2027, 12, 31),
            },
            "months",
        ),
        ({"notice_days": 30, "notice_months": 1}, "notice_months"),
        ({"notice_days": 0}, "notice_days"),
        ({"notice_months": 13}, "notice_months"),
        ({"payment_end_of_month": True}, "payment_days"),
        ({"payment_days": 61}, "payment_days"),
        ({"scope": "   "}, "scope"),
    ],
)
def test_terms_that_cannot_be_printed_are_refused_by_field(
    overrides: dict[str, object], field: str
) -> None:
    with pytest.raises(ValidationFailed) as refused:
        T.check_terms(T.ContractTerms(**overrides))  # type: ignore[arg-type]
    assert str(refused.value).startswith(f"contract_terms.{field}:")


def test_terms_are_stored_as_set_and_read_back_whole() -> None:
    stored = T.as_stored(RETAINER)
    assert stored["monthly_fee"] == "7080.00" and stored["auto_renewal"] is False
    assert "notice_days" not in stored
    assert T.stored_terms({T.TERMS_KEY: stored}) == RETAINER
    assert T.stored_terms({"attivita": "x"}) is None and T.stored_terms(None) is None


def test_months_and_dates_and_the_agreements_calendar() -> None:
    assert T.whole_months(dt.date(2027, 1, 1), dt.date(2027, 12, 31)) == 12
    assert T.whole_months(dt.date(2027, 3, 15), dt.date(2027, 4, 14)) == 1
    assert T.whole_months(dt.date(2027, 1, 1), dt.date(2027, 1, 15)) is None
    assert T.add_months(dt.date(2027, 1, 31), 1) == dt.date(2027, 2, 28)
    signed = dt.date(2026, 12, 20)
    # A fixed term does not renew: no renewal and no last day for a notice.
    assert T.next_renewal(RETAINER, signed, dt.date(2027, 6, 1)) is None
    renewing = T.ContractTerms(starts_on=dt.date(2027, 1, 1), notice_months=2)
    renewal = T.next_renewal(renewing, signed, dt.date(2027, 6, 1))
    assert renewal == dt.date(2028, 1, 1)
    assert T.last_notice_day(renewing, renewal) == dt.date(2027, 11, 1)
    assert T.last_notice_day(T.ContractTerms(), dt.date(2028, 1, 1)) == dt.date(2027, 12, 2)


def test_each_term_names_the_paths_a_text_must_read_to_print_it() -> None:
    needed = T.paths_read_for(RETAINER)
    assert set(needed) == {
        "monthly_fee",
        "starts_on",
        "auto_renewal",
        "notice_days",
        "payment_days",
        "scope",
    }
    assert T.paths_read_for(T.ContractTerms()) == {}


def test_the_default_text_keeps_the_per_engagement_agreement() -> None:
    compiled = compile_text(
        _framework_text(),
        {"professionista": {"forfettario": False}, "contratto": T.contract_scope(None)},
    )
    text = _plain(compiled.markdown)
    assert 'title: "Contratto quadro"' in compiled.markdown
    for printed in (
        "Il Contratto dura 12 mesi dalla firma e si rinnova automaticamente per periodi di 12 "
        "mesi, salvo disdetta di una delle Parti comunicata almeno 30 giorni prima della scadenza",
        "con un preavviso di 30 giorni, comunicato come dice l'articolo 17.2.",
        "rebase paga ogni fattura con bonifico a 30 giorni data fattura fine mese, salvo che la "
        "Lettera di incarico indichi un altro termine, e in ogni caso entro 60 giorni",
        "la tariffa giornaliera che chiede",
        "6.2 rebase sottopone il Rendiconto al Cliente",
        "Il Compenso è al netto dell'IVA, se dovuta.",
        "rebase opera la ritenuta d'acconto quando la legge la prevede.",
        "2.2 Il Contratto non obbliga rebase a proporre Incarichi",
    ):
        assert printed in text, printed
    assert "regime forfettario" not in text and "compenso fisso" not in text
    # A clause the text leaves out lists no blank of its own.
    assert "contratto compenso mensile" not in compiled.labels.values()


def test_the_retainer_text_for_a_flat_rate_freelancer() -> None:
    compiled = compile_text(
        _framework_text(),
        {"professionista": {"forfettario": True}, "contratto": T.contract_scope(RETAINER)},
    )
    text = _plain(compiled.markdown)
    assert 'title: "Contratto di collaborazione"' in compiled.markdown
    for printed in (
        "un compenso fisso di 7.080,00 € al mese, per 12 mesi, pari a 84.960,00 € in tutto",
        "Il Contratto dura dal 01/01/2027 al 31/12/2027. Alla scadenza cessa senza bisogno di "
        "disdetta e non si rinnova automaticamente",
        "con un preavviso di 1 mese, comunicato come dice l'articolo 17.2. Il Compenso è dovuto "
        "fino all'ultimo giorno di preavviso, in proporzione ai giorni di calendario",
        "rebase paga ogni fattura con bonifico a 60 giorni data fattura fine mese.",
        "L'Ambito della collaborazione è: attività per due clienti.",
        "operazione effettuata ai sensi dell'art. 1, commi 54-89, L. 190/2014 e s.m.i., non "
        "soggetta a IVA né a ritenuta d'acconto",
        "La fattura non dipende da rendiconti, da approvazioni di rebase o dei Clienti",
    ):
        assert printed in text, printed
    for absent in (
        "tariffa giornaliera",
        "30 giorni data fattura",
        "entro 60 giorni dal ricevimento",
        "si rinnova automaticamente per periodi",
        "rebase opera la ritenuta d'acconto",
        "al netto dell'IVA",
        "Rendiconto",
        "non obbliga rebase a proporre Incarichi",
        "7.4",
        "9.1, rinnovo automatico",
    ):
        assert absent not in text, absent
