"""Create documents and document_pages (task 2.2, ADR 0015).

Generated with `alembic revision --autogenerate`, then reviewed by hand.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-15 19:23:41.427323

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "documents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("pmcid", sa.String(length=16), nullable=True),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("sha256", sa.CHAR(length=64), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("page_count", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("ingestion_error", sa.Text(), nullable=True),
        sa.Column("extractor", sa.String(length=64), nullable=False),
        sa.CheckConstraint(
            "(status = 'ingested') = (ingestion_error IS NULL)",
            name=op.f("ck_documents_error_matches_status"),
        ),
        sa.CheckConstraint(
            "source IN ('corpus', 'upload')", name=op.f("ck_documents_source_allowed")
        ),
        sa.CheckConstraint(
            "status IN ('ingested', 'unsupported', 'failed')",
            name=op.f("ck_documents_status_allowed"),
        ),
        sa.CheckConstraint(
            "page_count IS NULL OR page_count >= 0",
            name=op.f("ck_documents_page_count_non_negative"),
        ),
        sa.CheckConstraint("size_bytes >= 0", name=op.f("ck_documents_size_bytes_non_negative")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_documents")),
        sa.UniqueConstraint("sha256", name=op.f("uq_documents_sha256")),
    )
    op.create_index(op.f("ix_documents_pmcid"), "documents", ["pmcid"], unique=False)
    op.create_table(
        "document_pages",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("char_count", sa.Integer(), nullable=False),
        sa.Column("needs_ocr", sa.Boolean(), server_default="false", nullable=False),
        sa.CheckConstraint(
            "char_count = char_length(text)", name=op.f("ck_document_pages_char_count_matches_text")
        ),
        sa.CheckConstraint(
            "page_number >= 1", name=op.f("ck_document_pages_page_number_one_indexed")
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name=op.f("fk_document_pages_document_id_documents"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_document_pages")),
        sa.UniqueConstraint(
            "document_id",
            "page_number",
            name=op.f("uq_document_pages_document_id_page_number"),
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("document_pages")
    op.drop_index(op.f("ix_documents_pmcid"), table_name="documents")
    op.drop_table("documents")
