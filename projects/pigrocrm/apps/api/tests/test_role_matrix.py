"""REB-293: nobody could prove a `readonly` person is refused on every writing route.

Authorization lives in the services (`actor.require_write()`, `actor.require_admin()`),
route by route, and no suite walked that route list with the two restricted roles. This
file is that walk. The route list is *generated* from the OpenAPI schema (see
`test_the_matrix_classifies_every_route_in_the_schema`): every non-GET route the schema
declares must appear in exactly one of the two lists below -- `ROWS`, walked with a
refusal expected, or `PUBLIC_ROUTES`, open on purpose with a sentence saying why. A new
writing route that forgets its `require_write()` therefore fails this suite two ways: it
is unclassified (the guard test), and once classified by whoever added it it answers 404
or 201 where the sweep demanded 403.

Two assertions, one per role:

* every row as `readonly` must answer 403 with `code: permission_denied`;
* every row as `collaborator` must answer 403 iff the route is admin-gated, and must
  *not* be role-refused otherwise (the walk past the gate may land on a 404 or a 422,
  which is the point: the refusal the suite forbids is the role's, not the entity's).

The bodies are schema-valid on purpose. FastAPI validates the body *before* the route
function runs, so an invalid body would answer 422 from the validation layer and prove
nothing about the gate; a valid body with a nonexistent id proves the stronger claim the
card asked for -- the gate fires before the service looks anything up, so a readonly
request learns nothing (not even whether the row exists).

The rows marked `google=True` are the ones whose route answers 409 or 503 for an
*unconfigured* installation before the role gate sees the request (the Gmail services
call `require_gmail_configured`; the invite routes resolve a sender, `mail.py:121`).
Under the configured settings the role refusal is what surfaces. The one exception is
`PATCH /api/drive/account/roots`, whose service deliberately skips the config gate (a
revoked credential must stay reconfigurable); its `require_write` is the first
statement, so it holds either way.

Nothing here changes service code: the walk came up clean. Two decisions are recorded
in this file's `PUBLIC_ROUTES` sentences rather than in a service, because they are
"open on purpose" calls, not missing gates. The spec of 2026-09-17 says the matrix is
not a table in the document; this file is the table:

* `POST /api/tokens` / `DELETE /api/tokens/{id}` are *not* role-gated, and the sweep
  asserts that stays true: a token inherits its owner's role, so a readonly person's
  token can do exactly what their session already can (the write routes refuse it), and
  revocation is own-scoped (`PatService.revoke` filters on `user_id`). REB-295 landed
  that inheritance as CURRENT rather than frozen: `resolve()` reads the owner fresh on
  every call (demotion lowers the ceiling on the next request, deactivation answers
  401), and a deactivation revokes the rows in its own transaction. None of that gates
  minting, so the two rows and the spec §10 table below are unchanged.
* `POST /api/templates/{id}/preview` is a render, not a write; the same content is
  reachable through the ungated `GET describe`.

The roles are one axis; the *credential* is the other (PAPI-01). A personal access token
inherits its owner's role, so the role sweeps cannot say what an agent may do. The last
sweep walks the same rows with an administrator's token and requires `agent_forbidden`
on every row not listed in `AGENT_REACHABLE`.
"""

from __future__ import annotations

import re
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from pigrocrm.core.actor import Actor
from pigrocrm.core.auth.schemas import UserCreate
from pigrocrm.core.auth.service import UserService
from pigrocrm.core.config import Settings, get_settings
from pigrocrm.core.db import session_factory
from pigrocrm.core.storage import LocalFileStorage
from pigrocrm_api.deps import get_session, get_storage
from pigrocrm_api.main import create_app

# The same value `conftest.py` carries. A `from conftest import` is not the convention
# here (no other file in the suite does it, and the rootdir the suite runs under resolves
# `conftest` to packages/core/tests' anyway), so the literal is local, named identically
# so a reader lands on the same string the login fixture uses.
ADMIN_PASSWORD = "supersegreta1"

# A path/bearer id used wherever the gate must fire before any lookup; a real row would
# make a 404 answerable two ways. `re.match` on the Drive id pattern accepts it.
FAKE = str(uuid4())
# bodies also carry template markdown with real `{{...}}` placeholders.
SEED_IDS = {
    "__FAKE__": FAKE,
    "__CUST__": "",  # filled by the fixture
}


@dataclass(frozen=True)
class Row:
    """One route, as the sweep walks it.

    `expect` is "refused" (the role gate must answer 403 `permission_denied`) or "open"
    (the role must NOT be the refusal; the walk-through status is whatever the route
    answers for a well-formed request against a nonexistent row). `admin_only` marks the
    rows whose service calls `require_admin` rather than `require_write`, which decides
    what the collaboratore half asserts. `google` marks the rows whose service refuses
    unconfigured installations before the role gate sees the request.
    """

    method: str
    path: str
    expect: str = "refused"
    admin_only: bool = False
    google: bool = False
    body: Any = None
    params: dict[str, Any] | None = None
    multipart: bool = False


# Path parameters all stand in for "a row that does not exist". The two integers are the
# period/year shapes the paths ask for; every gate that runs after them is admin-gated,
# so their values never matter -- but they must parse or FastAPI answers 422 and the
# assertion goes vacuous.
PATH_VALUES = {"year": "2026", "month": "1", "number": "1", "collection": "deals", "part": "1"}

