"""The synthetic batch (task 5.1): reproducible, unique files and labels that follow the spec.

`spec_findings` below is a small second reading of track-a-spec.md sections 7 to 9, written
for these tests. It shares no code with the generator or with `common.validation`, and it
creates no label: it checks that the planted labels are right and nothing else is wrong.
"""

import csv
import hashlib
import io
import re
import subprocess
import sys
from collections import Counter
from datetime import date
from pathlib import Path

import pytest

from lifesciences_platform.analytics.synthetic_batch.__main__ import main
from lifesciences_platform.analytics.synthetic_batch.generate import (
    DEFAULT_SEED,
    Batch,
    batch_files,
    build_batch,
    write_batch,
)
from lifesciences_platform.analytics.synthetic_batch.planting import CELL_MUTATIONS
from lifesciences_platform.workflows.intake import SubmissionMetadata

COMMITTED = Path(__file__).resolve().parents[2] / "evaluation" / "batches" / "v1"
COMMITTED_FILES = ("batch.json", "submissions.csv", "labels.csv", "uncatchable_labels.csv")

# ------------------------------------------------------------------ the spec, read again

VALIDATION_DATE = date(2026, 11, 30)  # the batch's reference date
REQUIRED = (
    "sample_id",
    "organism",
    "reference_genome",
    "sample_type",
    "assay",
    "variant_file",
    "dna_conc_ng_per_ul",
    "collection_date",
)
SCHEMA = ("client_sample_label", *REQUIRED)
ALLOWED = {
    "organism": ("Homo sapiens", "Mus musculus"),
    "reference_genome": ("GRCh38", "GRCm39"),
    "sample_type": ("blood", "saliva", "tissue", "cell_line", "dna_extract"),
    "assay": ("WGS", "WES", "targeted_panel"),
}
PATTERNS = {
    "sample_id": r"S-[0-9]{4}",
    "client_sample_label": r"[A-Za-z0-9_-]{1,64}",
    "variant_file": r"[^/\\]+\.vcf(\.gz)?",
}
GENOME_OF = {"Homo sapiens": "GRCh38", "Mus musculus": "GRCm39"}

Finding = tuple[int | None, str | None, str]  # row, column, code


def spec_findings(content: bytes) -> list[Finding]:
    """What spec sections 7 to 9 require to be reported for a file."""
    if not content:
        return [(None, None, "EMPTY_FILE")]
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return [(None, None, "MALFORMED_CSV")]
    if "\x00" in text:
        return [(None, None, "MALFORMED_CSV")]
    try:
        records = read_records(text)
    except csv.Error:
        return [(None, None, "MALFORMED_CSV")]
    if not records:
        return [(None, None, "EMPTY_FILE")]

    header, rows = records[0][1], records[1:]
    names = [name for name in header if name]
    if len(header) > 50:
        return [(None, None, "TOO_MANY_COLUMNS")]
    if any(len(cells) != len(header) for _, cells in rows) or len(names) != len(set(names)):
        return [(None, None, "MALFORMED_CSV")]
    if not rows:
        return [(None, None, "NO_DATA_ROWS")]
    if len(rows) > 1000:
        return [(None, None, "TOO_MANY_ROWS")]

    findings: list[Finding] = [(None, n, "MISSING_COLUMN") for n in REQUIRED if n not in header]
    findings += [(None, n or None, "UNKNOWN_COLUMN") for n in header if n not in SCHEMA]
    seen_ids: set[str] = set()
    for line, cells in rows:
        row = dict(zip(header, cells, strict=True))
        valid: dict[str, str] = {}
        for column in (c for c in SCHEMA if c in row):
            code = cell_problem(column, row[column])
            if code:
                findings.append((line, column, code))
            elif row[column]:
                valid[column] = row[column]
        sample_id = valid.get("sample_id")
        if sample_id in seen_ids:
            findings.append((line, "sample_id", "DUPLICATE_SAMPLE_ID"))
        if sample_id:
            seen_ids.add(sample_id)
        organism, genome = valid.get("organism"), valid.get("reference_genome")
        if organism and genome and genome != GENOME_OF[organism]:
            findings.append((line, "reference_genome", "INCONSISTENT_REFERENCE"))
    return findings


def read_records(text: str) -> list[tuple[int, list[str]]]:
    """(file line, trimmed cells) of every record that holds a value."""
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    records, start = [], 1
    for raw in reader:
        cells = [cell.strip() for cell in raw]
        if any(cells):
            records.append((start, cells))
        start = reader.line_num + 1
    return records


