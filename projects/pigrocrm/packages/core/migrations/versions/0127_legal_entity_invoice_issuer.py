"""legal_entities.invoice_issuer: which system issues a legal entity's invoices

Revision ID: 0127
Revises: 0126

REB-1195. `crm` (every existing row) keeps today's behaviour: the CRM numbers and issues the
entity's invoices. `external` says another system does (an accountant's software, later an
invoicing platform), so the CRM never consumes a number of that register and a proforma becomes
an invoice only through «Segna come emessa». `downgrade` drops the column.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0127"
down_revision: str | Sequence[str] | None = "0126"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "legal_entities",
        sa.Column("invoice_issuer", sa.String(length=10), server_default="crm", nullable=False),
    )
    op.create_check_constraint(
        "ck_legal_entities_invoice_issuer",
        "legal_entities",
        "invoice_issuer IN ('crm', 'external')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_legal_entities_invoice_issuer", "legal_entities", type_="check")
    op.drop_column("legal_entities", "invoice_issuer")