ROWS: list[Row] = [
    # --- notes thread of a deal, a customer, a person: `require_write` (notes/service.py) --
    Row("POST", "/api/{collection}/{entity_id}/notes", body={"text": "matrice-nota"}),
    Row("PATCH", "/api/notes/{note_id}", body={"text": "matrice-nota"}),
    Row("DELETE", "/api/notes/{note_id}"),
    # --- activities: `require_write` on every method (attivita/service.py) ----------
    Row("POST", "/api/activities", body={"title": "matrice-attivita"}),
    Row("DELETE", "/api/activities/{task_id}"),
    Row("PATCH", "/api/activities/{task_id}", body={}),
    Row("POST", "/api/activities/{task_id}/cancel"),
    Row("POST", "/api/activities/{task_id}/complete"),
    Row("POST", "/api/activities/{task_id}/reopen"),
    Row("POST", "/api/activities/{task_id}/restore"),
    # --- auth: the one write a readonly person legitimately performs ----------------
    # Their own digest switch (spec 2026-09-16 §3.6; `update_own_digest` has no gate
    # deliberately). Asserted open here so nobody adds one by accident.
    Row("PATCH", "/api/auth/me", expect="open", body={"weekly_digest": False}),
    # --- automation config: admin (config_service.py:103) ---------------------------
    Row("PUT", "/api/automation-config", admin_only=True, body={}),
    # --- staff and directors with their pay (REB-977): admin, before any lookup -----------
    Row(
        "POST",
        "/api/staff",
        admin_only=True,
        body={
            "kind": "employee",
            "legal_entity_id": "__FAKE__",
            "name": "matrice-staff",
            "start_date": "2026-01-01",
            "gross_annual_pay": "20000.00",
            "monthly_payments": 13,
        },
    ),
    Row("PATCH", "/api/staff/{staff_member_id}", admin_only=True, body={"name": "matrice-staff"}),
    Row(
        "PUT",
        "/api/staff/pay-days/{legal_entity_id}",
        admin_only=True,
        body={"pay_day": 27, "pay_month_offset": 0},
    ),
    Row(
        "POST",
        "/api/staff/{staff_member_id}/payslips",
        admin_only=True,
        body={
            "period": "2026-01-01",
            "gross": "2000.00",
            "net": "1500.00",
            "withholding": "300.00",
        },
    ),
    Row(
        "PATCH",
        "/api/staff/{staff_member_id}/payslips/{payslip_id}",
        admin_only=True,
        body={"gross": "2000.00", "net": "1500.00", "withholding": "300.00"},
    ),
    Row(
        "POST",
        "/api/staff/payroll/{legal_entity_id}/closures",
        admin_only=True,
        body={"month": "2026-01-01"},
    ),
    Row(
        "POST",
        "/api/staff/{staff_member_id}/hourly-cost",
        admin_only=True,
        body={"hourly_cost": "20.47"},
    ),
    # --- expense notes (REB-1046): submit is a write (admin or collaborator, the staff member's
    # own), the three decisions an administrator's, before any lookup ------------------------
    Row(
        "POST",
        "/api/expense-notes",
        body={
            "date": "2026-01-02",
            "description": "matrice-nota",
            "category_id": "__FAKE__",
            "amount": "10.00",
        },
    ),
    Row("POST", "/api/expense-notes/{note_id}/approve", admin_only=True),
    Row("POST", "/api/expense-notes/{note_id}/reject", admin_only=True, body={"reason": "no"}),
    Row(
        "POST",
        "/api/expense-notes/{note_id}/reimburse",
        admin_only=True,
        body={"method": "payslip"},
    ),
    # --- declared tax figures (REB-1006): admin, before any lookup -------------------------
    Row(
        "PUT",
        "/api/analytics/fiscal/declared",
        admin_only=True,
        body={"tax": "irpef", "year": 2025, "balance": "100.00"},
    ),
    # --- tax losses carried to later years (REB-1088): admin, before any lookup ------------
    Row(
        "PUT",
        "/api/analytics/fiscal/losses",
        admin_only=True,
        body={"tax": "ires", "year": 2025, "amount": "100.00"},
    ),
    Row(
        "DELETE",
        "/api/analytics/fiscal/losses",
        admin_only=True,
        params={"tax": "ires", "year": 2025},
    ),
    # --- tax advance method (REB-1074): admin, before any lookup ---------------------------
    Row(
        "PUT",
        "/api/analytics/fiscal/advance-method",
        admin_only=True,
        body={"year": 2026, "method": "forecast"},
    ),
    # --- tax instalment plans and the plans of a notice (REB-1075): admin, before any lookup ---
    Row(
        "PUT",
        "/api/analytics/fiscal/instalment-plan",
        admin_only=True,
        body={"year": 2026, "instalments": 3},
    ),
    Row(
        "POST",
        "/api/analytics/fiscal/notice-plans",
        admin_only=True,
        body={
            "label": "matrice-avviso",
            "tax": "irpef",
            "total": "100.00",
            "instalments": [{"due_date": "2027-01-10"}],
        },
    ),
    Row(
        "PUT",
        "/api/analytics/fiscal/notice-plans/{plan_id}",
        admin_only=True,
        body={"label": "matrice-avviso"},
    ),
    Row("DELETE", "/api/analytics/fiscal/notice-plans/{plan_id}", admin_only=True),
    # --- F24 groups (REB-1076): admin, before any lookup ----------------------------------
    Row("GET", "/api/f24-groups", admin_only=True),
    Row(
        "POST",
        "/api/f24-groups",
        admin_only=True,
        body={"due_item_ids": ["00000000-0000-0000-0000-000000000001"]},
    ),
    Row("GET", "/api/f24-groups/{group_id}", admin_only=True),
    Row("POST", "/api/f24-groups/{group_id}/ungroup", admin_only=True),
    Row(
        "POST",
        "/api/f24-groups/{group_id}/file",
        admin_only=True,
        body={"filed_on": "2026-11-12"},
    ),
    Row("POST", "/api/f24-groups/{group_id}/reopen", admin_only=True),
    Row(
        "POST",
        "/api/f24-groups/{group_id}/receipts",
        admin_only=True,
        body={"inbox_item_id": "00000000-0000-0000-0000-000000000002"},
    ),
    Row("DELETE", "/api/f24-groups/{group_id}/receipts/{inbox_item_id}", admin_only=True),
    # --- cost categories: admin on every method (timetracking/categories.py) --------
    # --- bank accounts (REB-1025): `require_admin` (bank/accounts.py, bank/statements.py) ---
    Row(
        "POST",
        "/api/bank-accounts",
        admin_only=True,
        body={"name": "matrice-conto", "bank": "Banca", "iban": "IT60X0542811101000000123456"},
    ),
    Row("PATCH", "/api/bank-accounts/{account_id}", admin_only=True, body={"name": "matrice"}),
    Row("POST", "/api/bank-accounts/{account_id}/archive", admin_only=True),
    Row("POST", "/api/bank-accounts/{account_id}/statements", admin_only=True, multipart=True),
    Row("POST", "/api/bank-statements/{statement_id}/revert", admin_only=True),
    # --- matching a movement to the due items it pays (REB-1042): `require_admin`, and a
    # person's act for confirming and undoing (bank/matching.py) --------------------------
    Row(
        "POST",
        "/api/bank-movements/{movement_id}/match-preview",
        admin_only=True,
        body={"due_item_ids": ["__FAKE__"]},
    ),
    Row(
        "POST",
        "/api/bank-movements/{movement_id}/match-proposal",
        admin_only=True,
        body={"due_item_ids": ["__FAKE__"]},
    ),
    Row(
        "POST",
        "/api/bank-movements/{movement_id}/match",
        admin_only=True,
        body={"due_item_ids": ["__FAKE__"]},
    ),
    Row("POST", "/api/bank-movements/{movement_id}/unmatch", admin_only=True, body={}),
    Row("POST", "/api/cost-categories", admin_only=True, body={"name": "matrice-cat"}),
    Row("POST", "/api/cost-categories/seed", admin_only=True),
    Row("PATCH", "/api/cost-categories/{category_id}", admin_only=True, body={}),
    Row("POST", "/api/cost-categories/{category_id}/archive", admin_only=True),
    Row("POST", "/api/cost-categories/{category_id}/unarchive", admin_only=True),
    # --- purchases: `require_write` (purchases/service.py) ------------------------------
    Row(
        "POST",
        "/api/purchases",
        body={
            "category_id": "__FAKE__",
            "date": "2026-01-05",
            "amount": "10.00",
            "description": "matrice-costo",
        },
    ),
    Row("DELETE", "/api/purchases/{purchase_id}"),
    Row("PATCH", "/api/purchases/{purchase_id}", body={}),
    Row("POST", "/api/purchases/{purchase_id}/restore"),
    Row("POST", "/api/purchases/{purchase_id}/cancel"),
    # --- recurring expenses: `require_write` (due_items/recurring.py) --------------------
    Row(
        "POST",
        "/api/recurring-expenses",
        body={
            "supplier_id": "__CUST__",
            "category_id": "__FAKE__",
            "description": "matrice-ricorrente",
            "amount": "10.00",
            "cadence": "monthly",
            "first_due_date": "2026-01-05",
        },
    ),
    Row("POST", "/api/recurring-expenses/{rule_id}/stop"),
    # --- contracts / rate cards (REB-358): `require_write` (contracts/service.py) ----
    Row(
        "POST",
        "/api/contracts",
        body={
            "customer_id": "__CUST__",
            "title": "Matrice",
            "start": "2026-01-01",
            "renewal_type": "none",
            "termination_notice_days": 30,
            "billing_cadence": "monthly",
            "expense_policy": {"kind": "not_reimbursable"},
        },
    ),
    Row(
        "POST",
        "/api/contracts/{contract_id}/rate-cards",
        body={
            "valid_from": "2026-01-01",
            "type": "fixed_recurring",
            "amount": "1000.00",
            "unit": "month",
        },
    ),
    Row("PATCH", "/api/contracts/{contract_id}", body={"title": "Matrice 2"}),
    Row("POST", "/api/contracts/{contract_id}/state", body={"status": "active"}),
    Row("POST", "/api/contracts/{contract_id}/renew", body={}),
    Row("PATCH", "/api/contracts/{contract_id}/rate-cards/{rate_card_id}", body={}),
    # --- contracts / clause notes (REB-762): `require_write` (contracts/service.py) ---
    Row(
        "POST",
        "/api/contracts/{contract_id}/clause-notes",
        body={
            "clause_reference": "Art. 8.3 Rinnovo",
            "literal_text": "Il contratto si rinnova salvo disdetta.",
            "adopted_interpretation": "Rinnovo tacito, disdetta a 60 giorni.",
        },
    ),
    Row("PATCH", "/api/contracts/{contract_id}/clause-notes/{note_id}", body={}),
    # --- contracts / expenses (REB-360): `require_write` (contract_expenses/service.py)
    Row(
        "POST",
        "/api/contracts/{contract_id}/expenses",
        body={
            "category_id": "__FAKE__",
            "date": "2026-01-01",
            "amount": "10.00",
            "description": "Matrice",
        },
    ),
    Row("PATCH", "/api/contracts/{contract_id}/expenses/{expense_id}", body={}),
    # --- contracts / billing days (REB-751, REB-752) ---------------------------------
    # The draft is `require_admin` (the rung `bind_time_to_invoice` sits on); the register's
    # PDF is a document written, so `require_write`. Both before any lookup.
    Row("POST", "/api/contracts/{contract_id}/invoice-days", body={}, admin_only=True),
    # REB-1032: the recurring fee's draft is the same rung (`bill_contract_fee`).
    Row(
        "POST",
        "/api/contracts/{contract_id}/invoice-fee",
        body={"rate_card_id": "__FAKE__", "period_start": "2026-10-01"},
        admin_only=True,
    ),
    Row(
        "POST",
        "/api/contracts/{contract_id}/register/pdf",
        params={"from": "2026-10-01", "to": "2026-10-31"},
    ),
    # --- contracts / email templates (REB-753): `require_write` ----------------------
    Row(
        "POST",
        "/api/contracts/{contract_id}/email-templates",
        body={"name": "Matrice", "subject": "Matrice", "body": "Matrice"},
    ),
    Row("PATCH", "/api/contracts/{contract_id}/email-templates/{template_id}", body={}),
    Row(
        "POST",
        "/api/contracts/{contract_id}/email/draft",
        body={
            "template_id": "__FAKE__",
            "invoice_id": "__FAKE__",
            "to_addresses": ["matrice@example.test"],
        },
    ),
    # A render, not a write: it answers what would leave and stores nothing, and a reader
    # may read an invoice and a contract already.
    Row(
        "POST",
        "/api/contracts/{contract_id}/email/preview",
        expect="open",
        body={"template_id": "__FAKE__", "invoice_id": "__FAKE__"},
    ),
    # --- contracts / renewal assumption (REB-375): `require_write` -------------------
    Row(
        "PUT",
        "/api/contracts/{contract_id}/renewal-assumption",
        body={"probability": 50, "expected_volume": "1000.00", "horizon_until": "2027-01-01"},
    ),
    # --- proposals (REB-362): `require_write` (proposals/service.py) ----------------
    Row(
        "POST",
        "/api/proposals",
        body={
            "document_id": "__FAKE__",
            "contract_id": "__FAKE__",
            "target_type": "work_unit",
            "proposed_fields": {
                "contract_id": "__FAKE__",
                "date": "2026-01-01",
                "quantity": "1.00",
                "description": "Matrice",
                "approval": {
                    "channel": "email",
                    "sender": "matrice@example.it",
                    "received_at": "2026-01-01T00:00:00Z",
                },
            },
            "excerpt": "Matrice",
            "confidence": "0.90",
        },
    ),
    Row("POST", "/api/proposals/{proposal_id}/accept", body={}),
    Row("POST", "/api/proposals/{proposal_id}/reject", body={}),
    # --- the day ledger (REB-745): `require_write` (work_units/service.py) ----------
    Row(
        "POST",
        "/api/work-units",
        body={
            "contract_id": "__FAKE__",
            "date": "2026-01-01",
            "quantity": "1.00",
            "description": "Matrice",
            "status": "worked",
        },
    ),
    Row(
        "POST",
        "/api/contracts/{contract_id}/approval-request",
        body={
            "days": [{"date": "2026-01-05", "quantity": "1.00", "description": "Matrice"}],
            "to_addresses": ["cliente@example.it"],
            "subject": "Matrice",
            "body": "Matrice",
        },
    ),
    # The preview is a render of the request, written and not stored: a read, like a template's.
    Row(
        "POST",
        "/api/contracts/{contract_id}/approval-request/preview",
        expect="open",
        body={"days": [{"date": "2026-01-05", "quantity": "1.00", "description": "Matrice"}]},
    ),
    Row(
        "POST",
        "/api/approvals",
        body={
            "contract_id": "__FAKE__",
            "channel": "email",
            "sender": "cliente@example.it",
            "received_at": "2026-01-01T09:00:00Z",
            "excerpt": "Matrice",
            "document_id": "__FAKE__",
            "work_unit_ids": ["__FAKE__"],
        },
    ),
    Row(
        "POST",
        "/api/work-units/{work_unit_id}/transitions",
        body={"status": "disputed", "reason": "Matrice"},
    ),
    # --- organizations / people / deals: `require_write` on every plain write ------------
    Row("POST", "/api/organizations", body={"legal_name": "Matrice Due Srl"}),
    # The ticked Gmail proposals (REB-223): `require_write`, like one «Nuovo cliente».
    Row(
        "POST",
        "/api/organizations/from-suggestions",
        body={"organizations": [{"domain": "matrice.it", "legal_name": "Matrice", "people": []}]},
    ),
    Row("DELETE", "/api/organizations/{organization_id}"),
    Row("PATCH", "/api/organizations/{organization_id}", body={}),
    Row("POST", "/api/organizations/{organization_id}/restore"),
    # Folding two organizations into one (REB-995): an unscoped administrator's, first.
    Row(
        "POST",
        "/api/organizations/{organization_id}/merge",
        admin_only=True,
        body={"loser_id": "__FAKE__", "dry_run": False},
    ),
    Row(
        "POST",
        "/api/organizations/{organization_id}/people-from-mail",
        body={"address": "marco@acme.it", "name": "Marco"},
    ),
    Row("POST", "/api/deals", body={"name": "matrice-deal", "customer_id": "__CUST__"}),
    # The preview computes figures and writes nothing, so no role is refused it.
    Row(
        "POST",
        "/api/deals/value-preview",
        expect="open",
        body={"value_lines": [{"unit": "flat", "delivery_period": "one_off", "unit_price": "1"}]},
    ),
    Row("DELETE", "/api/deals/{deal_id}"),
    Row("PATCH", "/api/deals/{deal_id}", body={}),
    # Rates rewrite what a quarter's work was worth: admin (timetracking/service.py:440,
    # :472), and `bind_time_to_invoice` is the same class (analytics/service.py:613).
    Row("PUT", "/api/deals/{deal_id}/rate", admin_only=True, body={"hourly_rate": "50.00"}),
    Row(
        "POST",
        "/api/deals/{deal_id}/rates/recalculate",
        admin_only=True,
        body={"date_from": "2026-01-01", "date_to": "2026-01-31"},
    ),
    Row(
        "POST",
        "/api/deals/{deal_id}/contract",
        body={
            "title": "Matrice",
            "start": "2026-01-01",
            "end": None,
            "renewal_type": "none",
            "termination_notice_days": 30,
            "billing_cadence": "monthly",
            "expense_policy": {"kind": "not_reimbursable"},
        },
    ),
    Row("POST", "/api/deals/{deal_id}/restore"),
    Row("PATCH", "/api/deals/{deal_id}/stage", body={"stage_id": "__FAKE__"}),
    Row(
        "POST",
        "/api/deals/{deal_id}/time-entries/to-invoice-draft",
        admin_only=True,
        body={"entry_ids": ["__FAKE__"]},
    ),
    # The PDF of a month's hours archives a document (REB-880: a POST, not a GET).
    Row("POST", "/api/deals/{deal_id}/time-report/pdf", params={"month": "2026-01"}),
    # --- documents: `require_write` on every method (documents/service.py) -----------
    Row("POST", "/api/documents", body={"title": "matrice-doc"}),
    Row(
        "POST",
        "/api/documents/from-template",
        body={"template_id": "__FAKE__", "title": "matrice-doc"},
    ),
    Row("DELETE", "/api/documents/{document_id}"),
    Row("PATCH", "/api/documents/{document_id}", body={}),
    Row("POST", "/api/documents/{document_id}/restore"),
    Row("POST", "/api/documents/{document_id}/status", body={"status": "sent"}),
    Row("POST", "/api/documents/{document_id}/versions", multipart=True),
    Row("POST", "/api/documents/{document_id}/versions/{number}/regenerate"),
    # --- drive: connect/disconnect/roots are writes on the credential, not on data --
    # (`require_write`; `GoogleDriveOAuthService` mirrors the Gmail one). The two
    # `oauth/start|callback` GETs are in this sweep because they *are* gated
    # (`require_write`, drive/oauth.py:94,:134): they are GETs only in HTTP-shape, they
    # connect an account. The rest of the GET surface (health) is an open read.
    Row("DELETE", "/api/drive/account", google=True),
    Row("PATCH", "/api/drive/account/roots", body={"root_folder_ids": ["abcdefghijkl"]}),
    Row("GET", "/api/drive/oauth/start", google=True),
    Row(
        "GET",
        "/api/drive/oauth/callback",
        google=True,
        params={"code": "codice-finto", "state": "stato-finto"},
    ),
    # --- slack: the workspace is the space's, so every write is an unscoped admin's
    # (`require_unscoped_admin`, slack/oauth.py and slack/service.py), checked before
    # Slack is reached. The install's `oauth/start` GET is configured-first like Drive's and
    # is walked in `test_slack_api.py`.
    # --- mailboxes: connecting is a writer's for their own and an unscoped admin's for the
    # space's (`mailboxes/imap_service.py`), the role checked before any lookup. The body asks
    # for the space's mailbox, so the collaborator half of the first row is admin-gated.
    Row(
        "POST",
        "/api/mailboxes/imap",
        admin_only=True,
        body={
            "address": "fatture@studio.test",
            "host": "imap.studio.test",
            "port": 993,
            "security": "tls",
            "username": "fatture",
            "password": "matrice-password",
            "purposes": ["billing"],
            "space_owned": True,
        },
    ),
    Row("PUT", "/api/mailboxes/{mailbox_id}/password", body={"password": "matrice-password"}),
    Row("DELETE", "/api/mailboxes/{mailbox_id}"),
    Row("DELETE", "/api/slack/account", admin_only=True),
    Row("POST", "/api/slack/account/rematch", admin_only=True),
    Row("PUT", "/api/slack/users/{user_id}/link", admin_only=True, body={"email": "a@b.example"}),
    Row("DELETE", "/api/slack/users/{user_id}/link", admin_only=True),
    Row("PUT", "/api/slack/channel", admin_only=True, body={"channel_id": None}),
    # --- email drafts: every mutation is `require_write` (gmail/drafts.py, send.py) --
    # `send` and `reconcile` behind the installation-configured gate too: unconfigured
    # they answer 409 before the role asks anything, so they walk under Google settings.
    Row(
        "POST",
        "/api/email-drafts",
        body={
            "entity_type": "organization",
            "entity_id": "__CUST__",
            "to_addresses": ["uno@pigro.it"],
            "subject": "matrice",
            "body_markdown": "ciao",
        },
    ),
    Row("DELETE", "/api/email-drafts/{draft_id}"),
    Row("PATCH", "/api/email-drafts/{draft_id}", body={}),
    Row("POST", "/api/email-drafts/{draft_id}/reconcile", google=True),
    # The send names the revision it read (REB-419); without it FastAPI answers 422
    # before the gate and the row would prove nothing.
    Row(
        "POST",
        "/api/email-drafts/{draft_id}/send",
        google=True,
        body={"updated_at": "2026-01-01T00:00:00+00:00"},
    ),
    # --- the aziende and their fiscal profiles: admin (aziende/) ----------------------
    Row(
        "POST",
        "/api/legal-entities",
        admin_only=True,
        body={
            "name": "matrice",
            "legal_name": "Matrice Ltd",
            "country": "GB",
            "fiscal_profile": {"pack_id": "non-it", "default_vat_rate": "20.00"},
        },
    ),
    Row(
        "PUT",
        "/api/legal-entities/{legal_entity_id}",
        admin_only=True,
        body={"legal_name": "Matrice Srl"},
    ),
    Row("POST", "/api/legal-entities/{legal_entity_id}/default", admin_only=True),
    Row("DELETE", "/api/legal-entities/{legal_entity_id}", admin_only=True),
    # The places of business beside the registered office (REB-1092).
    Row(
        "POST",
        "/api/legal-entities/{legal_entity_id}/sites",
        admin_only=True,
        body={"region": "05"},
    ),
    Row(
        "PATCH",
        "/api/legal-entities/{legal_entity_id}/sites/{site_id}",
        admin_only=True,
        body={"city": "Padova"},
    ),
    Row("DELETE", "/api/legal-entities/{legal_entity_id}/sites/{site_id}", admin_only=True),
    # The logo and the signature (REB-628): admin writes, every role reads them, since
    # the panel's preview and every PDF header need them.
    Row("PUT", "/api/legal-entities/{legal_entity_id}/logo", admin_only=True, multipart=True),
    Row("DELETE", "/api/legal-entities/{legal_entity_id}/logo", admin_only=True),
    Row("PUT", "/api/legal-entities/{legal_entity_id}/signature", admin_only=True, multipart=True),
    Row("DELETE", "/api/legal-entities/{legal_entity_id}/signature", admin_only=True),
    Row(
        "PUT",
        "/api/legal-entities/{legal_entity_id}/fiscal-profile",
        admin_only=True,
        body={"regime_code": "RF19"},
    ),
    # --- field definitions: admin, they reshape every entity's stored data -----------
    Row(
        "POST",
        "/api/field-definitions",
        admin_only=True,
        body={
            "entity_type": "organization",
            "key": "matrice_k",
            "label": "Matrice",
            "field_type": "text",
        },
    ),
    Row("PATCH", "/api/field-definitions/{field_id}", admin_only=True, body={}),
    Row("POST", "/api/field-definitions/{field_id}/archive", admin_only=True),
    Row("POST", "/api/field-definitions/{field_id}/unarchive", admin_only=True),
    # --- gmail: same shape as drive, plus sync/backfill which spend the owner's quota
    Row("DELETE", "/api/gmail/account", google=True),
    Row("PATCH", "/api/gmail/account", google=True, body={"gmail_store_bodies": False}),
    Row(
        "POST",
        "/api/gmail/backfill",
        google=True,
        body={"entity_type": "organization", "entity_id": "__CUST__"},
    ),
    Row("POST", "/api/gmail/sync", google=True),
    # A GET, and gated all the same: the proposals spend the owner's Gmail quota, as
    # discovery does (REB-223), so a readonly person is refused like on `sync`.
    Row("GET", "/api/gmail/organization-suggestions", google=True),
    # The same for one customer's domain (REB-766).
    Row("GET", "/api/gmail/organizations/{customer_id}/correspondents", google=True),
    Row("GET", "/api/gmail/oauth/start", google=True),
    Row(
        "GET",
        "/api/gmail/oauth/callback",
        google=True,
        params={"code": "codice-finto", "state": "stato-finto"},
    ),
    # --- invoices, proforma half: `require_write` (invoices/service.py) --------------
    Row("POST", "/api/invoices", body={"customer_id": "__CUST__"}),
    Row("DELETE", "/api/invoices/{invoice_id}"),
    Row("PATCH", "/api/invoices/{invoice_id}", body={}),
    Row("POST", "/api/invoices/{invoice_id}/artifacts"),
    Row("POST", "/api/invoices/{invoice_id}/confirm"),
    Row("PUT", "/api/invoices/{invoice_id}/lines", body={"lines": []}),
    Row("PATCH", "/api/invoices/{invoice_id}/payment", body={"payment_status": "unpaid"}),
    # The live preview renders and stores nothing (REB-1188): a read, like the stored PDF's
    # download, so no role is refused it.
    Row("POST", "/api/invoices/{invoice_id}/preview", expect="open", body={}),
    # --- due items (REB-967): a payment recorded or undone is `require_write` before the
    # item is looked up; what money going out and a fiscal source add comes after it ------
    Row(
        "POST",
        "/api/due-items/{item_id}/settlements",
        body={"amount": "10.00", "settled_on": "2026-01-05"},
    ),
    Row("POST", "/api/due-items/settlements/{settlement_id}/reverse", body={}),
    # The difference an advance already paid left on a tax item (REB-1079): admin, before lookup.
    Row("POST", "/api/due-items/{item_id}/carry-confirmation", admin_only=True),
    # --- engagements with freelancers (REB-976): every one is `require_admin` ------------------
    Row(
        "POST",
        "/api/engagements",
        admin_only=True,
        body={
            "freelancer_id": "__FAKE__",
            "role": "matrice",
            "starts_on": "2026-01-05",
            "days_per_week": "1",
            "fee": "1",
            "fee_unit": "day",
            "payment_rule": "fixed_term",
            "payment_days": 30,
        },
    ),
    Row("PATCH", "/api/engagements/{engagement_id}", admin_only=True, body={"role": "matrice"}),
    Row(
        "POST",
        "/api/engagements/{engagement_id}/state",
        admin_only=True,
        body={"state": "cancelled"},
    ),
    Row("POST", "/api/engagements/{engagement_id}/letter", admin_only=True, body={}),
    Row("POST", "/api/engagements/{engagement_id}/letter/preview", admin_only=True, body={}),
    Row("POST", "/api/engagements/{engagement_id}/letter/preview/pdf", admin_only=True, body={}),
    # --- signing (REB-1019): `require_admin`, before any lookup of the document ------------------
    Row("POST", "/api/engagements/{engagement_id}/send", admin_only=True),
    Row("POST", "/api/documents/{document_id}/signature/refresh", admin_only=True),
    Row("POST", "/api/documents/{document_id}/signature/resend-mail", admin_only=True),
    Row("POST", "/api/documents/{document_id}/signature/cancel", admin_only=True),
    Row("POST", "/api/documents/{document_id}/signature/notice", admin_only=True),
    Row("POST", "/api/documents/{document_id}/signed-copy", admin_only=True, multipart=True),
    Row("POST", "/api/freelancers/{freelancer_id}/framework-agreement", admin_only=True, body={}),
    Row(
        "POST",
        "/api/freelancers/{freelancer_id}/framework-agreement/preview",
        admin_only=True,
        body={},
    ),
    Row(
        "POST",
        "/api/engagements/{engagement_id}/monthly-reports",
        admin_only=True,
        body={"month": "2026-01"},
    ),
    Row(
        "POST",
        "/api/engagements/{engagement_id}/monthly-reports/{month}/approval",
        admin_only=True,
        body={},
    ),
    Row(
        "PUT", "/api/freelancers/{freelancer_id}/tax-data", admin_only=True, body={"tax_code": "X"}
    ),
    # --- invoices, fiscal half: `require_admin` -- every one of these consumes or
    # rewrites the gap-free register (spec 2026-08-20 slice 3 §4; the AGENT_FORBIDDEN
    # list in core/actor.py names the same five for agents).
    Row(
        "POST",
        "/api/invoices/import",
        admin_only=True,
        body={
            "year": 2026,
            "number": 9500,
            "issue_date": "2026-01-02",
            "customer_id": "__CUST__",
            "lines": [
                {
                    "description": "matrice",
                    "unit_price": "10.00",
                    "total_price": "10.00",
                    "vat_rate": "0.00",
                    "vat_nature": "N2.2",
                }
            ],
            "taxable_amount": "10.00",
            "vat_amount": "0.00",
            "stamp_duty": "0.00",
            "total": "10.00",
        },
    ),
    Row(
        "POST",
        "/api/invoices/import/review",
        admin_only=True,
        body={"document_ids": ["__FAKE__"]},
    ),
    Row(
        "POST",
        "/api/invoices/import/confirm",
        admin_only=True,
        body={"document_id": "__FAKE__"},
    ),
    Row("POST", "/api/invoices/import/upload/review", admin_only=True, multipart=True),
    Row("POST", "/api/invoices/import/upload/confirm", admin_only=True, multipart=True),
    # --- the inbox's upload (REB-971): `require_write`; an agent needs `full_access` ------
    Row("POST", "/api/inbox/upload", multipart=True),
    # --- reading what arrived (REB-972): it spends the model, so a token needs `full_access` ---
    Row("POST", "/api/inbox/classify"),
    Row("POST", "/api/inbox/items/{item_id}/classify"),
    # --- what a person says about an item that waits (REB-984): `require_write`; agents too ---
    Row("POST", "/api/inbox/items/{item_id}/discard", body={"reason": "matrice"}),
    Row("POST", "/api/inbox/items/{item_id}/duplicate", body={"original_id": "__FAKE__"}),
    Row("POST", "/api/inbox/items/{item_id}/kind", body={"kind": "other"}),
    # --- a sales invoice of the inbox written on the register: the import's own gate ---
    Row("POST", "/api/inbox/items/{item_id}/issued-import", admin_only=True, body={}),
    Row(
        "POST",
        "/api/invoices/register/{year}/gaps",
        admin_only=True,
        body={"gaps": [{"number": 9501, "reason": "matrice"}]},
    ),
    Row("POST", "/api/invoices/{invoice_id}/annul", admin_only=True, body={"reason": "matrice"}),
    Row("POST", "/api/invoices/{invoice_id}/issue", admin_only=True, body={}),
    Row(
        "POST",
        "/api/invoices/{invoice_id}/external-issue",
        admin_only=True,
        body={"number": 9502, "issue_date": "2026-01-02"},
    ),
    Row(
        "POST",
        "/api/invoices/{invoice_id}/transmitted",
        admin_only=True,
        body={"date": "2026-01-02"},
    ),
    # --- payment reminders: preparing one is a write (gmail/solleciti.py:220) --------
    Row("POST", "/api/payment-reminders", body={"invoice_id": "__FAKE__"}),
    # --- people: same CRUD shape as organizations ----------------------------------------
    Row("POST", "/api/people", body={"first_name": "Matrice Persona"}),
    Row("DELETE", "/api/people/{person_id}"),
    Row("PATCH", "/api/people/{person_id}", body={}),
    Row("POST", "/api/people/{person_id}/restore"),
    # --- period locks: closing a period freezes the register: admin ------------------
    Row("POST", "/api/period-locks", admin_only=True, body={"year": 2020, "month": 1}),
    Row("DELETE", "/api/period-locks/{year}/{month}", admin_only=True),
    # --- IVA period locks (REB-1036): closing one freezes the registers: admin ----------
    Row("POST", "/api/iva-period-locks", admin_only=True, body={"year": 2020, "number": 1}),
    Row("DELETE", "/api/iva-period-locks/{year}/{number}", admin_only=True),
    # --- pipeline: configuration, admin (pipeline/service.py) -------------------------
    Row("POST", "/api/pipeline-stages", admin_only=True, body={"name": "Matrice", "position": 99}),
    Row("POST", "/api/pipeline-stages/seed", admin_only=True),
    Row("DELETE", "/api/pipeline-stages/{stage_id}", admin_only=True),
    Row("PATCH", "/api/pipeline-stages/{stage_id}", admin_only=True, body={}),
    # --- space settings: admin on read *and* write (space_settings/service.py:78,:84) -
    Row("PUT", "/api/settings/space", admin_only=True, body={}),
    Row("GET", "/api/settings/space", admin_only=True),
    # --- the model PigroCRM reads documents with, its key and its cap (REB-972): an admin's ---
    Row("PUT", "/api/settings/ai-model", admin_only=True, body={}),
    Row("GET", "/api/settings/ai-model", admin_only=True),
    Row("POST", "/api/settings/ai-model/test", admin_only=True),
    # --- the space's profile and modules (spec 2026-11-09, B1): an admin's act ----------
    Row("PUT", "/api/settings/modules", admin_only=True, body={}),
    Row("PUT", "/api/settings/modules/profile", admin_only=True, body={"profile": "solo"}),
    Row("POST", "/api/settings/modules/onboarding/skip", admin_only=True),
    # --- templates: configuration, admin on every mutation (templates/service.py) -----
    Row(
        "POST",
        "/api/templates",
        admin_only=True,
        body={"name": "matrice-tpl", "type": "offer", "body_markdown": "ciao"},
    ),
    Row("DELETE", "/api/templates/{template_id}", admin_only=True),
    Row("PATCH", "/api/templates/{template_id}", admin_only=True, body={}),
    Row("POST", "/api/templates/{template_id}/activate", admin_only=True),
    # Preview is a render, not a write (the same content is reachable through the
    # ungated `GET /api/templates/{id}/describe`), so it is asserted *not* role-refused;
    # the fake id makes it a 404, which is the wanted answer for the wrong-id shape.
    Row("POST", "/api/templates/{template_id}/preview", expect="open", body={}),
    # --- time entries: `require_write` (timetracking/service.py, timer.py) ------------
    Row(
        "POST",
        "/api/time-entries",
        body={
            "deal_id": "__FAKE__",
            "user_id": "__ADMIN__",
            "date": "2026-01-05",
            "hours": "1.00",
            "description": "matrice",
        },
    ),
    Row("DELETE", "/api/time-entries/timer"),
    Row("PATCH", "/api/time-entries/timer", body={}),
    Row("POST", "/api/time-entries/timer/start", body={}),
    Row("POST", "/api/time-entries/timer/stop", body={}),
    Row("DELETE", "/api/time-entries/{entry_id}"),
    Row("PATCH", "/api/time-entries/{entry_id}", body={}),
    Row("POST", "/api/time-entries/{entry_id}/restore"),
    # --- personal access tokens: own-scoped, not role-gated. A readonly user's token
    # inherits readonly, so every write route above refuses it the same way it refuses
    # the session; minting one is self-service like the digest switch. `revoke` filters
    # on `user_id`, so a foreign id is a 404 rather than a refusal -- which is the
    # right shape: the row's nonexistence is the answer, not the role. REB-295 landed
    # with the inheritance current, not frozen (see this module's docstring), and it
    # did NOT gate minting: both rows and the spec §10 table stand as written.
    Row("POST", "/api/tokens", expect="open", body={"name": "matrice-token"}),
    Row("DELETE", "/api/tokens/{token_id}", expect="open"),
    # REB-810: a token's own full access. Open to every role for the same reason: it is the
    # owner's own token, and a foreign id is a 404 from here (an administrator may change a
    # colleague's, which no row in this matrix reaches). An agent credential is refused by
    # the service whatever its role, and `test_token_full_access_api.py` owns that.
    Row("PATCH", "/api/tokens/{token_id}", expect="open", body={"full_access": False}),
    # --- users, invites, rates: admin (auth/service.py, auth/invitations.py) ---------
    # `PATCH /api/users/{user_id}` is REB-292's route: its last-admin guard sits behind
    # `require_admin`, so as `collaborator` this answers 403 before and after that
    # lands. What 292 can change is only what an *admin* caller sees, and no caller
    # here is one.
    Row(
        "POST",
        "/api/users",
        admin_only=True,
        body={"email": "matrice-nuovo@pigro.it", "name": "Matrice", "password": ADMIN_PASSWORD},
    ),
    Row("GET", "/api/users", admin_only=True),
    Row("GET", "/api/users/directory", expect="open"),
    # `google=True` here is "the installation is configured", not Google: the invite
    # router resolves a sender before its body runs, and an installation without
    # `PIGROCRM_RESEND_API_KEY` answers 503 whatever the role, the same class as the
    # Gmail rows. GOOGLE_SETTINGS carries the key for that reason.
    Row(
        "POST",
        "/api/users/invites",
        admin_only=True,
        google=True,
        body={"email": "matrice-inv@pigro.it"},
    ),
    Row("GET", "/api/users/invites", admin_only=True),
    Row("POST", "/api/users/invites/{invitation_id}/resend", admin_only=True, google=True),
    Row("DELETE", "/api/users/invites/{invitation_id}", admin_only=True),
    Row("PATCH", "/api/users/{user_id}", admin_only=True, body={}),
    Row("PUT", "/api/users/{user_id}/rates", admin_only=True, body={}),
    # --- the fiscal estimate: the one *read* admin gates (analytics/service.py:552) --
    Row("GET", "/api/analytics/fiscal", admin_only=True, params={"year": 2026}),
    Row("GET", "/api/analytics/fiscal/calendar", admin_only=True, params={"year": 2026}),
    # --- the accountant's period bundle: every fiscal figure of an entity (REB-1011, REB-1012) --
    Row(
        "POST",
        "/api/accountant-export/exports",
        admin_only=True,
        body={"date_from": "2026-01-01", "date_to": "2026-03-31"},
    ),
    Row("GET", "/api/accountant-export/exports", admin_only=True),
    Row("GET", "/api/accountant-export/parts", admin_only=True),
    # The readiness checklist of a period (REB-1048), the same position as the build.
    Row(
        "GET",
        "/api/accountant-export/checklist",
        admin_only=True,
        params={"date_from": "2026-01-01", "date_to": "2026-03-31"},
    ),
    Row("GET", "/api/accountant-export/exports/{export_id}", admin_only=True),
    Row("GET", "/api/accountant-export/exports/{export_id}/parts/{part}", admin_only=True),
    # --- handing an export over: share links and the copy in Drive (REB-1047) --
    Row("POST", "/api/accountant-export/exports/{export_id}/share-links", admin_only=True, body={}),
    Row("GET", "/api/accountant-export/share-links", admin_only=True),
    Row("GET", "/api/accountant-export/share-links/{link_id}", admin_only=True),
    Row("POST", "/api/accountant-export/share-links/{link_id}/revoke", admin_only=True),
    Row("GET", "/api/accountant-export/drive", admin_only=True),
    Row("GET", "/api/accountant-export/exports/{export_id}/drive-writes", admin_only=True),
    Row("POST", "/api/accountant-export/exports/{export_id}/drive-writes", admin_only=True),
]

