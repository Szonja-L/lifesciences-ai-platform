"""Add Anthropic's error type and message to llm_calls (task 2.4, ADR 0014 update).

Before this, a failed call kept only the exception class and HTTP status, so a billing
refusal ("credit balance too low", HTTP 400) looked like a malformed request.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-16 10:05:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("llm_calls", sa.Column("api_error_type", sa.String(length=64), nullable=True))
    op.add_column("llm_calls", sa.Column("api_error_message", sa.String(length=300), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("llm_calls", "api_error_message")
    op.drop_column("llm_calls", "api_error_type")
