"""Create llm_batches and link llm_calls to a batch (task 2.6, ADR 0014 amendment).

A session that ends between submitting a Message Batch and collecting it must still be able
to collect it, so the batch id lives in the database. `llm_calls` gets a `batch_id` and two
statuses that only a batch can produce (`expired`, `canceled`).

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-17 12:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0006"
down_revision: str | Sequence[str] | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MONEY = sa.Numeric(14, 6)

OLD_STATUSES = (
    "reserved",
    "succeeded",
    "cache_hit",
    "refused",
    "truncated",
    "context_exceeded",
    "invalid_output",
    "unexpected_stop",
    "failed",
)
NEW_STATUSES = (*OLD_STATUSES, "expired", "canceled")


def _in_list(values: Sequence[str]) -> str:
    return "status IN ({})".format(", ".join(f"'{v}'" for v in values))


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "llm_batches",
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
        sa.Column("anthropic_batch_id", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("model", sa.String(length=64), nullable=False),
        sa.Column("prompt_name", sa.String(length=64), nullable=False),
        sa.Column("prompt_version", sa.String(length=16), nullable=False),
        sa.Column("request_count", sa.Integer(), nullable=False),
        sa.Column("reserved_eur", MONEY, nullable=False),
        sa.Column("api_created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("api_ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("request_counts", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            _in_list(("submitting", "in_progress", "canceling", "ended", "failed")),
            name=op.f("ck_llm_batches_status_allowed"),
        ),
        sa.CheckConstraint("request_count > 0", name=op.f("ck_llm_batches_request_count_positive")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_llm_batches")),
        sa.UniqueConstraint("anthropic_batch_id", name=op.f("uq_llm_batches_anthropic_batch_id")),
    )
    op.add_column("llm_calls", sa.Column("batch_id", sa.BigInteger(), nullable=True))
    op.create_index(op.f("ix_llm_calls_batch_id"), "llm_calls", ["batch_id"], unique=False)
    op.create_foreign_key(
        op.f("fk_llm_calls_batch_id_llm_batches"),
        "llm_calls",
        "llm_batches",
        ["batch_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(op.f("ck_llm_calls_status_allowed"), "llm_calls", type_="check")
    op.create_check_constraint(
        op.f("ck_llm_calls_status_allowed"), "llm_calls", _in_list(NEW_STATUSES)
    )


def downgrade() -> None:
    """Downgrade schema. Fails if a row already has a batch-only status (never rewritten)."""
    op.drop_constraint(op.f("ck_llm_calls_status_allowed"), "llm_calls", type_="check")
    op.create_check_constraint(
        op.f("ck_llm_calls_status_allowed"), "llm_calls", _in_list(OLD_STATUSES)
    )
    op.drop_constraint(op.f("fk_llm_calls_batch_id_llm_batches"), "llm_calls", type_="foreignkey")
    op.drop_index(op.f("ix_llm_calls_batch_id"), table_name="llm_calls")
    op.drop_column("llm_calls", "batch_id")
    op.drop_table("llm_batches")