# The routes the sweep never calls, each open on purpose. Every entry is a
# (method, path) the OpenAPI schema carries, so the guard test below proves this list
# cannot silently rot.
PUBLIC_ROUTES: dict[tuple[str, str], str] = {
    ("POST", "/api/auth/login"): (
        "Opens a session for anybody with a password; unauthenticated by design "
        "(spec 2026-09-12), throttled per client. Calling it from the sweep would "
        "re-login the role whose client is doing the calling and swap its cookies."
    ),
    ("POST", "/api/auth/verify"): (
        "Spends a magic-link token and opens a session; unauthenticated by design. "
        "No token exists to spend, so it answers 401 -- an auth refusal, not an "
        "authorization one, and the wrong thing to assert 403 about."
    ),
    ("POST", "/api/auth/link"): (
        "Requests the magic link; unauthenticated by design (spec 2026-09-12 §6.2), "
        "and it queues a mail the suite has no sender for."
    ),
    ("POST", "/api/auth/refresh"): (
        "Session mechanics: rotates the refresh cookie, which the role clients never "
        "received in a form worth refreshing. No actor dependency exists here to gate."
    ),
    ("POST", "/api/auth/logout"): (
        "Idempotent and deliberately ungated (its docstring in routers/auth.py says "
        "why: logging out must work for a dying session). Calling it would end the "
        "very session the sweep is walking."
    ),
    ("POST", "/api/auth/invite"): (
        "The public half of the invitation flow (REB-290, spec 2026-09-17 §1): open to "
        "anybody holding a valid token, and it creates a user -- exactly the write the "
        "authenticated half of this sweep must not be reachable for. Not called: "
        "spending a token this suite never minted would answer 404/410, a status that "
        "says nothing about roles."
    ),
    ("POST", "/api/accountant-export/shared/describe"): (
        "The door of an export's share link (REB-1047): open to whoever holds the token, and it "
        "writes nothing. Not called: a token this suite never made answers 404, which says "
        "nothing about roles; `test_accountant_export_share_api.py` walks it."
    ),
    ("POST", "/api/accountant-export/shared/code"): (
        "The same door, mailing the one-time code of a link to an export with pay (REB-1048): "
        "open to whoever holds the token, throttled per link and per client, and covered by "
        "`test_accountant_export_share_api.py`."
    ),
    ("POST", "/api/accountant-export/shared/verify"): (
        "The same door, trading a right code for the session that opens the files (REB-1048): "
        "unauthenticated by design, a wrong answer counts against the code and the client."
    ),
    ("POST", "/api/accountant-export/shared/download"): (
        "The same door, handing a ZIP out and counting the opening: unauthenticated by design, "
        "throttled per client, covered by `test_accountant_export_share_api.py`."
    ),
    ("POST", "/api/tenants/"): (
        "Space signup: public by design (the person has no account yet), and it "
        "provisions a real database. The sweep has no business creating spaces; the "
        "root-admin-bearer half of the tenants surface is a GET and stays out of this "
        "walk's method set."
    ),
    ("POST", "/api/tenants/member"): (
        "The pre-signup question about an address, public by design and throttled per "
        "client; it reaches the hub over the network and answers even when the hub is "
        "down (ORB-173)."
    ),
    ("PUT", "/api/rebase/leads/{request_id}"): (
        "Gated by `PIGROCRM_ENGAGEMENTS_TOKEN` like the engagements route (spec 2026-10-30 "
        "§ 2, REB-866), not a role: the caller is the hub itself, with no session and no "
        "actor to check, and the space it writes to is the installation's own setting. "
        "None of the three role clients holds that bearer, so the sweep would only ever see "
        "the door's own 404/401."
    ),
    ("PUT", "/api/rebase/freelancers/{hub_freelancer_id}/organization"): (
        "Gated by `PIGROCRM_ENGAGEMENTS_TOKEN` like the leads route (REB-1105), not a role: "
        "the caller is the hub's «Crea match» with no session and no actor, and the space it "
        "writes to is the installation's leads space. None of the three role clients holds "
        "that bearer, so the sweep would only ever see the door's own 404/401. "
        "`test_freelancer_door_api.py` walks it."
    ),
    ("POST", "/api/documenso/webhook"): (
        "Documenso's own delivery (REB-1019), authenticated by the `X-Documenso-Secret` header "
        "against `PIGROCRM_DOCUMENSO_WEBHOOK_SECRET`, not by a role: the caller is Documenso, "
        "with no session and no actor, and the route answers on the root installation only. "
        "None of the three role clients holds that secret, so the sweep would only ever see the "
        "door's own 401/503. `test_documenso_webhook_api.py` walks it."
    ),
    ("POST", "/api/identity/logout"): (
        "Root-scoped and deliberately ungated (design 2026-09-23 §2/§3, REB-376): the "
        "cookie it reads is not a space actor, so there is no role to gate on, and it "
        "is idempotent for the same reason /api/auth/logout is. Calling it from the "
        "sweep would end an identity session none of the three role clients hold in a "
        "form worth revoking."
    ),
    ("POST", "/api/identity/enter/{slug}"): (
        "Root-scoped and gated by the identity cookie, not a space actor (design "
        "2026-09-23 §3, REB-377): there is no role to check before a space's own "
        "database is even open, and the three role clients here hold no identity "
        "session worth entering with."
    ),
    ("POST", "/api/identity/invite/{slug}"): (
        "Root-scoped and gated by the identity cookie, not a space actor (REB-678): it "
        "mints a token for the address that cookie proved and answers the acceptance "
        "page's path. No role exists before a space's database is open, the three role "
        "clients hold no identity session, and calling it would rotate a token no test "
        "minted."
    ),
    ("POST", "/api/push/subscribe"): (
        "A person's own browser (REB-738, spec 2026-10-26 §6.1), open to every role like "
        "their profile: the row is keyed by the caller's user id and carries nothing of "
        "the space. It needs a real push subscription body (keys that decode, an endpoint "
        "of a push service), which the sweep's `{}` bodies are not; `test_push_api.py` "
        "walks it for every role."
    ),
    ("POST", "/api/push/unsubscribe"): (
        "The same as subscribe, in reverse: it removes only the caller's own row. Any "
        "role; `test_push_api.py` walks it."
    ),
    ("POST", "/api/reminders/acknowledge"): (
        "A person's own bookkeeping (REB-732, spec 2026-10-26 §8.2), open to every role "
        "by design: a `readonly` member is reminded too and may say they have seen it. "
        "The row it writes is keyed by the caller's user id and hides nothing from "
        "anybody else, so there is no write to refuse a role for."
    ),
    ("POST", "/api/reminders/snooze"): (
        "The same as acknowledge, with a date: the caller's own state, any role."
    ),
    ("PATCH", "/api/reminders/preferences/{scope}/{type_key}"): (
        "Two layers behind one path. `me` is the caller's own overrides, open to every "
        "role like their profile. `space` is the space's defaults and is an unscoped "
        "admin's (`ReminderPreferenceService._owner`, `require_unscoped_admin`): "
        "`test_reminders_api.py` and `test_reminders_preferences.py` walk that refusal, "
        "which this sweep's single path template cannot express."
    ),
    ("DELETE", "/api/reminders/preferences/{scope}/{type_key}"): (
        "The way back to the default, for the same two layers and with the same gate as "
        "the PATCH above."
    ),
}

