"""Bulk extraction of the corpus with Message Batches (task 2.6, ADR 0014 amendment 1).

For one model: split the papers into batches, and for each batch in turn check the spend
gate, submit (cache hits skipped), wait, collect and store every record through the same
evidence check as single-paper extraction (`store_extraction`). Batches run one after the
other, because a batch's whole worst case stays reserved until it is collected: with the
bound ADR 0014 uses, all of Opus in one batch would reserve more than the console limit.

Nothing here prints record content: the report module decides what may be shown
(evaluation/papers/GUIDE.md rule 2).
"""

import csv
import hashlib
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from lifesciences_platform.common.llm import (
    BatchCollection,
    BatchItem,
    LLMBatchNotFinishedError,
    LLMClient,
)
from lifesciences_platform.common.llm.models import LLMCall
from lifesciences_platform.common.llm.pricing import TokenUsage, cost_usd
from lifesciences_platform.common.llm.prompts import Prompt
from lifesciences_platform.documents.extraction.extract import (
    DocumentNotExtractableError,
    find_corpus_document,
    load_pages,
    store_extraction,
)
from lifesciences_platform.documents.extraction.models import PaperRecordRow
from lifesciences_platform.documents.extraction.page_text import (
    PageTextError,
    build_page_tagged_text,
)
from lifesciences_platform.documents.schema import PaperRecord

DEVELOPMENT = "development"
TEST = "test"

# Measured in task 2.4 (ADR 0016): about 2.1 characters per input token on the three
# development papers, and 2,289 output tokens per paper on average on Opus 5.5. Used only
# for the expected-cost line of `plan`; the reservation never uses it.
EXPECTED_CHARS_PER_TOKEN = Decimal("2.1")
EXPECTED_OUTPUT_TOKENS = 2_290

DEFAULT_BATCH_SIZE = 12
DEFAULT_SPEND_LIMIT_USD = Decimal(8)


class BulkError(Exception):
    """A reason the bulk run cannot go on. Never quotes a document."""


