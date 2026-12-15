"""Checksum, extraction and provenance logic of the region download, without a network.

The server and bcftools are replaced by fakes. Every record here is made up for the
test; none of it is 1000 Genomes data.
"""

import gzip
import hashlib
import io
import json
import sys
import urllib.error
import urllib.request
from collections.abc import Sequence
from datetime import UTC, datetime
from email.message import Message
from pathlib import Path
from typing import Any

import pytest
import yaml

from download_region import (
    PROVENANCE_NAME,
    DownloadError,
    HttpRemote,
    RemoteInfo,
    download_region,
    main,
    run_command,
)
from provenance import ChecksumError, ProvenanceRecord, parse_manifest
from variant_config import PipelineConfig, load_config

NOW = datetime(2026, 12, 4, 9, 30, tzinfo=UTC)
VCF_NAME = "toy.chr22.panel.vcf.gz"
INDEX = b"pretend tabix index"
PARENT = b"pretend whole chromosome file"
TABLE = b"FamilyID SampleID\nF1 S1\n"
VCF_TEXT = (
    "##fileformat=VCFv4.2\n"
    "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS1\tS2\n"
    "chr22\t100\t.\tA\tG\t.\t.\t.\tGT\t0|0\t0|1\n"
    "chr22\t200\t.\tC\tT\t.\t.\t.\tGT\t1|1\t0|0\n"
)


def md5(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()


MANIFEST = f"{VCF_NAME} {md5(PARENT)}\n{VCF_NAME}.tbi {md5(INDEX)}\n"


def config_data(**region: object) -> dict[str, Any]:
    return {
        "schema_version": 3,
        "config_version": "0.1.0",
        "dataset": {
            "collection": "toy",
            "collection_url": "https://example.org/toy",
            "folder": "working/panel",
            "genome_build": "GRCh38",
            "manifest": "manifest.txt",
            "citation": "none",
            "vcf": {
                "name": VCF_NAME,
                "md5": md5(PARENT),
                "index_md5": md5(INDEX),
                "size_bytes": len(PARENT),
            },
            "sample_metadata": {"file": "samples.txt", "sha256": hashlib.sha256(TABLE).hexdigest()},
        },
        "region": {
            "contig": "chr22",
            "contig_length": 50818468,
            "start": 100,
            "end": 200,
            "expected_records": 2,
        }
        | region,
        "filters": {
            "structural_variants": "set_aside",
            "allowed_filter_values": [".", "PASS"],
            "panel_allele_frequency": {"min": None, "max": None},
        },
        # Not used by the region download; tests/unit/test_variant_reference.py covers it.
        "annotation": {
            "tool": "bcftools_csq",
            "mode": "local",
            "ensembl_release": 116,
            "base_url": "https://example.org/release-116",
            "fasta": {
                "path": "fasta/x.dna.chromosome.22.fa.gz",
                "size_bytes": 1,
                "bsd_sum": "1 1",
                "sha256": "0" * 64,
            },
            "gff3": {
                "path": "gff3/x.116.chromosome.22.gff3.gz",
                "size_bytes": 1,
                "bsd_sum": "1 1",
                "sha256": "0" * 64,
            },
            "citation": "none",
            "output_dir": "data/raw/reference",
        },
        "output_dir": "data/raw/variants",
    }


class FakeRemote:
    def __init__(self) -> None:
        self.files = {
            "manifest.txt": MANIFEST.encode(),
            f"{VCF_NAME}.tbi": INDEX,
            "samples.txt": TABLE,
        }
        self.parent = PARENT
        self.infos = [RemoteInfo(len(PARENT), "Mon, 25 Apr 2022 15:46:25 GMT", '"tag"')]
        self.md5_calls = 0

    def download(self, url: str, destination: Path) -> None:
        destination.write_bytes(self.files[url.rsplit("/", 1)[1]])

    def info(self, url: str) -> RemoteInfo:
        return self.infos.pop(0) if len(self.infos) > 1 else self.infos[0]

    def md5(self, url: str) -> str:
        self.md5_calls += 1
        return md5(self.parent)


class FakeBcftools:
    def __init__(self, vcf: bytes | None = None) -> None:
        self.vcf = gzip.compress(VCF_TEXT.encode()) if vcf is None else vcf
        self.commands: list[list[str]] = []
        self.version = "bcftools 1.25\nUsing htslib 1.25\n"
        self.write_index = True

    def __call__(self, command: Sequence[str]) -> str:
        self.commands.append(list(command))
        if command[1] == "--version":
            return self.version
        if command[1] == "view":
            Path(command[command.index("--output") + 1]).write_bytes(self.vcf)
        if command[1] == "index" and self.write_index:
            Path(f"{command[-1]}.tbi").write_bytes(b"slice index")
        return ""


class Setup:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.remote = FakeRemote()
        self.bcftools = FakeBcftools()
        self.config_path = root / "config.yaml"
        self.use_config(config_data())
        self.out_dir = root / "data" / "raw" / "variants" / "chr22_100_200"

    def use_config(self, data: dict[str, Any]) -> None:
        self.config_path.write_text(yaml.safe_dump(data), encoding="utf-8")
        self.config: PipelineConfig = load_config(self.config_path)

    def run(self, *, verify_parent_md5: bool = False, force: bool = False) -> ProvenanceRecord:
        return download_region(
            self.config,
            config_path=self.config_path,
            root=self.root,
            remote=self.remote,
            run=self.bcftools,
            now=lambda: NOW,
            verify_parent_md5=verify_parent_md5,
            force=force,
        )

    def assert_nothing_written(self) -> None:
        assert not self.out_dir.exists()
        parent = self.out_dir.parent
        assert not parent.exists() or list(parent.iterdir()) == []  # staging removed too


@pytest.fixture
def setup(tmp_path: Path) -> Setup:
    return Setup(tmp_path)


# ------------------------------------------------------------------ manifest


def test_manifest_is_parsed() -> None:
    assert parse_manifest(MANIFEST + "\n")[VCF_NAME] == md5(PARENT)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "<html>not found</html>",
        "file.vcf.gz abc123\n",
        f"a {md5(b'1')} extra\n",
        f"a {md5(b'1')}\na {md5(b'2')}\n",
    ],
)
def test_unusable_manifest_is_rejected(text: str) -> None:
    with pytest.raises(ChecksumError):
        parse_manifest(text)


