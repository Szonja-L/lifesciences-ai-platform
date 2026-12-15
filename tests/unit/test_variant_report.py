"""Summary tables, provenance manifest and HTML report, with made-up data and a fake bcftools.

The real run on the committed fixture is in tests/workflow/test_variant_pipeline.py. Every
record, hash and gene here is made up for the test.
"""

import gzip
import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from annotate_variants import summarise
from html_report import TEMPLATE, render_report, thousands
from html_report import main as html_main
from output_hashes import HASH_EXCLUDE_END, HASH_EXCLUDE_START, content_hash
from pipeline_io import BGZF_EOF, PipelineError, content_sha256, sha256_of
from provenance import (
    ConfigUsed,
    ExtractedRegion,
    OutputFile,
    ProvenanceRecord,
    ReferenceFileRecord,
    ReferenceProvenanceRecord,
    SampleTable,
    Source,
    SourceChecks,
)
from provenance_manifest import (
    NO_DOWNLOAD,
    Manifest,
    build_manifest,
)
from provenance_manifest import (
    main as manifest_main,
)
from summary_tables import (
    TABLES,
    consequence_rows,
    filter_rows,
    gene_rows,
    parse_stats,
    qc_rows,
    read_tsv,
    summary_tables,
    write_tsv,
)
from summary_tables import main as tables_main
from variant_config import PipelineConfig, load_config

ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = ROOT / "pipelines/variant_annotation/config/config.yaml"
NOW = datetime(2026, 12, 4, 9, 30, tzinfo=UTC)
HEADER = "##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n"
RECORDS = [
    "chr22\t100\t.\tA\tG\t.\t.\tAF=0.5\n",
    "chr22\t200\t.\tC\tT\t.\t.\tAF=0.1\n",
    "chr22\t300\t.\tG\tA\t.\t.\tAF=0.2\n",
]
# Gene names come from the GFF3, so one holds markup to show that the report escapes it.
EVIL = "SF3A1<script>alert(1)</script>"
ANNOTATED = [
    f"chr22\t100\t.\tA\tG\t.\t.\tAF=0.5;BCSQ=missense|{EVIL}|ENST1|protein_coding|-|5A>5V|100A>G,"
    f"intron|{EVIL}|ENST2|NMD\n",
    "chr22\t200\t.\tC\tT\t.\t.\tAF=0.1\n",
    "chr22\t300\t.\tG\tA\t.\t.\tAF=0.2;BCSQ=missense&NMD_transcript|RNF215|ENST3|NMD,"
    "synonymous|RNF215|ENST4|protein_coding\n",
]
FASTA_SHA, GFF_SHA = "a" * 64, "b" * 64


def stats(values: dict[str, str], tstv: str = "2.5") -> str:
    lines = ["# This file was produced by bcftools stats (1.25)", "ID\t0\tsome/path.vcf"]
    lines += [f"SN\t0\t{key}:\t{value}" for key, value in values.items()]
    lines.append(f"TSTV\t0\t5\t2\t{tstv}\t4\t2\t2.0")
    lines.append("SN\t1\tnumber of records:\t99")  # a per-sample line must not be read
    return "\n".join(lines) + "\n"


METRICS = {
    "number of samples": "2",
    "number of records": "3",
    "number of SNPs": "3",
    "number of MNPs": "0",
    "number of indels": "0",
    "number of others": "0",
    "number of multiallelic sites": "0",
    "number of multiallelic SNP sites": "0",
}


def bgzip(text: str) -> bytes:
    return gzip.compress(text.encode()) + BGZF_EOF


def fake_bcftools(command: Sequence[str]) -> str:
    assert list(command) == ["bcftools", "--version"]
    return "bcftools 1.25\nUsing htslib 1.25\nCopyright\n"


