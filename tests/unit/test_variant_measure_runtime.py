"""The runtime and memory measurement: parsing and process-tree arithmetic, not a real run."""

from pathlib import Path

import pytest

import measure_runtime as mr

TIME_V = """\tCommand being timed: "snakemake --cores 2"
\tUser time (seconds): 187.81
\tSystem time (seconds): 25.01
\tPercent of CPU this job got: 127%
\tElapsed (wall clock) time (h:mm:ss or m:ss): 2:47.36
\tAverage shared text size (kbytes): 0
\tMaximum resident set size (kbytes): 88796
\tExit status: 0
"""


def test_the_output_of_time_v_is_read() -> None:
    parsed = mr.parse_time_output(TIME_V)
    assert parsed["wall_seconds"] == pytest.approx(167.36)
    assert parsed["user_seconds"] == 187.81 and parsed["system_seconds"] == 25.01
    assert parsed["max_rss_kb"] == 88796 and parsed["exit_status"] == 0


def test_a_wall_clock_with_hours_is_read() -> None:
    text = TIME_V.replace("2:47.36", "1:02:03.5")
    assert mr.parse_time_output(text)["wall_seconds"] == pytest.approx(3723.5)


def test_output_without_the_expected_lines_is_an_error_not_zeros() -> None:
    with pytest.raises(mr.MeasureError, match="cannot read"):
        mr.parse_time_output("Command terminated by signal 9\n")


def test_the_process_tree_below_one_process_is_found() -> None:
    parents = {10: 1, 11: 10, 12: 11, 13: 10, 20: 1, 21: 20}
    assert mr.descendants(10, parents) == {10, 11, 12, 13}
    assert mr.descendants(99, parents) == {99}


def test_the_sampler_keeps_the_largest_sum_and_the_largest_single_process() -> None:
    readings = iter(
        [
            ({10: 1, 11: 10, 99: 1}, {10: 100, 11: 300, 99: 5000}),  # 99 is not in the tree
            ({10: 1, 11: 10, 12: 10}, {10: 100, 11: 200, 12: 250}),
            ({10: 1}, {10: 100}),
        ]
    )
    sampler = mr.Sampler(10, reader=lambda: next(readings))
    for _ in range(3):
        sampler.sample_once()
    assert sampler.peak_total == 550  # 100 + 200 + 250, not the 5000 of another tree
    assert sampler.peak_single == 300
    assert sampler.samples == 3


def test_the_commands_are_those_of_the_readme() -> None:
    fixture = mr.snakemake_command("fixture", "results/x", 2)
    assert fixture[:2] == ["snakemake", "--snakefile"]
    assert "--sdm" in fixture and "conda" in fixture
    assert "results_dir=results/x" in fixture
    assert any(item.startswith("input_vcf=tests/fixtures/variants/") for item in fixture)
    full = mr.snakemake_command("full", "results/y", 2)
    assert not any(item.startswith(("input_vcf=", "reference_fasta=")) for item in full)
    with pytest.raises(mr.MeasureError):
        mr.snakemake_command("other", "r", 2)


def test_fewer_than_three_repeats_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = mr.main(["--case", "fixture", "--repeats", "2", "--out", str(tmp_path / "r.tsv")])
    assert code == 1
    assert "at least 3 repeats" in capsys.readouterr().err
    assert not (tmp_path / "r.tsv").exists()
