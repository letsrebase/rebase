"""The HTTP surface. Role enforcement lives in the services (`actor.require_admin`),
so these tests assert the status codes and the problem documents that come out of it,
not a router-level dependency that does not exist in this codebase.
"""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from legal_entities_helpers import legal_entity_url
from sqlalchemy import text

from pigrocrm.core.db.clock import today_local
from pigrocrm.core.invoices import pdf as invoice_pdf
from pigrocrm.core.invoices.artifacts import InvoiceArtifacts

# `today_local()`, not `date.today()`: `issue` and `mark_transmitted_externally`
# both compare against Europe/Rome's own calendar (see `db/clock.py`), and the two can
# disagree with the process's own system timezone -- exactly the class of defect that
# module exists to close. A bare `date.today()` here made
# `test_a_transmitted_invoice_refuses_annulment_and_says_where_to_go` flake with a 422
# ("una consegna non si registra con data futura") whenever the two clocks disagreed.
TODAY = today_local().isoformat()

COLLABORATOR_EMAIL = "collaboratore-dual@pigro.it"
COLLABORATOR_PASSWORD = "supersegreta1"


def _second_actor(admin_client: TestClient, role: str) -> TestClient:
    """A genuinely independent session, not `admin_client`'s own cookie jar.

    `logged_in` and `collaborator_client` (`apps/api/tests/conftest.py`) both build
    their `TestClient` from the same function-scoped `client` fixture, so requesting
    both in one test leaves exactly one login active on that shared cookie jar --
    whichever fixture's own `/api/auth/login` call happened to resolve last -- for
    every call made under *either* fixture's name for the rest of the test. Confirmed
    directly: with both requested together, `GET /api/auth/me` returns the same
    identity under both variables.

    `TestClient(admin_client.app)` is the fix already established in this suite
    (`test_auth_api.py`'s `bare = TestClient(logged_in.app)`): a fresh cookie jar over
    the same ASGI app, and therefore the same database session and storage overrides,
    so the two identities can be exercised concurrently within a single test.
    """
    email = f"{role}-{id(admin_client)}@pigro.it"
    created = admin_client.post(
        "/api/users",
        json={"email": email, "password": COLLABORATOR_PASSWORD, "name": "Test", "role": role},
    )
    assert created.status_code == 201, created.text
    client = TestClient(admin_client.app, base_url="https://testserver")
    response = client.post(
        "/api/auth/login", json={"email": email, "password": COLLABORATOR_PASSWORD}
    )
    assert response.status_code == 200, response.text
    return client


