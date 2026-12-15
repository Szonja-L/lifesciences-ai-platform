"""The Ensembl reference: BSD checksums, the download (fake server) and the CI fixture cut.

Every sequence and gene model here is made up; the committed fixture is checked at the end.
"""

import copy
import gzip
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
import yaml

from download_reference import download_reference
from download_reference import main as download_main
from download_region import DownloadError, RemoteInfo
from make_reference_fixture import (
    FixtureError,
    Window,
    fixture_names,
    make_fixture,
    mask_fasta,
    parse_window,
    subset_gff,
)
from provenance import ChecksumError, bsd_sum, parse_bsd_checksums
from variant_config import PipelineConfig, load_config

ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = ROOT / "pipelines/variant_annotation/config/config.yaml"
FIXTURES = ROOT / "tests/fixtures/variants"
REFERENCE = FIXTURES / "reference"
NOW = datetime(2026, 12, 15, 5, 0, tzinfo=UTC)

FASTA_NAME = "Homo_sapiens.GRCh38.dna.chromosome.22.fa.gz"
GFF_NAME = "Homo_sapiens.GRCh38.116.chromosome.22.gff3.gz"
FASTA = gzip.compress(b">22 made up\nACGTNNNN\n", mtime=0)
GFF = gzip.compress(b"##gff-version 3\n", mtime=0)


# ------------------------------------------------------------------ BSD sum


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        # Reference values from GNU coreutils `sum` 9.4 (BSD algorithm) on Ubuntu 24.04.
        (b"hello\n", "36979 1"),
        (b"A" * 3000, "12414 3"),
        (b"", "0 0"),
    ],
)
def test_bsd_sum_matches_coreutils(tmp_path: Path, data: bytes, expected: str) -> None:
    path = tmp_path / "file"
    path.write_bytes(data)
    assert bsd_sum(path) == expected


def test_checksums_file_is_parsed() -> None:
    text = f"31309 11123 {FASTA_NAME}\n22786  6089 other.fa.gz\n\n"
    assert parse_bsd_checksums(text) == {FASTA_NAME: "31309 11123", "other.fa.gz": "22786 6089"}


@pytest.mark.parametrize(
    "text",
    ["", "<html>not found</html>\n", "abc 1 file\n", "1 2\n", "1 2 a\n3 4 a\n"],
)
def test_unusable_checksums_file_is_rejected(text: str) -> None:
    with pytest.raises(ChecksumError):
        parse_bsd_checksums(text)


# ------------------------------------------------------------------ download


def sums_of(data: bytes, tmp_path: Path) -> str:
    path = tmp_path / "sum-input"
    path.write_bytes(data)
    return bsd_sum(path)


class FakeRemote:
    """The Ensembl FTP site, by URL path below the release."""

    def __init__(self, tmp_path: Path) -> None:
        fasta_sum, gff_sum = sums_of(FASTA, tmp_path), sums_of(GFF, tmp_path)
        self.files: dict[str, bytes] = {
            f"fasta/homo_sapiens/dna/{FASTA_NAME}": FASTA,
            "fasta/homo_sapiens/dna/CHECKSUMS": f"{fasta_sum} {FASTA_NAME}\n".encode(),
            f"gff3/homo_sapiens/{GFF_NAME}": GFF,
            "gff3/homo_sapiens/CHECKSUMS": f"{gff_sum} {GFF_NAME}\n".encode(),
        }
        self.sizes: dict[str, int] = {}

    def _key(self, url: str) -> str:
        return url.removeprefix("https://ftp.ensembl.org/pub/release-116/")

    def download(self, url: str, destination: Path) -> None:
        destination.write_bytes(self.files[self._key(url)])

    def info(self, url: str) -> RemoteInfo:
        key = self._key(url)
        return RemoteInfo(self.sizes.get(key, len(self.files[key])), "Mon, 23 Mar 2026", None)

    def md5(self, url: str) -> str:
        raise AssertionError("not used for the reference")


