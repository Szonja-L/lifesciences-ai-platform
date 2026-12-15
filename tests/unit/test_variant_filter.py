"""Rule filter_variants (with a fake bcftools), output hashing and the rule environments.

Whether the bcftools expressions select the right records is checked with the real tool
in tests/workflow/test_variant_pipeline.py.
"""

import gzip
import json
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
import yaml

from filter_variants import filter_variants, main
from output_hashes import (
    HASH_EXCLUDE_END,
    HASH_EXCLUDE_START,
    OUTPUTS,
    content_hash,
    differences,
    hash_outputs,
    parse_hashes,
)
from output_hashes import main as hashes_main
from pipeline_io import BGZF_EOF, PipelineError
from variant_config import PipelineConfig

ROOT = Path(__file__).resolve().parents[2]
PIPELINE = ROOT / "pipelines/variant_annotation"
CONFIG_PATH = PIPELINE / "config/config.yaml"
EXPECTED = ROOT / "tests/fixtures/variants/expected_outputs.sha256"


def config_data(**filters: object) -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
    data["filters"] |= filters
    return data


def config(**filters: object) -> PipelineConfig:
    return PipelineConfig.model_validate(config_data(**filters))


def vcf_bytes(records: int, tags: Sequence[str] = ("AF", "SVTYPE")) -> bytes:
    header = ["##fileformat=VCFv4.2", *(f"##INFO=<ID={tag},Number=1>" for tag in tags), "#CHROM"]
    lines = header + [f"chr22\t{number}" for number in range(records)]
    return gzip.compress("".join(f"{line}\n" for line in lines).encode()) + BGZF_EOF


class FakeBcftools:
    """Writes, for each filtering call in turn, a file with the next scripted count."""

    def __init__(self, *counts: int, without_frequency: int = 0, fail_on: str = "") -> None:
        self.counts = list(counts)
        self.without_frequency = without_frequency
        self.fail_on = fail_on
        self.tags: Sequence[str] = ()  # INFO tags of the input; bcftools keeps the header
        self.commands: list[list[str]] = []

    def __call__(self, command: Sequence[str]) -> str:
        self.commands.append(list(command))
        if self.fail_on and self.fail_on in command:
            raise PipelineError("bcftools failed with exit code 1")
        if command[1] == "index":
            Path(f"{command[-1]}.tbi").write_bytes(b"index")
        elif "--output" in command:
            records = 0 if "--header-only" in command else self.counts.pop(0)
            output = Path(command[command.index("--output") + 1])
            output.write_bytes(vcf_bytes(records, self.tags))
        else:
            return "record without AF\n" * self.without_frequency
        return ""

    def options(self, name: str) -> list[str]:
        return [c[c.index(name) + 1] for c in self.commands if name in c]


class Run:
    def __init__(self, root: Path, tags: Sequence[str] = ("AF", "SVTYPE"), records: int = 10):
        self.tags = tags
        self.input = root / "input.vcf.gz"
        self.input.write_bytes(vcf_bytes(records, tags))
        self.out = root / "filtered"
        self.paths = {
            "filtered": self.out / "filtered.vcf.gz",
            "structural": self.out / "structural.vcf.gz",
            "report": self.out / "filter_report.json",
        }

    def __call__(self, settings: PipelineConfig, bcftools: FakeBcftools) -> dict[str, Any]:
        bcftools.tags = self.tags
        result = filter_variants(settings, vcf=self.input, run=bcftools, **self.paths)
        assert json.loads(self.paths["report"].read_text(encoding="utf-8")) == result
        return result


def removed(result: dict[str, Any]) -> dict[str, int]:
    return {step["filter"]: step["removed"] for step in result["steps"]}


def test_committed_settings(tmp_path: Path) -> None:
    run = Run(tmp_path)
    bcftools = FakeBcftools(10, 2, 8)  # FILTER step, structural file, remaining records
    result = run(config(), bcftools)
    assert removed(result) == {
        "allowed_filter_values": 0,
        "structural_variants": 2,
        "panel_allele_frequency.min": 0,
        "panel_allele_frequency.max": 0,
    }
    assert (result["input_records"], result["kept_records"]) == (10, 8)
    assert result["structural_records_set_aside"] == 2
    assert bcftools.options("--apply-filters") == [".,PASS"]
    assert bcftools.options("--include") == ['INFO/SVTYPE!="."']
    assert bcftools.options("--exclude") == ['INFO/SVTYPE!="."']
    assert all("--no-version" in c for c in bcftools.commands if c[1] == "view")
    assert sorted(path.name for path in run.out.iterdir()) == [
        "filter_report.json",
        "filtered.vcf.gz",
        "filtered.vcf.gz.tbi",
        "structural.vcf.gz",
    ]