@dataclass(frozen=True)
class Paper:
    pmcid: str
    document_id: uuid.UUID
    split: str  # DEVELOPMENT or TEST
    pages: tuple[tuple[int, str], ...]
    text: str  # page-tagged, exactly what the model is sent

    @property
    def input_sha256(self) -> str:
        return hashlib.sha256(self.text.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------- the split and the papers


def read_split(path: Path) -> dict[str, str]:
    """pmcid -> `development` or `test`, from evaluation/papers/split.csv (ADR 0028)."""
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    split = {row["pmcid"]: row["set"] for row in rows}
    if len(split) != len(rows):
        raise BulkError("split.csv lists a paper twice")
    unknown = {value for value in split.values() if value not in (DEVELOPMENT, TEST)}
    if unknown:
        raise BulkError(f"split.csv has a set that is not development or test: {sorted(unknown)}")
    return split


def split_sha256(path: Path) -> str:
    """Hash of the file with CRLF read as LF, so Windows and Linux checkouts agree."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def load_papers(
    sessions: sessionmaker[Session], split: dict[str, str]
) -> tuple[list[Paper], list[str]]:
    """Every paper of the split that is ingested, and a problem line for each that is not."""
    papers: list[Paper] = []
    problems: list[str] = []
    for pmcid in sorted(split):
        with sessions() as session:
            document = find_corpus_document(session, pmcid)
            if document is None:
                problems.append(f"{pmcid}: not in the database (run scripts/ingest_corpus.py)")
                continue
            try:
                pages = load_pages(session, document.id)
                text = build_page_tagged_text(pages)
            except (DocumentNotExtractableError, PageTextError) as error:
                problems.append(f"{pmcid}: {type(error).__name__}")
                continue
            papers.append(Paper(pmcid, document.id, split[pmcid], tuple(pages), text))
    return papers, problems


def chunks(papers: Sequence[Paper], size: int) -> list[list[Paper]]:
    if size < 1:
        raise BulkError("batch size must be at least 1")
    return [list(papers[i : i + size]) for i in range(0, len(papers), size)]


def items_for(papers: Sequence[Paper]) -> list[BatchItem]:
    return [BatchItem(key=paper.pmcid, document_text=paper.text) for paper in papers]


# ---------------------------------------------------------------- spend and what is stored


def committed_usd(sessions: sessionmaker[Session]) -> Decimal:
    """Logged spend in USD: real costs, plus open reservations at their worst case.

    Counts every row of the database, which for this task's own database is the task's spend.
    """
    with sessions() as session:
        total = session.scalar(
            select(
                func.coalesce(
                    func.sum(
                        func.coalesce(
                            LLMCall.cost_usd,
                            LLMCall.cost_eur / func.nullif(LLMCall.eur_per_usd, 0),
                            0,
                        )
                    ),
                    0,
                )
            )
        )
    return Decimal(total or 0)


def stored_document_ids(
    sessions: sessionmaker[Session], model: str, prompt: Prompt
) -> set[uuid.UUID]:
    with sessions() as session:
        return set(
            session.scalars(
                select(PaperRecordRow.document_id).where(
                    PaperRecordRow.model == model,
                    PaperRecordRow.prompt_name == prompt.name,
                    PaperRecordRow.prompt_version == prompt.version,
                    PaperRecordRow.prompt_sha256 == prompt.sha256,
                )
            )
        )


# ---------------------------------------------------------------- plan (no key, no call)


@dataclass(frozen=True)
class BatchPlan:
    papers: int
    cache_hits: int
    new_requests: int
    worst_case_usd: Decimal
    worst_case_eur: Decimal | None


@dataclass(frozen=True)
class ModelPlan:
    model: str
    papers: int
    already_stored: int
    batches: list[BatchPlan]
    expected_usd: Decimal  # an estimate from the 2.4 token ratios, never a bound

    @property
    def cache_hits(self) -> int:
        return sum(b.cache_hits for b in self.batches)

    @property
    def new_requests(self) -> int:
        return sum(b.new_requests for b in self.batches)

    @property
    def worst_case_usd(self) -> Decimal:
        return sum((b.worst_case_usd for b in self.batches), Decimal(0))

    @property
    def largest_batch_usd(self) -> Decimal:
        return max((b.worst_case_usd for b in self.batches), default=Decimal(0))


def plan_model(
    client: LLMClient,
    sessions: sessionmaker[Session],
    papers: Sequence[Paper],
    *,
    prompt: Prompt,
    model: str,
    batch_size: int,
) -> ModelPlan:
    done = stored_document_ids(sessions, model, prompt)
    todo = [p for p in papers if p.document_id not in done]
    plans: list[BatchPlan] = []
    for chunk in chunks(todo, batch_size) if todo else []:
        estimate = client.estimate_batch(
            prompt=prompt, items=items_for(chunk), output_model=PaperRecord, model=model
        )
        plans.append(
            BatchPlan(
                len(chunk),
                estimate.cache_hits,
                estimate.new_requests,
                estimate.worst_case_usd,
                estimate.worst_case_eur,
            )
        )
    expected = sum(
        (
            cost_usd(
                model,
                TokenUsage(
                    input_tokens=int(Decimal(len(p.text)) / EXPECTED_CHARS_PER_TOKEN),
                    output_tokens=EXPECTED_OUTPUT_TOKENS,
                ),
                batch=True,
            )
            for p in todo
        ),
        Decimal(0),
    )
    return ModelPlan(model, len(papers), len(papers) - len(todo), plans, expected)


# ---------------------------------------------------------------- run and collect


@dataclass
class RunSummary:
    model: str
    batches: list[int] = field(default_factory=list)  # llm_batches ids submitted by this run
    stored: int = 0
    cache_hits: int = 0
    failures: list[tuple[str, str, str | None]] = field(default_factory=list)  # pmcid, status, stop
    stopped_because: str | None = None  # why the run did not go through every batch


def store_collection(
    sessions: sessionmaker[Session],
    papers: Sequence[Paper],
    prompt: Prompt,
    collection: BatchCollection[PaperRecord],
    summary: RunSummary,
) -> None:
    """Store a record for every valid answer; list every other request with its status."""
    by_sha = {paper.input_sha256: paper for paper in papers}
    for outcome in collection.outcomes:
        paper = by_sha.get(outcome.input_sha256)
        label = paper.pmcid if paper is not None else f"call-{outcome.call_id}"
        if outcome.result is None or paper is None:
            summary.failures.append((label, outcome.status, outcome.stop_reason))
            continue
        store_extraction(sessions, paper.document_id, dict(paper.pages), prompt, outcome.result)
        summary.stored += 1


def run_model(
    client: LLMClient,
    sessions: sessionmaker[Session],
    papers: Sequence[Paper],
    *,
    prompt: Prompt,
    model: str,
    batch_size: int = DEFAULT_BATCH_SIZE,
    spend_limit_usd: Decimal = DEFAULT_SPEND_LIMIT_USD,
    poll_seconds: float = 60.0,
    timeout_seconds: float = 3600.0,
    sleep: Callable[[float], None] = time.sleep,
    say: Callable[[str], None] = print,
) -> RunSummary:
    """Submit, wait for and collect every batch of one model, one after the other.

    Stops (and says why in `stopped_because`) when the spend gate would be passed or a
    batch is still running after `timeout_seconds`; everything stays reserved and stored, so
    `collect_open` finishes the job in a later session. Papers that already have a record
    for this model and prompt are left out.
    """
    open_batches = client.open_batches()
    if open_batches:
        raise BulkError(
            f"batches {open_batches} were submitted and not yet collected: collect them first"
        )
    summary = RunSummary(model)
    done = stored_document_ids(sessions, model, prompt)
    todo = [p for p in papers if p.document_id not in done]
    for number, chunk in enumerate(chunks(todo, batch_size), start=1):
        items = items_for(chunk)
        estimate = client.estimate_batch(
            prompt=prompt, items=items, output_model=PaperRecord, model=model
        )
        spent = committed_usd(sessions)
        if spent + estimate.worst_case_usd > spend_limit_usd:
            summary.stopped_because = (
                f"spend gate: logged {spent:.4f} USD + batch {number} worst case "
                f"{estimate.worst_case_usd:.4f} USD would pass {spend_limit_usd} USD"
            )
            return summary
        submission = client.submit_batch(
            prompt=prompt, items=items, output_model=PaperRecord, model=model
        )
        say(
            f"batch {number}: {len(submission.pending)} submitted, "
            f"{len(submission.cache_hits)} cache hits, reserved {submission.reserved_eur} EUR"
        )
        by_key = {p.pmcid: p for p in chunk}
        for key, hit in submission.cache_hits.items():
            store_extraction(
                sessions, by_key[key].document_id, dict(by_key[key].pages), prompt, hit
            )
            summary.stored += 1
            summary.cache_hits += 1
        if submission.batch_id is None:
            continue
        summary.batches.append(submission.batch_id)
        started = time.monotonic()
        try:
            client.wait_batch(
                submission.batch_id,
                poll_seconds=poll_seconds,
                timeout_seconds=timeout_seconds,
                sleep=sleep,
            )
        except LLMBatchNotFinishedError as error:
            summary.stopped_because = f"{error}; run `collect` later"
            return summary
        say(f"batch {number}: ended after {time.monotonic() - started:.0f} s of waiting here")
        collection = client.collect_batch(submission.batch_id, output_model=PaperRecord)
        store_collection(sessions, chunk, prompt, collection, summary)
    return summary


def collect_open(
    client: LLMClient,
    sessions: sessionmaker[Session],
    papers: Sequence[Paper],
    *,
    prompt: Prompt,
    model: str,
    say: Callable[[str], None] = print,
) -> RunSummary:
    """Collect every submitted batch that has ended (a session may have ended after submit)."""
    summary = RunSummary(model)
    for batch_id in client.open_batches():
        status = client.poll_batch(batch_id)
        if status.processing_status != "ended":
            say(f"batch {batch_id}: still {status.processing_status}, left for later")
            summary.stopped_because = "a batch is still running"
            continue
        collection = client.collect_batch(batch_id, output_model=PaperRecord)
        summary.batches.append(batch_id)
        store_collection(sessions, papers, prompt, collection, summary)
        say(f"batch {batch_id}: collected {len(collection.outcomes)} requests")
    return summary
