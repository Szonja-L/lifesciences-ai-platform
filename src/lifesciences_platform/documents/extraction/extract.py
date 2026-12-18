"""Single-paper extraction: stored pages in, evidence-checked PaperRecord out (ADR 0016).

1. Load an `ingested` document's pages and build page-tagged text.
2. One LLMClient call (cache, budget cap and cost log come with it, ADR 0014).
3. Check every quote against its stated page in code.
4. Store the record with its verdicts in `paper_records`.

Every outcome other than a valid answer is an LLMError from the client (refusal, max_tokens,
context exceeded, invalid output, service failure, budget). It propagates unchanged, with
its `llm_calls` id, and nothing is written to `paper_records`. Nothing is retried here.
"""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from lifesciences_platform.common.llm import LLMClient, LLMResult, load_prompt
from lifesciences_platform.common.llm.prompts import Prompt
from lifesciences_platform.documents.extraction.evidence import (
    EVIDENCE_CHECK_VERSION,
    VerificationSummary,
    summarise,
    verify_record,
)
from lifesciences_platform.documents.extraction.models import PaperRecordRow
from lifesciences_platform.documents.extraction.page_text import build_page_tagged_text
from lifesciences_platform.documents.models import (
    Document,
    DocumentPage,
    DocumentSource,
    DocumentStatus,
)
from lifesciences_platform.documents.schema import PaperRecord, VerifiedPaperRecord

PROMPT_NAME = "paper_record"
PROMPT_VERSION = "v1"


class DocumentNotExtractableError(Exception):
    """The document does not exist, or was not fully ingested. Never quotes the document."""


@dataclass(frozen=True)
class ExtractionOutcome:
    record_id: int
    document_id: uuid.UUID
    record: VerifiedPaperRecord
    summary: VerificationSummary
    created: bool  # False: this exact output was already stored (a cache-hit re-run)
    cache_hit: bool
    llm_call_id: int
    source_llm_call_id: int
    cost_eur: Decimal


def find_corpus_document(session: Session, pmcid: str) -> Document | None:
    return session.scalars(
        select(Document).where(
            Document.pmcid == pmcid, Document.source == DocumentSource.CORPUS.value
        )
    ).one_or_none()


def load_pages(session: Session, document_id: uuid.UUID) -> list[tuple[int, str]]:
    """The pages of an ingested document, in order. Raises DocumentNotExtractableError."""
    document = session.get(Document, document_id)
    if document is None:
        raise DocumentNotExtractableError(f"no document with id {document_id}")
    if document.status != DocumentStatus.INGESTED.value:
        raise DocumentNotExtractableError(
            f"document {document_id} has status {document.status!r}, not 'ingested'"
        )
    rows = session.execute(
        select(DocumentPage.page_number, DocumentPage.text)
        .where(DocumentPage.document_id == document_id)
        .order_by(DocumentPage.page_number)
    ).all()
    return [(number, text) for number, text in rows]


def extract_paper_record(
    client: LLMClient,
    sessions: sessionmaker[Session],
    document_id: uuid.UUID,
    *,
    prompt: Prompt | None = None,
    model: str | None = None,
) -> ExtractionOutcome:
    """Extract, check and store one paper's record. LLM errors propagate (see module doc)."""
    prompt = prompt or load_prompt(PROMPT_NAME, PROMPT_VERSION)
    with sessions() as session:
        pages = load_pages(session, document_id)
    text = build_page_tagged_text(pages)  # PageTextError before any money is spent

    result = client.parse(prompt=prompt, document_text=text, output_model=PaperRecord, model=model)
    return store_extraction(sessions, document_id, dict(pages), prompt, result)


def store_extraction(
    sessions: sessionmaker[Session],
    document_id: uuid.UUID,
    pages: Mapping[int, str],
    prompt: Prompt,
    result: LLMResult[PaperRecord],
) -> ExtractionOutcome:
    """Check every quote against its page and store the record. Used by the single-paper and
    the batch route alike, so a record is the same whichever way it was asked for."""
    record = verify_record(result.output, pages)
    summary = summarise(record)

    with sessions() as session:
        inserted_id = session.scalar(
            insert(PaperRecordRow)
            .values(
                document_id=document_id,
                model=result.model,
                prompt_name=prompt.name,
                prompt_version=prompt.version,
                prompt_sha256=result.prompt_sha256,
                schema_name=PaperRecord.__name__,
                evidence_check_version=EVIDENCE_CHECK_VERSION,
                llm_call_id=result.call_id,
                source_llm_call_id=result.source_call_id,
                record=record.model_dump(mode="json"),
                verification=summary.as_json(),
                verified_items=summary.verified_items,
                unverified_items=summary.unverified_items,
                unknown_fields=summary.unknown_fields,
            )
            .on_conflict_do_nothing(constraint="uq_paper_records_document_source_call_check")
            .returning(PaperRecordRow.id)
        )
        if inserted_id is None:  # already stored: same document, same output, same check
            inserted_id = session.scalars(
                select(PaperRecordRow.id).where(
                    PaperRecordRow.document_id == document_id,
                    PaperRecordRow.source_llm_call_id == result.source_call_id,
                    PaperRecordRow.evidence_check_version == EVIDENCE_CHECK_VERSION,
                )
            ).one()
            created = False
        else:
            created = True
        session.commit()

    return ExtractionOutcome(
        record_id=inserted_id,
        document_id=document_id,
        record=record,
        summary=summary,
        created=created,
        cache_hit=result.cache_hit,
        llm_call_id=result.call_id,
        source_llm_call_id=result.source_call_id,
        cost_eur=result.cost_eur,
    )
