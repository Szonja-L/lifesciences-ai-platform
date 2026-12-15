"""Rules validate_vcf and validate_samples: the fixture passes, unusable input is rejected.

bcftools is faked here; tests/workflow/test_variant_pipeline.py runs the real one.
"""

import gzip
import json
from collections.abc import Sequence
from pathlib import Path

import pytest

from pipeline_io import BGZF_EOF, PipelineError, count_records
from validate_samples import main as samples_main
from validate_samples import validate_samples
from validate_vcf import MAX_PROBLEMS, InvalidVcf, check_vcf
from validate_vcf import main as vcf_main
from variant_config import load_config

ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = ROOT / "pipelines/variant_annotation/config/config.yaml"
VCF = ROOT / "tests/fixtures/variants/chr22_30300000_30399999.7samples.vcf"
TABLE = ROOT / "tests/fixtures/variants/7samples_ped_population.txt"
REGION = load_config(CONFIG_PATH).region

HEADER = [
    "##fileformat=VCFv4.2",
    '##FILTER=<ID=LowQual,Description="low">',
    "##contig=<ID=chr22,length=50818468>",
    '##INFO=<ID=AF,Number=A,Type=Float,Description="frequency">',
    '##INFO=<ID=SVTYPE,Number=1,Type=String,Description="type">',
    '##FORMAT=<ID=GT,Number=1,Type=String,Description="genotype">',
    "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS1\tS2",
]
SNV = "chr22\t30000100\t.\tA\tG\t.\t.\tAF=0.5\tGT\t0|0\t0|1"
DELETION = "chr22\t30000200\t.\tC\t<DEL>\t50\tPASS\tSVTYPE=DEL\tGT\t1|1\t.|."


def write_vcf(tmp_path: Path, *records: str, header: Sequence[str] = HEADER) -> Path:
    path = tmp_path / "input.vcf"
    path.write_bytes("".join(f"{line}\n" for line in [*header, *records]).encode())
    return path


def replaced(old: str, new: str) -> list[str]:
    assert any(old in line for line in HEADER)
    return [line.replace(old, new) for line in HEADER]


def with_field(record: str, column: int, value: str) -> str:
    fields = record.split("\t")
    fields[column] = value
    return "\t".join(fields)


def test_fixture_is_valid() -> None:
    facts = check_vcf(VCF, REGION)
    assert (facts.fileformat, facts.sample_count) == ("VCFv4.2", 7)
    assert (facts.record_count, facts.structural_count) == (282, 5)


def test_small_vcf_is_valid(tmp_path: Path) -> None:
    assert check_vcf(write_vcf(tmp_path, SNV, DELETION), REGION).record_count == 2


@pytest.mark.parametrize(
    ("record", "message"),
    [
        (SNV.rsplit("\t", 1)[0], "has 10 columns, expected 11"),
        (SNV.replace("\t", " "), "has 1 columns"),
        (with_field(SNV, 0, "chr21"), "not the configured chr22"),
        (with_field(SNV, 1, "x"), "not a positive whole number"),
        (with_field(SNV, 1, "100"), "outside the configured region"),
        (with_field(SNV, 3, "AZ"), "REF 'AZ'"),
        (with_field(SNV, 4, "."), "ALT '.'"),
        (with_field(SNV, 4, "G,T"), "split them first"),
        (with_field(SNV, 4, "<DUP>"), "no INFO/SVTYPE"),
        (with_field(SNV, 5, "-1"), "QUAL"),
        (with_field(SNV, 5, "nan"), "QUAL"),
        (with_field(SNV, 6, "q10"), "FILTER 'q10' is not declared"),
        (with_field(SNV, 7, "AF=0.5;NEW=1"), "INFO 'NEW' is not declared"),
        (with_field(SNV, 8, "DP"), "must start with GT"),
        (with_field(SNV, 9, "0|2"), "sample S1 has the unusable genotype '0|2'"),
        (with_field(SNV, 10, "0|1:12"), "sample S2"),
        (with_field(SNV, 10, ""), "sample S2"),
    ],
)
def test_bad_record_is_rejected_with_its_line(tmp_path: Path, record: str, message: str) -> None:
    with pytest.raises(InvalidVcf) as caught:
        check_vcf(write_vcf(tmp_path, record), REGION)
    assert any(p.startswith("line 8: ") and message in p for p in caught.value.problems)


@pytest.mark.parametrize(
    ("records", "message"),
    [
        ((DELETION, SNV), "not sorted"),
        ((SNV, SNV), "repeats the variant"),
        ((), "no records"),
    ],
)
def test_bad_record_set_is_rejected(tmp_path: Path, records: tuple[str, ...], message: str) -> None:
    with pytest.raises(InvalidVcf, match=message):
        check_vcf(write_vcf(tmp_path, *records), REGION)