def cell_problem(column: str, value: str) -> str | None:
    if not value:
        return "MISSING_VALUE" if column in REQUIRED else None
    if column in ALLOWED:
        return None if value in ALLOWED[column] else "INVALID_VALUE"
    if column in PATTERNS:
        matches = value.isprintable() and re.fullmatch(PATTERNS[column], value)
        return None if matches else "INVALID_VALUE"
    if column == "dna_conc_ng_per_ul":
        if not re.fullmatch(r"-?[0-9]+(\.[0-9]+)?", value):
            return "INVALID_TYPE"
        return None if 0.5 <= float(value) <= 500 else "OUT_OF_RANGE"
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return "INVALID_TYPE"
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return "INVALID_TYPE"
    return None if parsed <= VALIDATION_DATE else "OUT_OF_RANGE"


def cell_at(content: bytes, line: int, column: str) -> str:
    records = read_records(content.decode("utf-8-sig"))
    header = records[0][1]
    return dict(records)[line][header.index(column)]


# ------------------------------------------------------------------ fixtures


@pytest.fixture(scope="module")
def default_batch() -> Batch:
    return build_batch(DEFAULT_SEED)


@pytest.fixture(scope="module", params=(DEFAULT_SEED, 1, 2))
def batch(request: pytest.FixtureRequest) -> Batch:
    """Several seeds, so that nothing below holds only by luck."""
    return build_batch(request.param)


# ------------------------------------------------------------------ reproducible and unique


def test_same_seed_gives_the_same_bytes(default_batch: Batch, tmp_path: Path) -> None:
    write_batch(default_batch, tmp_path / "first")
    write_batch(build_batch(DEFAULT_SEED), tmp_path / "second")

    first, second = (
        {
            path.relative_to(tmp_path / name).as_posix(): path.read_bytes()
            for path in (tmp_path / name).rglob("*")
            if path.is_file()
        }
        for name in ("first", "second")
    )

    assert len(first) == 204  # 200 manifests and 4 files about them
    assert first == second


def test_another_seed_gives_another_batch(default_batch: Batch) -> None:
    assert build_batch(DEFAULT_SEED + 1).manifests != default_batch.manifests


def test_committed_batch_matches_the_generator(default_batch: Batch) -> None:
    """Also covers the manifests, through the checksums in submissions.csv.

    If this fails after a deliberate change: raise GENERATOR_VERSION and regenerate.
    """
    built = batch_files(default_batch)
    for name in COMMITTED_FILES:
        assert (COMMITTED / name).read_bytes() == built[name], name


def test_every_file_is_unique_and_matches_its_checksum(batch: Batch) -> None:
    assert len(batch.submissions) == len(batch.manifests) == 200
    assert len({record.sha256 for record in batch.submissions}) == 200
    for record in batch.submissions:
        content = batch.manifests[record.file]
        assert record.sha256 == hashlib.sha256(content).hexdigest()
        assert record.size_bytes == len(content) < 5 * 1024 * 1024


# ------------------------------------------------------------------ labels


def test_labels_are_exactly_what_the_spec_requires(batch: Batch) -> None:
    """Both directions: every label is right, and no unlabelled mistake exists."""
    expected: dict[str, Counter[Finding]] = {name: Counter() for name in batch.manifests}
    for label in batch.labels:
        expected[label.file][(label.row, label.column, str(label.expected_code))] += 1

    for name, content in batch.manifests.items():
        assert Counter(spec_findings(content)) == expected[name], name


def test_the_mix_is_exactly_the_configured_one(batch: Batch) -> None:
    assert Counter(str(r.category) for r in batch.submissions) == {
        "clean": 90,
        "warning_only": 12,
        "cell_errors": 70,
        "header_errors": 12,
        "file_error": 16,
    }
    assert Counter(str(label.expected_code) for label in batch.labels) == {
        "INVALID_VALUE": 72,
        "MISSING_VALUE": 60,
        "INVALID_TYPE": 36,
        "OUT_OF_RANGE": 36,
        "DUPLICATE_SAMPLE_ID": 18,
        "INCONSISTENT_REFERENCE": 18,
        "MISSING_COLUMN": 15,
        "UNKNOWN_COLUMN": 23,
        "EMPTY_FILE": 3,
        "MALFORMED_CSV": 5,
        "NO_DATA_ROWS": 4,
        "TOO_MANY_ROWS": 2,
        "TOO_MANY_COLUMNS": 2,
    }
    assert Counter(str(u.mutation) for u in batch.uncatchable) == {
        "duplicate_variant_file": 10,
        "duplicate_client_sample_label": 10,
        "implausible_collection_year": 10,
    }


