"""Engagements with freelancers: update a draft, read, ask when a freelancer is free, and refresh
where a document stands on the signing site.

Creating, cancelling and closing an engagement, the tax data and sending a document for signature
are in `privileged.py`: each draws a letter number, sends or ends a legal document, so they exist
only where `mcp_full_access` is on.
"""

from collections.abc import Callable
from typing import Any, cast

from mcp.server import MCPServer

from pigrocrm_mcp.annotations import ADDITIVE, DESTRUCTIVE, READ_ONLY
from pigrocrm_mcp.context import McpContext
from pigrocrm_mcp.tools import collaborators
from pigrocrm_mcp.tools.params import (
    BoundedLimit,
    EngagementChanges,
    IsoDateStr,
    OptionalContractTerms,
)


def register(mcp: MCPServer, context: McpContext, guard: Callable[..., Any]) -> None:

    @mcp.tool(annotations=DESTRUCTIVE)
    @guard
    def update_engagement(engagement_id: str, changes: EngagementChanges) -> dict[str, Any]:
        """Update an engagement. A draft changes freely; once sent only `days_per_week` and the
        client, deal and contract. Naming `payment_rule` restates the whole rule.
        """
        return collaborators.update(context, engagement_id, changes)

    @mcp.tool(annotations=READ_ONLY)
    @guard
    def get_engagement(engagement_id: str) -> dict[str, Any]:
        """One engagement: `missing` lists what is still to fill in, `warnings` the overlaps."""
        return collaborators.get(context, engagement_id)

    @mcp.tool(annotations=READ_ONLY)
    @guard
    def get_engagement_report(
        engagement_id: str, date_from: IsoDateStr = None, date_to: IsoDateStr = None
    ) -> dict[str, Any]:
        """An engagement's days, read live from the freelancer's space, by month. A day is
        `payable` only in a month whose «Rendiconto» a person approved or whose tacit date
        passed, and not `held`. Approving is a person's act: there is no tool for it.
        """
        return collaborators.engagement_report(context, engagement_id, date_from, date_to)

    @mcp.tool(annotations=READ_ONLY)
    @guard
    def list_engagements(
        freelancer_id: str | None = None,
        state: str | None = None,
        client_organization_id: str | None = None,
        deal_id: str | None = None,
        contract_id: str | None = None,
        bucket: str | None = None,
        limit: BoundedLimit = 50,
        cursor: str | None = None,
    ) -> dict[str, Any]:
        """List engagements, newest first. `state`: draft, awaiting_signature, active, concluded
        or cancelled. `bucket`: `todo` (waits for a person), `ongoing` or `closed`; each
        engagement answers what it waits for in `waiting`.
        """
        return collaborators.search(
            context,
            freelancer_id=freelancer_id,
            state=state,
            client_organization_id=client_organization_id,
            deal_id=deal_id,
            contract_id=contract_id,
            bucket=bucket,
            limit=cast(int, limit),
            cursor=cursor,
        )

    @mcp.tool(annotations=READ_ONLY)
    @guard
    def preview_engagement(
        engagement_id: str,
        variables: dict[str, str | None] | None = None,
        contract_terms: OptionalContractTerms = None,
    ) -> dict[str, Any]:
        """Render an engagement's letter as it would be written now, from its regime's template.
        Nothing is stored. Answers the text `version`, whether it is still a `draft` (a draft is
        never sent), the letter `number`, the `markdown` and `blank`: the fields left blank.
        `variables` are the template's free-text fields by name (`attivita`, `luogo`, ...); the
        engagement, the parties and the issuer cannot be set. The letter never carries the
        client's price. `contract_terms`: a monthly retainer only.
        """
        return collaborators.preview_letter(context, engagement_id, variables, contract_terms)

    @mcp.tool(annotations=READ_ONLY)
    @guard
    def preview_framework_agreement(
        freelancer_id: str,
        letter_type: str | None = None,
        contract_terms: OptionalContractTerms = None,
    ) -> dict[str, Any]:
        """Render a freelancer's framework agreement as it would be written now. Nothing is
        stored. `letter_type`: ordinary or occasional, omitted following the freelancer's fiscal
        kind. `contract_terms` as `create_document_from_template` takes them. Same answer as
        `preview_engagement`.
        """
        return collaborators.preview_framework_agreement(
            context, freelancer_id, letter_type, contract_terms
        )

    @mcp.tool(annotations=ADDITIVE)
    @guard
    def refresh_document_signature(document_id: str) -> dict[str, Any]:
        """Ask the signing site where a document stands and apply its answer, the way its webhook
        does: the signature, a refusal or a cancellation, then what a signature still leaves to
        do (the signed copy, the letter waiting for a framework agreement). Answers the document's
        signature `state`. A document that never left is refused.
        """
        return collaborators.refresh_signature(context, document_id)

    @mcp.tool(annotations=READ_ONLY)
    @guard
    def get_freelancer_availability(
        freelancer_id: str | None = None,
        hub_freelancer_id: str | None = None,
        date_from: IsoDateStr = None,
        date_to: IsoDateStr = None,
    ) -> dict[str, Any]:
        """Days a week a freelancer is committed to, by ISO week, from their live engagements
        (draft, out for signature and active, the ones the overlap warning counts). Name the
        freelancer by organization id or hub id. `status` `unknown` (sconosciuta) where an
        engagement has no `days_per_week`, never `free`.
        Default: twelve weeks from this one.
        """
        return collaborators.availability(
            context,
            freelancer_id=freelancer_id,
            hub_freelancer_id=hub_freelancer_id,
            date_from=date_from,
            date_to=date_to,
        )
