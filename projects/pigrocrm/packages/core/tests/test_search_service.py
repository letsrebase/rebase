"""Spec §8.1, §8.5 and §8.6's server half.

Three things get asserted here that a happy-path test would not reach: the floor discards
the trigram tail, the count is exact up to 200 and declared as a minimum beyond it, and a
soft-deleted row is not a search result.

Two more that a happy-path test would not reach either, and that §16 criterion 4 needs
before task A10 can assert twenty identical runs: the count a group reports is the same
predicate as the hits it carries (a card and its drill-through are one calculation, not
two), and the ordering is *total* -- two rows that tie on score and on `updated_at` still
come back in one fixed order.
"""

from datetime import UTC, datetime
from decimal import Decimal
from typing import get_args

import pydantic
import pytest

# Top-level, not `from .corpus import ...`: none of this repository's three test roots has
# an `__init__.py`, so a relative import has no parent package to resolve against. See
# `test_corpus.py`, which is the shipped precedent.
from corpus import KNOWN_LEGAL_NAME, KNOWN_VAT_NUMBER, SMALL, build_corpus
from fakes.contacts import points
from sqlalchemy.orm import Session

from pigrocrm.core.actor import Actor
from pigrocrm.core.contact_points.models import ContactPoint
from pigrocrm.core.contact_points.schemas import ContactPointIn
from pigrocrm.core.contact_points.service import prepare
from pigrocrm.core.db.base import uuid7
from pigrocrm.core.deals.models import Deal
from pigrocrm.core.documents.models import Document
from pigrocrm.core.organizations.models import Organization
from pigrocrm.core.people.models import Person
from pigrocrm.core.search.schemas import (
    COUNT_CEILING,
    SearchEntity,
    SearchGroup,
    SearchQuery,
    SearchResults,
)
from pigrocrm.core.search.scoring import SCORE_FLOOR
from pigrocrm.core.search.service import SearchService

READONLY = Actor(id=uuid7(), type="user", role="readonly")


def _groups(results: SearchResults) -> dict[str, SearchGroup]:
    return {group.entity: group for group in results.groups}


def _search(session: Session, term: str, limit: int = 5) -> dict[str, SearchGroup]:
    return _groups(
        SearchService(session).search_everything(SearchQuery(term=term, limit=limit), READONLY)
    )


def test_a_vat_fragment_finds_the_customer(db_session: Session) -> None:
    """The use case §17 names as 6A's reason to exist on its own."""
    build_corpus(db_session, SMALL)
    organizations = _search(db_session, "34567")["organization"]
    assert KNOWN_LEGAL_NAME in [hit.label for hit in organizations.hits]


def test_an_exact_vat_number_ranks_the_customer_first(db_session: Session) -> None:
    """§16 criterion 4, first sentence."""
    build_corpus(db_session, SMALL)
    organizations = _search(db_session, KNOWN_VAT_NUMBER)["organization"]
    assert organizations.hits[0].label == KNOWN_LEGAL_NAME
    assert organizations.hits[0].field == "vat_number"
    assert organizations.hits[0].score == Decimal("1.0000")


def test_every_group_is_present_even_when_empty(db_session: Session) -> None:
    """§8.6's states are per-palette, not per-group, so the response always carries all
    five groups: a missing group and an empty group would render identically, and the
    client would have to guess which it was.

    Five since Task C12. The fifth was the point: `SearchEntity` declared `invoice` from
    the start and the fan-out never queried it, so an invoice number came back as
    «Nessun risultato» -- an empty group and a group that was never asked, rendering the
    same, which is exactly what this assertion exists to prevent."""
    results = SearchService(db_session).search_everything(SearchQuery(term="zzzqqq"), READONLY)
    assert [group.entity for group in results.groups] == [
        "organization",
        "person",
        "deal",
        "document",
        "invoice",
        "task",
    ]
    # Every member of `SearchEntity`, not a list that happens to be six long: a seventh
    # entity declared and not searched would be the same defect again.
    assert {group.entity for group in results.groups} == set(get_args(SearchEntity))
    assert all(group.total == 0 and group.hits == [] for group in results.groups)


def test_a_group_is_truncated_to_the_limit_and_reports_the_real_count(
    db_session: Session,
) -> None:
    for index in range(40):
        db_session.add(
            Organization(
                legal_name=f"Vulcano Impianti {index} Srl",
                country="IT",
                custom_fields={},
            )
        )
    db_session.flush()

    organizations = _search(db_session, "Vulcano")["organization"]
    assert len(organizations.hits) == 5
    assert organizations.total == 40
    assert organizations.total_is_minimum is False


