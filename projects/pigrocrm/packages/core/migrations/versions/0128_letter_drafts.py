"""documents.signature_state: `draft`, a letter written to be read and never sent

Revision ID: 0128
Revises: 0127

A framework agreement, a retainer contract or an engagement letter can now be written as an
unsigned draft (`create_document_from_template` on a letter template): it prints no signature, it
is never sent for signature, and it stands in nobody's way. So `ck_documents_signature_state`
admits `draft`, and `uq_documents_framework_agreement` (one live framework agreement per freelancer
and regime) leaves drafts out, as it already leaves out one that was cancelled or ended by a
notice. A draft never carries an engagement, so `uq_documents_engagement_letter` is unchanged.

`downgrade` puts every draft aside with a soft delete and clears its state, since the constraint
as it was does not know the name, then restores the constraint and the index as they were.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0128"
down_revision: str | Sequence[str] | None = "0127"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STATE_CHECK = "ck_documents_signature_state"
FRAMEWORK_INDEX = "uq_documents_framework_agreement"
STATES = ("generated", "pending", "sent", "signed", "cancelled", "notice_served")
LIVE_FRAMEWORK = (
    "type = 'framework_agreement' AND deleted_at IS NULL "
    "AND signature_state IS DISTINCT FROM 'cancelled' "
    "AND signature_state IS DISTINCT FROM 'notice_served'"
)


def _in(column: str, values: Sequence[str]) -> str:
    return f"{column} IN ({', '.join(repr(value) for value in values)})"


def _framework_index(where: str) -> None:
    op.create_index(
        FRAMEWORK_INDEX,
        "documents",
        ["customer_id", "letter_type"],
        unique=True,
        postgresql_where=sa.text(where),
    )


def upgrade() -> None:
    op.drop_constraint(STATE_CHECK, "documents", type_="check")
    op.create_check_constraint(
        STATE_CHECK,
        "documents",
        f"signature_state IS NULL OR {_in('signature_state', (*STATES, 'draft'))}",
    )
    op.drop_index(FRAMEWORK_INDEX, table_name="documents")
    _framework_index(f"{LIVE_FRAMEWORK} AND signature_state IS DISTINCT FROM 'draft'")


def downgrade() -> None:
    op.execute(
        "UPDATE documents SET deleted_at = COALESCE(deleted_at, now()), signature_state = NULL "
        "WHERE signature_state = 'draft'"
    )
    op.drop_index(FRAMEWORK_INDEX, table_name="documents")
    _framework_index(LIVE_FRAMEWORK)
    op.drop_constraint(STATE_CHECK, "documents", type_="check")
    op.create_check_constraint(
        STATE_CHECK, "documents", f"signature_state IS NULL OR {_in('signature_state', STATES)}"
    )
