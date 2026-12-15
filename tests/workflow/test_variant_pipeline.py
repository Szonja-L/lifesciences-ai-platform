"""The variant pipeline run for real, with Snakemake and bcftools, on the committed fixture.

Needs the environment of pipelines/variant_annotation/workflow/envs/snakemake.yaml (Linux
or WSL2). Skipped elsewhere; REQUIRE_PIPELINE=1, set in CI, turns the skip into a failure.
From the repository root:

    pytest --noconftest tests/workflow/test_variant_pipeline.py

`--noconftest` because tests/conftest.py needs the web application's packages.
"""

import gzip
import hashlib
import json
import os
import shutil
import subprocess
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml

from output_hashes import OUTPUTS, content_hash, differences, hash_outputs, parse_hashes
from pipeline_io import vcf_lines
from summary_tables import read_tsv

ROOT = Path(__file__).resolve().parents[2]
PIPELINE = ROOT / "pipelines/variant_annotation"
SNAKEFILE = PIPELINE / "workflow/Snakefile"
FIXTURES = ROOT / "tests/fixtures/variants"
VCF = FIXTURES / "chr22_30300000_30399999.7samples.vcf"
TABLE = FIXTURES / "7samples_ped_population.txt"
EXPECTED = FIXTURES / "expected_outputs.sha256"
FASTA = FIXTURES / "reference/Homo_sapiens.GRCh38.dna.chromosome.22.fixture.fa.gz"
GFF = FIXTURES / "reference/Homo_sapiens.GRCh38.116.chromosome.22.fixture.gff3"
TABLES = (
    "tables/qc_counts.tsv",
    "tables/filter_steps.tsv",
    "tables/consequences.tsv",
    "tables/consequences_per_gene.tsv",
)
# Per rule: what it reads from earlier rules and what it writes, below the results folder.
# Indexes (.tbi) are written next to their VCF and are not listed. The Snakefile is the
# source of truth; test_rule_files_cover_every_output keeps this table from drifting.
RULE_FILES: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "validate_vcf": ((), ("validation/vcf.json",)),
    "validate_samples": ((), ("validation/samples.json",)),
    "qc_stats_input": (
        ("validation/vcf.json", "validation/samples.json"),
        ("qc/input.stats.txt",),
    ),
    "filter_variants": (
        ("validation/vcf.json", "validation/samples.json"),
        ("filtered/filtered.vcf.gz", "filtered/structural.vcf.gz", "filtered/filter_report.json"),
    ),
    "qc_stats_filtered": (
        ("filtered/filtered.vcf.gz", "filtered/filter_report.json"),
        ("qc/filtered.stats.txt",),
    ),
    "annotate_variants": (
        ("filtered/filtered.vcf.gz",),
        ("annotated/annotated.vcf.gz", "annotated/annotation_report.json"),
    ),
    "summary_tables": (
        (
            "qc/input.stats.txt",
            "qc/filtered.stats.txt",
            "filtered/filter_report.json",
            "annotated/annotation_report.json",
            "annotated/annotated.vcf.gz",
        ),
        TABLES,
    ),
    "provenance_manifest": (
        (
            "validation/vcf.json",
            "validation/samples.json",
            "annotated/annotated.vcf.gz",
            "annotated/annotation_report.json",
        ),
        ("provenance/manifest.json",),
    ),
    "html_report": (
        (
            *TABLES,
            "provenance/manifest.json",
            "validation/samples.json",
            "filtered/filter_report.json",
            "annotated/annotation_report.json",
        ),
        ("report/report.html",),
    ),
}
RULES = (
    "validate_vcf",
    "validate_samples",
    "qc_stats_input",
    "filter_variants",
    "annotate_variants",
    "summary_tables",
    "provenance_manifest",
    "html_report",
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
    gff: Path = GFF,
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
        f"reference_gff={gff}",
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


def test_fixture_run_passes_no_download_records_to_the_manifest(tmp_path: Path) -> None:
    output = succeeded(snakemake(tmp_path / "results", "--dry-run", "--printshellcmds"))
    assert "provenance_manifest.py" in output and "-record" not in output


def test_default_input_gives_the_manifest_both_download_records(tmp_path: Path) -> None:
    # The downloaded files are made up: a dry run only needs them to exist. They live in a
    # folder below data/raw/, which git ignores, and are removed afterwards.
    data = ROOT / "data/raw" / f"_dry_run_{uuid.uuid4().hex[:8]}"
    config: dict[str, Any] = yaml.safe_load(
        (PIPELINE / "config/config.yaml").read_text(encoding="utf-8")
    )
    config["output_dir"] = config["annotation"]["output_dir"] = data.relative_to(ROOT).as_posix()
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(config), encoding="utf-8")
    slug = "chr22_30000000_30500000"
    release = config["annotation"]["ensembl_release"]
    files = [
        data / slug / f"{slug}.vcf.gz",
        data / slug / config["dataset"]["sample_metadata"]["file"],
        data / slug / "provenance.json",
        data / f"ensembl-{release}" / Path(config["annotation"]["fasta"]["path"]).name,
        data / f"ensembl-{release}" / Path(config["annotation"]["gff3"]["path"]).name,
        data / f"ensembl-{release}" / "provenance.json",
    ]
    try:
        for file in files:
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(b"made up")
        command = [
            "snakemake", "--snakefile", str(SNAKEFILE), "--directory", str(PIPELINE),
            "--sdm", "conda", "--cores", "2", "--dry-run", "--printshellcmds",
            "--config", f"pipeline_config={path}", f"results_dir={tmp_path / 'results'}",
        ]  # fmt: skip
        result = subprocess.run(
            command, cwd=ROOT, capture_output=True, text=True, timeout=300, check=False
        )
    finally:
        shutil.rmtree(data, ignore_errors=True)
    output = succeeded(result)
    assert f"--download-record ../../data/raw/{data.name}/{slug}/provenance.json" in output
    assert (
        f"--reference-record ../../data/raw/{data.name}/ensembl-{release}/provenance.json" in output
    )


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


