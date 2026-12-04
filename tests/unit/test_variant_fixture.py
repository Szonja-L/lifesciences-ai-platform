"""The committed variant fixture is what its README says it is.

Later pipeline tests rely on these properties, so a changed or damaged file fails here
with a clear reason.
"""

import hashlib
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import pytest

from variant_config import load_config

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "variants"
VCF = FIXTURES / "chr22_30300000_30399999.7samples.vcf"
TABLE = FIXTURES / "7samples_ped_population.txt"
README = (FIXTURES / "README.md").read_text(encoding="utf-8")
SAMPLES = ["NA12878", "NA12891", "NA12892", "HG01879", "HG00551", "HG00403", "HG01583"]


@dataclass(frozen=True)
class Record:
    contig: str
    pos: int
    ref: str
    alt: str
    filter: str
    info: dict[str, str]
    format: str
    genotypes: list[str]


@pytest.fixture(scope="module")
def lines() -> list[str]:
    return VCF.read_text(encoding="utf-8").splitlines()


@pytest.fixture(scope="module")
def records(lines: list[str]) -> list[Record]:
    found = []
    for line in lines:
        if line.startswith("#"):
            continue
        fields = line.split("\t")
        info = dict(item.partition("=")[::2] for item in fields[7].split(";"))
        found.append(
            Record(
                fields[0], int(fields[1]), fields[3], fields[4], fields[6], info,
                fields[8], fields[9:],
            )
        )  # fmt: skip
    return found


@pytest.mark.parametrize("path", [VCF, TABLE])
def test_files_match_the_readme_checksums(path: Path) -> None:
    assert hashlib.sha256(path.read_bytes()).hexdigest() in README


def test_readme_names_the_source() -> None:
    dataset = load_config(ROOT / "pipelines/variant_annotation/config/config.yaml").dataset
    assert dataset.vcf.name in README
    assert dataset.vcf.md5 in README
    assert dataset.sample_metadata.sha256 in README
    assert "not synthetic" in README


def test_fixture_stays_small() -> None:
    assert VCF.stat().st_size < 500_000


def test_header(lines: list[str]) -> None:
    assert lines[0] == "##fileformat=VCFv4.2"
    columns = next(line for line in lines if line.startswith("#CHROM")).split("\t")
    assert columns[9:] == SAMPLES
    # --no-version: no tool timestamp that would change on every rebuild.
    assert not any(line.startswith("##bcftools") for line in lines)


def test_records_lie_in_the_window_and_inside_the_configured_region(
    records: list[Record],
) -> None:
    region = load_config(ROOT / "pipelines/variant_annotation/config/config.yaml").region
    assert len(records) == 282
    assert all(r.contig == region.contig for r in records)
    assert all(30_300_000 <= r.pos <= 30_399_999 for r in records)
    assert region.start <= 30_300_000 and region.end >= 30_399_999
    assert [r.pos for r in records] == sorted(r.pos for r in records)


def test_genotypes_are_phased_diploid_and_complete(records: list[Record]) -> None:
    assert {r.format for r in records} == {"GT"}
    assert {r.filter for r in records} == {"."}
    assert {g for r in records for g in r.genotypes} <= {"0|0", "0|1", "1|0", "1|1"}
    assert all(len(r.genotypes) == len(SAMPLES) for r in records)


def test_every_record_is_carried_or_structural(records: list[Record]) -> None:
    assert all("SVTYPE" in r.info or any("1" in g for g in r.genotypes) for r in records)


def test_structural_variants_are_present_for_filter_tests(records: list[Record]) -> None:
    structural = [r for r in records if "SVTYPE" in r.info]
    assert Counter(r.info["SVTYPE"] for r in structural) == {"DEL": 3, "INS": 1, "DUP": 1}
    assert all(r.alt.startswith("<") for r in structural)
    assert not any(r.alt.startswith("<") for r in records if "SVTYPE" not in r.info)


def test_multiallelic_sites_are_split_rows(records: list[Record]) -> None:
    assert not any("," in r.alt for r in records)
    assert sum(count > 1 for count in Counter(r.pos for r in records).values()) == 15
    assert len({(r.contig, r.pos, r.ref, r.alt) for r in records}) == len(records)


def test_info_still_describes_the_full_panel(records: list[Record]) -> None:
    snvs = [r for r in records if "SVTYPE" not in r.info]
    assert {r.info["AN"] for r in snvs} == {"6404"}  # 3202 diploid samples


def test_sample_table_matches_the_vcf() -> None:
    header, *rows = [line.split() for line in TABLE.read_text(encoding="utf-8").splitlines()]
    assert header == [
        "FamilyID", "SampleID", "FatherID", "MotherID", "Sex", "Population", "Superpopulation",
    ]  # fmt: skip
    by_id = {row[1]: dict(zip(header, row, strict=True)) for row in rows}
    assert sorted(by_id) == sorted(SAMPLES)
    assert (by_id["NA12878"]["FatherID"], by_id["NA12878"]["MotherID"]) == ("NA12891", "NA12892")
    assert {row["Superpopulation"] for row in by_id.values()} == {
        "AFR", "AMR", "EAS", "EUR", "SAS",
    }  # fmt: skip
    assert {row["Sex"] for row in by_id.values()} == {"1", "2"}