def test_frequency_bounds(tmp_path: Path) -> None:
    bcftools = FakeBcftools(10, 0, 10, 7, 6)
    frequency = {"min": 0.01, "max": 0.99}
    result = Run(tmp_path)(config(panel_allele_frequency=frequency), bcftools)
    assert removed(result)["panel_allele_frequency.min"] == 3
    assert removed(result)["panel_allele_frequency.max"] == 1
    assert bcftools.options("--exclude")[1:] == ["INFO/AF<0.01", "INFO/AF>0.99"]


@pytest.mark.parametrize(
    ("settings", "tags"),
    [("keep", ("AF", "SVTYPE")), ("set_aside", ("AF",))],  # kept, or none can exist
)
def test_nothing_set_aside(tmp_path: Path, settings: str, tags: tuple[str, ...]) -> None:
    bcftools = FakeBcftools(10)
    result = Run(tmp_path, tags)(config(structural_variants=settings), bcftools)
    assert removed(result)["structural_variants"] == 0
    assert result["structural_records_set_aside"] == 0
    assert not bcftools.options("--exclude")
    assert any("--header-only" in command for command in bcftools.commands)


@pytest.mark.parametrize(
    ("tags", "bcftools", "message"),
    [
        (("SVTYPE",), FakeBcftools(10, 0, 10), "declares no INFO/AF"),
        (("AF", "SVTYPE"), FakeBcftools(10, 0, 10, without_frequency=4), "4 records have no AF"),
        (("AF", "SVTYPE"), FakeBcftools(10, 0, 10, 0, 0), "no records are left"),
        (("AF", "SVTYPE"), FakeBcftools(10, fail_on="index"), "exit code 1"),
    ],
)
def test_failure_leaves_no_output(
    tmp_path: Path, tags: tuple[str, ...], bcftools: FakeBcftools, message: str
) -> None:
    run = Run(tmp_path, tags)
    if bcftools.fail_on:
        bcftools.counts = [10, 0, 10, 9]
    settings = config(panel_allele_frequency={"min": 0.5, "max": None})
    with pytest.raises(PipelineError, match=message):
        run(settings, bcftools)
    assert list(run.out.iterdir()) == []