def test_severity_status_and_category_agree_with_the_labels(batch: Batch) -> None:
    for record in batch.submissions:
        labels = [label for label in batch.labels if label.file == record.file]
        severities = {str(label.severity) for label in labels}
        codes = {str(label.expected_code) for label in labels}
        assert all(
            (label.severity == "warning") == (label.expected_code == "UNKNOWN_COLUMN")
            for label in labels
        )
        assert (record.expected_status == "VALIDATION_FAILED") == ("error" in severities)
        match str(record.category):
            case "clean":
                assert not labels
            case "warning_only":
                assert codes == {"UNKNOWN_COLUMN"}
            case "cell_errors":
                assert any(label.row for label in labels)
            case "header_errors":
                assert "MISSING_COLUMN" in codes
            case "file_error":
                assert [(label.row, label.column) for label in labels] == [(None, None)]


def test_uncatchable_mistakes_are_really_there_and_break_no_rule(batch: Batch) -> None:
    rule_cells = {(label.file, label.row, label.column) for label in batch.labels}
    assert len({u.file for u in batch.uncatchable}) == 30  # at most one per file

    for mistake in batch.uncatchable:
        content = batch.manifests[mistake.file]
        value = cell_at(content, mistake.row, mistake.column)
        assert (mistake.file, mistake.row, mistake.column) not in rule_cells
        assert cell_problem(mistake.column, value) is None
        if mistake.related_row is None:
            assert str(mistake.mutation) == "implausible_collection_year"
            assert date.fromisoformat(value).year < 1950
        else:
            assert mistake.related_row < mistake.row
            assert value == cell_at(content, mistake.related_row, mistake.column) != ""


def test_no_cell_has_two_planted_mistakes(batch: Batch) -> None:
    cells = [(m.file, m.row, m.column) for m in batch.labels if m.row is not None]
    cells += [(m.file, m.row, m.column) for m in batch.uncatchable]

    assert len(cells) == len(set(cells))


def test_every_cell_mutation_is_used(default_batch: Batch) -> None:
    used = {label.mutation for label in default_batch.labels}

    assert {mutation.name for mutation in CELL_MUTATIONS} <= used


# ------------------------------------------------------------------ realism


def test_awkward_but_valid_features_are_in_the_files(default_batch: Batch) -> None:
    found: Counter[str] = Counter()
    for record in default_batch.submissions:
        content = default_batch.manifests[record.file]
        features = record.features.split(";") if record.features else []
        found.update(features)
        if "bom" in features:
            assert content.startswith(b"\xef\xbb\xbf")
        if "crlf" in features:
            assert b"\r\n" in content
        if "blank_lines" in features:
            assert content.endswith((b"\n\n", b"\r\n\r\n"))

    assert found == {
        "bom": 20,
        "crlf": 40,
        "padded": 15,
        "blank_lines": 15,
        "reordered_columns": 40,
        "no_label_column": 20,
        "multiline_value": 5,
    }


def test_form_fields_would_be_accepted_at_upload(default_batch: Batch) -> None:
    for record in default_batch.submissions:
        SubmissionMetadata.model_validate(
            record.model_dump(include=set(SubmissionMetadata.model_fields))
        )
        assert record.contact_email.endswith("@example.org")


# ------------------------------------------------------------------ independence and writing


def test_the_generator_never_loads_the_validator() -> None:
    """A fresh interpreter, because this test session has already imported the validator."""
    script = (
        "import sys\n"
        "import lifesciences_platform.analytics.synthetic_batch.__main__\n"
        "print([m for m in sys.modules if '.validation' in m])"
    )

    result = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, check=True
    )

    assert result.stdout.strip() == "[]"


def test_writing_refuses_a_folder_with_other_manifests(
    default_batch: Batch, tmp_path: Path
) -> None:
    stranger = tmp_path / "manifests" / "old.csv"
    stranger.parent.mkdir()
    stranger.write_bytes(b"left over")

    with pytest.raises(FileExistsError, match=r"old\.csv"):
        write_batch(default_batch, tmp_path)

    assert stranger.read_bytes() == b"left over"
    assert not (tmp_path / "labels.csv").exists()


def test_command_line_writes_the_batch(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--out", str(tmp_path), "--seed", "7"]) == 0
    assert "200 manifests" in capsys.readouterr().out
    assert len(list((tmp_path / "manifests").iterdir())) == 200

    (tmp_path / "manifests" / "old.csv").write_bytes(b"left over")
    assert main(["--out", str(tmp_path), "--seed", "7"]) == 1
    assert "old.csv" in capsys.readouterr().err
