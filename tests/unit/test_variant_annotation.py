"""Rule annotate_variants with a fake bcftools: command, report and failures.

What csq predicts is checked with the real tool in tests/workflow/test_variant_pipeline.py.
The records and consequences here are made up.
"""

import gzip
import json
from collections.abc import Sequence
from pathlib import Path

import pytest

from annotate_variants import NOTE, annotate_variants, consequences, csq_command, main, summarise
from pipeline_io import BGZF_EOF, PipelineError
from variant_config import PipelineConfig, load_config

ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = ROOT / "pipelines/variant_annotation/config/config.yaml"

HEADER = "##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n"
RECORDS = [
    "chr22\t100\t.\tA\tG\t.\t.\tAF=0.5\n",
    "chr22\t200\t.\tC\tT\t.\t.\tAF=0.1\n",
    "chr22\t300\t.\tG\tA\t.\t.\tAF=0.2\n",
]
ANNOTATED = [
    "chr22\t100\t.\tA\tG\t.\t.\tAF=0.5;BCSQ=missense|SF3A1|ENST1|protein_coding|-|5A>5V|"
    "100A>G,intron|SF3A1|ENST2|NMD\n",
    "chr22\t200\t.\tC\tT\t.\t.\tAF=0.1\n",
    "chr22\t300\t.\tG\tA\t.\t.\tAF=0.2;BCSQ=missense&NMD_transcript|RNF215|ENST3|NMD,"
    "synonymous|RNF215|ENST4|protein_coding\n",
]


def bgzip(text: str) -> bytes:
    return gzip.compress(text.encode()) + BGZF_EOF


class FakeBcftools:
    def __init__(self, records: Sequence[str] = ANNOTATED, fail: str = "") -> None:
        self.records = records
        self.fail = fail
        self.commands: list[list[str]] = []
        self.reference_text = ""

    def __call__(self, command: Sequence[str]) -> str:
        self.commands.append(list(command))
        if command[1] == "csq":
            if self.fail:
                raise PipelineError(self.fail)
            fasta = Path(command[command.index("--fasta-ref") + 1])
            self.reference_text = fasta.read_text(encoding="ascii")
            output = Path(command[command.index("--output") + 1])
            output.write_bytes(bgzip(HEADER + "".join(self.records)))
        elif command[1] == "index":
            Path(f"{command[-1]}.tbi").write_bytes(b"index")
        return ""


class Run:
    def __init__(self, root: Path, *, fasta_gz: bool = True) -> None:
        self.vcf = root / "filtered.vcf.gz"
        self.vcf.write_bytes(bgzip(HEADER + "".join(RECORDS)))
        reference = ">22 made up\nACGT\n"
        if fasta_gz:
            self.fasta = root / "ref.fa.gz"
            self.fasta.write_bytes(gzip.compress(reference.encode()))
        else:
            self.fasta = root / "ref.fa"
            self.fasta.write_text(reference, encoding="ascii")
        self.gff = root / "genes.gff3"
        self.gff.write_text("##gff-version 3\n", encoding="ascii")
        self.out = root / "annotated"
        self.annotated = self.out / "annotated.vcf.gz"
        self.report = self.out / "annotation_report.json"
        self.config: PipelineConfig = load_config(CONFIG_PATH)

    def __call__(self, bcftools: FakeBcftools) -> dict[str, object]:
        return annotate_variants(
            self.config,
            vcf=self.vcf,
            fasta=self.fasta,
            gff=self.gff,
            annotated=self.annotated,
            report=self.report,
            run=bcftools,
        )


def test_command_is_local_ignores_samples_and_strips_chr_on_the_vcf_side() -> None:
    command = csq_command(Path("in.vcf.gz"), Path("ref.fa"), Path("g.gff3"), Path("out.vcf.gz"))
    assert command[:2] == ["bcftools", "csq"]
    assert "--local-csq" in command and "--no-version" in command
    assert command[command.index("--samples") + 1] == "-"
    assert command[command.index("--unify-chr-names") + 1] == "chr,-,-"
    assert command[-1] == "in.vcf.gz"


def test_consequences_are_split_into_fields() -> None:
    info = "AF=1;BCSQ=missense|G|T|protein_coding|+|1A>1V|1C>T,@123,*intron|G|T2|NMD"
    assert consequences(info) == [
        ["missense", "G", "T", "protein_coding", "+", "1A>1V", "1C>T"],
        ["intron", "G", "T2", "NMD"],
    ]
    assert consequences("AF=1") == []