_SAFE_METHODS = {"get", "head", "options", "trace"}


def _fill(value: Any, ids: dict[str, str]) -> Any:
    """Substitute the `__NAME__` tokens in bodies with seeded ids."""
    if isinstance(value, str):
        for token, real in ids.items():
            value = value.replace(token, real)
        return value
    if isinstance(value, dict):
        return {k: _fill(v, ids) for k, v in value.items()}
    if isinstance(value, list):
        return [_fill(v, ids) for v in value]
    return value


def _url(path: str) -> str:
    # One capture group, so findall yields plain strings, not tuples.
    for name in re.findall(r"\{(\w+)\}", path):
        path = path.replace("{" + name + "}", PATH_VALUES.get(name, FAKE))
    return path


class Matrix:
    """Three logged-in clients (one per role) over one app and one session, plus the
    seeded rows the bodies need. Module-scoped: the walk is ~110 requests and every one
    of them is a refusal or a self-service call that commits nothing the next test can
    trip on, so paying the argon2 logins once per module is the whole cost of the file.
    """

    def __init__(self, app: FastAPI, clients: dict[str, TestClient], ids: dict[str, str]) -> None:
        self.app = app
        self.clients = clients
        self.ids = ids

    def call(self, role: str, row: Row) -> Any:
        """Fire one row's request as `role`, with the Google half configured for the
        rows that need it. The override is per call and restored in `finally` because
        the app is shared by the three role clients."""
        assert role in self.clients
        if row.google:
            self.app.dependency_overrides[get_settings] = lambda: GOOGLE_SETTINGS
        else:
            self.app.dependency_overrides[get_settings] = lambda: BASE_SETTINGS
        try:
            kwargs: dict[str, Any] = {}
            if row.params:
                kwargs["params"] = row.params
            if row.multipart:
                kwargs["files"] = {"file": ("matrice.txt", b"matrice", "text/plain")}
            else:
                kwargs["json"] = _fill(row.body, {**self.ids, "__FAKE__": FAKE})
            return self.clients[role].request(row.method, _url(row.path), **kwargs)
        finally:
            self.app.dependency_overrides[get_settings] = lambda: BASE_SETTINGS


