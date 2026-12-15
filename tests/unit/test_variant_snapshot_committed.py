"""The committed VEP snapshot: intact, within its limits, and carrying nothing but variants."""

import hashlib
import re
from pathlib import Path
from typing import Any

import pytest

import vep_snapshot as snap

ROOT = Path(__file__).resolve().parents[2]
SNAPSHOT = ROOT / "evaluation" / "variant_pipeline" / "v1" / "vep_snapshot"
FIXTURE = ROOT / "tests" / "fixtures" / "variants" / "chr22_30300000_30399999.7samples.vcf"
FOUR_FIELDS = re.compile(r"^22 \d+ \. [ACGTN]+ [ACGTN]+ \. \. \.$")


@pytest.fixture(scope="module")
def manifest() -> dict[str, Any]:
    return snap.verify_snapshot(SNAPSHOT)


def sent_lines() -> list[str]:
    lines: list[str] = []
    for path in sorted((SNAPSHOT / "requests").glob("*.json.gz")):
        entry = snap.read_entry(path)
        if entry["status"] == 200:
            assert len(entry["request"]["variants"]) <= snap.BATCH_SIZE
            lines += entry["request"]["variants"]
    return lines


def test_every_file_matches_the_manifest(manifest: dict[str, Any]) -> None:
    assert manifest["files"]


def test_the_release_was_the_pinned_one_before_and_after_the_calls(
    manifest: dict[str, Any],
) -> None:
    before, after = manifest["ensembl_before"], manifest["ensembl_after"]
    assert before == after
    assert before["data_releases"] == [manifest["expected_ensembl_release"]]
    assert before["software_release"] == manifest["expected_ensembl_release"]


def test_the_snapshot_is_small_enough_to_commit(manifest: dict[str, Any]) -> None:
    assert manifest["total_bytes"] < 5_000_000  # ADR 0026


def test_only_chrom_pos_ref_and_alt_were_sent() -> None:
    lines = sent_lines()
    assert lines
    assert all(FOUR_FIELDS.match(line) for line in lines)


def test_the_variants_sent_are_the_ones_the_manifest_hashes(manifest: dict[str, Any]) -> None:
    lines = sorted(
        set(sent_lines()) | set(manifest["variants_rejected_by_vep"]),
        key=lambda line: (int(line.split()[1]), line.split()[3], line.split()[4]),
    )
    digest = hashlib.sha256(("\n".join(lines) + "\n").encode("utf-8")).hexdigest()
    assert digest == manifest["variants_sha256"]
    assert len(lines) == manifest["variants"]


def test_every_non_structural_record_of_the_ci_fixture_is_in_the_snapshot() -> None:
    sent = set(sent_lines())
    wanted = {
        f"22 {fields[1]} . {fields[3]} {fields[4]} . . ."
        for fields in (
            line.rstrip("\r\n").split("\t")
            for line in FIXTURE.read_text(encoding="utf-8").splitlines()
            if not line.startswith("#")
        )
        if "SVTYPE=" not in fields[7]
    }
    assert len(wanted) == 277  # the filtered fixture records (ADR 0022)
    assert wanted <= sent