def test_fixture_tables_agree_with_the_reports(fixture_run: Path) -> None:
    tables = fixture_run / "tables"
    annotation = json.loads(
        (fixture_run / "annotated/annotation_report.json").read_text(encoding="utf-8")
    )
    qc = {row[0]: row[1:] for row in read_tsv(tables / "qc_counts.tsv")[1]}
    assert qc["number of samples"] == ["7", "7"]
    assert qc["number of records"] == ["282", "277"]
    steps = read_tsv(tables / "filter_steps.tsv")[1]
    assert (steps[0][3], steps[-1][3]) == ("282", "277")
    assert [row[2] for row in steps[1:-1]] == ["0", "5", "0", "0"]
    terms = {term: int(n) for term, n in read_tsv(tables / "consequences.tsv")[1]}
    assert terms == annotation["records_per_consequence"]
    per_gene = read_tsv(tables / "consequences_per_gene.tsv")[1]
    assert {gene for gene, _, _ in per_gene} == set(annotation["records_per_gene"])
    for gene, records in annotation["records_per_gene"].items():
        counts = [int(n) for g, _, n in per_gene if g == gene]
        assert max(counts) <= records <= sum(counts)


def test_fixture_manifest_says_what_it_does_not_know(fixture_run: Path) -> None:
    text = (fixture_run / "provenance/manifest.json").read_text(encoding="utf-8")
    manifest = json.loads(text)
    assert manifest["download"]["available"] is False
    assert manifest["download"]["retrieved_at"] is None
    assert manifest["reference"]["download"]["available"] is False
    assert manifest["reference"]["fasta"]["matches_pinned_release_file"] is False
    assert manifest["input_vcf"]["file_name"] == VCF.name
    assert manifest["input_vcf"]["sha256"] == hashlib.sha256(VCF.read_bytes()).hexdigest()
    config = PIPELINE / "config/config.yaml"
    assert (
        manifest["parameters"]["config_sha256"] == hashlib.sha256(config.read_bytes()).hexdigest()
    )
    assert manifest["tool_versions"]["bcftools"] == "1.25"
    assert str(ROOT) not in text and str(fixture_run) not in text