def test_the_count_is_the_same_predicate_as_the_hits(db_session: Session) -> None:
    """A card and its drill-through are one calculation, not two (Global Constraints).

    `total` comes from a second query, so it can drift from the hits: a `deleted_at`
    filter or a floor applied on one side and not the other shows up here and nowhere else
    in this file. Fifteen live rows -- under `limit`, so the group is not truncated and
    the two numbers have to agree exactly -- plus one soft-deleted row and one row the
    term does not reach, each of which a half-written count query would add to `total`
    and not to `hits`. The floor's own half of the same agreement is
    `test_a_containment_below_the_floor_is_not_a_result`, which asserts both numbers.
    """
    for index in range(15):
        db_session.add(
            Organization(
                legal_name=f"Vulcano Impianti {index} Srl",
                country="IT",
                custom_fields={},
            )
        )
    deleted_customer = Organization(
        legal_name="Vulcano Cancellata Srl", country="IT", custom_fields={}
    )
    db_session.add(deleted_customer)
    db_session.add(
        Organization(legal_name="Quadrifoglio Logistica Spa", country="IT", custom_fields={})
    )
    db_session.flush()
    deleted_customer.deleted_at = datetime.now(UTC)
    db_session.flush()

    organizations = _search(db_session, "Vulcano", limit=20)["organization"]
    assert organizations.total == len(organizations.hits), (
        "the count and the hits disagree, so one of them applies a filter the other does not"
    )
    assert organizations.total == 15
    assert organizations.total_is_minimum is False


def test_beyond_the_ceiling_the_count_is_declared_as_a_minimum(
    db_session: Session,
) -> None:
    """Exact when exactness serves, cheap when it does not, never a lie (§8.5)."""
    for index in range(COUNT_CEILING + 25):
        db_session.add(
            Organization(
                legal_name=f"Quadrifoglio {index} Srl",
                country="IT",
                custom_fields={},
            )
        )
    db_session.flush()

    organizations = _search(db_session, "Quadrifoglio")["organization"]
    assert organizations.total == COUNT_CEILING
    assert organizations.total_is_minimum is True


def test_every_returned_hit_is_above_the_floor(db_session: Session) -> None:
    """The tail of a trigram match is noise, and showing noise in a palette teaches the
    user to ignore the palette."""
    build_corpus(db_session, SMALL)
    results = SearchService(db_session).search_everything(
        SearchQuery(term="ingegneria", limit=20), READONLY
    )
    assert any(group.hits for group in results.groups), "nothing matched, so nothing was tested"
    for group in results.groups:
        for hit in group.hits:
            assert hit.score >= SCORE_FLOOR, (group.entity, hit)


def test_a_containment_below_the_floor_is_not_a_result(db_session: Session) -> None:
    """The floor, in the one shape that can still fire once the substring arm measures
    `word_similarity`.

    Every candidate row already contains the term verbatim -- `matches_any` is an
    `ILIKE '%…%'`, not a similarity operator -- so the floor cannot be tested with a row
    that merely resembles the term: such a row is never a candidate. What it does discard
    is a *buried* fragment: "ino" strictly inside "Quadrifoglinoxyz" shares one trigram
    with the term's four and scores 0.6 x 0.25 = 0.1500, while the same three characters
    ending the word "Marino" score 0.6 x 0.50 = 0.3000. The first is the accident the
    floor exists for; the second is a surname somebody typed the end of.

    Without the floor in both the scored query and the count, this is the test that goes
    red.
    """
    buried = Organization(
        legal_name="Quadrifoglinoxyz Logistica Spa", country="IT", custom_fields={}
    )
    ending = Organization(legal_name="Marino Trasporti Srl", country="IT", custom_fields={})
    db_session.add_all([buried, ending])
    db_session.flush()

    organizations = _search(db_session, "ino", limit=20)["organization"]

    assert [hit.id for hit in organizations.hits] == [ending.id]
    assert organizations.total == 1


