"""The terms a framework agreement can set for itself, as pure functions: a fixed monthly retainer,
a term with its own dates and whether it renews, the notice either party gives, the payment term
and the scope of the work.

Without terms a framework agreement says what its text says by default (article 9.1: twelve months
from the signature, renewed by themselves; 9.2 and 10.1: thirty days' notice; 7.1: thirty days end
of month; 5.1: a fee agreed letter by letter from the freelancer's daily rate), which is what every
agreement written before these terms existed says. With terms, the text reads the `contratto` root
of the scope that `contract_scope` builds and prints the clauses that fit: a retainer replaces the
daily rate, the monthly «Rendiconto» and the approvals invoicing waited for, and the duty to accept
or offer nothing; a fixed term without renewal replaces the twelve months renewed by themselves.

An engagement letter reads the same root for one case, a fixed monthly retainer: the fee and its
months, and the notice, the payment term and the scope when they differ from the engagement's
(`LetterService._letter_terms` says what else it refuses).

The terms are stored with the document version they were printed in (`TERMS_KEY` in its
`variables`), never on a table of their own: the document is the record of what was agreed, and
the copy that leaves for signature and a regenerated version read them back from there.

Nothing here reads a session. Messages are Italian: a person or an assistant reads them as they
are; the field descriptions are English, since they are published in the OpenAPI document and the
MCP tools.
"""

import datetime as dt
from collections.abc import Mapping
from decimal import Decimal
from typing import Any, Final

from pydantic import BaseModel, ConfigDict, Field

from pigrocrm.core.collaborators.letters import italian_money
from pigrocrm.core.errors import ValidationFailed
from pigrocrm.core.validation import SafeStr

ENTITY: Final = "contract_terms"
# Where a version's `variables` keep the terms it was printed with.
TERMS_KEY: Final = "contract_terms"
# The scope root the texts read the terms under.
SCOPE_ROOT: Final = "contratto"

# The same precision as an engagement's fee, `Numeric(12, 2)`.
MONTHLY_FEE_MAX_DIGITS = 12
MONTHS_MAX = 60
NOTICE_DAYS_MAX = 365
NOTICE_MONTHS_MAX = 12
# A contract's payment term is the parties' own choice, up to 60 days from the invoice, counted
# from its date or from the end of its month (60 days end of month included). It is deliberately
# not `rules.check_payment_rule`, which an engagement letter keeps: that one holds a term to 60 days
# from the invoice's receipt, 30 when counted from the end of the month, as law 81/2017 art. 3
# reads; a term past that line is the parties' decision and the legal review's, and a contract that
# sets one prints it as agreed, without a second ceiling that contradicts it.
PAYMENT_DAYS_MAX = 60
SCOPE_MAX_LENGTH = 1_000

# What the text says when the terms leave a point open: article 9.1's twelve months, the thirty days
# of 9.2 and 10.1, the thirty days end of month of 7.1.
DEFAULT_TERM_MONTHS: Final = 12
DEFAULT_NOTICE_DAYS: Final = 30
DEFAULT_PAYMENT_DAYS: Final = 30


class ContractTerms(BaseModel):
    """What a framework agreement sets for itself instead of its text's defaults. Every field left
    out keeps the default: twelve months from the signature renewed by themselves, thirty days'
    notice, payment at thirty days end of month, a fee agreed letter by letter."""

    model_config = ConfigDict(extra="forbid")

    monthly_fee: Decimal | None = Field(
        default=None,
        max_digits=MONTHLY_FEE_MAX_DIGITS,
        description=(
            "A fixed monthly retainer in euro: the fee no longer depends on days or hours worked, "
            "and invoicing waits for no report or approval"
        ),
    )
    months: int | None = Field(
        default=None, description="How many months the retainer is paid for; required with it"
    )
    starts_on: dt.date | None = Field(default=None, description="First day of the agreement")
    ends_on: dt.date | None = Field(default=None, description="Last day of the agreement")
    auto_renewal: bool = Field(
        default=True, description="false: the agreement ends at its term and does not renew"
    )
    notice_days: int | None = Field(
        default=None, description="Notice either party gives to withdraw, in days"
    )
    notice_months: int | None = Field(
        default=None, description="Notice either party gives to withdraw, in months"
    )
    payment_days: int | None = Field(default=None, description="Payment term, days from invoice")
    payment_end_of_month: bool = Field(
        default=False, description="The payment term counts from the end of the invoice's month"
    )
    scope: SafeStr | None = Field(
        default=None,
        max_length=SCOPE_MAX_LENGTH,
        description="What the work covers, naming its clients or projects",
    )


