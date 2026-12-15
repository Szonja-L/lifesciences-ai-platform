"""The variant pipeline run for real, with Snakemake and bcftools, on the committed fixture.

Needs the environment of pipelines/variant_annotation/workflow/envs/snakemake.yaml (Linux
or WSL2). Skipped elsewhere; REQUIRE_PIPELINE=1, set in CI, turns the skip into a failure.
From the repository root:

    pytest --noconftest tests/workflow/test_variant_pipeline.py

`--noconftest` because tests/conftest.py needs the web application's packages.
"""

import gzip
import json
import os
import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml

from output_hashes import differences, hash_outputs, parse_hashes
from pipeline_io import vcf_lines

ROOT = Path(__file__).resolve().parents[2]
PIPELINE = ROOT / "pipelines/variant_annotation"
SNAKEFILE = PIPELINE / "workflow/Snakefile"
FIXTURES = ROOT / "tests/fixtures/variants"
VCF = FIXTURES / "chr22_30300000_30399999.7samples.vcf"
TABLE = FIXTURES / "7samples_ped_population.txt"
EXPECTED = FIXTURES / "expected_outputs.sha256"
FASTA = FIXTURES / "reference/Homo_sapiens.GRCh38.dna.chromosome.22.fixture.fa.gz"
GFF = FIXTURES / "reference/Homo_sapiens.GRCh38.116.chromosome.22.fixture.gff3"
RULES = (
    "validate_vcf",
    "validate_samples",
    "qc_stats_input",
    "filter_variants",
    "annotate_variants",
)


@pytest.fixture(scope="module", autouse=True)
def snakemake_available() -> None:
    if shutil.which("snakemake") is None:
        reason = "snakemake is not on PATH (workflow/envs/snakemake.yaml, Linux or WSL2)"
        if os.environ.get("REQUIRE_PIPELINE") == "1":
            pytest.fail(f"REQUIRE_PIPELINE=1 but {reason}")
        pytest.skip(reason)


def snakemake(
    results: Path,
    *options: str,
    vcf: Path = VCF,
    table: Path = TABLE,
    fasta: Path = FASTA,
    extra: tuple[str, ...] = (),
) -> subprocess.CompletedProcess[str]:
    command = [
        "snakemake",
        "--snakefile",
        str(SNAKEFILE),
        "--directory",
        str(PIPELINE),  # where .snakemake/ and its logs go, a folder git ignores
        "--sdm",
        "conda",
        "--cores",
        "2",
        *options,
        "--config",
        f"input_vcf={vcf}",
        f"sample_table={table}",
        f"reference_fasta={fasta}",
        f"reference_gff={GFF}",
        f"results_dir={results}",
        *extra,
    ]
    return subprocess.run(
        command, cwd=ROOT, capture_output=True, text=True, timeout=900, check=False
    )


def succeeded(result: subprocess.CompletedProcess[str]) -> str:
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout + result.stderr


def failed(result: subprocess.CompletedProcess[str]) -> str:
    assert result.returncode != 0, result.stdout + result.stderr
    return result.stdout + result.stderr


def config_with(tmp_path: Path, **filters: object) -> str:
    """A `--config` entry pointing at the committed config with other filter settings."""
    data: dict[str, Any] = yaml.safe_load(
        (PIPELINE / "config/config.yaml").read_text(encoding="utf-8")
    )
    data["filters"] |= filters
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return f"pipeline_config={path}"


def filter_report(results: Path) -> dict[str, Any]:
    report: dict[str, Any] = json.loads(
        (results / "filtered/filter_report.json").read_text(encoding="utf-8")
    )
    return report


def variants(path: Path) -> list[list[str]]:
    return [line.split("\t") for line in vcf_lines(path) if not line.startswith("#")]


def test_dry_run_plans_every_rule_and_writes_nothing(tmp_path: Path) -> None:
    output = succeeded(snakemake(tmp_path / "results", "--dry-run"))
    for rule in (*RULES, "qc_stats_filtered"):
        assert rule in output
    assert not (tmp_path / "results").exists()


@pytest.mark.parametrize(
    ("setting", "message"),
    [
        ({"panel_allele_frequency": {"min": 0.9, "max": 0.1}}, "min is greater than max"),
        ({"allowed_filter_values": []}, "allowed_filter_values"),
    ],
)
def test_dry_run_rejects_bad_filter_settings(
    tmp_path: Path, setting: dict[str, object], message: str
) -> None:
    entry = config_with(tmp_path, **setting)
    assert message in failed(snakemake(tmp_path / "results", "--dry-run", extra=(entry,)))


def test_unknown_config_key_is_rejected(tmp_path: Path) -> None:
    result = snakemake(tmp_path / "results", "--dry-run", extra=("input_vfc=x.vcf",))
    assert "unknown --config key(s): input_vfc" in failed(result)