def test_bad_filter_settings_stop_the_rule(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "config.yaml"
    path.write_text(
        yaml.safe_dump(config_data(panel_allele_frequency={"min": 0.9, "max": 0.1})),
        encoding="utf-8",
    )
    run = Run(tmp_path)
    arguments = ["--config", str(path), "--vcf", str(run.input)]
    for name, output in run.paths.items():
        arguments += [f"--{name}", str(output)]
    bcftools = FakeBcftools()
    assert main(arguments, run=bcftools) == 1
    assert "min is greater than max" in capsys.readouterr().err
    assert not bcftools.commands and not run.out.exists()


@pytest.mark.parametrize(
    ("broken", "content"),
    [("config", None), ("config", b""), ("vcf", None)],
    ids=["missing-config", "empty-config", "missing-vcf"],
)
def test_missing_or_empty_input_stops_the_rule_before_any_tool_runs(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    broken: str,
    content: bytes | None,
) -> None:
    # An empty VCF reaches bcftools, which refuses it; that is run for real in the pipeline test.
    run = Run(tmp_path)
    bad = tmp_path / "unusable.txt"
    if content is not None:
        bad.write_bytes(content)
    inputs = {"config": CONFIG_PATH, "vcf": run.input} | {broken: bad}
    arguments = ["--config", str(inputs["config"]), "--vcf", str(inputs["vcf"])]
    for name, output in run.paths.items():
        arguments += [f"--{name}", str(output)]
    bcftools = FakeBcftools()
    error = _clean_failure(main(arguments, run=bcftools), capsys)
    assert "unusable.txt" in error
    assert not bcftools.commands
    assert not run.out.exists() or not list(run.out.iterdir())


def _clean_failure(code: int, capsys: pytest.CaptureFixture[str]) -> str:
    error = capsys.readouterr().err
    assert code == 1 and error.startswith("error: ") and "Traceback" not in error
    return error


# ------------------------------------------------------------ output hashes


def write_outputs(results: Path, stats_version: str = "1.25") -> None:
    for name in OUTPUTS:
        path = results / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if name.endswith(".gz"):
            path.write_bytes(gzip.compress(name.encode()))
        elif name.endswith(".stats.txt"):
            text = f"# bcftools {stats_version}\nID\t0\t/some/{stats_version}\nSN\t0\trecords:\t1\n"
            path.write_bytes(text.encode())
        elif name.endswith("manifest.json"):
            path.write_text(json.dumps({"tool_versions": {"python": stats_version}}), "utf-8")
        elif name.endswith("report.html"):
            text = f"<p>report</p>{HASH_EXCLUDE_START}{stats_version}{HASH_EXCLUDE_END}\n"
            path.write_text(text, encoding="utf-8")
        else:
            path.write_bytes(b"{}\n")


def test_hashes_ignore_versions_paths_and_compression(tmp_path: Path) -> None:
    write_outputs(tmp_path / "a", "1.25")
    write_outputs(tmp_path / "b", "9.99")
    assert hash_outputs(tmp_path / "a") == hash_outputs(tmp_path / "b")
    other = tmp_path / "other.vcf.gz"
    other.write_bytes(gzip.compress(b"filtered/filtered.vcf.gz", compresslevel=1, mtime=5))
    assert content_hash(other) == hash_outputs(tmp_path / "a")["filtered/filtered.vcf.gz"]


def test_hashes_see_changed_content(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write_outputs(tmp_path)
    expected = tmp_path / "expected.sha256"
    assert hashes_main([str(tmp_path)]) == 0
    expected.write_text(capsys.readouterr().out, encoding="utf-8")
    assert hashes_main([str(tmp_path), "--expected", str(expected)]) == 0
    (tmp_path / "qc/input.stats.txt").write_bytes(b"SN\t0\trecords:\t2\n")
    assert hashes_main([str(tmp_path), "--expected", str(expected)]) == 1
    assert "qc/input.stats.txt: expected" in capsys.readouterr().err


def test_missing_output_is_an_error(tmp_path: Path) -> None:
    write_outputs(tmp_path)
    (tmp_path / OUTPUTS[0]).unlink()
    with pytest.raises(PipelineError, match="cannot read the output"):
        hash_outputs(tmp_path)


def test_bad_expected_list() -> None:
    with pytest.raises(PipelineError, match="sha256"):
        parse_hashes("not a hash line\n")
    assert differences({"a": "1"}, {}) == ["a: expected 1, got nothing"]


def test_committed_hashes_cover_every_output() -> None:
    assert list(parse_hashes(EXPECTED.read_text(encoding="utf-8"))) == list(OUTPUTS)


# ------------------------------------------------------------ rule environments


def test_every_rule_has_its_own_environment() -> None:
    snakefile = (PIPELINE / "workflow/Snakefile").read_text(encoding="utf-8")
    used = re.findall(r'"envs/([a-z_]+)\.yaml"', snakefile)
    # qc_stats_filtered reuses the rule qc_stats_input, environment included.
    assert used == [
        "validate_vcf",
        "validate_samples",
        "qc_stats",
        "filter_variants",
        "annotate_variants",
        # The three reporting rules share one environment file.
        "report",
        "report",
        "report",
    ]
    for name in used:
        assert (PIPELINE / f"workflow/envs/{name}.yaml").is_file()


def test_environments_agree_on_the_tool_versions() -> None:
    pins: dict[str, set[str]] = {}
    for path in (PIPELINE / "workflow/envs").glob("*.yaml"):
        for dependency in yaml.safe_load(path.read_text(encoding="utf-8"))["dependencies"]:
            name, _, version = dependency.partition("=")
            assert version, f"{path.name}: {name} has no version"
            pins.setdefault(name, set()).add(version)
    assert pins["bcftools"] == pins["htslib"] == {"1.25"}
    assert all(len(versions) == 1 for versions in pins.values()), pins
