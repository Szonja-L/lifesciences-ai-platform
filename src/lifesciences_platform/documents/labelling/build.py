"""Check every labelled paper and write `labels.jsonl` and `entity_labels.jsonl` (ADR 0028).

One line per paper, sorted by PMCID, no timestamps: the same labels always give the same
bytes. A paper is written to both files or to neither, so the two files always cover the
same papers. The one exception is a fields-only build (`include_entities=False`, amendment 1
of ADR 0028): it checks `fields.csv` only and writes `labels.jsonl` only, byte for byte what
a full build writes for the same papers; the command refuses to run it while an
`entity_labels.jsonl` exists, so the two files cannot drift apart.

Each line records the SHA-256 of the filled CSV it came from (CRLF read as LF) and the guide
version, so a label can be traced to the file and the rules that produced it.

`labels.jsonl` line:

    {"label_format": "paper-labels-v1", "pmcid": ..., "page_count": N, "guide_version": "1",
     "source_sha256": ..., "labels": <a PaperRecord: status and items per field>}

`entity_labels.jsonl` line:

    {"label_format": "entity-labels-v1", "pmcid": ..., "page": 1, "page_char_count": N,
     "page_sha256": ..., "guide_version": "1", "source_sha256": ...,
     "entities": [{"entity_type": ..., "start": ..., "end": ..., "text": ...}, ...]}

`page_sha256` is the hash of the stored page 1 text, so a later task can tell whether the
text the offsets refer to has changed.
"""

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

from lifesciences_platform.documents.labelling.columns import (
    ABSTRACT_PAGE,
    ENTITY_LABEL_FORMAT,
    GUIDE_VERSION,
    PAPER_LABEL_FORMAT,
)
from lifesciences_platform.documents.labelling.entities import EntitySpan, validate_entities_file
from lifesciences_platform.documents.labelling.fields import validate_fields_file
from lifesciences_platform.documents.labelling.pages import PageSource
from lifesciences_platform.documents.labelling.problems import LabelProblem, sha256_lf
from lifesciences_platform.documents.labelling.split import DEV, SplitRow
from lifesciences_platform.documents.labelling.template import ENTITIES_FILE, FIELDS_FILE

PAPER_LABELS_FILE = "labels.jsonl"
ENTITY_LABELS_FILE = "entity_labels.jsonl"

JsonLine = dict[str, object]


@dataclass
class PaperOutcome:
    pmcid: str
    state: str  # "ok", "problems" or "not_started"
    problems: list[tuple[str, LabelProblem]] = field(default_factory=list)  # (file, problem)
    paper_line: JsonLine | None = None
    entity_line: JsonLine | None = None


@dataclass
class BuildReport:
    outcomes: list[PaperOutcome]

    @property
    def ok(self) -> list[PaperOutcome]:
        return [outcome for outcome in self.outcomes if outcome.state == "ok"]

    @property
    def has_problems(self) -> bool:
        return any(outcome.state == "problems" for outcome in self.outcomes)


def check_paper(
    pmcid: str, folder: Path, source: PageSource, include_entities: bool = True
) -> PaperOutcome:
    """Validate one paper's folder. A missing folder means labelling has not started.

    With `include_entities=False` only `fields.csv` is required and read; `entities.csv` may
    be missing, empty or invalid and is not looked at.
    """
    if not folder.is_dir():
        return PaperOutcome(pmcid, "not_started")
    outcome = PaperOutcome(pmcid, "problems")
    pages = source.page_texts(pmcid)
    if pages is None:
        outcome.problems.append(
            ("", LabelProblem("document_not_available", "the paper is not ingested"))
        )
        return outcome
    fields_path, entities_path = folder / FIELDS_FILE, folder / ENTITIES_FILE
    required = (fields_path, entities_path) if include_entities else (fields_path,)
    for path in required:
        if not path.is_file():
            outcome.problems.append((path.name, LabelProblem("missing_file", "file not found")))
    if outcome.problems:
        return outcome

    record, field_problems = validate_fields_file(fields_path, pages)
    page_one = pages[ABSTRACT_PAGE - 1]
    spans: list[EntitySpan] | None = None
    entity_problems: list[LabelProblem] = []
    if include_entities:
        spans, entity_problems = validate_entities_file(entities_path, page_one)
    outcome.problems += [(FIELDS_FILE, problem) for problem in field_problems]
    outcome.problems += [(ENTITIES_FILE, problem) for problem in entity_problems]
    if record is None or (include_entities and spans is None) or outcome.problems:
        return outcome

    outcome.state = "ok"
    outcome.paper_line = {
        "label_format": PAPER_LABEL_FORMAT,
        "pmcid": pmcid,
        "page_count": len(pages),
        "guide_version": GUIDE_VERSION,
        "source_sha256": sha256_lf(fields_path),
        "labels": record.model_dump(),
    }
    if spans is None:  # fields-only: no entity line
        return outcome
    outcome.entity_line = {
        "label_format": ENTITY_LABEL_FORMAT,
        "pmcid": pmcid,
        "page": ABSTRACT_PAGE,
        "page_char_count": len(page_one),
        "page_sha256": hashlib.sha256(page_one.encode("utf-8")).hexdigest(),
        "guide_version": GUIDE_VERSION,
        "source_sha256": sha256_lf(entities_path),
        "entities": [
            {"entity_type": s.entity_type, "start": s.start, "end": s.end, "text": s.text}
            for s in spans
        ],
    }
    return outcome


def check_all(
    labelling_dir: Path,
    split: list[SplitRow],
    source: PageSource,
    include_entities: bool = True,
) -> BuildReport:
    """Check every test paper, and report folders that do not belong to a test paper."""
    test_ids = [row.pmcid for row in split if row.set != DEV]
    outcomes = [
        check_paper(pmcid, labelling_dir / pmcid, source, include_entities) for pmcid in test_ids
    ]
    if labelling_dir.is_dir():
        development = {row.pmcid for row in split if row.set == DEV}
        for folder in sorted(p for p in labelling_dir.iterdir() if p.is_dir()):
            if folder.name in test_ids:
                continue
            reason = (
                "development papers are not labelled"
                if folder.name in development
                else "the folder is not a test paper in the split"
            )
            outcomes.append(
                PaperOutcome(
                    folder.name, "problems", [("", LabelProblem("not_a_test_paper", reason))]
                )
            )
    return BuildReport(outcomes)


def _jsonl(lines: list[JsonLine]) -> str:
    return "".join(json.dumps(line, ensure_ascii=False) + "\n" for line in lines)


def write_jsonl(report: BuildReport, out_dir: Path, include_entities: bool = True) -> list[Path]:
    """Write both files for the papers that passed. Nothing is written when none passed.

    With `include_entities=False` only `labels.jsonl` is written and `entity_labels.jsonl` is
    not touched.
    """
    passed = sorted(report.ok, key=lambda outcome: outcome.pmcid)
    if not passed:
        return []
    out_dir.mkdir(parents=True, exist_ok=True)
    paper_lines = [o.paper_line for o in passed if o.paper_line is not None]
    paper_path = out_dir / PAPER_LABELS_FILE
    paper_path.write_text(_jsonl(paper_lines), encoding="utf-8", newline="\n")
    if not include_entities:
        return [paper_path]
    entity_lines = [o.entity_line for o in passed if o.entity_line is not None]
    entity_path = out_dir / ENTITY_LABELS_FILE
    entity_path.write_text(_jsonl(entity_lines), encoding="utf-8", newline="\n")
    return [paper_path, entity_path]