class Scene:
    """Files of one finished run, built by hand."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.config: PipelineConfig = load_config(CONFIG_PATH)
        self.vcf = root / "input.vcf"
        self.vcf.write_text(HEADER + "".join(RECORDS), encoding="utf-8")
        self.samples = root / "samples.txt"
        self.samples.write_text("FamilyID SampleID\nF1 S1\n", encoding="utf-8")
        self.annotated = root / "annotated.vcf.gz"
        self.annotated.write_bytes(bgzip(HEADER + "".join(ANNOTATED)))
        summary = summarise([HEADER, *ANNOTATED])
        self.reports: dict[str, dict[str, Any]] = {
            "vcf": {
                "input_sha256": sha256_of(self.vcf),
                "record_count": 3,
                "sample_count": 2,
            },
            "samples": {
                "table_sha256": sha256_of(self.samples),
                "sex_counts": {"female": 1, "male": 1},
                "superpopulation_counts": {"EUR": 2},
            },
            "annotation": {
                "input_content_sha256": "c" * 64,
                "reference": {
                    "fasta": {"file_name": "ref.fa.gz", "sha256": FASTA_SHA},
                    "gff3": {"file_name": "genes.gff3", "sha256": GFF_SHA},
                },
                **{k: v for k, v in summary.items() if k != "records"},
            },
            "filters": {
                "input_records": 3,
                "steps": [
                    {
                        "filter": "allowed_filter_values",
                        "setting": [".", "PASS"],
                        "removed": 0,
                        "remaining": 3,
                    },
                    {
                        "filter": "structural_variants",
                        "setting": "set_aside",
                        "removed": 0,
                        "remaining": 3,
                    },
                ],
                "kept_records": 3,
                "structural_records_set_aside": 0,
            },
        }

    def manifest(
        self,
        *,
        download: Path | None = None,
        reference: Path | None = None,
        versions: Any = fake_bcftools,
    ) -> Manifest:
        return build_manifest(
            self.config,
            config_path=CONFIG_PATH,
            vcf=self.vcf,
            samples=self.samples,
            annotated=self.annotated,
            reports=self.reports,
            download_record=download,
            reference_record=reference,
            snakemake_version="9.27.2",
            run=versions,
        )

    def download_record(self, vcf_content: str | None = None) -> Path:
        record = ProvenanceRecord(
            retrieved_at=NOW,
            source=Source(
                url="https://example.org/x.vcf.gz",
                collection="toy_collection",
                folder="toy/folder",
                file_name="x.vcf.gz",
                genome_build="GRCh38",
                citation="Made Up et al., 2022",
            ),
            checks=SourceChecks(
                manifest_url="https://example.org/manifest.txt",
                manifest_sha256="d" * 64,
                parent_md5_manifest="e" * 32,
                parent_md5_verified=False,
                parent_md5_computed=None,
                parent_size_bytes=10,
                parent_last_modified=None,
                parent_etag=None,
                index_url="https://example.org/x.vcf.gz.tbi",
                index_md5_manifest="f" * 32,
                index_md5_computed="f" * 32,
            ),
            region=ExtractedRegion(
                contig="chr22",
                start=1,
                end=1000,
                selection="made up",
                record_count=3,
                expected_records=3,
                sample_count=2,
            ),
            vcf_content_sha256=vcf_content or content_sha256(self.vcf),
            outputs=[OutputFile(file_name="x.vcf.gz", size_bytes=1, sha256="1" * 64)],
            sample_table=SampleTable(
                url="https://example.org/s.txt", file_name="s", sha256="2" * 64
            ),
            command=["bcftools", "view"],
            tool_versions={"bcftools": "1.25"},
            config=ConfigUsed(file="config.yaml", config_version="3.0.0", sha256="3" * 64),
        )
        path = self.root / "download.json"
        path.write_text(record.model_dump_json(), encoding="utf-8")
        return path

    def reference_record(self, fasta_sha: str = FASTA_SHA) -> Path:
        def entry(name: str, sha: str) -> ReferenceFileRecord:
            return ReferenceFileRecord(
                url=f"https://example.org/{name}",
                file_name=name,
                size_bytes=1,
                checksums_url="https://example.org/CHECKSUMS",
                bsd_sum_listed="1 1",
                bsd_sum_computed="1 1",
                sha256=sha,
                last_modified=None,
            )

        record = ReferenceProvenanceRecord(
            retrieved_at=NOW,
            source="https://example.org/release-116",
            ensembl_release=116,
            genome_build="GRCh38",
            citation="Made Up",
            files=[entry("ref.fa.gz", fasta_sha), entry("genes.gff3", GFF_SHA)],
            tool_versions={},
            config=ConfigUsed(file="config.yaml", config_version="3.0.0", sha256="3" * 64),
        )
        path = self.root / "reference.json"
        path.write_text(record.model_dump_json(), encoding="utf-8")
        return path

    def tables(self) -> Path:
        """The four tables of this run, written by the real code."""
        write_json = {name: self.root / f"{name}.json" for name in self.reports}
        for name, path in write_json.items():
            path.write_text(json.dumps(self.reports[name]), encoding="utf-8")
        input_stats, filtered_stats = self.root / "in.stats", self.root / "out.stats"
        input_stats.write_text(stats(METRICS), encoding="utf-8")
        filtered_stats.write_text(stats(METRICS), encoding="utf-8")
        out = self.root / "tables"
        summary_tables(
            input_stats=input_stats,
            filtered_stats=filtered_stats,
            filter_report=write_json["filters"],
            annotation_report=write_json["annotation"],
            annotated=self.annotated,
            out_dir=out,
        )
        return out

    def report_paths(self) -> dict[str, Path]:
        return {name: self.root / f"{name}.json" for name in ("samples", "filters", "annotation")}


@pytest.fixture
def scene(tmp_path: Path) -> Scene:
    return Scene(tmp_path)


# --- tables ---------------------------------------------------------------------------


def test_stats_reads_the_all_samples_lines_only() -> None:
    values = parse_stats(stats(METRICS))
    assert values["number of records"] == "3" and values["ts/tv"] == "2.5"


def test_qc_rows_put_input_and_filtered_side_by_side() -> None:
    after = {**METRICS, "number of records": "2"}
    rows = qc_rows(stats(METRICS, "2.0"), stats(after, "3.0"))
    assert ["number of records", "3", "2"] in rows
    assert rows[-1] == ["ts/tv", "2.0", "3.0"]


def test_qc_rows_stop_on_a_missing_metric() -> None:
    broken = {k: v for k, v in METRICS.items() if k != "number of indels"}
    with pytest.raises(
        PipelineError, match="filtered bcftools stats report has no 'number of indels'"
    ):
        qc_rows(stats(METRICS), stats(broken))


def test_filter_rows_leave_inapplicable_cells_empty(scene: Scene) -> None:
    rows = filter_rows(scene.reports["filters"])
    assert rows[0] == ["input", "", "", "3"]
    assert rows[1] == ["allowed_filter_values", '[".", "PASS"]', "0", "3"]
    assert rows[-1] == ["kept", "", "", "3"]


@pytest.mark.parametrize("report", [{}, {"steps": [], "input_records": 1, "kept_records": 1}])
def test_filter_rows_stop_without_steps(report: dict[str, Any]) -> None:
    with pytest.raises(PipelineError):
        filter_rows(report)


def test_filter_rows_stop_on_an_incomplete_step() -> None:
    report = {"input_records": 1, "kept_records": 1, "steps": [{"filter": "x"}]}
    with pytest.raises(PipelineError, match="incomplete"):
        filter_rows(report)


def test_consequence_rows_keep_the_report_order(scene: Scene) -> None:
    rows = consequence_rows(scene.reports["annotation"])
    assert rows[0] == ["missense", "2"]
    assert ["NMD_transcript", "1"] in rows


def test_gene_rows_count_a_record_once_per_gene_and_term(scene: Scene) -> None:
    rows = gene_rows([HEADER, *ANNOTATED], scene.reports["annotation"])
    assert rows == [
        ["RNF215", "NMD_transcript", "1"],
        ["RNF215", "missense", "1"],
        ["RNF215", "synonymous", "1"],
        [EVIL, "intron", "1"],
        [EVIL, "missense", "1"],
    ]


def test_gene_rows_stop_when_the_report_is_from_another_run(scene: Scene) -> None:
    other = {**scene.reports["annotation"], "records_per_gene": {"RNF215": 1}}
    with pytest.raises(PipelineError, match="different runs"):
        gene_rows([HEADER, *ANNOTATED], other)


def test_write_tsv_refuses_a_tab_in_a_value(tmp_path: Path) -> None:
    with pytest.raises(PipelineError, match="tab or line break"):
        write_tsv(tmp_path / "t.tsv", ["a"], [["x\ty"]])
    assert not (tmp_path / "t.tsv").exists()


def test_summary_tables_write_all_four_and_are_repeatable(scene: Scene) -> None:
    out = scene.tables()
    first = {name: (out / name).read_bytes() for name in TABLES}
    assert set(first) == {p.name for p in out.iterdir()}
    assert read_tsv(out / "qc_counts.tsv")[0] == ["metric", "input", "filtered"]
    assert all(data.endswith(b"\n") and b"\r" not in data for data in first.values())
    scene.tables()
    assert {name: (out / name).read_bytes() for name in TABLES} == first


def test_summary_tables_write_nothing_when_one_input_is_bad(scene: Scene) -> None:
    scene.reports["filters"]["steps"] = []
    with pytest.raises(PipelineError):
        scene.tables()
    assert not (scene.root / "tables").exists()


# --- manifest -------------------------------------------------------------------------


def test_manifest_without_a_download_record_says_so(scene: Scene) -> None:
    manifest = scene.manifest()
    assert manifest.download.available is False
    assert manifest.download.retrieved_at is None
    assert manifest.download.reason == NO_DOWNLOAD
    assert manifest.reference.download.available is False
    # The fixture-like reference differs from the pinned release files, and the manifest says so.
    assert manifest.reference.fasta.matches_pinned_release_file is False
    assert manifest.reference.note is not None


def test_manifest_records_parameters_inputs_and_tools(scene: Scene) -> None:
    manifest = scene.manifest()
    assert manifest.parameters.config_version == scene.config.config_version
    assert manifest.parameters.config_sha256 == sha256_of(CONFIG_PATH)
    assert manifest.parameters.region == "chr22:30000000-30500000"
    assert manifest.input_vcf.sha256 == sha256_of(scene.vcf)
    assert manifest.input_vcf.content_sha256 == content_sha256(scene.vcf)
    assert manifest.annotated_content_sha256 == content_sha256(scene.annotated)
    assert manifest.tool_versions["bcftools"] == "1.25"
    assert manifest.tool_versions["snakemake"] == "9.27.2"


def test_manifest_holds_no_time_of_the_run_and_no_local_path(scene: Scene) -> None:
    text = scene.manifest().model_dump_json()
    assert str(scene.root) not in text and str(ROOT) not in text
    assert "generated" not in text and "started" not in text


def test_manifest_with_download_records(scene: Scene) -> None:
    manifest = scene.manifest(download=scene.download_record(), reference=scene.reference_record())
    assert manifest.download.available is True
    assert manifest.download.retrieved_at == "2026-12-04T09:30:00+00:00"
    assert manifest.download.accession.collection == "toy_collection"
    assert manifest.download.accession.parent_md5_verified is False
    assert manifest.reference.download.retrieved_at == "2026-12-04T09:30:00+00:00"


def test_download_record_of_another_file_is_refused(scene: Scene) -> None:
    record = scene.download_record(vcf_content="9" * 64)
    with pytest.raises(PipelineError, match="describes a different VCF"):
        scene.manifest(download=record)


def test_reference_record_that_does_not_list_the_used_file_is_refused(scene: Scene) -> None:
    record = scene.reference_record(fasta_sha="8" * 64)
    with pytest.raises(PipelineError, match=r"does not list ref\.fa\.gz"):
        scene.manifest(reference=record)


def test_unreadable_download_record_is_refused(scene: Scene, tmp_path: Path) -> None:
    broken = tmp_path / "broken.json"
    broken.write_text('{"record_version": 1}', encoding="utf-8")
    with pytest.raises(PipelineError, match="cannot use the download record"):
        scene.manifest(download=broken)


def test_reports_of_another_input_are_refused(scene: Scene) -> None:
    scene.vcf.write_text(HEADER + RECORDS[0], encoding="utf-8")
    with pytest.raises(PipelineError, match="different input file"):
        scene.manifest()


def test_unreadable_tool_version_is_an_error(scene: Scene) -> None:
    with pytest.raises(PipelineError, match="versions"):
        scene.manifest(versions=lambda command: "not a version line")


def test_manifest_command_writes_the_file(scene: Scene, tmp_path: Path) -> None:
    paths = scene.report_paths()
    for name, path in {**paths, "vcf": tmp_path / "vcf.json"}.items():
        path.write_text(json.dumps(scene.reports[name]), encoding="utf-8")
    out = tmp_path / "provenance" / "manifest.json"
    code = manifest_main(
        [
            "--config", str(CONFIG_PATH),
            "--vcf", str(scene.vcf),
            "--samples", str(scene.samples),
            "--annotated", str(scene.annotated),
            "--vcf-report", str(tmp_path / "vcf.json"),
            "--samples-report", str(paths["samples"]),
            "--annotation-report", str(paths["annotation"]),
            "--manifest", str(out),
        ],
        run=fake_bcftools,
    )  # fmt: skip
    assert code == 0
    assert json.loads(out.read_text(encoding="utf-8"))["download"]["available"] is False


def test_manifest_command_reports_a_missing_report(
    scene: Scene, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = manifest_main(
        [
            "--config", str(CONFIG_PATH),
            "--vcf", str(scene.vcf),
            "--samples", str(scene.samples),
            "--annotated", str(scene.annotated),
            "--vcf-report", str(tmp_path / "missing.json"),
            "--samples-report", str(tmp_path / "missing.json"),
            "--annotation-report", str(tmp_path / "missing.json"),
            "--manifest", str(tmp_path / "m.json"),
        ],
        run=fake_bcftools,
    )  # fmt: skip
    assert code == 1
    assert "cannot read the report" in capsys.readouterr().err


# --- report ---------------------------------------------------------------------------


def render(scene: Scene, manifest: Path) -> str:
    return render_report(
        template=TEMPLATE,
        tables_dir=scene.tables(),
        manifest=manifest,
        reports=scene.report_paths(),
    )


def write_manifest(scene: Scene, **options: Any) -> Path:
    path = scene.root / "manifest.json"
    path.write_text(scene.manifest(**options).model_dump_json(indent=2), encoding="utf-8")
    return path


def test_report_starts_with_the_research_notice(scene: Scene) -> None:
    html = render(scene, write_manifest(scene))
    body = html.split("<body>", 1)[1]
    assert body.lstrip().startswith('<p class="notice" role="note">')
    assert "Research and educational use only." in body[:400]
    assert "not clinical decision support" in body[:600].replace("\n", " ").replace("  ", " ")


def test_report_escapes_text_read_from_the_data(scene: Scene) -> None:
    html = render(scene, write_manifest(scene))
    assert "<script>alert(1)" not in html
    assert "SF3A1&lt;script&gt;alert(1)&lt;/script&gt;" in html


def test_report_says_when_there_is_no_download_record(scene: Scene) -> None:
    html = render(scene, write_manifest(scene))
    assert "No download record." in html and NO_DOWNLOAD in html


def test_report_shows_the_accession_when_there_is_a_record(scene: Scene) -> None:
    manifest = write_manifest(
        scene, download=scene.download_record(), reference=scene.reference_record()
    )
    html = render(scene, manifest)
    assert "toy_collection" in html and "2026-12-04T09:30:00+00:00" in html
    assert NO_DOWNLOAD not in html


def test_report_has_no_clinical_wording(scene: Scene) -> None:
    html = render(scene, write_manifest(scene)).lower()
    for word in ("pathogenic", "benign", "likely", "disease-causing", "risk of", "recommend "):
        assert word not in html


def test_report_has_one_hash_exclude_block_and_loads_nothing_external(scene: Scene) -> None:
    html = render(scene, write_manifest(scene))
    assert html.count(HASH_EXCLUDE_START) == html.count(HASH_EXCLUDE_END) == 1
    assert "<script" not in html and "<link" not in html and "src=" not in html


def test_report_stops_on_a_missing_manifest_value(scene: Scene) -> None:
    path = write_manifest(scene)
    data = json.loads(path.read_text(encoding="utf-8"))
    del data["parameters"]["config_version"]
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(PipelineError, match="template failed"):
        render(scene, path)


def test_report_stops_when_the_template_has_no_exclude_block(scene: Scene, tmp_path: Path) -> None:
    text = TEMPLATE.read_text(encoding="utf-8").replace("{{ hash_exclude_end|safe }}", "")
    template = tmp_path / "t.html.j2"
    template.write_text(text, encoding="utf-8")
    with pytest.raises(PipelineError, match="exactly one hash-exclude block"):
        render_report(
            template=template,
            tables_dir=scene.tables(),
            manifest=write_manifest(scene),
            reports=scene.report_paths(),
        )


def test_report_command_writes_the_file(scene: Scene, tmp_path: Path) -> None:
    paths = scene.report_paths()
    tables, manifest = scene.tables(), write_manifest(scene)
    out = tmp_path / "report" / "report.html"
    code = html_main(
        [
            "--tables-dir", str(tables),
            "--manifest", str(manifest),
            "--samples-report", str(paths["samples"]),
            "--filter-report", str(paths["filters"]),
            "--annotation-report", str(paths["annotation"]),
            "--output", str(out),
        ]
    )  # fmt: skip
    assert code == 0 and out.read_text(encoding="utf-8").startswith("<!DOCTYPE html>")


def test_thousands_separator_only_for_whole_numbers() -> None:
    assert thousands(12345) == "12,345"
    assert thousands("2.5") == "2.5" and thousands(True) == "True"


# --- what the hash comparison leaves out ---------------------------------------------


def test_manifest_hash_ignores_tool_versions_but_not_inputs(tmp_path: Path) -> None:
    base = {"tool_versions": {"python": "3.12.1"}, "input": {"sha256": "a"}}

    def hash_of(data: dict[str, Any]) -> str:
        path = tmp_path / "manifest.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return content_hash(path)

    assert hash_of(base) == hash_of({**base, "tool_versions": {"python": "3.12.9"}})
    assert hash_of(base) != hash_of({**base, "input": {"sha256": "b"}})
    with pytest.raises(PipelineError, match="tool_versions"):
        hash_of({"input": {}})


def test_report_hash_ignores_the_marked_block_only(tmp_path: Path) -> None:
    def hash_of(inside: str, outside: str) -> str:
        path = tmp_path / "report.html"
        path.write_text(
            f"<p>{outside}</p>\n{HASH_EXCLUDE_START}{inside}{HASH_EXCLUDE_END}\n",
            encoding="utf-8",
        )
        return content_hash(path)

    assert hash_of("python 3.12.1", "same") == hash_of("python 3.12.9\nmore", "same")
    assert hash_of("x", "same") != hash_of("x", "different")
    (tmp_path / "report.html").write_text("<p>no block</p>", encoding="utf-8")
    with pytest.raises(PipelineError, match="exactly one hash-exclude block"):
        content_hash(tmp_path / "report.html")


def test_the_committed_template_wraps_the_tool_versions_in_the_marker_comments() -> None:
    template = TEMPLATE.read_text(encoding="utf-8")
    assert "{{ hash_exclude_start|safe }}" in template and "manifest.tool_versions" in template
    start = template.index("hash_exclude_start")
    end = template.index("hash_exclude_end")
    assert start < template.index("manifest.tool_versions") < end


# --- missing and empty input files ----------------------------------------------------


def unusable(
    root: Path, content: bytes | None, *, name: str = "unusable", directory: bool = False
) -> Path:
    """Something that does not exist (None) or is empty (b"", or an empty folder).

    A name ending in .gz makes the pipeline read the file as bgzip, as it does for the real one.
    """
    path = root / name
    if content is not None and directory:
        path.mkdir()
    elif content is not None:
        path.write_bytes(content)
    return path


def arguments_of(inputs: dict[str, Path]) -> list[str]:
    return [item for option, path in inputs.items() for item in (option, str(path))]


def assert_clean_failure(code: int, capsys: pytest.CaptureFixture[str]) -> None:
    error = capsys.readouterr().err
    assert code == 1 and error.startswith("error: ") and "Traceback" not in error


MISSING_OR_EMPTY = pytest.mark.parametrize("content", [None, b""], ids=["missing", "empty"])


@MISSING_OR_EMPTY
@pytest.mark.parametrize(
    "option",
    ["--input-stats", "--filtered-stats", "--filter-report", "--annotation-report", "--annotated"],
)
def test_tables_command_stops_on_a_missing_or_empty_input(
    scene: Scene, capsys: pytest.CaptureFixture[str], option: str, content: bytes | None
) -> None:
    scene.tables()  # leaves every input of the command in the scene's folder
    root = scene.root
    inputs = {
        "--input-stats": root / "in.stats",
        "--filtered-stats": root / "out.stats",
        "--filter-report": root / "filters.json",
        "--annotation-report": root / "annotation.json",
        "--annotated": scene.annotated,
    }
    inputs[option] = unusable(root, content, name="unusable.vcf.gz")
    out = root / "again"
    assert_clean_failure(tables_main([*arguments_of(inputs), "--out-dir", str(out)]), capsys)
    assert not out.exists()


@MISSING_OR_EMPTY
@pytest.mark.parametrize(
    "option",
    [
        "--config",
        "--vcf",
        "--samples",
        "--annotated",
        "--vcf-report",
        "--samples-report",
        "--annotation-report",
    ],
)
def test_manifest_command_stops_on_a_missing_or_empty_input(
    scene: Scene, capsys: pytest.CaptureFixture[str], option: str, content: bytes | None
) -> None:
    root = scene.root
    reports = {"vcf": root / "vcf.json", **scene.report_paths()}
    for name, path in reports.items():
        path.write_text(json.dumps(scene.reports[name]), encoding="utf-8")
    inputs = {
        "--config": CONFIG_PATH,
        "--vcf": scene.vcf,
        "--samples": scene.samples,
        "--annotated": scene.annotated,
        "--vcf-report": reports["vcf"],
        "--samples-report": reports["samples"],
        "--annotation-report": reports["annotation"],
    }
    inputs[option] = unusable(root, content, name="unusable.vcf.gz")
    out = root / "manifest.json"
    code = manifest_main([*arguments_of(inputs), "--manifest", str(out)], run=fake_bcftools)
    assert_clean_failure(code, capsys)
    assert not out.exists()


@MISSING_OR_EMPTY
@pytest.mark.parametrize(
    "option",
    [
        "--tables-dir",
        "--manifest",
        "--samples-report",
        "--filter-report",
        "--annotation-report",
        "--template",
    ],
)
def test_report_command_stops_on_a_missing_or_empty_input(
    scene: Scene, capsys: pytest.CaptureFixture[str], option: str, content: bytes | None
) -> None:
    paths = scene.report_paths()
    inputs = {
        "--tables-dir": scene.tables(),
        "--manifest": write_manifest(scene),
        "--samples-report": paths["samples"],
        "--filter-report": paths["filters"],
        "--annotation-report": paths["annotation"],
        "--template": TEMPLATE,
    }
    inputs[option] = unusable(scene.root, content, directory=option == "--tables-dir")
    out = scene.root / "report/report.html"
    assert_clean_failure(html_main([*arguments_of(inputs), "--output", str(out)]), capsys)
    assert not out.exists()