# `collaborators` is off until a space switches it on; its routes answer 404 before any role gate.
BASE_SETTINGS = Settings(_env_file=None, module_collaborators=True)  # type: ignore[call-arg]
# The same shape `test_gmail_router._configured` uses -- a copy of the base, never a
# fresh `Settings(...)`, because `jwt_secret` is what the login cookies were signed
# with. The Google fields are what `gmail_configured` asks for (config.py:273).

GOOGLE_SETTINGS = BASE_SETTINGS.model_copy(
    update={
        "google_client_id": "cid.apps.googleusercontent.com",
        "google_client_secret": "il-segreto-del-client",
        "google_token_key": "a2tra2tra2tra2tra2tra2tra2tra2tra2tra2tra2s=",
        "public_url": "https://crm.example.it",
        # "configured" covers the mail too: the invite rows resolve a sender before
        # their body runs (mail.py:121), and without the key the installation answers
        # 503 whatever the role. A fake literal is enough; nothing here sends.
        "resend_api_key": "re_madre-finta-per-la-sweep",
    }
)


def _logged_in_as(app: FastAPI, session: Session, *, email: str, role: str) -> TestClient:
    UserService(session).create(
        UserCreate(email=email, password=ADMIN_PASSWORD, name="Matrice", role=role),  # type: ignore[arg-type]
        Actor.system(),
    )
    client = TestClient(app, base_url="https://testserver")
    response = client.post("/api/auth/login", json={"email": email, "password": ADMIN_PASSWORD})
    assert response.status_code == 200, response.text
    return client