def config_data(tmp_path: Path) -> dict[str, Any]:
    data: dict[str, Any] = copy.deepcopy(yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8")))
    for kind, content in (("fasta", FASTA), ("gff3", GFF)):
        data["annotation"][kind] |= {
            "size_bytes": len(content),
            "bsd_sum": sums_of(content, tmp_path),
            "sha256": hashlib.sha256(content).hexdigest(),
        }
    return data


class Setup:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.remote = FakeRemote(root)
        self.config_path = root / "config.yaml"
        self.use(config_data(root))
        self.out_dir = root / "data/raw/reference/ensembl-116"

    def use(self, data: dict[str, Any]) -> None:
        self.config_path.write_text(yaml.safe_dump(data), encoding="utf-8")
        self.config: PipelineConfig = load_config(self.config_path)

    def run(self, *, force: bool = False) -> None:
        download_reference(
            self.config,
            config_path=self.config_path,
            root=self.root,
            remote=self.remote,
            now=lambda: NOW,
            force=force,
        )

    def assert_nothing_written(self) -> None:
        assert not self.out_dir.exists()
        assert list(self.out_dir.parent.iterdir()) == []  # staging removed too


@pytest.fixture
def setup(tmp_path: Path) -> Setup:
    return Setup(tmp_path)


def test_download_writes_files_and_provenance(setup: Setup) -> None:
    setup.run()
    assert sorted(path.name for path in setup.out_dir.iterdir()) == sorted(
        [FASTA_NAME, GFF_NAME, "CHECKSUMS.fasta", "CHECKSUMS.gff3", "provenance.json"]
    )
    assert (setup.out_dir / FASTA_NAME).read_bytes() == FASTA
    record = json.loads((setup.out_dir / "provenance.json").read_text(encoding="utf-8"))
    assert record["ensembl_release"] == 116
    assert record["retrieved_at"] == "2026-12-15T05:00:00Z"
    assert record["config"]["file"] == "config.yaml"  # relative: no home folder
    fasta = record["files"][0]
    assert fasta["url"].endswith(f"/release-116/fasta/homo_sapiens/dna/{FASTA_NAME}")
    assert fasta["bsd_sum_listed"] == fasta["bsd_sum_computed"]
    assert fasta["sha256"] == hashlib.sha256(FASTA).hexdigest()


def test_existing_download_needs_force(setup: Setup) -> None:
    setup.run()
    with pytest.raises(DownloadError, match="--force"):
        setup.run()
    setup.run(force=True)


def test_changed_file_on_the_server_is_rejected(setup: Setup) -> None:
    changed = FASTA[:-1] + bytes([FASTA[-1] ^ 1])  # same size: only the checksums can tell
    setup.remote.files[f"fasta/homo_sapiens/dna/{FASTA_NAME}"] = changed
    with pytest.raises(ChecksumError, match="BSD sum of"):
        setup.run()
    setup.assert_nothing_written()


def test_relisted_checksum_is_rejected(setup: Setup) -> None:
    setup.remote.files["gff3/homo_sapiens/CHECKSUMS"] = f"1 1 {GFF_NAME}\n".encode()
    with pytest.raises(ChecksumError, match="config pin"):
        setup.run()
    setup.assert_nothing_written()


def test_file_missing_from_checksums_is_rejected(setup: Setup) -> None:
    setup.remote.files["gff3/homo_sapiens/CHECKSUMS"] = b"1 1 other.gff3.gz\n"
    with pytest.raises(ChecksumError, match="does not list"):
        setup.run()


def test_size_on_the_server_is_checked_first(setup: Setup) -> None:
    setup.remote.sizes[f"fasta/homo_sapiens/dna/{FASTA_NAME}"] = 999
    with pytest.raises(DownloadError, match="999 bytes on the server"):
        setup.run()
    setup.assert_nothing_written()


def test_sha256_pin_catches_what_the_bsd_sum_cannot(tmp_path: Path) -> None:
    setup = Setup(tmp_path)
    data = config_data(tmp_path)
    data["annotation"]["fasta"]["sha256"] = "0" * 64
    setup.use(data)
    with pytest.raises(ChecksumError, match="SHA-256 of"):
        setup.run()


def test_main_reports_errors_without_a_traceback(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    setup.remote.sizes[f"gff3/homo_sapiens/{GFF_NAME}"] = 1
    code = download_main(["--config", str(setup.config_path)], root=setup.root, remote=setup.remote)
    assert code == 1
    assert capsys.readouterr().err.startswith("error: ")


# ------------------------------------------------------------------ fixture cut

GFF_LINES = [
    "##gff-version 3\n",
    "##sequence-region   22 1 100\n",
    "22\tGRCh38\tchromosome\t1\t100\t.\t.\t.\tID=chromosome:22\n",
    "###\n",
    "22\tx\tgene\t10\t30\t.\t+\t.\tID=gene:A;Name=GENEA\n",
    "22\tx\tmRNA\t10\t30\t.\t+\t.\tID=transcript:A1;Parent=gene:A\n",
    "22\tx\texon\t10\t15\t.\t+\t.\tParent=transcript:A1\n",
    "22\tx\tCDS\t12\t15\t.\t+\t0\tParent=transcript:A1\n",
    "###\n",
    "22\tx\tncRNA_gene\t70\t90\t.\t-\t.\tID=gene:B;Name=GENEB\n",
    "22\tx\tlnc_RNA\t70\t90\t.\t-\t.\tID=transcript:B1;Parent=gene:B\n",
    "22\tx\texon\t70\t90\t.\t-\t.\tParent=transcript:B1\n",
    "22\tx\tbiological_region\t40\t41\t.\t.\t.\tlogic_name=cpg\n",
]


def test_subset_keeps_overlapping_genes_with_all_their_rows() -> None:
    subset = subset_gff(GFF_LINES, Window("22", 25, 35))
    assert subset.genes == ["GENEA"]
    assert (subset.start, subset.end) == (10, 30)
    assert subset.lines == [*GFF_LINES[:3], *GFF_LINES[4:8]]


def test_subset_follows_children_listed_before_their_parent() -> None:
    reordered = [GFF_LINES[0], GFF_LINES[11], GFF_LINES[10], GFF_LINES[9]]
    subset = subset_gff(reordered, Window("22", 80, 80))
    assert len(subset.lines) == 4
    assert subset.genes == ["GENEB"]


def test_subset_without_a_gene_in_the_window_fails() -> None:
    with pytest.raises(FixtureError, match="no gene"):
        subset_gff(GFF_LINES, Window("22", 50, 60))


def test_subset_rejects_a_broken_row() -> None:
    with pytest.raises(FixtureError, match="9 columns"):
        subset_gff(["22\tx\tgene\n"], Window("22", 1, 2))


def test_mask_keeps_coordinates_and_the_kept_bases() -> None:
    masked = mask_fasta(">22 x\nACGTA\nCGTAC\n", 3, 7)
    header, *rows = masked.splitlines()
    assert header == ">22 x"
    assert "".join(rows) == "NNGTACGNNN"


def test_mask_clamps_the_margin_at_the_ends() -> None:
    assert mask_fasta(">22\nACGT\n", -5, 99).splitlines()[1] == "ACGT"


@pytest.mark.parametrize("text", ["ACGT\n", ">a\nAC\n>b\nGT\n"])
def test_mask_needs_one_sequence(text: str) -> None:
    with pytest.raises(FixtureError, match="exactly one sequence"):
        mask_fasta(text, 1, 2)


@pytest.mark.parametrize(
    ("text", "expected"),
    [("chr22:30300000-30399999", Window("22", 30300000, 30399999)), ("22:5-9", Window("22", 5, 9))],
)
def test_window_is_parsed(text: str, expected: Window) -> None:
    assert parse_window(text) == expected


@pytest.mark.parametrize("text", ["chr22", "chr22:9-5", "chrM:1-2"])
def test_bad_window_is_rejected(text: str) -> None:
    with pytest.raises(FixtureError):
        parse_window(text)


def test_fixture_is_deterministic(tmp_path: Path) -> None:
    fasta = tmp_path / FASTA_NAME
    fasta.write_bytes(gzip.compress(b">22 x\n" + b"A" * 100 + b"\n"))
    gff = tmp_path / GFF_NAME
    gff.write_bytes(gzip.compress("".join(GFF_LINES).encode()))
    first = make_fixture(fasta, gff, Window("22", 25, 35), 2, tmp_path / "one")
    second = make_fixture(fasta, gff, Window("22", 25, 35), 2, tmp_path / "two")
    assert first[0].read_bytes() == second[0].read_bytes()
    sequence = "".join(gzip.decompress(first[0].read_bytes()).decode().splitlines()[1:])
    assert sequence == "N" * 7 + "A" * 25 + "N" * 68  # genes 10-30, margin 2


# ------------------------------------------------------------------ committed fixture


def test_committed_reference_fixture_matches_its_readme() -> None:
    readme = (FIXTURES / "README.md").read_text(encoding="utf-8")
    fasta_name, gff_name = fixture_names(Path(FASTA_NAME), Path(GFF_NAME))
    for name in (fasta_name, gff_name):
        path = REFERENCE / name
        assert hashlib.sha256(path.read_bytes()).hexdigest() in readme, name
    config = load_config(CONFIG_PATH).annotation
    assert config.fasta.sha256 in readme and config.gff3.sha256 in readme


def test_committed_reference_fixture_keeps_the_real_coordinates() -> None:
    fasta_name, gff_name = fixture_names(Path(FASTA_NAME), Path(GFF_NAME))
    text = gzip.decompress((REFERENCE / fasta_name).read_bytes()).decode("ascii")
    header, _, body = text.partition("\n")
    sequence = body.replace("\n", "")
    assert header.startswith(">22 ") and len(sequence) == 50_818_468  # GRCh38 chr22
    assert set(sequence[:30_290_989]) == {"N"}
    assert set(sequence[30_426_303:]) == {"N"}
    assert "N" not in sequence[30_300_000:30_400_000]
    gff = (REFERENCE / gff_name).read_text(encoding="ascii")
    assert "#!genome-build Genome Reference Consortium GRCh38.p14" in gff
    for gene in ("TBC1D10A", "SF3A1", "CCDC157", "RNF215", "SEC14L2"):
        assert f"Name={gene};" in gff