@pytest.fixture(scope="module")
def fixture_run(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    results = tmp_path_factory.mktemp("fixture") / "results"
    succeeded(snakemake(results))
    yield results


def test_fixture_filter_counts(fixture_run: Path) -> None:
    report = filter_report(fixture_run)
    assert (report["input_records"], report["kept_records"]) == (282, 277)
    assert report["structural_records_set_aside"] == 5
    assert [step["removed"] for step in report["steps"]] == [0, 5, 0, 0]
    kept = variants(fixture_run / "filtered/filtered.vcf.gz")
    aside = variants(fixture_run / "filtered/structural.vcf.gz")
    assert not any("SVTYPE=" in record[7] for record in kept)
    assert all("SVTYPE=" in record[7] for record in aside)
    # Nothing lost and nothing counted twice.
    keys = [(r[0], r[1], r[3], r[4]) for r in [*kept, *aside]]
    assert sorted(keys) == sorted((r[0], r[1], r[3], r[4]) for r in variants(VCF))


def test_fixture_annotation(fixture_run: Path) -> None:
    report = json.loads(
        (fixture_run / "annotated/annotation_report.json").read_text(encoding="utf-8")
    )
    assert report["input_records"] == 277
    assert report["records_with_consequence"] + report["records_without_consequence"] == 277
    assert report["ensembl_release"] == 116
    assert set(report["records_per_gene"]) == {"TBC1D10A", "SF3A1", "CCDC157", "RNF215", "SEC14L2"}
    assert {"missense", "synonymous", "intron"} <= set(report["records_per_consequence"])
    annotated = variants(fixture_run / "annotated/annotated.vcf.gz")
    filtered = variants(fixture_run / "filtered/filtered.vcf.gz")
    # csq adds INFO/BCSQ and changes nothing else: same records, same genotypes.
    assert [r[:7] + r[8:] for r in annotated] == [r[:7] + r[8:] for r in filtered]
    with_tag = sum("BCSQ=" in r[7] for r in annotated)
    assert with_tag == report["records_with_consequence"]


def test_outputs_match_the_committed_hashes(fixture_run: Path) -> None:
    expected = parse_hashes(EXPECTED.read_text(encoding="utf-8"))
    assert differences(expected, hash_outputs(fixture_run)) == []


def test_second_run_gives_identical_outputs(fixture_run: Path, tmp_path: Path) -> None:
    succeeded(snakemake(tmp_path / "again"))
    assert hash_outputs(tmp_path / "again") == hash_outputs(fixture_run)


def test_frequency_bounds_with_real_bcftools(tmp_path: Path) -> None:
    # Both bounds equal a value in the fixture, so this also shows that equal values stay.
    low, high = 0.067614, 0.984385
    entry = config_with(tmp_path, panel_allele_frequency={"min": low, "max": high})
    succeeded(snakemake(tmp_path / "results", extra=(entry,)))

    def frequency(record: list[str]) -> float:
        return float(dict(item.partition("=")[::2] for item in record[7].split(";"))["AF"])

    sequence = [r for r in variants(VCF) if "SVTYPE=" not in r[7]]
    expected = [r[:5] for r in sequence if low <= frequency(r) <= high]
    assert {low, high} <= {frequency(r) for r in sequence}
    assert [r[:5] for r in variants(tmp_path / "results/filtered/filtered.vcf.gz")] == expected
    report = filter_report(tmp_path / "results")
    assert [step["removed"] for step in report["steps"]][2:] == [
        sum(frequency(r) < low for r in sequence),
        sum(frequency(r) > high for r in sequence),
    ]


def test_filtering_everything_away_fails(tmp_path: Path) -> None:
    # The released call set has "." in FILTER on every record.
    entry = config_with(tmp_path, allowed_filter_values=["PASS"])
    output = failed(snakemake(tmp_path / "results", extra=(entry,)))
    assert "no records are left after filtering" in output
    assert not (tmp_path / "results/filtered/filtered.vcf.gz").exists()


def test_sample_mismatch_stops_the_pipeline(tmp_path: Path) -> None:
    table = tmp_path / "samples.txt"
    table.write_bytes(b"".join(TABLE.read_bytes().splitlines(keepends=True)[:-1]))
    output = failed(snakemake(tmp_path / "results", table=table))
    assert "in the VCF but not in the table: NA12892" in output
    assert not (tmp_path / "results/filtered/filtered.vcf.gz").exists()


def test_bad_vcf_stops_the_pipeline(tmp_path: Path) -> None:
    vcf = tmp_path / "bad.vcf"
    vcf.write_bytes(VCF.read_bytes()[:-40])  # cut off inside the last record
    output = failed(snakemake(tmp_path / "results", vcf=vcf))
    assert "the VCF is invalid" in output and "looks cut off" in output
    assert not (tmp_path / "results/qc/input.stats.txt").exists()


def test_reference_that_does_not_match_stops_annotation(tmp_path: Path) -> None:
    # Swapping bases stands in for a reference of another genome build.
    text = gzip.decompress(FASTA.read_bytes()).decode("ascii")
    header, _, body = text.partition("\n")
    swapped = tmp_path / "swapped.fa.gz"
    swapped.write_bytes(
        gzip.compress(f"{header}\n{body.translate(str.maketrans('ACGT', 'CATG'))}".encode())
    )
    output = failed(snakemake(tmp_path / "results", fasta=swapped))
    assert "does not match the VCF REF allele" in output
    assert not (tmp_path / "results/annotated/annotated.vcf.gz").exists()
