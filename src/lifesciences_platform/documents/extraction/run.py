"""Extract evidence-checked records for a few named corpus papers (task 2.4, ADR 0016).

    python scripts/extract_papers.py --pmcid PMC9833042 --pmcid PMC9883528

Deliberately small: PMCIDs must be named, at most MAX_PAPERS per run, one call each, no
batching and no "all papers" option. Development-set papers only (ADR 0016).

Prints every item with its page, verdict and quote, so the record can be checked by eye.
The quotes are public CC BY text; nothing is written to the log except ids and counts.
Exit code: 0 all papers stored, 1 any paper failed, 2 the database or settings are unusable.
"""

import argparse
import sys
from collections.abc import Sequence

from sqlalchemy import Engine, inspect, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from lifesciences_platform.common.config import get_settings
from lifesciences_platform.common.db import (
    DatabaseNotConfiguredError,
    create_db_engine,
    create_session_factory,
)
from lifesciences_platform.common.llm import LLMClient, LLMError
from lifesciences_platform.documents.extraction.extract import (
    DocumentNotExtractableError,
    ExtractionOutcome,
    extract_paper_record,
    find_corpus_document,
)
from lifesciences_platform.documents.extraction.page_text import PageTextError
from lifesciences_platform.documents.schema import VerifiedPaperRecord

MAX_PAPERS = 3


def database_problem(engine: Engine) -> str | None:
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
            has_table = inspect(connection).has_table("paper_records")
    except OperationalError:
        return "PostgreSQL is not reachable at DATABASE_URL (is the container running?)"
    if not has_table:
        return "the paper_records table does not exist: run `alembic upgrade head` first"
    return None


def format_outcome(pmcid: str, outcome: ExtractionOutcome) -> str:
    summary = outcome.summary
    source = "cache hit" if outcome.cache_hit else "API call"
    lines = [
        f"{pmcid}: record {outcome.record_id} ({'new' if outcome.created else 'already stored'}),"
        f" {source}, llm_calls {outcome.llm_call_id} (source {outcome.source_llm_call_id}),"
        f" {outcome.cost_eur} EUR",
        f"  verified {summary.verified_items}, unverified {summary.unverified_items},"
        f" unknown fields {summary.unknown_fields}",
    ]
    lines.extend(format_record_items(outcome.record))
    return "\n".join(lines)


def format_record_items(record: VerifiedPaperRecord) -> list[str]:
    """Every field with its items: value, page, verdict and quote. Record CONTENT: callers
    must not use this for a test-set paper (evaluation/papers/GUIDE.md, rule 2)."""
    lines: list[str] = []
    for name, checked in record.fields():
        if checked.status == "unknown":
            lines.append(f"  {name}: unknown")
            continue
        for item in checked.items:
            verdict: str = item.verification
            if item.reason is not None:
                verdict += f" ({item.reason}"
                if item.found_on_pages:
                    verdict += f", found on {item.found_on_pages}"
                if item.loose_match:
                    verdict += ", loose match"
                verdict += ")"
            lines.append(f"  {name}: {item.value!s} | page {item.page} | {verdict}")
            lines.append(f'      "{item.evidence}"')
    return lines


def extract_one(client: LLMClient, sessions: sessionmaker[Session], pmcid: str) -> bool:
    with sessions() as session:
        document = find_corpus_document(session, pmcid)
    if document is None:
        print(f"{pmcid}: not in the database (run scripts/ingest_corpus.py)", flush=True)
        return False
    try:
        outcome = extract_paper_record(client, sessions, document.id)
    except (LLMError, DocumentNotExtractableError, PageTextError) as error:
        # LLM errors carry the llm_calls id and never the document text.
        print(f"{pmcid}: {type(error).__name__}: {error}", flush=True)
        return False
    print(format_outcome(pmcid, outcome), flush=True)
    return True


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Extract records for named corpus papers.")
    parser.add_argument(
        "--pmcid", action="append", required=True, help=f"repeat, at most {MAX_PAPERS}"
    )
    arguments = parser.parse_args(argv)
    pmcids: list[str] = list(dict.fromkeys(arguments.pmcid))
    if len(pmcids) > MAX_PAPERS:
        print(f"error: at most {MAX_PAPERS} papers per run (got {len(pmcids)})", file=sys.stderr)
        return 2

    settings = get_settings()
    try:
        engine = create_db_engine(settings)
    except DatabaseNotConfiguredError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    try:
        if (problem := database_problem(engine)) is not None:
            print(f"error: {problem}", file=sys.stderr)
            return 2
        sessions = create_session_factory(engine)
        client = LLMClient(settings, sessions)
        results = [extract_one(client, sessions, pmcid) for pmcid in pmcids]
    finally:
        engine.dispose()
    print(f"{sum(results)} of {len(results)} papers stored")
    return 0 if all(results) else 1