def test_two_alleles_at_one_position_are_allowed(tmp_path: Path) -> None:
    other = with_field(SNV, 4, "T")
    assert check_vcf(write_vcf(tmp_path, SNV, other), REGION).record_count == 2


@pytest.mark.parametrize(
    ("header", "message"),
    [
        (replaced("VCFv4.2", "VCFv3.3"), "fileformat"),
        (replaced("length=50818468", "length=51304566"), "wrong genome build"),
        (replaced("ID=chr22,", "ID=22,"), "does not declare contig chr22"),
        (replaced("\tFORMAT\tS1\tS2", ""), "at least one sample"),
        (replaced("S1\tS2", "S1\tS1"), "unique"),
        (HEADER[:-1], "data before the #CHROM line"),
    ],
)
def test_bad_header_is_rejected(tmp_path: Path, header: list[str], message: str) -> None:
    with pytest.raises(InvalidVcf, match=message):
        check_vcf(write_vcf(tmp_path, SNV, header=header), REGION)


@pytest.mark.parametrize(("content", "message"), [(b"", "empty"), (b"hello\n", "fileformat")])
def test_not_a_vcf(tmp_path: Path, content: bytes, message: str) -> None:
    path = tmp_path / "input.vcf"
    path.write_bytes(content)
    with pytest.raises(InvalidVcf, match=message):
        check_vcf(path, REGION)


def test_cut_off_file_is_rejected(tmp_path: Path) -> None:
    path = write_vcf(tmp_path, SNV, DELETION)
    path.write_bytes(path.read_bytes()[:-1])
    with pytest.raises(InvalidVcf, match="looks cut off"):
        check_vcf(path, REGION)


def test_problem_list_is_capped(tmp_path: Path) -> None:
    bad = [with_field(SNV, 0, "chr1")] * 100
    with pytest.raises(InvalidVcf) as caught:
        check_vcf(write_vcf(tmp_path, *bad), REGION)
    assert len(caught.value.problems) == MAX_PROBLEMS + 1


def compressed(tmp_path: Path, data: bytes) -> Path:
    path = tmp_path / "input.vcf.gz"
    path.write_bytes(data)
    return path


def test_compressed_input(tmp_path: Path) -> None:
    # One gzip member followed by the empty BGZF block, which is how bgzip files end.
    data = gzip.compress(write_vcf(tmp_path, SNV).read_bytes()) + BGZF_EOF
    assert count_records(compressed(tmp_path, data)) == 1
    assert check_vcf(compressed(tmp_path, data), REGION).record_count == 1


@pytest.mark.parametrize(
    "data",
    [
        gzip.compress(b"##fileformat=VCFv4.2\n"),  # complete gzip, but no BGZF end marker
        gzip.compress(b"##fileformat=VCFv4.2\n")[:-5] + BGZF_EOF,  # damaged inside
        b"not compressed at all" + BGZF_EOF,
        b"",
    ],
)
def test_damaged_compressed_input(tmp_path: Path, data: bytes) -> None:
    with pytest.raises(PipelineError, match=r"bgzip|cannot read"):
        check_vcf(compressed(tmp_path, data), REGION)


def run_vcf_rule(tmp_path: Path, vcf: Path, commands: list[list[str]], fail: bool) -> int:
    def bcftools(command: Sequence[str]) -> str:
        commands.append(list(command))
        if fail:
            raise PipelineError("bcftools failed with exit code 255: broken")
        return ""

    arguments = ["--config", str(CONFIG_PATH), "--vcf", str(vcf)]
    return vcf_main([*arguments, "--report", str(tmp_path / "out/vcf.json")], run=bcftools)


def test_vcf_rule_writes_a_report(tmp_path: Path) -> None:
    commands: list[list[str]] = []
    assert run_vcf_rule(tmp_path, VCF, commands, fail=False) == 0
    report = json.loads((tmp_path / "out/vcf.json").read_text(encoding="utf-8"))
    assert (report["record_count"], report["bcftools_parse"]) == (282, "passed")
    assert report["input_sha256"].startswith("00bba610")
    assert commands[0][:2] == ["bcftools", "view"]


@pytest.mark.parametrize("fail", [True, False])
def test_vcf_rule_fails_without_a_report(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], fail: bool
) -> None:
    # Either bcftools rejects a file that passed the checks, or the checks reject it first.
    vcf = VCF if fail else write_vcf(tmp_path, with_field(SNV, 4, "G,T"))
    commands: list[list[str]] = []
    assert run_vcf_rule(tmp_path, vcf, commands, fail=fail) == 1
    assert not (tmp_path / "out/vcf.json").exists()
    assert len(commands) == (1 if fail else 0)
    assert "error:" in capsys.readouterr().err