@pytest.fixture(scope="module")
def matrix(api_engine: Engine) -> Iterator[Matrix]:
    app = create_app()
    # The same isolation `api_session` gives every single test, lifted to module
    # scope: one connection, one external transaction the whole fixture lives
    # inside, rolled back at the end. The collaboratore half of the sweep PASSES the
    # role gate, so its rows really write (the activity it POSTs is created and
    # committed), and the container is session-scoped and shared with every other
    # file in the directory: without the outer rollback, `test_calendario_api` finds
    # `matrice-attivita` in a list it asserts empty. `create_savepoint` makes the
    # sweep's own commits nest instead of ending the transaction (see api_session's
    # comment, same trap, established in Task 2).
    connection = api_engine.connect()
    transaction = connection.begin()
    session = session_factory(api_engine)(bind=connection, join_transaction_mode="create_savepoint")
    storage_dir = Path(tempfile.mkdtemp(prefix="role-matrix-"))
    app.dependency_overrides[get_session] = lambda: session
    app.dependency_overrides[get_storage] = lambda: LocalFileStorage(storage_dir)
    app.dependency_overrides[get_settings] = lambda: BASE_SETTINGS
    try:
        admin = _logged_in_as(app, session, email="matrice-admin@pigro.it", role="admin")
        users = {
            "readonly": _logged_in_as(
                app, session, email="matrice-readonly@pigro.it", role="readonly"
            ),
            "collaborator": _logged_in_as(
                app, session, email="matrice-collab@pigro.it", role="collaborator"
            ),
        }
        admin_id = users and admin.get("/api/auth/me").json()["id"]
        ids = {"__ADMIN__": str(admin_id)}
        # Seed the rows whose bodies need a *real* id for FastAPI to parse (UUID fields
        # would parse a fake too -- these exist so at least one swept row proves the
        # gate is not merely "the id was wrong": with a real customer and deal, a
        # readonly request that skipped its gate would 201, not 404.) The deal also
        # needs an *open* stage to exist (the service refuses a deal with none), and
        # the space the sweep runs in is a bare schema, not a provisioned one.
        # `POST /api/pipeline-stages/seed` is itself a swept row, allowed to admin and
        # refused to the two roles exactly as the other admin routes; the seed here
        # happens before the sweep, so running it early costs the sweep nothing.
        assert admin.post("/api/pipeline-stages/seed").status_code == 200
        customer = admin.post("/api/organizations", json={"legal_name": "Matrice Srl"})
        assert customer.status_code == 201, customer.text
        ids["__CUST__"] = customer.json()["id"]
        deal = admin.post("/api/deals", json={"name": "Matrice", "customer_id": ids["__CUST__"]})
        assert deal.status_code == 201, deal.text
        ids["__DEAL__"] = deal.json()["id"]
        # An administrator's personal access token, which is a *credential*, not a role:
        # the same person, the same role, carried by `Bearer pgc_...` and no cookie.
        minted = admin.post("/api/tokens", json={"name": "matrice-agente"})
        assert minted.status_code == 201, minted.text
        agent = TestClient(
            app,
            base_url="https://testserver",
            headers={"Authorization": f"Bearer {minted.json()['token']}"},
        )
        yield Matrix(app, {"admin": admin, "agent": agent, **users}, ids)
    finally:
        session.close()
        transaction.rollback()
        connection.close()