def test_fixture_report_is_labelled_and_complete(fixture_run: Path) -> None:
    html = (fixture_run / "report/report.html").read_text(encoding="utf-8")
    assert "Research and educational use only." in html.split("<h1>")[0]
    assert "No download record." in html
    for gene in ("TBC1D10A", "SF3A1", "CCDC157", "RNF215", "SEC14L2"):
        assert gene in html
    assert "277" in html and VCF.name in html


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


# ----------------------------------------------------------------- one rule at a time


def snakemake_rule(
    results: Path, rule: str, *, vcf: Path = VCF, gff: Path = GFF
) -> subprocess.CompletedProcess[str]:
    """Run one rule and nothing else; whatever it needs must already be in `results`."""
    outputs = RULE_FILES[rule][1]
    targets = [os.path.relpath(results / name, PIPELINE) for name in outputs]
    return snakemake(results, *targets, "--allowed-rules", rule, vcf=vcf, gff=gff)


def stage(source: Path, results: Path, names: tuple[str, ...]) -> None:
    """Copy the files a rule reads from a finished run into a fresh results folder."""
    for name in names:
        (results / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source / name, results / name)


def test_rule_files_cover_every_output() -> None:
    assert {name for _, written in RULE_FILES.values() for name in written} == set(OUTPUTS)
    assert set(RULE_FILES) == {*RULES, "qc_stats_filtered"}


@pytest.mark.parametrize("rule", list(RULE_FILES))
def test_rule_alone_reproduces_its_hashes(rule: str, fixture_run: Path, tmp_path: Path) -> None:
    read, written = RULE_FILES[rule]
    results = tmp_path / "results"
    stage(fixture_run, results, read)
    output = succeeded(snakemake_rule(results, rule))
    assert f"rule {rule}:" in output
    expected = parse_hashes(EXPECTED.read_text(encoding="utf-8"))
    assert {name: content_hash(results / name) for name in written} == {
        name: expected[name] for name in written
    }
    # Only what the rule declares: nothing else appeared next to the staged files.
    found = {p.relative_to(results).as_posix() for p in results.rglob("*") if p.is_file()}
    assert {name for name in found if not name.endswith(".tbi")} == {*read, *written}


@pytest.mark.parametrize("rule", ["qc_stats_input", "qc_stats_filtered"])
def test_qc_stats_stops_on_an_empty_vcf_and_leaves_no_report(
    rule: str, fixture_run: Path, tmp_path: Path
) -> None:
    # These two rules are one bcftools command in the Snakefile, with no script to test.
    read, written = RULE_FILES[rule]
    results = tmp_path / "results"
    stage(fixture_run, results, read)
    empty = tmp_path / "empty.vcf"
    empty.write_bytes(b"")
    if rule == "qc_stats_input":
        failed(snakemake_rule(results, rule, vcf=empty))
    else:
        (results / "filtered/filtered.vcf.gz").write_bytes(b"")
        failed(snakemake_rule(results, rule))
    assert not (results / written[0]).exists()


@pytest.mark.parametrize(
    ("rule", "empty_input", "message"),
    [
        ("filter_variants", "vcf", "bcftools failed with exit code"),  # bcftools refuses it
        ("annotate_variants", "filtered", "not a complete bgzip file"),  # the script does first
        ("annotate_variants", "gff", "bcftools failed with exit code"),
    ],
)
def test_bcftools_rules_stop_on_an_empty_input(
    rule: str, empty_input: str, message: str, fixture_run: Path, tmp_path: Path
) -> None:
    # Whoever notices, the rule says why and leaves nothing behind.
    read, written = RULE_FILES[rule]
    results = tmp_path / "results"
    stage(fixture_run, results, read)
    empty = tmp_path / "empty.file"
    empty.write_bytes(b"")
    if empty_input == "filtered":
        (results / "filtered/filtered.vcf.gz").write_bytes(b"")
    output = failed(
        snakemake_rule(
            results,
            rule,
            vcf=empty if empty_input == "vcf" else VCF,
            gff=empty if empty_input == "gff" else GFF,
        )
    )
    assert message in output
    assert not any((results / name).exists() for name in written)