def table_lines() -> list[str]:
    return TABLE.read_text(encoding="utf-8").splitlines()


def write_table(tmp_path: Path, lines: Sequence[str]) -> Path:
    path = tmp_path / "samples.txt"
    path.write_bytes("".join(f"{line}\n" for line in lines).encode())
    return path


def test_fixture_table_matches() -> None:
    report = validate_samples(VCF, TABLE)
    assert report["sample_count"] == 7
    assert report["parent_references_not_in_table"] == 0
    assert report["sex_counts"] == {"1": 4, "2": 3}


def test_unlisted_parent_is_counted_not_rejected(tmp_path: Path) -> None:
    lines = [line.replace("HG00403 0 0", "HG00403 HG99999 0") for line in table_lines()]
    report = validate_samples(VCF, write_table(tmp_path, lines))
    assert report["parent_references_not_in_table"] == 1


EXTRA_ROW = "X1 HG99999 0 0 1 CEU EUR"


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda lines: lines[:-1], "in the VCF but not in the table: NA12892"),
        (lambda lines: [*lines, EXTRA_ROW], "in the table but not in the VCF: HG99999"),
        (lambda lines: [*lines, lines[-1]], "more than once"),
        (lambda lines: [*lines[:-1], lines[-1].replace(" 2 CEU", " CEU")], "a value is missing"),
        (lambda lines: [*lines[:-1], lines[-1].replace(" 2 CEU", " F CEU")], "Sex 'F'"),
        (lambda lines: lines[1:], "must start with the columns"),
        (lambda lines: lines[:1], "no samples"),
        (lambda lines: [], "must start with the columns"),
    ],
)
def test_sample_table_problems(tmp_path: Path, change: object, message: str) -> None:
    assert callable(change)
    table = write_table(tmp_path, change(table_lines()))
    with pytest.raises(PipelineError, match=message):
        validate_samples(VCF, table)


@pytest.mark.parametrize(("table", "expected"), [(TABLE, 0), (None, 1)])
def test_samples_rule_exit_code(tmp_path: Path, table: Path | None, expected: int) -> None:
    report = tmp_path / "samples.json"
    arguments = ["--vcf", str(VCF), "--samples", str(table or tmp_path / "absent.txt")]
    assert samples_main([*arguments, "--report", str(report)]) == expected
    assert report.exists() == (expected == 0)


# ------------------------------------------------ missing and empty input files


def clean_failure(code: int, capsys: pytest.CaptureFixture[str]) -> str:
    """The rule said why in one `error:` line (no traceback) and returned 1."""
    error = capsys.readouterr().err
    assert code == 1 and error.startswith("error: ") and "Traceback" not in error
    return error


def unusable(tmp_path: Path, content: bytes | None) -> Path:
    """A file that does not exist (None) or is empty (b"")."""
    path = tmp_path / "unusable.txt"
    if content is not None:
        path.write_bytes(content)
    return path


MISSING_OR_EMPTY = pytest.mark.parametrize("content", [None, b""], ids=["missing", "empty"])


@MISSING_OR_EMPTY
def test_vcf_rule_stops_on_a_missing_or_empty_vcf(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], content: bytes | None
) -> None:
    commands: list[list[str]] = []
    code = run_vcf_rule(tmp_path, unusable(tmp_path, content), commands, fail=False)
    error = clean_failure(code, capsys)
    assert ("unusable.txt" in error) == (content is None)
    assert not (tmp_path / "out/vcf.json").exists() and commands == []


@MISSING_OR_EMPTY
def test_vcf_rule_stops_on_a_missing_or_empty_config(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], content: bytes | None
) -> None:
    report = tmp_path / "out/vcf.json"
    arguments = ["--config", str(unusable(tmp_path, content)), "--vcf", str(VCF)]
    code = vcf_main([*arguments, "--report", str(report)], run=lambda command: "")
    clean_failure(code, capsys)
    assert not report.exists()


@MISSING_OR_EMPTY
@pytest.mark.parametrize("broken", ["vcf", "table"])
def test_samples_rule_stops_on_a_missing_or_empty_input(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], broken: str, content: bytes | None
) -> None:
    inputs = {"vcf": VCF, "table": TABLE} | {broken: unusable(tmp_path, content)}
    report = tmp_path / "samples.json"
    arguments = ["--vcf", str(inputs["vcf"]), "--samples", str(inputs["table"])]
    clean_failure(samples_main([*arguments, "--report", str(report)]), capsys)
    assert not report.exists()