def test_the_hits_are_ordered_by_score_and_the_order_is_total(db_session: Session) -> None:
    """§16 criterion 4 asks for twenty byte-identical runs, which needs a *total* order.

    Score first, then `updated_at`, then `id` -- and the third key is not decoration: all
    the rows below are written in one transaction, so `server_default=func.now()` gives
    them the same `updated_at` to the microsecond, and every one of them scores exactly
    0.80. Without the tie-break Postgres may return them in any order it likes, which is
    the same set in a different sequence on the next keystroke.
    """
    tied = [
        Organization(legal_name=f"Vulcano Impianti {index} Srl", country="IT", custom_fields={})
        for index in range(6)
    ]
    for row in tied:
        db_session.add(row)
    db_session.flush()

    first = _search(db_session, "Vulcano", limit=6)["organization"]
    second = _search(db_session, "Vulcano", limit=6)["organization"]

    assert {hit.score for hit in first.hits} == {Decimal("0.8000")}
    assert [hit.id for hit in first.hits] == sorted((row.id for row in tied), reverse=True)
    assert [hit.id for hit in first.hits] == [hit.id for hit in second.hits]


def test_a_soft_deleted_row_is_not_a_result(db_session: Session) -> None:
    row = Organization(legal_name="Cancellata Srl", country="IT", custom_fields={})
    db_session.add(row)
    db_session.flush()
    # Found while it lives, so the assertion below is about the soft delete and not about
    # a term that never matched anything.
    assert _search(db_session, "Cancellata")["organization"].total == 1

    row.deleted_at = datetime.now(UTC)
    db_session.flush()

    gone = _search(db_session, "Cancellata")["organization"]
    assert gone.total == 0
    assert gone.hits == []


def test_people_are_found_by_first_name_by_surname_and_by_email(
    db_session: Session,
) -> None:
    db_session.add(
        Person(
            first_name="Ludovica",
            last_name="Ferraresi",
            contact_points=points(email="lf@studio.example"),
            custom_fields={},
        )
    )
    db_session.flush()

    for term in ("Ludovi", "Ferrar", "lf@studio"):
        group = _search(db_session, term)["person"]
        assert group.total == 1, term
        assert group.hits[0].label == "Ludovica Ferraresi", term


def test_a_person_without_a_surname_has_a_label_and_no_trailing_space(
    db_session: Session,
) -> None:
    db_session.add(Person(first_name="Ludovica", last_name=None, custom_fields={}))
    db_session.flush()
    group = _search(db_session, "Ludovi")["person"]
    assert group.hits[0].label == "Ludovica"


def test_a_deal_hit_carries_its_customer_as_the_subtitle(db_session: Session) -> None:
    """A palette row reading "Rifacimento impianti 42" with no client is not an answer.
    The subtitle is built by the repository, never by the browser concatenating fields."""
    ids = build_corpus(db_session, SMALL)
    customer = db_session.get(Organization, ids.customer_ids[0])
    assert customer is not None
    db_session.add(
        Deal(
            name="Rifacimento cabina elettrica",
            customer_id=customer.id,
            pipeline_stage_id=ids.stage_open_id,
            probability=50,
            custom_fields={},
        )
    )
    db_session.flush()

    group = _search(db_session, "cabina elettrica")["deal"]
    assert group.hits[0].label == "Rifacimento cabina elettrica"
    assert group.hits[0].subtitle == customer.legal_name


def test_a_customer_name_finds_its_deals_below_a_deal_named_with_the_term(
    db_session: Session,
) -> None:
    """REB-1187: the customer is not part of the deal's name, so its name must find the deal.
    A deal whose own name carries the term outranks one found only by its customer."""
    ids = build_corpus(db_session, SMALL)
    customer = Organization(legal_name="Zyxwvut Quokka Srl")
    db_session.add(customer)
    db_session.flush()
    for name, owner in (
        ("Sito vetrina", customer.id),
        ("Zyxwvut Quokka restyling", ids.customer_ids[0]),
    ):
        db_session.add(
            Deal(
                name=name,
                customer_id=owner,
                pipeline_stage_id=ids.stage_open_id,
                probability=50,
                custom_fields={},
            )
        )
    db_session.flush()

    hits = _search(db_session, "zyxwvut quokka")["deal"].hits
    assert [(h.label, h.field) for h in hits] == [
        ("Zyxwvut Quokka restyling", "name"),
        ("Sito vetrina", "customer"),
    ]


def test_a_document_hit_carries_its_type_as_the_subtitle(db_session: Session) -> None:
    ids = build_corpus(db_session, SMALL)
    db_session.add(
        Document(
            customer_id=ids.customer_ids[0],
            type="offer",
            title="Capitolato speciale d'appalto",
            current_version=1,
            custom_fields={},
        )
    )
    db_session.flush()

    group = _search(db_session, "capitolato speciale")["document"]
    assert group.hits[0].label == "Capitolato speciale d'appalto"
    assert group.hits[0].subtitle == "offerta"


