"""Letter drafts and retainer terms over the MCP client: a default admin token writes an unsigned
draft of a retainer contract with `create_document_from_template` and its `contract_terms`, and
previews one with `preview_framework_agreement`; the listing shows the terms' fields, and a term
the text cannot print comes back as guidance, not as a contract that says something else.
"""

import json
from pathlib import Path
from typing import Any
from uuid import UUID

from fakes.letter_world import World, needs_binaries
from mcp import Client
from sqlalchemy import select
from sqlalchemy.orm import Session

from pigrocrm.core.actor import Actor
from pigrocrm.core.collaborators import terms as T
from pigrocrm.core.config import Settings
from pigrocrm.core.documents.models import Document, DocumentVersion
from pigrocrm.core.storage import LocalFileStorage
from pigrocrm_mcp.server import build_server

TERMS = {
    "monthly_fee": "7080.00",
    "months": 12,
    "starts_on": "2027-01-01",
    "ends_on": "2027-12-31",
    "auto_renewal": False,
    "notice_months": 1,
    "payment_days": 60,
    "payment_end_of_month": True,
    "scope": "attività per Acme e altri clienti di rebase",
}


def _server(session: Session, tmp_path: Path) -> Any:
    return build_server(
        lambda: session,
        lambda: Actor(id=None, type="mcp", role="admin"),
        LocalFileStorage(tmp_path),
        Settings(_env_file=None, module_collaborators=True),  # type: ignore[call-arg]
    )


def _payload(result: Any) -> dict[str, Any]:
    assert not result.is_error, result.content[0].text
    return result.structured_content or json.loads(result.content[0].text)


async def test_the_listing_shows_the_terms_on_both_tools(
    mcp_session: Session, tmp_path: Path
) -> None:
    tools = {tool.name: tool for tool in await _server(mcp_session, tmp_path).list_tools()}
    for name in ("create_document_from_template", "preview_framework_agreement"):
        properties = tools[name].input_schema["properties"]
        listed = json.dumps(properties["contract_terms"])
        for field in TERMS:
            assert f'"{field}"' in listed, (name, field)
    assert "engagement_id" in tools["create_document_from_template"].input_schema["properties"]


@needs_binaries
async def test_a_default_token_writes_an_unsigned_retainer_draft(
    mcp_session: Session, tmp_path: Path
) -> None:
    world = World(mcp_session, tmp_path)
    who = world.freelancer(supplier_kind="flat_rate")
    template = world.final_template("framework_agreement", "ordinary")
    async with Client(_server(mcp_session, tmp_path)) as client:
        preview = _payload(
            await client.call_tool(
                "preview_framework_agreement",
                {"freelancer_id": str(who.id), "contract_terms": TERMS},
            )
        )
        made = _payload(
            await client.call_tool(
                "create_document_from_template",
                {
                    "template_id": str(template.id),
                    "title": "Contratto di collaborazione 2027 (bozza)",
                    "customer_id": str(who.id),
                    "contract_terms": TERMS,
                },
            )
        )
    assert "7\\.080\\,00 €" in preview["markdown"]
    assert "firmato elettronicamente" not in preview["markdown"]
    document = mcp_session.get(Document, UUID(made["id"]))
    assert document is not None
    assert (document.type, document.signature_state, document.engagement_id) == (
        "framework_agreement",
        "draft",
        None,
    )
    version = mcp_session.scalars(
        select(DocumentVersion).where(DocumentVersion.document_id == document.id)
    ).one()
    assert T.stored_terms(version.variables) == T.ContractTerms.model_validate(TERMS)


async def test_a_term_the_text_cannot_print_comes_back_as_guidance(
    mcp_session: Session, tmp_path: Path
) -> None:
    world = World(mcp_session, tmp_path)
    who = world.freelancer(supplier_kind="occasional", vat_number=None)
    template = world.final_template("framework_agreement", "occasional")
    # Committed, so the first refusal's rollback keeps the freelancer for the second call.
    mcp_session.commit()
    async with Client(_server(mcp_session, tmp_path)) as client:
        refused = await client.call_tool(
            "create_document_from_template",
            {
                "template_id": str(template.id),
                "title": "Bozza",
                "customer_id": str(who.id),
                "contract_terms": TERMS,
            },
        )
        malformed = await client.call_tool(
            "preview_framework_agreement",
            {"freelancer_id": str(who.id), "contract_terms": {"monthly_fee": "100"}},
        )
    assert refused.is_error and "aggiorna il template" in refused.content[0].text
    assert malformed.is_error and "mesi" in malformed.content[0].text
    assert mcp_session.scalars(select(Document).where(Document.customer_id == who.id)).all() == []
