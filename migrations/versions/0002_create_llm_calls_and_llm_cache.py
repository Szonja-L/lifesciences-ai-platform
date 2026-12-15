"""Create llm_calls (cost log) and llm_cache (response cache) (task 2.3, ADR 0014).

Written by hand to match `lifesciences_platform.common.llm.models`; `alembic check`
confirms they agree.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-03

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MONEY = sa.Numeric(14, 6)


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "llm_calls",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("model", sa.String(length=64), nullable=False),
        sa.Column("prompt_name", sa.String(length=64), nullable=False),
        sa.Column("prompt_version", sa.String(length=16), nullable=False),
        sa.Column("prompt_sha256", sa.CHAR(length=64), nullable=False),
        sa.Column("output_schema_name", sa.String(length=128), nullable=False),
        sa.Column("input_sha256", sa.CHAR(length=64), nullable=False),
        sa.Column("cache_key", sa.CHAR(length=64), nullable=False),
        sa.Column("max_tokens", sa.Integer(), nullable=False),
        sa.Column("effort", sa.String(length=16), nullable=False),
        sa.Column("request_id", sa.String(length=128), nullable=True),
        sa.Column("stop_reason", sa.String(length=64), nullable=True),
        sa.Column("refusal_category", sa.String(length=64), nullable=True),
        sa.Column("error_type", sa.String(length=64), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("thinking_tokens", sa.Integer(), nullable=True),
        sa.Column("cache_read_input_tokens", sa.Integer(), nullable=True),
        sa.Column("cache_write_input_tokens", sa.Integer(), nullable=True),
        sa.Column("reserved_eur", MONEY, nullable=False),
        sa.Column("cost_usd", MONEY, nullable=True),
        sa.Column("eur_per_usd", MONEY, nullable=True),
        sa.Column("cost_eur", MONEY, nullable=False),
        sa.CheckConstraint(
            "status IN ('reserved', 'succeeded', 'cache_hit', 'refused', 'truncated', "
            "'context_exceeded', 'invalid_output', 'unexpected_stop', 'failed')",
            name=op.f("ck_llm_calls_status_allowed"),
        ),
        sa.CheckConstraint("cost_eur >= 0", name=op.f("ck_llm_calls_cost_eur_non_negative")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_llm_calls")),
    )
    op.create_index(op.f("ix_llm_calls_created_at"), "llm_calls", ["created_at"], unique=False)
    op.create_index(op.f("ix_llm_calls_cache_key"), "llm_calls", ["cache_key"], unique=False)
    op.create_table(
        "llm_cache",
        sa.Column("cache_key", sa.CHAR(length=64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("llm_call_id", sa.BigInteger(), nullable=False),
        sa.Column("output", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.ForeignKeyConstraint(
            ["llm_call_id"],
            ["llm_calls.id"],
            name=op.f("fk_llm_cache_llm_call_id_llm_calls"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("cache_key", name=op.f("pk_llm_cache")),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("llm_cache")
    op.drop_index(op.f("ix_llm_calls_cache_key"), table_name="llm_calls")
    op.drop_index(op.f("ix_llm_calls_created_at"), table_name="llm_calls")
    op.drop_table("llm_calls")