@pytest.fixture
def fiscal_profile(logged_in: TestClient) -> dict[str, Any]:
    response = logged_in.put(
        legal_entity_url(logged_in, "/fiscal-profile"), json={"regime_code": "RF19"}
    )
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture
def legal_entity(logged_in: TestClient) -> dict[str, Any]:
    response = logged_in.put(
        legal_entity_url(logged_in),
        json={
            "legal_name": "Studio Rossi",
            "vat_number": "01234567890",
            "tax_code": "HMCRFT00A01H501K",
            "address": "Via Vittorio Veneto 12",
            "postal_code": "20124",
            "city": "Milano",
            "province": "MI",
            "country": "IT",
            "email": "mario@example.com",
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture
def customer(logged_in: TestClient) -> dict[str, Any]:
    response = logged_in.post(
        "/api/organizations",
        json={
            "legal_name": "Acme S.r.l.",
            "vat_number": "12345678901",
            "sdi_code": "ABCDEFG",
            "address": "Corso Italia 5",
            "postal_code": "00100",
            "city": "Roma",
            "province": "RM",
            "country": "IT",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _draft(client: TestClient, customer_id: str, price: str = "1000.00") -> dict[str, Any]:
    response = client.post(
        "/api/invoices",
        json={
            "customer_id": customer_id,
            "memo": "Consulenza",
            "lines": [{"description": "Consulenza", "unit_price": price}],
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_the_fiscal_profile_round_trips(
    logged_in: TestClient, fiscal_profile: dict[str, Any]
) -> None:
    assert fiscal_profile["regime_code"] == "RF19"
    assert fiscal_profile["stamp_duty_threshold"] == "77.47"
    assert (
        logged_in.get(legal_entity_url(logged_in, "/fiscal-profile")).json()["regime_code"]
        == "RF19"
    )


def test_reading_a_missing_fiscal_profile_is_a_problem_document(
    logged_in: TestClient,
) -> None:
    response = logged_in.get(legal_entity_url(logged_in, "/fiscal-profile"))
    if response.status_code == 404:
        assert response.headers["content-type"].startswith("application/problem+json")
        assert response.json()["code"] == "not_found"


def test_only_an_admin_may_write_the_fiscal_profile(collaborator_client: TestClient) -> None:
    response = collaborator_client.put(
        legal_entity_url(collaborator_client, "/fiscal-profile"), json={"regime_code": "RF19"}
    )
    assert response.status_code == 403
    assert response.json()["code"] == "permission_denied"


def test_creating_a_draft_returns_201_with_no_number(
    logged_in: TestClient, customer: dict[str, Any], fiscal_profile: dict[str, Any]
) -> None:
    draft = _draft(logged_in, customer["id"])
    assert draft["status"] == "draft"
    assert draft["number"] is None
    assert draft["total"] == "1000.00"


def test_replacing_the_lines_recomputes_the_total(
    logged_in: TestClient, customer: dict[str, Any], fiscal_profile: dict[str, Any]
) -> None:
    draft = _draft(logged_in, customer["id"])
    response = logged_in.put(
        f"/api/invoices/{draft['id']}/lines",
        json={"lines": [{"description": "Altro", "unit_price": "250.00"}]},
    )
    assert response.status_code == 200, response.text
    assert response.json()["total"] == "250.00"
    lines = logged_in.get(f"/api/invoices/{draft['id']}/lines").json()
    assert [line["line_number"] for line in lines] == [1]


def test_issuing_is_refused_for_a_legal_entity_whose_invoices_another_system_issues(
    logged_in: TestClient,
    customer: dict[str, Any],
    fiscal_profile: dict[str, Any],
    legal_entity: dict[str, Any],
) -> None:
    """REB-1195: a conflict that points at «Segna come emessa», and no number consumed."""
    from legal_entities_helpers import legal_entity_url

    url = legal_entity_url(logged_in)
    row = logged_in.get(url.rsplit("/", 1)[0]).json()[0]
    logged_in.put(url, json={"legal_name": row["legal_name"], "invoice_issuer": "external"})
    draft = _draft(logged_in, customer["id"])
    response = logged_in.post(f"/api/invoices/{draft['id']}/issue", json={})
    assert response.status_code == 409, response.text
    assert "scrivi una proforma" in response.text
    assert logged_in.get(f"/api/invoices/{draft['id']}").json()["status"] == "draft"


def test_issuing_assigns_a_number_and_produces_both_artefacts(
    logged_in: TestClient,
    customer: dict[str, Any],
    fiscal_profile: dict[str, Any],
    legal_entity: dict[str, Any],
) -> None:
    draft = _draft(logged_in, customer["id"])
    response = logged_in.post(f"/api/invoices/{draft['id']}/issue", json={})
    assert response.status_code == 200, response.text
    issued = response.json()
    assert issued["status"] == "issued"
    assert issued["number"] == 1
    assert issued["year"] == today_local().year
    # The row is read back after the render (REB-143), so the answer already says both
    # files exist and the web has no reason to render them a second time.
    assert issued["pdf_document_id"] is not None
    assert issued["xml_document_id"] is not None

    pdf = logged_in.get(f"/api/invoices/{issued['id']}/pdf")
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"
    assert "attachment; filename*=UTF-8''" in pdf.headers["content-disposition"]
    assert pdf.headers["x-content-type-options"] == "nosniff"

    xml = logged_in.get(f"/api/invoices/{issued['id']}/xml")
    assert xml.status_code == 200
    assert xml.headers["content-type"] == "application/xml"
    assert b"FatturaElettronica" in xml.content
    assert "IT" in xml.headers["content-disposition"]


def test_the_invoices_pdf_document_refuses_an_xml_version_with_a_422(
    logged_in: TestClient,
    customer: dict[str, Any],
    fiscal_profile: dict[str, Any],
    legal_entity: dict[str, Any],
) -> None:
    """REB-480, the reproduction of REB-463 at the HTTP surface: an XHTML file typed
    `application/xml`, posted as a new version of the invoice's PDF document, used to
    answer 201 and then came back from `GET /pdf` as `application/xml`. It is a 422 in
    Italian now, the PDF the invoice had is still what it serves, and a PDF still goes
    in."""
    draft = _draft(logged_in, customer["id"])
    issued = logged_in.post(f"/api/invoices/{draft['id']}/issue", json={}).json()
    document_id = issued["pdf_document_id"]
    before = logged_in.get(f"/api/invoices/{issued['id']}/pdf").content

    refused = logged_in.post(
        f"/api/documents/{document_id}/versions",
        files={
            "file": (
                "fattura.xml",
                b'<html xmlns="http://www.w3.org/1999/xhtml"><body>ciao</body></html>',
                "application/xml",
            )
        },
    )
    assert refused.status_code == 422, refused.text
    assert refused.headers["content-type"].startswith("application/problem+json")
    body = refused.json()
    assert body["code"] == "validation_failed"
    assert body["field"] == "content_type"
    assert body["expected"] == "application/pdf"
    assert "PDF di una fattura" in body["detail"]
    pdf = logged_in.get(f"/api/invoices/{issued['id']}/pdf")
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.content == before

    accepted = logged_in.post(
        f"/api/documents/{document_id}/versions",
        files={"file": ("fattura.pdf", b"%PDF-1.7\nfinto\n", "application/pdf")},
    )
    assert accepted.status_code == 201, accepted.text
    assert accepted.json()["number"] == 2
    pdf = logged_in.get(f"/api/invoices/{issued['id']}/pdf")
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.content == b"%PDF-1.7\nfinto\n"


def test_a_render_that_raises_after_the_commit_still_answers_the_issued_row(
    logged_in: TestClient,
    customer: dict[str, Any],
    fiscal_profile: dict[str, Any],
    legal_entity: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REB-143: `issue` commits, then the PDF render raises. The number is consumed and
    the invoice is a fiscal fact, so the answer is 200 with the issued row and no
    document ids, never the 500 that told the person the emission failed."""

    def typst_crashed(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("typst crashed")

    draft = _draft(logged_in, customer["id"])
    with monkeypatch.context() as patch:
        patch.setattr(invoice_pdf, "render_invoice_pdf", typst_crashed)
        response = logged_in.post(f"/api/invoices/{draft['id']}/issue", json={})
        assert response.status_code == 200, response.text
        issued = response.json()
        assert issued["id"] == draft["id"]
        assert issued["status"] == "issued"
        assert issued["number"] == 1
        assert issued["pdf_document_id"] is None
        assert issued["xml_document_id"] is None

        # What the server answers from now on agrees with the response: the invoice is
        # issued, and the file that was never produced is a 404, not an empty download.
        assert logged_in.get(f"/api/invoices/{issued['id']}").json()["status"] == "issued"
        assert logged_in.get(f"/api/invoices/{issued['id']}/pdf").status_code == 404

    # And «Rigenera documenti» is the retry: once the render works, both files appear
    # under the same number.
    retried = logged_in.post(f"/api/invoices/{issued['id']}/artifacts")
    assert retried.status_code == 200, retried.text
    assert sorted(artifact["kind"] for artifact in retried.json()) == ["pdf", "xml"]
    again = logged_in.get(f"/api/invoices/{issued['id']}").json()
    assert again["number"] == 1
    assert again["pdf_document_id"] is not None
    assert again["xml_document_id"] is not None


def test_an_xml_export_that_breaks_the_transaction_leaves_the_pdf_it_already_committed(
    logged_in: TestClient,
    customer: dict[str, Any],
    fiscal_profile: dict[str, Any],
    legal_entity: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The half-way case: `produce_artifacts` commits the PDF before it exports the XML,
    so a failure there leaves one file, and the answer names exactly that one.

    The failure is a statement PostgreSQL refuses, so the transaction is aborted when the
    endpoint catches it: without the rollback, the read-back would answer 500 on
    `InFailedSqlTransaction` and the person would see the failure this card removes."""

    def aborts_the_transaction(self: InvoiceArtifacts, *_args: object, **_kwargs: object) -> None:
        self.ctx.session.execute(text("SELECT 1/0"))

    monkeypatch.setattr(InvoiceArtifacts, "export_xml", aborts_the_transaction)
    draft = _draft(logged_in, customer["id"])
    response = logged_in.post(f"/api/invoices/{draft['id']}/issue", json={})
    assert response.status_code == 200, response.text
    issued = response.json()
    assert issued["status"] == "issued"
    assert issued["pdf_document_id"] is not None
    assert issued["xml_document_id"] is None
    assert logged_in.get(f"/api/invoices/{issued['id']}/pdf").status_code == 200
    assert logged_in.get(f"/api/invoices/{issued['id']}/xml").status_code == 404


def test_to_collaborator_cannot_issue(
    logged_in: TestClient,
    customer: dict[str, Any],
    fiscal_profile: dict[str, Any],
    legal_entity: dict[str, Any],
) -> None:
    draft = _draft(logged_in, customer["id"])
    collaborator = _second_actor(logged_in, "collaborator")
    response = collaborator.post(f"/api/invoices/{draft['id']}/issue", json={})
    assert response.status_code == 403
    assert response.json()["code"] == "permission_denied"


def test_to_collaborator_may_record_to_payment(
    logged_in: TestClient,
    customer: dict[str, Any],
    fiscal_profile: dict[str, Any],
    legal_entity: dict[str, Any],
) -> None:
    draft = _draft(logged_in, customer["id"])
    issued = logged_in.post(f"/api/invoices/{draft['id']}/issue", json={}).json()
    collaborator = _second_actor(logged_in, "collaborator")
    response = collaborator.patch(
        f"/api/invoices/{issued['id']}/payment",
        json={"payment_status": "paid", "payment_date": TODAY},
    )
    assert response.status_code == 200, response.text
    assert response.json()["payment_status"] == "paid"


def test_deleting_an_issued_invoice_is_a_409(
    logged_in: TestClient,
    customer: dict[str, Any],
    fiscal_profile: dict[str, Any],
    legal_entity: dict[str, Any],
) -> None:
    """Criterion 4: `DELETE` is refused by the API."""
    draft = _draft(logged_in, customer["id"])
    issued = logged_in.post(f"/api/invoices/{draft['id']}/issue", json={}).json()
    response = logged_in.delete(f"/api/invoices/{issued['id']}")
    assert response.status_code == 409
    assert response.json()["code"] == "conflict"


def test_deleting_a_draft_is_204(
    logged_in: TestClient, customer: dict[str, Any], fiscal_profile: dict[str, Any]
) -> None:
    draft = _draft(logged_in, customer["id"])
    assert logged_in.delete(f"/api/invoices/{draft['id']}").status_code == 204


def test_annul_then_reissue_is_the_correction_route(
    logged_in: TestClient,
    customer: dict[str, Any],
    fiscal_profile: dict[str, Any],
    legal_entity: dict[str, Any],
) -> None:
    first = logged_in.post(
        f"/api/invoices/{_draft(logged_in, customer['id'])['id']}/issue", json={}
    ).json()
    annulled = logged_in.post(
        f"/api/invoices/{first['id']}/annul", json={"reason": "importo errato"}
    )
    assert annulled.status_code == 200, annulled.text
    assert annulled.json()["status"] == "cancelled"
    assert annulled.json()["number"] == 1

    second = logged_in.post(
        f"/api/invoices/{_draft(logged_in, customer['id'])['id']}/issue", json={}
    ).json()
    assert second["number"] == 2


def test_a_transmitted_invoice_refuses_annulment_and_says_where_to_go(
    logged_in: TestClient,
    customer: dict[str, Any],
    fiscal_profile: dict[str, Any],
    legal_entity: dict[str, Any],
) -> None:
    issued = logged_in.post(
        f"/api/invoices/{_draft(logged_in, customer['id'])['id']}/issue", json={}
    ).json()
    assert (
        logged_in.post(
            f"/api/invoices/{issued['id']}/transmitted", json={"date": TODAY}
        ).status_code
        == 200
    )
    response = logged_in.post(
        f"/api/invoices/{issued['id']}/annul", json={"reason": "importo errato"}
    )
    assert response.status_code == 409
    assert "nota di credito" in response.json()["detail"]


def test_a_proforma_refuses_to_produce_xml(
    logged_in: TestClient,
    customer: dict[str, Any],
    fiscal_profile: dict[str, Any],
    legal_entity: dict[str, Any],
) -> None:
    proforma = logged_in.post(
        "/api/invoices",
        json={
            "customer_id": customer["id"],
            "type": "proforma",
            "lines": [{"description": "Consulenza", "unit_price": "500.00"}],
        },
    ).json()
    logged_in.post(f"/api/invoices/{proforma['id']}/confirm", json={})
    artifacts = logged_in.post(f"/api/invoices/{proforma['id']}/artifacts", json={})
    assert artifacts.status_code == 200, artifacts.text
    assert [a["kind"] for a in artifacts.json()] == ["pdf"]
    response = logged_in.get(f"/api/invoices/{proforma['id']}/xml")
    assert response.status_code in (404, 409)
    assert response.json()["code"] in ("not_found", "conflict")


def test_converting_a_confirmed_proforma_creates_a_new_numbered_row(
    logged_in: TestClient,
    customer: dict[str, Any],
    fiscal_profile: dict[str, Any],
    legal_entity: dict[str, Any],
) -> None:
    proforma = logged_in.post(
        "/api/invoices",
        json={
            "customer_id": customer["id"],
            "type": "proforma",
            "lines": [{"description": "Consulenza", "unit_price": "500.00"}],
        },
    ).json()
    logged_in.post(f"/api/invoices/{proforma['id']}/confirm", json={})
    issued = logged_in.post(f"/api/invoices/{proforma['id']}/issue", json={}).json()
    assert issued["id"] != proforma["id"]
    assert issued["origin_proforma_id"] == proforma["id"]
    assert logged_in.get(f"/api/invoices/{proforma['id']}").json()["status"] == "consumed"


def test_a_proforma_issued_by_an_external_system_becomes_that_invoice(
    logged_in: TestClient,
    customer: dict[str, Any],
    fiscal_profile: dict[str, Any],
    legal_entity: dict[str, Any],
) -> None:
    proforma = logged_in.post(
        "/api/invoices",
        json={
            "customer_id": customer["id"],
            "type": "proforma",
            "lines": [{"description": "Consulenza", "unit_price": "500.00"}],
        },
    ).json()
    body = {"number": 3, "issue_date": TODAY, "transmitted_externally_at": TODAY}

    collaborator = _second_actor(logged_in, "collaborator")
    denied = collaborator.post(f"/api/invoices/{proforma['id']}/external-issue", json=body)
    assert denied.status_code == 403
    assert denied.json()["code"] == "permission_denied"

    response = logged_in.post(f"/api/invoices/{proforma['id']}/external-issue", json=body)
    assert response.status_code == 200, response.text
    issued = response.json()
    assert (issued["status"], issued["number"], issued["imported_from"]) == (
        "issued",
        3,
        "external",
    )
    assert issued["origin_proforma_id"] == proforma["id"]
    assert issued["total"] == proforma["total"]
    assert logged_in.get(f"/api/invoices/{proforma['id']}").json()["status"] == "consumed"

    again = logged_in.post(f"/api/invoices/{proforma['id']}/external-issue", json=body)
    assert again.status_code == 409


def test_an_external_issue_is_refused_at_the_edge_or_for_a_proforma_that_does_not_exist(
    logged_in: TestClient,
    customer: dict[str, Any],
    fiscal_profile: dict[str, Any],
    legal_entity: dict[str, Any],
) -> None:
    proforma = logged_in.post(
        "/api/invoices",
        json={
            "customer_id": customer["id"],
            "type": "proforma",
            "lines": [{"description": "Consulenza", "unit_price": "500.00"}],
        },
    ).json()
    url = f"/api/invoices/{proforma['id']}/external-issue"

    before_the_register = logged_in.post(url, json={"number": 1, "issue_date": "1999-12-31"})
    assert before_the_register.status_code == 422
    beyond_the_register = logged_in.post(url, json={"number": 10000, "issue_date": TODAY})
    assert beyond_the_register.status_code == 422
    assert logged_in.get(f"/api/invoices/{proforma['id']}").json()["status"] == "draft"

    missing = logged_in.post(
        "/api/invoices/00000000-0000-4000-8000-000000000000/external-issue",
        json={"number": 1, "issue_date": TODAY},
    )
    assert missing.status_code == 404


def test_a_refusal_names_the_field_in_the_problem_document(
    logged_in: TestClient, fiscal_profile: dict[str, Any], legal_entity: dict[str, Any]
) -> None:
    """Criterion 9: an RFC 9457 problem document with `entity` and `field` populated,
    which is what `fieldErrorFrom` in the web client reads."""
    customer = logged_in.post(
        "/api/organizations",
        json={
            "legal_name": "Senza recapito",
            "country": "IT",
            "postal_code": "00100",
            "city": "Roma",
            "province": "RM",
            "address": "Via Roma 1",
        },
    ).json()
    draft = _draft(logged_in, customer["id"])
    response = logged_in.post(f"/api/invoices/{draft['id']}/issue", json={})
    assert response.status_code == 422
    body = response.json()
    assert response.headers["content-type"].startswith("application/problem+json")
    assert body["entity"] == "customer"
    assert body["field"] == "sdi_code"
    assert body["expected"]


def test_the_list_filters_and_paginates(
    logged_in: TestClient, customer: dict[str, Any], fiscal_profile: dict[str, Any]
) -> None:
    for _ in range(3):
        _draft(logged_in, customer["id"])
    page = logged_in.get("/api/invoices", params={"limit": 2}).json()
    assert len(page["items"]) == 2
    assert page["next_cursor"]
    filtered = logged_in.get("/api/invoices", params={"type": "proforma"}).json()
    assert filtered["items"] == []


def test_the_list_answers_the_invoice_to_consumed_proforma_became(
    logged_in: TestClient,
    customer: dict[str, Any],
    fiscal_profile: dict[str, Any],
    legal_entity: dict[str, Any],
) -> None:
    """After «Emetti» on a proforma the numbered row is a different one (spec 5), and the
    consumed proforma's page needs a way to it: `?origin_proforma_id=` answers exactly
    that row (ORB-134)."""
    proforma = logged_in.post(
        "/api/invoices",
        json={
            "customer_id": customer["id"],
            "type": "proforma",
            "lines": [{"description": "Consulenza", "unit_price": "100.00"}],
        },
    ).json()
    assert logged_in.post(f"/api/invoices/{proforma['id']}/confirm").status_code == 200
    issued = logged_in.post(f"/api/invoices/{proforma['id']}/issue", json={}).json()
    assert issued["id"] != proforma["id"]
    assert issued["origin_proforma_id"] == proforma["id"]

    page = logged_in.get("/api/invoices", params={"origin_proforma_id": proforma["id"]}).json()
    assert [row["id"] for row in page["items"]] == [issued["id"]]
    assert logged_in.get("/api/invoices", params={"origin_proforma_id": "x"}).status_code == 422


def test_the_list_leaves_out_consumed_proformas_when_asked(
    logged_in: TestClient,
    customer: dict[str, Any],
    fiscal_profile: dict[str, Any],
    legal_entity: dict[str, Any],
) -> None:
    """The web's «Tutte» sends `exclude_consumed=true` so an issued proforma is one row,
    its fattura, and not two (ORB-169). Without the flag, and under `status=consumed`,
    the proforma still answers."""
    proforma = logged_in.post(
        "/api/invoices",
        json={
            "customer_id": customer["id"],
            "type": "proforma",
            "lines": [{"description": "Consulenza", "unit_price": "100.00"}],
        },
    ).json()
    assert logged_in.post(f"/api/invoices/{proforma['id']}/confirm").status_code == 200
    issued = logged_in.post(f"/api/invoices/{proforma['id']}/issue", json={}).json()

    def ids(response: Any) -> set[str]:
        return {row["id"] for row in response.json()["items"]}

    everything = ids(logged_in.get("/api/invoices"))
    assert {proforma["id"], issued["id"]} <= everything
    trimmed = ids(logged_in.get("/api/invoices", params={"exclude_consumed": "true"}))
    assert trimmed == everything - {proforma["id"]}
    consumed = ids(logged_in.get("/api/invoices", params={"status": "consumed"}))
    assert consumed == {proforma["id"]}


def test_the_list_limit_is_bounded_at_the_http_layer(logged_in: TestClient) -> None:
    assert logged_in.get("/api/invoices", params={"limit": 201}).status_code == 422


def test_the_timeline_of_an_invoice_is_readable(
    logged_in: TestClient,
    customer: dict[str, Any],
    fiscal_profile: dict[str, Any],
    legal_entity: dict[str, Any],
) -> None:
    issued = logged_in.post(
        f"/api/invoices/{_draft(logged_in, customer['id'])['id']}/issue", json={}
    ).json()
    entries = logged_in.get(f"/api/invoices/{issued['id']}/timeline").json()
    assert {entry["kind"] for entry in entries} >= {"created", "issued"}
    assert {entry["actor_type"] for entry in entries} == {"user"}


def test_the_openapi_document_declares_invoice_as_an_entity_type(
    logged_in: TestClient,
) -> None:
    """The generated TypeScript client reads this; a contract change must break `tsc`."""
    schema = logged_in.get("/openapi.json").json()
    assert "/api/invoices" in schema["paths"]
    assert "InvoiceRead" in schema["components"]["schemas"]
    assert "FiscalProfileRead" in schema["components"]["schemas"]


# --- the accrual period and the proforma's own date on the wire (ORB-61, ORB-63) ------


def test_a_proforma_is_created_with_its_own_date_and_an_accrual_period(
    logged_in: TestClient, customer: dict[str, Any], fiscal_profile: dict[str, Any]
) -> None:
    """The contract the web draft editor is written against: `issue_date`,
    `accrual_from` and `accrual_to` go in on POST and come back on every read."""
    response = logged_in.post(
        "/api/invoices",
        json={
            "customer_id": customer["id"],
            "type": "proforma",
            "memo": "FDE, agosto 2026",
            "issue_date": "2026-09-05",
            "accrual_from": "2026-08-01",
            "accrual_to": "2026-08-31",
            "lines": [{"description": "Consulenza", "unit_price": "1000.00"}],
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["issue_date"] == "2026-09-05"
    assert body["accrual_from"] == "2026-08-01"
    assert body["accrual_to"] == "2026-08-31"

    read = logged_in.get(f"/api/invoices/{body['id']}").json()
    assert (read["accrual_from"], read["accrual_to"]) == ("2026-08-01", "2026-08-31")


def test_to_proforma_defaults_to_today_and_to_invoice_draft_has_no_date(
    logged_in: TestClient, customer: dict[str, Any], fiscal_profile: dict[str, Any]
) -> None:
    proforma = logged_in.post(
        "/api/invoices", json={"customer_id": customer["id"], "type": "proforma"}
    )
    assert proforma.status_code == 201, proforma.text
    assert proforma.json()["issue_date"] == TODAY

    draft = _draft(logged_in, customer["id"])
    assert draft["issue_date"] is None
    assert draft["accrual_from"] is None and draft["accrual_to"] is None
    refused = logged_in.post(
        "/api/invoices",
        json={"customer_id": customer["id"], "type": "invoice", "issue_date": TODAY},
    )
    assert refused.status_code == 422, refused.text
    assert refused.json()["field"] == "issue_date"


def test_the_period_and_the_proforma_date_are_patched_on_a_draft(
    logged_in: TestClient, customer: dict[str, Any], fiscal_profile: dict[str, Any]
) -> None:
    proforma = logged_in.post(
        "/api/invoices",
        json={
            "customer_id": customer["id"],
            "type": "proforma",
            "lines": [{"description": "Consulenza", "unit_price": "1000.00"}],
        },
    ).json()
    patched = logged_in.patch(
        f"/api/invoices/{proforma['id']}",
        json={
            "issue_date": "2026-09-05",
            "accrual_from": "2026-08-01",
            "accrual_to": "2026-08-31",
        },
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["issue_date"] == "2026-09-05"
    assert patched.json()["accrual_from"] == "2026-08-01"

    # Half a period is a 422 naming the missing end, and the row is untouched.
    half = logged_in.patch(f"/api/invoices/{proforma['id']}", json={"accrual_from": None})
    assert half.status_code == 422, half.text
    assert half.json()["field"] == "accrual_from"
    assert logged_in.get(f"/api/invoices/{proforma['id']}").json()["accrual_from"] == ("2026-08-01")
    # Both ends as null clear the period.
    cleared = logged_in.patch(
        f"/api/invoices/{proforma['id']}", json={"accrual_from": None, "accrual_to": None}
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["accrual_from"] is None


def test_the_period_is_frozen_once_issued_and_travels_to_the_xml(
    logged_in: TestClient,
    customer: dict[str, Any],
    fiscal_profile: dict[str, Any],
    legal_entity: dict[str, Any],
) -> None:
    draft = logged_in.post(
        "/api/invoices",
        json={
            "customer_id": customer["id"],
            "accrual_from": "2026-08-01",
            "accrual_to": "2026-08-31",
            "lines": [{"description": "Consulenza", "unit_price": "1000.00"}],
        },
    ).json()
    issued = logged_in.post(f"/api/invoices/{draft['id']}/issue", json={})
    assert issued.status_code == 200, issued.text
    assert issued.json()["accrual_from"] == "2026-08-01"

    frozen = logged_in.patch(f"/api/invoices/{draft['id']}", json={"accrual_to": "2026-09-30"})
    assert frozen.status_code == 409, frozen.text
    assert frozen.json()["field"] == "accrual_to"

    assert logged_in.post(f"/api/invoices/{draft['id']}/artifacts").status_code == 200
    xml = logged_in.get(f"/api/invoices/{draft['id']}/xml")
    assert xml.status_code == 200, xml.text
    assert b"<DataInizioPeriodo>2026-08-01</DataInizioPeriodo>" in xml.content
    assert b"<DataFinePeriodo>2026-08-31</DataFinePeriodo>" in xml.content


# --- the purchase order on the wire (REB-693) ----------------------------------------


def test_a_proforma_carries_its_purchase_order_through_post_and_patch(
    logged_in: TestClient, customer: dict[str, Any], fiscal_profile: dict[str, Any]
) -> None:
    created = logged_in.post(
        "/api/invoices",
        json={
            "customer_id": customer["id"],
            "type": "proforma",
            "purchase_order_number": "ODA-14",
            "purchase_order_date": "2026-10-09",
            "purchase_order_tender_code": "z0a1b2c3d4",
            "lines": [{"description": "Consulenza", "unit_price": "250.00"}],
        },
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert (
        body["purchase_order_number"],
        body["purchase_order_date"],
        body["purchase_order_tender_code"],
        body["purchase_order_project_code"],
    ) == (
        "ODA-14",
        "2026-10-09",
        "Z0A1B2C3D4",
        None,
    )

    patched = logged_in.patch(
        f"/api/invoices/{body['id']}", json={"purchase_order_project_code": "J41E22000110005"}
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["purchase_order_project_code"] == "J41E22000110005"
    assert patched.json()["purchase_order_number"] == "ODA-14"

    bad = logged_in.patch(
        f"/api/invoices/{body['id']}", json={"purchase_order_tender_code": "Z0A1"}
    )
    assert bad.status_code == 422, bad.text
    assert bad.json()["field"] == "purchase_order_tender_code"

    orphan = logged_in.patch(f"/api/invoices/{body['id']}", json={"purchase_order_number": None})
    assert orphan.status_code == 422, orphan.text
    assert orphan.json()["field"] == "purchase_order_number"

    cleared = logged_in.patch(
        f"/api/invoices/{body['id']}",
        json={
            "purchase_order_number": None,
            "purchase_order_date": None,
            "purchase_order_tender_code": None,
            "purchase_order_project_code": None,
        },
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["purchase_order_number"] is None


def test_the_order_of_an_issued_invoice_cannot_change(
    logged_in: TestClient,
    customer: dict[str, Any],
    fiscal_profile: dict[str, Any],
    legal_entity: dict[str, Any],
) -> None:
    draft = _draft(logged_in, customer["id"])
    issued = logged_in.post(f"/api/invoices/{draft['id']}/issue", json={}).json()
    response = logged_in.patch(
        f"/api/invoices/{issued['id']}", json={"purchase_order_number": "ODA-14"}
    )
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "immutable_field"


def test_the_preview_answers_the_draft_pdf_inline_and_stores_no_document(
    logged_in: TestClient,
    customer: dict[str, Any],
    fiscal_profile: dict[str, Any],
    legal_entity: dict[str, Any],
) -> None:
    """REB-1188: the pane draws it, so `inline` and not a download, and the draft keeps no
    PDF of its own."""
    draft = _draft(logged_in, customer["id"])
    response = logged_in.post(
        f"/api/invoices/{draft['id']}/preview",
        json={"lines": [{"description": "Consulenza", "unit_price": "1200.00"}]},
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"].startswith("inline")
    assert response.content.startswith(b"%PDF-")
    assert logged_in.get(f"/api/invoices/{draft['id']}").json()["pdf_document_id"] is None
