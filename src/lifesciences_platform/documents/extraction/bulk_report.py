"""Report on the bulk run: cost, tokens and time per model, and what became of every paper.

The rule (evaluation/papers/GUIDE.md, rule 2): Szonja labels the test papers without seeing
model output. So for a test paper this report holds counts, stop reasons, costs and the
verified / unverified totals only. It does not even count unknown fields, because that
says which papers the model found little in. The query for the per-paper lines never
selects the `record` column; record content comes from `development_records`, which only
reads development papers. No accuracy is computed here (that is task 2.7).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from lifesciences_platform.common.llm.models import LLMBatch, LLMCall
from lifesciences_platform.common.llm.pricing import BATCH_PRICES_CHECKED_ON
from lifesciences_platform.common.llm.prompts import Prompt
from lifesciences_platform.documents.extraction.bulk import DEVELOPMENT, TEST, Paper
from lifesciences_platform.documents.extraction.evidence import EVIDENCE_CHECK_VERSION
from lifesciences_platform.documents.extraction.models import PaperRecordRow
from lifesciences_platform.documents.extraction.run import format_record_items
from lifesciences_platform.documents.schema import VerifiedPaperRecord


@dataclass(frozen=True)
class PaperLine:
    pmcid: str
    split: str
    model: str
    status: str  # stored | an llm_calls status | not run
    stop_reason: str | None
    input_tokens: int | None
    output_tokens: int | None
    cost_usd: Decimal | None
    verified: int | None
    unverified: int | None
    unknown_fields: int | None  # None for a test paper, always


@dataclass(frozen=True)
class BatchLine:
    batch_id: int
    model: str
    requests: int
    status: str
    counts: dict[str, int]
    seconds: float | None  # Anthropic's ended_at minus created_at


@dataclass(frozen=True)
class ReportData:
    models: list[str]
    papers: list[Paper]
    lines: list[PaperLine]
    batches: list[BatchLine]
    prompt_ref: str
    prompt_sha256: str
    split_sha256: str
    problems: list[str]


def gather(
    session: Session,
    papers: Sequence[Paper],
    models: Sequence[str],
    prompt: Prompt,
    split_hash: str,
    problems: Sequence[str] = (),
) -> ReportData:
    """Read the log and the stored counts. Never selects `paper_records.record`."""
    lines: list[PaperLine] = []
    for model in models:
        calls = {
            row.input_sha256: row
            for row in session.scalars(
                select(LLMCall)
                .where(
                    LLMCall.model == model,
                    LLMCall.prompt_name == prompt.name,
                    LLMCall.prompt_sha256 == prompt.sha256,
                    LLMCall.batch_id.is_not(None),
                )
                .order_by(LLMCall.id)  # the latest attempt for a paper wins
            )
        }
        counts = {
            row.document_id: row
            for row in session.execute(
                select(
                    PaperRecordRow.document_id,
                    PaperRecordRow.verified_items,
                    PaperRecordRow.unverified_items,
                    PaperRecordRow.unknown_fields,
                )
                .where(
                    PaperRecordRow.model == model,
                    PaperRecordRow.prompt_sha256 == prompt.sha256,
                    PaperRecordRow.evidence_check_version == EVIDENCE_CHECK_VERSION,
                )
                .order_by(PaperRecordRow.id)
            )
        }
        for paper in papers:
            call = calls.get(paper.input_sha256)
            stored = counts.get(paper.document_id)
            if call is None and stored is None:
                lines.append(
                    PaperLine(
                        pmcid=paper.pmcid,
                        split=paper.split,
                        model=model,
                        status="not run",
                        stop_reason=None,
                        input_tokens=None,
                        output_tokens=None,
                        cost_usd=None,
                        verified=None,
                        unverified=None,
                        unknown_fields=None,
                    )
                )
                continue
            lines.append(
                PaperLine(
                    pmcid=paper.pmcid,
                    split=paper.split,
                    model=model,
                    status="stored" if stored is not None else (call.status if call else "-"),
                    stop_reason=call.stop_reason if call else None,
                    input_tokens=call.input_tokens if call else None,
                    output_tokens=call.output_tokens if call else None,
                    cost_usd=call.cost_usd if call else None,
                    verified=stored.verified_items if stored else None,
                    unverified=stored.unverified_items if stored else None,
                    unknown_fields=(
                        stored.unknown_fields if stored and paper.split == DEVELOPMENT else None
                    ),
                )
            )
    batches = []
    for batch in session.scalars(select(LLMBatch).order_by(LLMBatch.id)):
        if batch.model not in models:
            continue
        seconds = None
        if batch.api_created_at and batch.api_ended_at:
            seconds = (batch.api_ended_at - batch.api_created_at).total_seconds()
        batches.append(
            BatchLine(
                batch.id,
                batch.model,
                batch.request_count,
                batch.status,
                batch.request_counts or {},
                seconds,
            )
        )
    return ReportData(
        list(models),
        list(papers),
        lines,
        batches,
        prompt.ref,
        prompt.sha256,
        split_hash,
        list(problems),
    )


def development_records(
    session: Session, papers: Sequence[Paper], model: str
) -> list[tuple[str, VerifiedPaperRecord]]:
    """Stored records of DEVELOPMENT papers only (their contents may be shown)."""
    dev = {p.document_id: p.pmcid for p in papers if p.split == DEVELOPMENT}
    rows = session.execute(
        select(PaperRecordRow.document_id, PaperRecordRow.record)
        .where(PaperRecordRow.document_id.in_(dev), PaperRecordRow.model == model)
        .order_by(PaperRecordRow.document_id, PaperRecordRow.id)
    )
    return [
        (dev[document_id], VerifiedPaperRecord.model_validate(record))
        for document_id, record in rows
    ]


def format_development_records(records: Sequence[tuple[str, VerifiedPaperRecord]]) -> str:
    out: list[str] = []
    for pmcid, record in records:
        out.append(pmcid)
        out.extend(format_record_items(record))
    return "\n".join(out)


# ---------------------------------------------------------------- rendering


def _usd(value: Decimal | None, places: int = 4) -> str:
    return "-" if value is None else f"{value:.{places}f}"


def _int(value: int | None) -> str:
    return "-" if value is None else f"{value:,}"


def _table(header: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    out = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    out.extend("| " + " | ".join(row) + " |" for row in rows)
    return out


def render(data: ReportData, *, generated_on: date) -> str:
    """The report as Markdown. Contains no record content for any paper."""
    out = [
        "# Bulk extraction: Opus 5.5 and Haiku 5.5 over the 45 corpus papers (task 2.6)",
        "",
        f"Generated {generated_on} by `scripts/extract_bulk.py report`. All costs are at batch "
        f"prices (50 % of standard; prices read {BATCH_PRICES_CHECKED_ON}). No accuracy is "
        "computed here: that is task 2.7.",
        "",
        "**Test papers:** this report shows counts, stop reasons, costs and verified / "
        "unverified totals only, so that labelling stays independent of model output "
        "(`evaluation/papers/GUIDE.md`, rule 2).",
        "",
        f"- Prompt: `{data.prompt_ref}`, SHA-256 `{data.prompt_sha256}`",
        f"- Evidence check: `{EVIDENCE_CHECK_VERSION}`",
        f"- `evaluation/papers/split.csv` SHA-256 (CRLF read as LF): `{data.split_sha256}`",
        f"- Papers: {len(data.papers)} "
        f"({sum(p.split == DEVELOPMENT for p in data.papers)} development, "
        f"{sum(p.split == TEST for p in data.papers)} test)",
    ]
    for problem in data.problems:
        out.append(f"- Not usable: {problem}")

    out += ["", "## Records and failures", ""]
    rows = []
    for model in data.models:
        mine = [line for line in data.lines if line.model == model]
        stored = [line for line in mine if line.status == "stored"]
        failed = [line for line in mine if line.status not in ("stored", "not run")]
        rows.append(
            [
                f"`{model}`",
                str(len(mine)),
                str(len(stored)),
                str(len(failed)),
                str(sum(line.status == "not run" for line in mine)),
                _int(sum(line.verified or 0 for line in stored)),
                _int(sum(line.unverified or 0 for line in stored)),
            ]
        )
    out += _table(
        [
            "Model",
            "Papers",
            "Records stored",
            "Failed",
            "Not run",
            "Items verified",
            "Items unverified",
        ],
        rows,
    )

    failures = [line for line in data.lines if line.status not in ("stored", "not run")]
    if failures:
        out += ["", "Failures (a request with no record):", ""]
        out += _table(
            ["Paper", "Set", "Model", "Status", "stop_reason"],
            [
                [ln.pmcid, ln.split, f"`{ln.model}`", ln.status, ln.stop_reason or "-"]
                for ln in failures
            ],
        )

    out += ["", "## Cost, tokens and time per model", ""]
    cost_rows = []
    for model in data.models:
        costed = [line for line in data.lines if line.model == model and line.cost_usd is not None]
        total = sum((line.cost_usd or Decimal(0) for line in costed), Decimal(0))
        n = len(costed)
        times = [b.seconds for b in data.batches if b.model == model and b.seconds is not None]
        cost_rows.append(
            [
                f"`{model}`",
                str(n),
                _usd(total),
                _usd(total / n if n else None, 5),
                _usd(
                    min((ln.cost_usd for ln in costed if ln.cost_usd is not None), default=None), 5
                ),
                _usd(
                    max((ln.cost_usd for ln in costed if ln.cost_usd is not None), default=None), 5
                ),
                _int(sum(ln.input_tokens or 0 for ln in costed)),
                _int(sum(ln.output_tokens or 0 for ln in costed)),
                f"{sum(times):.0f} s over {len(times)} batch(es)" if times else "-",
            ]
        )
    out += _table(
        [
            "Model",
            "Papers costed",
            "Total USD",
            "Mean USD / paper",
            "Min",
            "Max",
            "Input tokens",
            "Output tokens",
            "Batch time (per batch, not per paper)",
        ],
        cost_rows,
    )

    out += ["", "## Batches", ""]
    out += _table(
        ["Batch", "Model", "Requests", "Status", "Anthropic counts", "Created to ended"],
        [
            [
                str(b.batch_id),
                f"`{b.model}`",
                str(b.requests),
                b.status,
                ", ".join(f"{k} {v}" for k, v in b.counts.items() if v) or "-",
                "-" if b.seconds is None else f"{b.seconds:.0f} s",
            ]
            for b in data.batches
        ],
    )

    out += ["", "## Per paper (counts only)", ""]
    out += _table(
        [
            "Paper",
            "Set",
            "Model",
            "Status",
            "stop_reason",
            "Input tok",
            "Output tok",
            "Cost USD",
            "Verified",
            "Unverified",
            "Unknown fields",
        ],
        [
            [
                line.pmcid,
                line.split,
                f"`{line.model}`",
                line.status,
                line.stop_reason or "-",
                _int(line.input_tokens),
                _int(line.output_tokens),
                _usd(line.cost_usd, 5),
                _int(line.verified),
                _int(line.unverified),
                _int(line.unknown_fields) if line.split == DEVELOPMENT else "withheld",
            ]
            for line in sorted(data.lines, key=lambda ln: (ln.model, ln.split, ln.pmcid))
        ],
    )
    return "\n".join(out) + "\n"
