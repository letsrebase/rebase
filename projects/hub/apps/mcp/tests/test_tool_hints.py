"""Which tools say they only read: a client may run these without asking, so both lists are
written out here and a new tool is put in one of them on purpose."""

from mcp.client import Client
from mcp_tool_support import IVAN
from sqlalchemy.orm import Session, sessionmaker

from rebase_mcp.server import build_server

READS = frozenset(
    {
        "get_campaign",
        "get_company",
        "get_company_audit",
        "get_freelancer",
        "get_freelancer_audit",
        "get_freelancer_card",
        "get_talent",
        "get_team_request",
        "get_work_profile",
        "guide_stats",
        "list_ai_config",
        "list_campaigns",
        "list_companies",
        "list_duplicates",
        "list_pigro_spaces",
        "list_talent_cloud_grants",
        "list_talents",
        "list_team_proposals",
        "list_team_requests",
        "login_stats",
        "read_freelancer_cv",
    }
)
WRITES = frozenset(
    {
        "add_company_note",
        "add_freelancer_note",
        "clear_freelancer_cv",
        "contact_team_talents",
        "create_company",
        "create_freelancer_from_signup",
        "delete_company",
        "delete_freelancer",
        "delete_note",
        "grant_talent_cloud",
        "link_company_to_pigro",
        "merge_freelancers",
        "override_company",
        "override_freelancer",
        "regenerate_freelancer_card",
        "restore_company",
        "restore_freelancer",
        "revert_company_action",
        "revert_freelancer_action",
        "revoke_talent_cloud",
        "set_company_status",
        "set_freelancer_status",
        "set_freelancer_vetted",
        "set_team_request_status",
        "set_team_request_summary",
        "update_note",
    }
)


async def test_only_the_reads_say_they_read_only(factory: sessionmaker[Session]) -> None:
    async with Client(build_server(factory, lambda: IVAN)) as client:
        tools = (await client.list_tools()).tools
    hinted = {tool.name for tool in tools if tool.annotations and tool.annotations.read_only_hint}
    assert {tool.name for tool in tools} == READS | WRITES
    assert hinted == READS