def _refuse(field: str, message: str, expected: str | None = None) -> ValidationFailed:
    return ValidationFailed(ENTITY, field, message, expected=expected)


def whole_months(starts_on: dt.date, ends_on: dt.date) -> int | None:
    """How many whole months run from `starts_on` to `ends_on`, both included, or `None` when
    the range is not a whole number of months (1 January to 31 December is 12, 15 March to 14
    April is 1, 1 January to 15 January is none)."""
    day_after = ends_on + dt.timedelta(days=1)
    months = (day_after.year - starts_on.year) * 12 + day_after.month - starts_on.month
    if months <= 0 or add_months(starts_on, months) != day_after:
        return None
    return months


def add_months(day: dt.date, months: int) -> dt.date:
    """`day` moved by `months` calendar months, the day clamped to the end of a shorter month."""
    index = day.year * 12 + day.month - 1 + months
    year, month = divmod(index, 12)
    month += 1
    following = dt.date(year + (month // 12), month % 12 + 1, 1)
    last_day = (following - dt.timedelta(days=1)).day
    return dt.date(year, month, min(day.day, last_day))


def check_terms(terms: ContractTerms) -> ContractTerms:
    """The terms as a contract can print them, or a refusal that names the field."""
    fee = terms.monthly_fee
    if fee is not None:
        if fee <= 0:
            raise _refuse("monthly_fee", "il compenso mensile deve essere maggiore di zero")
        if fee != fee.quantize(Decimal("0.01")):
            raise _refuse("monthly_fee", "il compenso mensile ha al massimo due decimali")
        if terms.months is None:
            raise _refuse(
                "months",
                "con un compenso fisso mensile servono i mesi per cui è pagato",
                expected=f"1..{MONTHS_MAX}",
            )
    if terms.months is not None:
        if fee is None:
            raise _refuse(
                "months",
                "i mesi valgono solo con un compenso fisso mensile",
                expected="monthly_fee",
            )
        if not 0 < terms.months <= MONTHS_MAX:
            raise _refuse(
                "months", f"i mesi sono {terms.months}: da 1 a {MONTHS_MAX}", f"1..{MONTHS_MAX}"
            )
    if terms.starts_on is not None and terms.ends_on is not None:
        if terms.ends_on < terms.starts_on:
            raise _refuse(
                "ends_on", "la fine non puo' essere prima dell'inizio", expected=">= starts_on"
            )
        spanned = whole_months(terms.starts_on, terms.ends_on)
        if terms.months is not None and spanned is not None and spanned != terms.months:
            raise _refuse(
                "months",
                f"le date coprono {spanned} mesi, ma il compenso è per {terms.months}",
                expected=str(spanned),
            )
    if terms.notice_days is not None and terms.notice_months is not None:
        raise _refuse(
            "notice_months",
            "il preavviso si dice in giorni o in mesi, non in tutti e due",
            expected="notice_days oppure notice_months",
        )
    if terms.notice_days is not None and not 0 < terms.notice_days <= NOTICE_DAYS_MAX:
        raise _refuse(
            "notice_days",
            f"il preavviso è di {terms.notice_days} giorni: da 1 a {NOTICE_DAYS_MAX}",
            expected=f"1..{NOTICE_DAYS_MAX}",
        )
    if terms.notice_months is not None and not 0 < terms.notice_months <= NOTICE_MONTHS_MAX:
        raise _refuse(
            "notice_months",
            f"il preavviso è di {terms.notice_months} mesi: da 1 a {NOTICE_MONTHS_MAX}",
            expected=f"1..{NOTICE_MONTHS_MAX}",
        )
    if terms.payment_days is None and terms.payment_end_of_month:
        raise _refuse(
            "payment_days",
            "serve il termine di pagamento, in giorni dalla fattura",
            expected=f"1..{PAYMENT_DAYS_MAX}",
        )
    if terms.payment_days is not None and not 0 < terms.payment_days <= PAYMENT_DAYS_MAX:
        raise _refuse(
            "payment_days",
            f"il termine di pagamento è di {terms.payment_days} giorni: da 1 a {PAYMENT_DAYS_MAX}",
            expected=f"1..{PAYMENT_DAYS_MAX}",
        )
    if terms.scope is not None and not terms.scope.strip():
        raise _refuse("scope", "l'ambito è vuoto: toglilo o scrivilo")
    return terms


def stored_terms(variables: Mapping[str, Any] | None) -> ContractTerms | None:
    """The terms a version was printed with, read back from its `variables`."""
    raw = (variables or {}).get(TERMS_KEY)
    if not isinstance(raw, Mapping):
        return None
    return check_terms(ContractTerms.model_validate(raw))


def as_stored(terms: ContractTerms) -> dict[str, Any]:
    """The terms as a version's `variables` keep them: only what was set."""
    return terms.model_dump(mode="json", exclude_defaults=True)


# ---- what the text prints -------------------------------------------------------------------


def count_words(number: int, one: str, many: str) -> str:
    return f"{number} {one if number == 1 else many}"


def months_words(months: int) -> str:
    """`1 mese`, `12 mesi`."""
    return count_words(months, "mese", "mesi")


def notice_words(terms: ContractTerms | None) -> str:
    """The notice as the text prints it: `1 mese`, `30 giorni`."""
    if terms is not None and terms.notice_months is not None:
        return months_words(terms.notice_months)
    days = terms.notice_days if terms is not None and terms.notice_days else DEFAULT_NOTICE_DAYS
    return count_words(days, "giorno", "giorni")


def term_date(day: dt.date) -> str:
    """A day of the agreement's term as the text prints it, `01/01/2027`: the term's two ends are
    the dates the parties check first, so they are written in the form nobody can misread."""
    return day.strftime("%d/%m/%Y")


def duration_words(terms: ContractTerms | None) -> str:
    """How long the agreement lasts, as article 9.1 prints it after «Il Contratto dura»: `12 mesi
    dalla firma` by default, `dal 01/01/2027 al 31/12/2027` with both dates."""
    months = DEFAULT_TERM_MONTHS
    starts_on = ends_on = None
    if terms is not None:
        months = terms.months or DEFAULT_TERM_MONTHS
        starts_on, ends_on = terms.starts_on, terms.ends_on
    if starts_on is not None and ends_on is not None:
        return f"dal {term_date(starts_on)} al {term_date(ends_on)}"
    if starts_on is not None:
        return f"{months_words(months)} dal {term_date(starts_on)}"
    if ends_on is not None:
        return f"dalla firma al {term_date(ends_on)}"
    return f"{months_words(months)} dalla firma"


def payment_words(terms: ContractTerms | None, *, receipt: bool) -> str:
    """Article 7.1's term: `60 giorni data fattura fine mese`. `receipt` is a contract paid on a
    ricevuta (an occasional one), not on a fattura."""
    paid_on = "ricevuta" if receipt else "fattura"
    if terms is None or terms.payment_days is None:
        return f"{DEFAULT_PAYMENT_DAYS} giorni data {paid_on} fine mese"
    end = " fine mese" if terms.payment_end_of_month else ""
    return f"{count_words(terms.payment_days, 'giorno', 'giorni')} data {paid_on}{end}"


def contract_scope(terms: ContractTerms | None, *, receipt: bool = False) -> dict[str, Any]:
    """The `contratto` root of a framework agreement's or an engagement letter's scope. A clause
    is chosen by a flag the text tests (`a_canone`, `rinnovo_automatico`, `con_preavviso`,
    `termine_concordato`, `con_ambito`) and never by the value it prints: the renderer gives a
    printed field left empty a placeholder, which an `{{#if}}` on the same path would read as
    true. `con_preavviso` is a letter's: an agreement prints its notice, default or not, and a
    letter prints its own only when the terms set one."""
    checked = check_terms(terms) if terms is not None else None
    fee = checked.monthly_fee if checked is not None else None
    months = checked.months if checked is not None else None
    scope_text = checked.scope.strip().rstrip(".").strip() if checked and checked.scope else None
    return {
        "a_canone": fee is not None,
        "compenso_mensile": italian_money(fee) if fee is not None else None,
        "mesi": months_words(months) if months is not None else None,
        "compenso_totale": (
            italian_money(fee * months) if fee is not None and months is not None else None
        ),
        "durata": duration_words(checked),
        "data_inizio": term_date(checked.starts_on) if checked and checked.starts_on else None,
        "data_fine": term_date(checked.ends_on) if checked and checked.ends_on else None,
        "rinnovo_automatico": checked.auto_renewal if checked is not None else True,
        "preavviso": notice_words(checked),
        "con_preavviso": checked is not None
        and (checked.notice_days is not None or checked.notice_months is not None),
        "termine_pagamento": payment_words(checked, receipt=receipt),
        "termine_concordato": checked is not None and checked.payment_days is not None,
        "ambito": scope_text,
        "con_ambito": scope_text is not None,
    }


def paths_read_for(terms: ContractTerms) -> dict[str, tuple[str, ...]]:
    """For each term that is set, the `contratto` paths a text must read to print it: a text that
    does not read them (one written before the terms, or an occasional one) would print its
    defaults instead, so the agreement would not say what the terms say."""
    needed: dict[str, tuple[str, ...]] = {}
    if terms.monthly_fee is not None:
        needed["monthly_fee"] = ("a_canone", "compenso_mensile", "mesi", "compenso_totale")
    if terms.starts_on is not None or terms.ends_on is not None:
        needed["starts_on"] = ("durata",)
    if not terms.auto_renewal:
        needed["auto_renewal"] = ("rinnovo_automatico",)
    if terms.notice_days is not None or terms.notice_months is not None:
        needed["notice_days"] = ("preavviso",)
    if terms.payment_days is not None:
        needed["payment_days"] = ("termine_pagamento", "termine_concordato")
    if terms.scope is not None:
        needed["scope"] = ("ambito",)
    return needed


# ---- the agreement's own calendar -------------------------------------------------------------


def first_term_end(terms: ContractTerms, signed_on: dt.date) -> dt.date:
    """The last day of the agreement's first term: its `ends_on`, else its months (twelve by
    default) from its `starts_on` or from the signature."""
    if terms.ends_on is not None:
        return terms.ends_on
    start = terms.starts_on or signed_on
    return add_months(start, terms.months or DEFAULT_TERM_MONTHS) - dt.timedelta(days=1)


def next_renewal(terms: ContractTerms, signed_on: dt.date, today: dt.date) -> dt.date | None:
    """The first day of the next twelve months after `today`, or `None` for an agreement that
    does not renew."""
    if not terms.auto_renewal:
        return None
    renewal = first_term_end(terms, signed_on) + dt.timedelta(days=1)
    while renewal <= today:
        renewal = add_months(renewal, DEFAULT_TERM_MONTHS)
    return renewal


def last_notice_day(terms: ContractTerms, renewal: dt.date) -> dt.date:
    """The last day a notice stops `renewal`: the agreement's notice before it."""
    if terms.notice_months is not None:
        return add_months(renewal, -terms.notice_months)
    return renewal - dt.timedelta(days=terms.notice_days or DEFAULT_NOTICE_DAYS)