def test_a_two_character_term_is_refused_by_the_schema() -> None:
    """The server-side half of the three-character rule. The palette does not send it,
    and an agent that does gets a named validation error rather than a table scan."""
    with pytest.raises(pydantic.ValidationError):
        SearchQuery(term="ab")


def test_the_term_is_stripped_before_it_is_matched(db_session: Session) -> None:
    """A palette sends what the user typed, spaces included, and a leading space would
    otherwise turn a prefix match into a substring one -- a different score for the same
    intention. The echoed `term` is the stripped one, because that is what was
    searched for."""
    db_session.add(Organization(legal_name="Vulcano Srl", country="IT", custom_fields={}))
    db_session.flush()

    results = SearchService(db_session).search_everything(SearchQuery(term="  Vulcano  "), READONLY)
    assert results.term == "Vulcano"
    assert _groups(results)["organization"].hits[0].score == Decimal("0.8000")


def test_a_readonly_actor_can_search(db_session: Session) -> None:
    """Search is a read, and slice 4 §11 gives every dashboard read to every role. There
    is no new authorisation rule in this slice (§13)."""
    build_corpus(db_session, SMALL)
    results = SearchService(db_session).search_everything(SearchQuery(term="Rossi"), READONLY)
    assert results.term == "Rossi"
    assert _groups(results)["organization"].total > 0


def test_search_service_exposes_exactly_one_public_method() -> None:
    """Task A11's exclusion list must be exactly `update_automation_config`, so every
    other public method of an audited service needs a tool. Pinning the count here makes
    a second method a failure in this file rather than a surprise in the architecture
    test."""
    import inspect

    public = {
        name
        for name, member in inspect.getmembers(SearchService, predicate=inspect.isfunction)
        if not name.startswith("_") and member.__qualname__.startswith("SearchService.")
    }
    assert public == {"search_everything"}


def _customer_with_two_phones(session: Session) -> Organization:
    """A customer whose second phone, the one nobody reads on the card, is the one searched."""
    owned = [
        ContactPoint(
            kind=point.kind,
            value=point.value,
            normalized=point.normalized,
            label=point.label,
            note=point.note,
            is_primary=point.is_primary,
            position=position,
        )
        for position, point in enumerate(
            prepare(
                "organization",
                [
                    ContactPointIn(kind="phone", value="+39 02 1234567"),
                    ContactPointIn(kind="phone", value="+39 388 871 3657", label="other"),
                    ContactPointIn(kind="linkedin", value="https://www.linkedin.com/company/acme"),
                ],
            )
        )
    ]
    row = Organization(
        legal_name="Telefono Srl", contact_points=owned, country="IT", custom_fields={}
    )
    session.add(row)
    session.flush()
    return row


def test_a_phone_is_found_in_any_form_and_the_hit_says_phone(db_session: Session) -> None:
    """The people and customer lists find a number as digits, with or without the country
    code and the separators; the palette answers the same, and names the point that matched
    (it used to call every contact point `email`)."""
    customer = _customer_with_two_phones(db_session)
    db_session.add(
        Person(
            first_name="Ada",
            last_name="Byron",
            contact_points=points(email="ada@acme.it", phone="+39 388 449 6965"),
            custom_fields={},
        )
    )
    db_session.flush()

    for term in ("3888713657", "+393888713657", "388-871-3657", "388 871 3657", "+39 388 871 3657"):
        group = _search(db_session, term)["organization"]
        assert [hit.id for hit in group.hits] == [customer.id], term
        assert group.hits[0].field == "phone", term
    people = _search(db_session, "3884496965")["person"]
    assert [hit.label for hit in people.hits] == ["Ada Byron"]
    assert people.hits[0].field == "phone"


def test_a_hit_names_the_kind_of_the_contact_point_that_matched(db_session: Session) -> None:
    _customer_with_two_phones(db_session)
    db_session.add(
        Person(
            first_name="Ada",
            last_name="Byron",
            contact_points=points(email="ada.unique@acme.it"),
            custom_fields={},
        )
    )
    db_session.flush()

    assert _search(db_session, "ada.unique@acme")["person"].hits[0].field == "email"
    assert (
        _search(db_session, "linkedin.com/company/acme")["organization"].hits[0].field == "linkedin"
    )
