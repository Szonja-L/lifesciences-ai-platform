"""The pipeline config schema: the committed file loads, bad values are rejected."""

import copy
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml

from variant_config import ConfigError, load_config

CONFIG_PATH = (
    Path(__file__).resolve().parents[2]
    / "pipelines"
    / "variant_annotation"
    / "config"
    / "config.yaml"
)

Change = Callable[[dict[str, Any]], None]


def committed() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
    return data


def write(tmp_path: Path, data: object) -> Path:
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return path


def test_committed_config_is_valid() -> None:
    config = load_config(CONFIG_PATH)
    assert config.region.locus == "chr22:30000000-30500000"
    assert config.dataset.vcf.md5 == "a2653cc7a1c8d03a96ca4f14d0fabdd2"
    assert config.dataset.vcf_url.startswith("https://ftp.1000genomes.ebi.ac.uk/")
    assert config.dataset.index_url == f"{config.dataset.vcf_url}.tbi"
    assert config.dataset.sample_metadata.name == "20130606_g1k_3202_samples_ped_population.txt"
    assert config.output_dir == "data/raw/variants"
    assert (config.schema_version, config.config_version) == (2, "2.0.0")
    assert config.filters.structural_variants == "set_aside"
    assert config.filters.allowed_filter_values == [".", "PASS"]
    frequency = config.filters.panel_allele_frequency
    assert (frequency.min, frequency.max) == (None, None)


def setting(*keys: str, value: object) -> Change:
    def change(data: dict[str, Any]) -> None:
        target = data
        for key in keys[:-1]:
            target = target[key]
        target[keys[-1]] = value

    return change


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (setting("schema_version", value=1), "schema_version"),
        (setting("config_version", value="latest"), "config_version"),
        (setting("surprise", value=True), "Extra inputs"),
        (setting("region", "regoin", value=1), "Extra inputs"),
        (setting("region", "start", value=0), "greater than 0"),
        (setting("region", "end", value=29_999_999), "before region start"),
        (setting("region", "end", value=40_000_000), "the limit is"),
        (setting("region", "contig", value="22"), "contig"),
        (setting("region", "contig", value="chr21"), "does not match the file"),
        (setting("region", "expected_records", value=0), "greater than 0"),
        (setting("dataset", "genome_build", value="GRCh37"), "genome_build"),
        (setting("dataset", "collection_url", value="http://example.org/x"), "collection_url"),
        (setting("dataset", "collection_url", value="https://example.org/x/"), "collection_url"),
        (setting("dataset", "folder", value="../elsewhere"), "relative path"),
        (setting("dataset", "manifest", value="a/b.txt"), "manifest"),
        (setting("dataset", "vcf", "md5", value="not-a-checksum"), "md5"),
        (setting("dataset", "vcf", "size_bytes", value=-1), "greater than 0"),
        (setting("dataset", "sample_metadata", "file", value="/etc/passwd"), "relative path"),
        (setting("dataset", "sample_metadata", "sha256", value="abc"), "sha256"),
        (setting("output_dir", value="results"), "which git ignores"),
        (setting("output_dir", value="data/raw/../../src"), "relative path"),
        (setting("output_dir", value="/tmp/data/raw"), "relative path"),
        (setting("output_dir", value="C:/data/raw"), "relative path"),
        (setting("region", "contig_length", value=30_400_000), "beyond contig_length"),
        (setting("filters", "structural_variants", value="drop"), "structural_variants"),
        (setting("filters", "min_quality", value=30), "Extra inputs"),
        (setting("filters", "allowed_filter_values", value=[]), "at least 1 item"),
        (setting("filters", "allowed_filter_values", value=["PASS", "PASS"]), "twice"),
        (setting("filters", "allowed_filter_values", value=["PASS,."]), "allowed_filter_values"),
        (setting("filters", "allowed_filter_values", value=["-e"]), "allowed_filter_values"),
        (setting("filters", "panel_allele_frequency", "min", value=-0.1), "greater than or equal"),
        (setting("filters", "panel_allele_frequency", "max", value=1.5), "less than or equal"),
        (setting("filters", "panel_allele_frequency", "max", value="0.5"), "valid number"),
        (setting("filters", "panel_allele_frequency", value={"min": 0.01}), "max"),
        (
            setting("filters", "panel_allele_frequency", value={"min": 0.6, "max": 0.4}),
            "greater than",
        ),
    ],
)
def test_invalid_values_are_rejected(tmp_path: Path, change: Change, message: str) -> None:
    data = copy.deepcopy(committed())
    change(data)
    with pytest.raises(ConfigError, match=message):
        load_config(write(tmp_path, data))


@pytest.mark.parametrize("section", ["region", "filters"])
def test_missing_section_is_rejected(tmp_path: Path, section: str) -> None:
    data = committed()
    del data[section]
    with pytest.raises(ConfigError, match=section):
        load_config(write(tmp_path, data))


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="cannot read config"):
        load_config(tmp_path / "absent.yaml")


@pytest.mark.parametrize("text", ["region: [unclosed", "- just\n- a list\n", ""])
def test_unusable_text(tmp_path: Path, text: str) -> None:
    path = tmp_path / "config.yaml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(path)