def _assert_role_refused(response: Any, *, action_required_roles: list[str], role: str) -> None:
    assert response.status_code == 403, (
        f"{response.request.method} {response.url} -> {response.status_code} {response.text[:200]}"
    )
    problem = response.json()
    assert problem["code"] == "permission_denied", problem
    assert problem["required_roles"] == action_required_roles, problem
    assert problem["actual_role"] == role, problem


@pytest.mark.parametrize("row", ROWS, ids=lambda r: f"{r.method} {r.path}")
def test_readonly_is_refused_on_every_gated_route(row: Row, matrix: Matrix) -> None:
    response = matrix.call("readonly", row)
    if row.expect == "open":
        assert not (
            response.status_code == 403 and response.json().get("code") == "permission_denied"
        ), f"{row.method} {row.path} is open on purpose but role-refused: {response.text[:200]}"
        return
    _assert_role_refused(
        response,
        action_required_roles=["admin"] if row.admin_only else ["admin", "collaborator"],
        role="readonly",
    )


@pytest.mark.parametrize("row", ROWS, ids=lambda r: f"{r.method} {r.path}")
def test_collaborator_holds_writes_and_is_refused_on_admin_routes(row: Row, matrix: Matrix) -> None:
    response = matrix.call("collaborator", row)
    if row.admin_only:
        _assert_role_refused(response, action_required_roles=["admin"], role="collaborator")
    else:
        # The pass-through half of the card: a collaboratore must clear the role gate on
        # every row that is not admin-only, whatever the service then makes of a
        # nonexistent row. A 403 `permission_denied` here means a route gated on admin
        # where it should gate on write (wrong but survivable) or a regression against
        # REB-294's premise; a 5xx means the walk-through crashed. Either way it is a
        # finding, and this test is where it surfaces.
        refused = response.status_code == 403 and response.json().get("code") == "permission_denied"
        assert not refused, (
            f"{row.method} {row.path} role-refused a collaboratore: {response.text[:200]}"
        )
        assert response.status_code < 500, response.text