def test_summary_counts_each_record_once_per_term_and_gene() -> None:
    summary = summarise([HEADER, *ANNOTATED])
    assert summary["records"] == 3
    assert summary["records_with_consequence"] == 2
    assert summary["records_without_consequence"] == 1
    assert summary["records_per_consequence"] == {
        "missense": 2,
        "NMD_transcript": 1,
        "intron": 1,
        "synonymous": 1,
    }
    assert summary["records_per_gene"] == {"RNF215": 1, "SF3A1": 1}


def test_summary_rejects_a_short_record() -> None:
    with pytest.raises(PipelineError, match="fewer than 8 columns"):
        summarise(["chr22\t1\n"])


@pytest.mark.parametrize("fasta_gz", [True, False])
def test_annotation_writes_vcf_index_and_report(tmp_path: Path, fasta_gz: bool) -> None:
    run = Run(tmp_path, fasta_gz=fasta_gz)
    bcftools = FakeBcftools()
    run(bcftools)
    # csq gets a plain copy in the staging folder, never the input file itself.
    assert bcftools.reference_text == ">22 made up\nACGT\n"
    csq_fasta = Path(bcftools.commands[0][bcftools.commands[0].index("--fasta-ref") + 1])
    assert csq_fasta.name == "reference.fa" and csq_fasta.parent.parent == run.out
    assert run.annotated.is_file() and Path(f"{run.annotated}.tbi").is_file()
    assert sorted(p.name for p in run.out.iterdir()) == [
        "annotated.vcf.gz",
        "annotated.vcf.gz.tbi",
        "annotation_report.json",
    ]  # staging folder removed
    report = json.loads(run.report.read_text(encoding="utf-8"))
    assert report["input_records"] == 3
    assert report["records_with_consequence"] == 2
    assert report["ensembl_release"] == 116
    assert report["reference"]["gff3"]["file_name"] == "genes.gff3"
    assert report["note"] == NOTE
    assert "clinical" in NOTE
    assert str(tmp_path) not in run.report.read_text(encoding="utf-8")  # no paths


def test_lost_records_are_an_error(tmp_path: Path) -> None:
    run = Run(tmp_path)
    with pytest.raises(PipelineError, match="2 records for 3 input records"):
        run(FakeBcftools(records=ANNOTATED[:2]))
    assert not run.annotated.exists()


def test_csq_failure_leaves_no_output(tmp_path: Path) -> None:
    run = Run(tmp_path)
    message = "bcftools failed: the fasta reference does not match the VCF REF allele"
    with pytest.raises(PipelineError, match="does not match the VCF REF"):
        run(FakeBcftools(fail=message))
    assert not run.annotated.exists() and not run.report.exists()
    assert list(run.out.iterdir()) == []


def test_missing_reference_is_reported(tmp_path: Path) -> None:
    run = Run(tmp_path)
    run.gff.unlink()
    with pytest.raises(PipelineError, match="does not exist"):
        run(FakeBcftools())


def test_damaged_reference_is_reported(tmp_path: Path) -> None:
    run = Run(tmp_path)
    run.fasta.write_bytes(b"\x1f\x8b not really gzip")
    with pytest.raises(PipelineError, match="cannot read the reference FASTA"):
        run(FakeBcftools())


@pytest.mark.parametrize("missing", ["vcf", "fasta", "gff"])
def test_missing_input_stops_the_rule_before_any_tool_runs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], missing: str
) -> None:
    # Empty inputs reach bcftools, which refuses them; that is run for real in the pipeline test.
    run = Run(tmp_path)
    inputs = {"vcf": run.vcf, "fasta": run.fasta, "gff": run.gff}
    inputs[missing] = tmp_path / "absent.file"
    arguments = ["--config", str(CONFIG_PATH), "--annotated", str(run.annotated)]
    for name, path in inputs.items():
        arguments += [f"--{name}", str(path)]
    bcftools = FakeBcftools()
    assert main([*arguments, "--report", str(run.report)], run=bcftools) == 1
    error = capsys.readouterr().err
    assert error.startswith("error: input ") and "absent.file" in error
    assert not bcftools.commands and not run.out.exists()


def test_main_reports_errors_without_a_traceback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = Run(tmp_path)
    arguments = [
        "--config", str(CONFIG_PATH), "--vcf", str(run.vcf), "--fasta", str(run.fasta),
        "--gff", str(tmp_path / "absent.gff3"), "--annotated", str(run.annotated),
        "--report", str(run.report),
    ]  # fmt: skip
    assert main(arguments, run=FakeBcftools()) == 1
    assert capsys.readouterr().err.startswith("error: input ")