# ------------------------------------------------------------------ success


def test_download_writes_data_and_provenance(setup: Setup) -> None:
    record = setup.run()

    names = {path.name for path in setup.out_dir.iterdir()}
    assert names == {
        "chr22_100_200.vcf.gz",
        "chr22_100_200.vcf.gz.tbi",
        f"{VCF_NAME}.tbi",
        "manifest.txt",
        "samples.txt",
        PROVENANCE_NAME,
    }
    assert [path.name for path in setup.out_dir.parent.iterdir()] == ["chr22_100_200"]
    saved = json.loads((setup.out_dir / PROVENANCE_NAME).read_text(encoding="utf-8"))
    assert ProvenanceRecord.model_validate(saved) == record

    assert record.retrieved_at == NOW
    assert record.source.url == f"https://example.org/toy/working/panel/{VCF_NAME}"
    assert (record.source.collection, record.source.folder) == ("toy", "working/panel")
    assert record.source.file_name == VCF_NAME
    assert record.checks.parent_md5_manifest == md5(PARENT)
    assert record.checks.index_md5_computed == record.checks.index_md5_manifest == md5(INDEX)
    assert (record.region.start, record.region.end, record.region.record_count) == (100, 200, 2)
    assert record.region.sample_count == 2
    assert record.vcf_content_sha256 == hashlib.sha256(VCF_TEXT.encode()).hexdigest()
    assert record.tool_versions["bcftools"] == "1.25"
    assert record.tool_versions["htslib"] == "1.25"
    assert record.config.file == "config.yaml"
    for output in record.outputs:
        data = (setup.out_dir / output.file_name).read_bytes()
        assert (output.size_bytes, output.sha256) == (len(data), hashlib.sha256(data).hexdigest())


def test_region_query_uses_the_verified_index_and_records_relative_paths(setup: Setup) -> None:
    record = setup.run()

    view = next(command for command in setup.bcftools.commands if command[1] == "view")
    assert view[view.index("--regions") + 1] == "chr22:100-200"
    assert view[view.index("--regions-overlap") + 1] == "pos"
    assert "--no-version" in view
    assert view[-1].startswith(f"{record.source.url}##idx##")
    recorded = " ".join(record.command)
    assert str(setup.root) not in recorded
    assert "--output data/raw/variants/chr22_100_200/chr22_100_200.vcf.gz" in recorded
    assert recorded.endswith(f"##idx##data/raw/variants/chr22_100_200/{VCF_NAME}.tbi")