# The writing routes an administrator's personal access token reaches (PAPI-01). A token
# is a credential, not a role: it inherits its owner's role, so the sweeps above (which
# walk roles) cannot say what a *token* may do, and the review found a PAT could create
# administrators, rewrite the space settings and mint further tokens over REST while no
# MCP tool existed for any of them. Every other row must answer 403 `agent_forbidden`.
# A route joins this list when an MCP tool (or a tool's own sub-step) does the same
# operation; adding one here is the decision to give an agent that operation.
AGENT_REACHABLE: frozenset[tuple[str, str]] = frozenset(
    {
        ("DELETE", "/api/activities/{task_id}"),
        ("DELETE", "/api/purchases/{purchase_id}"),
        ("DELETE", "/api/organizations/{organization_id}"),
        ("DELETE", "/api/deals/{deal_id}"),
        ("DELETE", "/api/documents/{document_id}"),
        ("DELETE", "/api/invoices/{invoice_id}"),
        ("DELETE", "/api/notes/{note_id}"),
        ("DELETE", "/api/people/{person_id}"),
        ("DELETE", "/api/time-entries/{entry_id}"),
        ("DELETE", "/api/time-entries/timer"),
        ("GET", "/api/users/directory"),
        ("PATCH", "/api/activities/{task_id}"),
        ("PATCH", "/api/auth/me"),
        ("PATCH", "/api/contracts/{contract_id}"),
        ("PATCH", "/api/contracts/{contract_id}/clause-notes/{note_id}"),
        ("PATCH", "/api/contracts/{contract_id}/expenses/{expense_id}"),
        ("PATCH", "/api/contracts/{contract_id}/rate-cards/{rate_card_id}"),
        ("PATCH", "/api/purchases/{purchase_id}"),
        ("PATCH", "/api/organizations/{organization_id}"),
        ("PATCH", "/api/deals/{deal_id}"),
        ("PATCH", "/api/deals/{deal_id}/stage"),
        ("PATCH", "/api/invoices/{invoice_id}"),
        ("PATCH", "/api/invoices/{invoice_id}/payment"),
        ("PATCH", "/api/notes/{note_id}"),
        ("PATCH", "/api/people/{person_id}"),
        ("PATCH", "/api/time-entries/{entry_id}"),
        ("PATCH", "/api/time-entries/timer"),
        ("POST", "/api/activities"),
        ("POST", "/api/activities/{task_id}/cancel"),
        ("POST", "/api/activities/{task_id}/complete"),
        ("POST", "/api/activities/{task_id}/reopen"),
        ("POST", "/api/activities/{task_id}/restore"),
        ("POST", "/api/legal-entities"),
        ("POST", "/api/{collection}/{entity_id}/notes"),
        ("POST", "/api/contracts"),
        ("POST", "/api/contracts/{contract_id}/approval-request/preview"),
        ("POST", "/api/contracts/{contract_id}/clause-notes"),
        ("POST", "/api/contracts/{contract_id}/email/preview"),
        ("POST", "/api/contracts/{contract_id}/expenses"),
        ("POST", "/api/contracts/{contract_id}/rate-cards"),
        ("POST", "/api/contracts/{contract_id}/renew"),
        ("POST", "/api/contracts/{contract_id}/state"),
        ("POST", "/api/expense-notes"),
        ("POST", "/api/purchases"),
        ("POST", "/api/purchases/{purchase_id}/cancel"),
        ("POST", "/api/purchases/{purchase_id}/restore"),
        ("POST", "/api/recurring-expenses"),
        ("POST", "/api/recurring-expenses/{rule_id}/stop"),
        ("POST", "/api/organizations"),
        ("POST", "/api/organizations/{organization_id}/people-from-mail"),
        ("POST", "/api/organizations/{organization_id}/restore"),
        ("POST", "/api/organizations/from-suggestions"),
        ("POST", "/api/deals"),
        ("POST", "/api/deals/{deal_id}/contract"),
        ("POST", "/api/deals/{deal_id}/restore"),
        ("POST", "/api/deals/value-preview"),
        ("POST", "/api/documents"),
        ("POST", "/api/documents/{document_id}/restore"),
        ("POST", "/api/documents/{document_id}/status"),
        ("POST", "/api/documents/{document_id}/versions"),
        ("POST", "/api/documents/{document_id}/versions/{number}/regenerate"),
        ("POST", "/api/documents/from-template"),
        ("POST", "/api/due-items/{item_id}/settlements"),
        ("POST", "/api/due-items/settlements/{settlement_id}/reverse"),
        ("POST", "/api/deals/{deal_id}/time-report/pdf"),
        ("POST", "/api/email-drafts"),
        ("POST", "/api/invoices"),
        ("POST", "/api/invoices/{invoice_id}/artifacts"),
        ("POST", "/api/invoices/{invoice_id}/confirm"),
        ("POST", "/api/invoices/{invoice_id}/preview"),
        ("POST", "/api/inbox/items/{item_id}/discard"),
        ("POST", "/api/inbox/items/{item_id}/duplicate"),
        ("POST", "/api/inbox/items/{item_id}/kind"),
        ("POST", "/api/people"),
        ("POST", "/api/people/{person_id}/restore"),
        ("POST", "/api/proposals"),
        ("POST", "/api/templates/{template_id}/preview"),
        ("POST", "/api/time-entries"),
        ("POST", "/api/time-entries/{entry_id}/restore"),
        ("POST", "/api/time-entries/timer/start"),
        ("POST", "/api/time-entries/timer/stop"),
        ("PUT", "/api/legal-entities/{legal_entity_id}"),
        ("PUT", "/api/legal-entities/{legal_entity_id}/fiscal-profile"),
        ("PUT", "/api/contracts/{contract_id}/renewal-assumption"),
        ("PUT", "/api/invoices/{invoice_id}/lines"),
        # REB-976: updating a draft engagement is the administrator's token's; the other three
        # engagement writes need `full_access`.
        ("PATCH", "/api/engagements/{engagement_id}"),
        ("POST", "/api/engagements/{engagement_id}/letter/preview"),
        ("POST", "/api/engagements/{engagement_id}/letter/preview/pdf"),
        ("POST", "/api/freelancers/{freelancer_id}/framework-agreement/preview"),
        # REB-1019: asking Documenso where a document stands only reads its state, as the webhook
        # does; sending, mailing again, cancelling and a notice need `full_access`, and the hand
        # signed upload is a person's alone.
        ("POST", "/api/documents/{document_id}/signature/refresh"),
    }
)


@pytest.mark.parametrize("row", ROWS, ids=lambda r: f"{r.method} {r.path}")
def test_an_admin_agent_token_reaches_only_the_listed_routes(row: Row, matrix: Matrix) -> None:
    response = matrix.call("agent", row)
    assert response.status_code != 401, response.text
    refused = response.status_code == 403 and response.json().get("code") == "agent_forbidden"
    listed = (row.method, row.path) in AGENT_REACHABLE
    assert refused != listed, (
        f"{row.method} {row.path}: the admin agent got {response.status_code} "
        f"{response.text[:160]}; it is {'listed as reachable' if listed else 'not listed'}"
    )


def test_the_matrix_classifies_every_route_in_the_schema(matrix: Matrix) -> None:
    """The guard that makes the file a tripwire: every non-GET route the schema declares
    must be in exactly one of the two lists. A new writing route cannot be *forgotten*
    by this suite -- it fails collection of this test with its method and path named in
    the assertion message, and the fix is to add the service's `require_write` and the
    row, not to edit this list to make the test pass."""
    schema = matrix.app.openapi()
    declared = {
        (method.upper(), path)
        for path, ops in schema["paths"].items()
        for method in ops
        if method not in _SAFE_METHODS
    }
    rows = {(row.method, row.path) for row in ROWS}
    # `declared` holds only the unsafe methods; the sweep also walks GETs that are
    # gates in HTTP shape (the two oauth/start pairs connect an account), so the
    # stale check compares just the walked write methods against the schema.
    walked_writes = {(m, p) for (m, p) in rows if m.lower() not in _SAFE_METHODS}
    unclassified = declared - walked_writes - set(PUBLIC_ROUTES)
    stale = walked_writes - declared
    ghost_public = set(PUBLIC_ROUTES) - declared
    assert not unclassified, f"routes the matrix does not classify: {sorted(unclassified)}"
    assert not stale, f"rows no longer in the schema (remove them): {sorted(stale)}"
    assert not ghost_public, f"allowlisted routes no longer in the schema: {sorted(ghost_public)}"
    # And the two lists are disjoint: a route cannot be both walked and exempt.
    assert not rows & set(PUBLIC_ROUTES)


def test_the_digest_switch_is_the_readonly_users_own_profile_write(matrix: Matrix) -> None:
    """The narrowest reading of the card's one named exception, kept apart from the
    sweep because it is the only row that *succeeds* as readonly and therefore must not
    leave the flag flipped for whoever reads this module next: PATCH, flip back."""
    client = matrix.clients["readonly"]
    before = client.get("/api/auth/me").json()["weekly_digest"]
    flipped = client.patch("/api/auth/me", json={"weekly_digest": not before})
    assert flipped.status_code == 200
    assert flipped.json()["weekly_digest"] is (not before)
    restored = client.patch("/api/auth/me", json={"weekly_digest": before})
    assert restored.status_code == 200
