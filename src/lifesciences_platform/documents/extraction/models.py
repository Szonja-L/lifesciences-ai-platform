"""ORM model for stored paper records (migration 0004, ADR 0016).

One row per validated, evidence-checked record. Failed calls (refusal, max_tokens, invalid
output, ...) get no row here: `llm_calls` already records them with their cost.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import CHAR, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from lifesciences_platform.common.db import Base


class PaperRecordRow(Base):
    __tablename__ = "paper_records"
    __table_args__ = (
        # A re-run that is answered from the LLM cache returns this row, not a duplicate.
        UniqueConstraint(
            "document_id",
            "source_llm_call_id",
            "evidence_check_version",
            name="uq_paper_records_document_source_call_check",
        ),
        CheckConstraint("verified_items >= 0", name="verified_items_non_negative"),
        CheckConstraint("unverified_items >= 0", name="unverified_items_non_negative"),
        CheckConstraint("unknown_fields >= 0", name="unknown_fields_non_negative"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # RESTRICT: records are evaluation evidence; deleting a document must not drop them.
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="RESTRICT"), index=True
    )

    # Provenance.
    model: Mapped[str] = mapped_column(String(64))
    prompt_name: Mapped[str] = mapped_column(String(64))
    prompt_version: Mapped[str] = mapped_column(String(16))
    prompt_sha256: Mapped[str] = mapped_column(CHAR(64))
    schema_name: Mapped[str] = mapped_column(String(128))
    evidence_check_version: Mapped[str] = mapped_column(String(32))
    # This request's cost-log row (a cache_hit row when answered from the cache) and the
    # row of the call that actually produced the output.
    llm_call_id: Mapped[int] = mapped_column(ForeignKey("llm_calls.id", ondelete="RESTRICT"))
    source_llm_call_id: Mapped[int] = mapped_column(ForeignKey("llm_calls.id", ondelete="RESTRICT"))

    # The VerifiedPaperRecord, and the counts from documents/extraction/evidence.py.
    record: Mapped[dict[str, Any]] = mapped_column(JSONB)
    verification: Mapped[dict[str, Any]] = mapped_column(JSONB)
    verified_items: Mapped[int] = mapped_column(Integer)
    unverified_items: Mapped[int] = mapped_column(Integer)
    unknown_fields: Mapped[int] = mapped_column(Integer)