def test_parent_md5_is_not_claimed_unless_computed(setup: Setup) -> None:
    record = setup.run()
    assert record.checks.parent_md5_verified is False
    assert record.checks.parent_md5_computed is None
    assert setup.remote.md5_calls == 0  # the whole file is never requested by default


def test_parent_md5_can_be_verified_on_request(setup: Setup) -> None:
    record = setup.run(verify_parent_md5=True)
    assert record.checks.parent_md5_verified is True
    assert record.checks.parent_md5_computed == md5(PARENT)


# ------------------------------------------------------------------ source checks


def test_wrong_parent_md5_fails(setup: Setup) -> None:
    setup.remote.parent = b"a different file"
    with pytest.raises(ChecksumError, match="MD5 of"):
        setup.run(verify_parent_md5=True)
    setup.assert_nothing_written()


@pytest.mark.parametrize(
    ("manifest", "message"),
    [
        (f"{VCF_NAME} {md5(b'new')}\n{VCF_NAME}.tbi {md5(INDEX)}\n", "config pin"),
        (f"{VCF_NAME} {md5(PARENT)}\n", "does not list"),
        ("<html>503</html>", "manifest line 1"),
    ],
)
def test_changed_manifest_fails_before_any_extraction(
    setup: Setup, manifest: str, message: str
) -> None:
    setup.remote.files["manifest.txt"] = manifest.encode()
    with pytest.raises(ChecksumError, match=message):
        setup.run()
    assert [command[1] for command in setup.bcftools.commands] == ["--version"]
    setup.assert_nothing_written()


@pytest.mark.parametrize(
    ("name", "message"),
    [(f"{VCF_NAME}.tbi", "downloaded index"), ("samples.txt", "sample table")],
)
def test_corrupted_download_fails(setup: Setup, name: str, message: str) -> None:
    setup.remote.files[name] = b"corrupted"
    with pytest.raises(ChecksumError, match=message):
        setup.run()
    setup.assert_nothing_written()


def test_changed_size_on_the_server_fails(setup: Setup) -> None:
    setup.remote.infos = [RemoteInfo(1, None, None)]
    with pytest.raises(DownloadError, match="bytes on the server"):
        setup.run()
    setup.assert_nothing_written()


def test_file_replaced_during_extraction_fails(setup: Setup) -> None:
    before = setup.remote.infos[0]
    setup.remote.infos = [before, RemoteInfo(before.size_bytes, "later", before.etag)]
    with pytest.raises(DownloadError, match="changed on the server"):
        setup.run()
    setup.assert_nothing_written()


# ------------------------------------------------------------------ extracted file


def vcf(*records: str) -> bytes:
    header = VCF_TEXT.split("chr22\t100", 1)[0]
    return gzip.compress((header + "".join(f"{record}\n" for record in records)).encode())


INSIDE = "chr22\t100\t.\tA\tG\t.\t.\t.\tGT\t0|0\t0|1"


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (vcf(), "no records"),
        (vcf(INSIDE), "expects 2"),
        (vcf(INSIDE, INSIDE.replace("100", "201")), "outside"),
        (vcf(INSIDE, INSIDE.replace("100", "99")), "outside"),
        (vcf(INSIDE, INSIDE.replace("chr22", "chr21")), "outside"),
        (vcf(INSIDE, "chr22"), "malformed"),
        (gzip.compress(VCF_TEXT.encode())[:-12], "cannot be read"),
        (b"not compressed at all", "cannot be read"),
        (gzip.compress(f"{INSIDE}\n".encode()), "before its #CHROM"),
        (gzip.compress(b"##fileformat=VCFv4.2\n"), "no sample columns"),
    ],
)
def test_bad_extraction_leaves_nothing_behind(setup: Setup, content: bytes, message: str) -> None:
    setup.bcftools.vcf = content
    with pytest.raises(DownloadError, match=message):
        setup.run()
    setup.assert_nothing_written()


