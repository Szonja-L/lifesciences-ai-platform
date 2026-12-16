"""Create paper_records (task 2.4, ADR 0016).

Written by hand; `alembic check` confirms it matches the models.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-16 10:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "paper_records",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("model", sa.String(length=64), nullable=False),
        sa.Column("prompt_name", sa.String(length=64), nullable=False),
        sa.Column("prompt_version", sa.String(length=16), nullable=False),
        sa.Column("prompt_sha256", sa.CHAR(length=64), nullable=False),
        sa.Column("schema_name", sa.String(length=128), nullable=False),
        sa.Column("evidence_check_version", sa.String(length=32), nullable=False),
        sa.Column("llm_call_id", sa.BigInteger(), nullable=False),
        sa.Column("source_llm_call_id", sa.BigInteger(), nullable=False),
        sa.Column("record", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("verification", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("verified_items", sa.Integer(), nullable=False),
        sa.Column("unverified_items", sa.Integer(), nullable=False),
        sa.Column("unknown_fields", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "verified_items >= 0", name=op.f("ck_paper_records_verified_items_non_negative")
        ),
        sa.CheckConstraint(
            "unverified_items >= 0", name=op.f("ck_paper_records_unverified_items_non_negative")
        ),
        sa.CheckConstraint(
            "unknown_fields >= 0", name=op.f("ck_paper_records_unknown_fields_non_negative")
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name=op.f("fk_paper_records_document_id_documents"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["llm_call_id"],
            ["llm_calls.id"],
            name=op.f("fk_paper_records_llm_call_id_llm_calls"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["source_llm_call_id"],
            ["llm_calls.id"],
            name=op.f("fk_paper_records_source_llm_call_id_llm_calls"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_paper_records")),
        sa.UniqueConstraint(
            "document_id",
            "source_llm_call_id",
            "evidence_check_version",
            name="uq_paper_records_document_source_call_check",
        ),
    )
    op.create_index(
        op.f("ix_paper_records_document_id"), "paper_records", ["document_id"], unique=False
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f("ix_paper_records_document_id"), table_name="paper_records")
    op.drop_table("paper_records")