def test_record_count_is_optional(setup: Setup) -> None:
    setup.use_config(config_data(expected_records=None))
    setup.bcftools.vcf = vcf(INSIDE)
    record = setup.run()
    assert (record.region.record_count, record.region.expected_records) == (1, None)


def test_missing_slice_index_fails(setup: Setup) -> None:
    setup.bcftools.write_index = False
    with pytest.raises(DownloadError, match="did not write an index"):
        setup.run()
    setup.assert_nothing_written()


def test_unreadable_tool_version_fails(setup: Setup) -> None:
    setup.bcftools.version = "something else"
    with pytest.raises(DownloadError, match="versions"):
        setup.run()


# ------------------------------------------------------------------ existing output


def test_existing_output_is_kept_unless_forced(setup: Setup) -> None:
    setup.run()
    with pytest.raises(DownloadError, match="--force"):
        setup.run()
    assert setup.run(force=True).region.record_count == 2


def test_failed_forced_rerun_keeps_the_earlier_download(setup: Setup) -> None:
    setup.run()
    earlier = (setup.out_dir / PROVENANCE_NAME).read_bytes()
    setup.bcftools.vcf = vcf()
    with pytest.raises(DownloadError):
        setup.run(force=True)
    assert (setup.out_dir / PROVENANCE_NAME).read_bytes() == earlier


# ------------------------------------------------------------------ command line


def test_main_reports_success(setup: Setup, capsys: pytest.CaptureFixture[str]) -> None:
    status = main(
        ["--config", str(setup.config_path)],
        root=setup.root,
        remote=setup.remote,
        run=setup.bcftools,
    )
    assert status == 0
    assert "parent file MD5: NOT verified" in capsys.readouterr().out


def test_main_reports_failures_without_a_traceback(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    setup.remote.files["samples.txt"] = b"corrupted"
    status = main(
        ["--config", str(setup.config_path)],
        root=setup.root,
        remote=setup.remote,
        run=setup.bcftools,
    )
    assert status == 1
    assert capsys.readouterr().err.startswith("error: SHA-256 of the sample table")


def test_main_reports_a_bad_config(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--config", str(tmp_path / "absent.yaml")], root=tmp_path) == 1
    assert "cannot read config" in capsys.readouterr().err


# ------------------------------------------------------------------ real runner and remote


def test_missing_tool_is_explained() -> None:
    with pytest.raises(DownloadError, match="was not found"):
        run_command(["no-such-tool-for-this-test"])


def test_failing_tool_reports_its_error() -> None:
    script = "import sys; sys.stderr.write('boom'); sys.exit(3)"
    with pytest.raises(DownloadError, match="exit code 3: boom"):
        run_command([sys.executable, "-c", script])


class FakeResponse(io.BytesIO):
    def __init__(self, body: bytes, **headers: str) -> None:
        super().__init__(body)
        self.headers = Message()
        for name, value in headers.items():
            self.headers[name.replace("_", "-")] = value


def serve(monkeypatch: pytest.MonkeyPatch, result: FakeResponse | Exception) -> None:
    def urlopen(request: urllib.request.Request, timeout: float) -> FakeResponse:
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)


def test_network_failure_is_a_download_error(monkeypatch: pytest.MonkeyPatch) -> None:
    serve(monkeypatch, urllib.error.URLError("no route to host"))
    with pytest.raises(DownloadError, match="no route to host"):
        HttpRemote().info("https://example.org/file")


def test_short_response_is_a_download_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    serve(monkeypatch, FakeResponse(b"half", Content_Length="8"))
    with pytest.raises(DownloadError, match="ended early: 4 of 8"):
        HttpRemote().download("https://example.org/file", tmp_path / "file")


def test_remote_md5_and_info(monkeypatch: pytest.MonkeyPatch) -> None:
    serve(monkeypatch, FakeResponse(PARENT, Content_Length=str(len(PARENT))))
    assert HttpRemote().md5("https://example.org/file") == md5(PARENT)
    serve(monkeypatch, FakeResponse(b"", Content_Length="7", ETag='"x"'))
    assert HttpRemote().info("https://example.org/file") == RemoteInfo(7, None, '"x"')


def test_missing_size_is_a_download_error(monkeypatch: pytest.MonkeyPatch) -> None:
    serve(monkeypatch, FakeResponse(b""))
    with pytest.raises(DownloadError, match="did not report a size"):
        HttpRemote().info("https://example.org/file")
