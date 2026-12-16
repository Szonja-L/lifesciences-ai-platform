"""Measure the runtime and memory of whole pipeline runs, several times each (task 3.7).

    python pipelines/variant_annotation/workflow/scripts/measure_runtime.py \
        --case fixture --repeats 5 --out evaluation/variant_pipeline/v1/runtime.tsv

Each run is `snakemake` on a fresh results folder, wrapped in GNU `/usr/bin/time -v`. That
reports the **largest single process** (the biggest resident set of any one process it ran),
not the sum over processes; Snakemake, `bcftools` and Python run as separate processes. So a
second number is taken by sampling `/proc` every 0.2 s: the sum over the whole process tree
of each process's proportional set size (shared pages counted once; resident size where the
kernel does not give it). A sample can miss a short peak, so this figure is a lower bound of
the true peak. Both figures are reported, each with what it measures.

Linux or WSL2 only. The rule environments must already exist (their build is not timed),
the repository should be in the Linux file system and not below `/mnt/c` (ADR 0025), and
Snakemake must be on PATH. The pipeline is not changed: no benchmark directive is added.
Research and education only.
"""

import argparse
import csv
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import threading
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[4]
PIPELINE = "pipelines/variant_annotation"
FIXTURES = "tests/fixtures/variants"
FIXTURE_CONFIG = [
    f"input_vcf={FIXTURES}/chr22_30300000_30399999.7samples.vcf",
    f"sample_table={FIXTURES}/7samples_ped_population.txt",
    f"reference_fasta={FIXTURES}/reference/Homo_sapiens.GRCh38.dna.chromosome.22.fixture.fa.gz",
    f"reference_gff={FIXTURES}/reference/Homo_sapiens.GRCh38.116.chromosome.22.fixture.gff3",
]
SAMPLE_INTERVAL_SECONDS = 0.2
COLUMNS = [
    "case",
    "run",
    "started_utc",
    "wall_seconds",
    "user_seconds",
    "system_seconds",
    "time_v_largest_single_process_kb",
    "sampled_peak_process_tree_pss_kb",
    "sampled_peak_single_process_pss_kb",
    "samples",
    "exit_status",
]


class MeasureError(Exception):
    """A run could not be measured."""


def snakemake_command(case: str, results_dir: str, cores: int) -> list[str]:
    """The command of a README run: the fixture, or the downloaded full region."""
    if case not in ("fixture", "full"):
        raise MeasureError(f"unknown case {case!r}: use fixture or full")
    command = [
        "snakemake",
        "--snakefile",
        f"{PIPELINE}/workflow/Snakefile",
        "--directory",
        PIPELINE,
        "--sdm",
        "conda",
        "--cores",
        str(cores),
        "--config",
        f"results_dir={results_dir}",
    ]
    if case == "fixture":
        command += FIXTURE_CONFIG
    return command


def parse_time_output(text: str) -> dict[str, float]:
    """Wall, user and system seconds and the largest resident set, from `time -v` output."""
    values: dict[str, str] = {}
    for line in text.splitlines():
        label, separator, value = line.strip().rpartition(": ")
        if separator:
            values[label] = value
    try:
        wall = _clock_seconds(values["Elapsed (wall clock) time (h:mm:ss or m:ss)"])
        return {
            "wall_seconds": wall,
            "user_seconds": float(values["User time (seconds)"]),
            "system_seconds": float(values["System time (seconds)"]),
            "max_rss_kb": float(values["Maximum resident set size (kbytes)"]),
            "exit_status": float(values["Exit status"]),
        }
    except (KeyError, ValueError) as error:
        raise MeasureError(f"cannot read the output of `time -v`: {error!r}") from error


def _clock_seconds(text: str) -> float:
    seconds = 0.0
    for part in text.split(":"):
        seconds = seconds * 60 + float(part)
    return seconds


def descendants(root: int, parents: Mapping[int, int]) -> set[int]:
    """`root` and every process below it, given each process's parent."""
    found = {root}
    changed = True
    while changed:
        changed = False
        for pid, parent in parents.items():
            if parent in found and pid not in found:
                found.add(pid)
                changed = True
    return found


def read_processes() -> tuple[dict[int, int], dict[int, int]]:
    """From /proc: each process's parent and its memory in kB (PSS, else resident size)."""
    parents: dict[int, int] = {}
    memory: dict[int, int] = {}
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        try:
            stat = (entry / "stat").read_text()
            # The command name sits in parentheses and may contain spaces.
            parents[pid] = int(stat[stat.rindex(")") + 2 :].split()[1])
            memory[pid] = _memory_kb(entry)
        except (OSError, ValueError, IndexError):
            continue  # the process ended while it was read
    return parents, memory


def _memory_kb(entry: Path) -> int:
    for name, key in (("smaps_rollup", "Pss:"), ("status", "VmRSS:")):
        try:
            for line in (entry / name).read_text().splitlines():
                if line.startswith(key):
                    return int(line.split()[1])
        except OSError:
            continue
    return 0


class Sampler(threading.Thread):
    """Peak memory of a process tree, sampled."""

    def __init__(
        self,
        root: int,
        reader: Callable[[], tuple[dict[int, int], dict[int, int]]] = read_processes,
        interval: float = SAMPLE_INTERVAL_SECONDS,
    ) -> None:
        super().__init__(daemon=True)
        self.root, self.reader, self.interval = root, reader, interval
        self.peak_total = 0
        self.peak_single = 0
        self.samples = 0
        self._stop_event = threading.Event()

    def sample_once(self) -> None:
        parents, memory = self.reader()
        members = descendants(self.root, parents)
        sizes = [memory.get(pid, 0) for pid in members]
        self.samples += 1
        self.peak_total = max(self.peak_total, sum(sizes))
        self.peak_single = max(self.peak_single, max(sizes, default=0))

    def run(self) -> None:
        while not self._stop_event.is_set():
            self.sample_once()
            self._stop_event.wait(self.interval)

    def stop(self) -> None:
        self._stop_event.set()
        self.join()


def measure_once(command: Sequence[str], cwd: Path) -> dict[str, float | int | str]:
    with tempfile.TemporaryDirectory() as folder:
        timing = Path(folder) / "time.txt"
        started = datetime.now(UTC)
        process = subprocess.Popen(  # tool output goes to the terminal
            ["/usr/bin/time", "-v", "-o", str(timing), *command],
            cwd=cwd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        sampler = Sampler(process.pid)
        sampler.start()
        process.wait()
        sampler.stop()
        if not timing.is_file():
            raise MeasureError("/usr/bin/time wrote no output; is GNU time installed?")
        parsed = parse_time_output(timing.read_text())
    return {
        "started_utc": started.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "wall_seconds": round(parsed["wall_seconds"], 2),
        "user_seconds": round(parsed["user_seconds"], 2),
        "system_seconds": round(parsed["system_seconds"], 2),
        "time_v_largest_single_process_kb": int(parsed["max_rss_kb"]),
        "sampled_peak_process_tree_pss_kb": sampler.peak_total,
        "sampled_peak_single_process_pss_kb": sampler.peak_single,
        "samples": sampler.samples,
        "exit_status": int(parsed["exit_status"]),
    }


def environment(root: Path) -> dict[str, object]:
    """Where and with what the measurements were made."""

    def first_line(command: Sequence[str]) -> str:
        try:
            out = subprocess.run(command, capture_output=True, text=True, check=False).stdout
        except OSError:
            return "unavailable"
        return out.strip().splitlines()[0] if out.strip() else "unavailable"

    cpu = next(
        (
            line.split(":", 1)[1].strip()
            for line in Path("/proc/cpuinfo").read_text().splitlines()
            if line.startswith("model name")
        ),
        "unknown",
    )
    memory = next(
        (
            line.split()[1]
            for line in Path("/proc/meminfo").read_text().splitlines()
            if line.startswith("MemTotal")
        ),
        "0",
    )
    return {
        "kernel": platform.release(),
        "cpu_model": cpu,
        "logical_cpus": os.cpu_count(),
        "memory_total_kb": int(memory),
        "repository_path": str(root),
        "filesystem_of_repository": first_line(["stat", "-f", "-c", "%T", str(root)]),
        "snakemake": first_line(["snakemake", "--version"]),
        "git_commit": first_line(["git", "-C", str(root), "rev-parse", "HEAD"]),
        "python": platform.python_version(),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Time and measure whole pipeline runs.")
    parser.add_argument("--case", choices=["fixture", "full"], required=True)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--cores", type=int, default=2)
    parser.add_argument("--out", type=Path, required=True, help="TSV, appended to")
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    arguments = parser.parse_args(argv)
    if arguments.repeats < 3:
        print("error: at least 3 repeats: this machine's timings vary", file=sys.stderr)
        return 1
    if not sys.platform.startswith("linux"):
        print("error: Linux or WSL2 only (needs /usr/bin/time and /proc)", file=sys.stderr)
        return 1
    if shutil.which("snakemake") is None:
        print("error: snakemake is not on PATH", file=sys.stderr)
        return 1
    root: Path = arguments.root.resolve()
    if str(root).startswith("/mnt/"):
        print(
            f"error: {root} is on a Windows drive; clone into the Linux file system",
            file=sys.stderr,
        )
        return 1
    arguments.out.parent.mkdir(parents=True, exist_ok=True)
    new_file = not arguments.out.exists()
    results_root = root / PIPELINE / "results" / "measure"
    try:
        with arguments.out.open("a", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=COLUMNS, delimiter="\t", lineterminator="\n")
            if new_file:
                writer.writeheader()
            for run in range(1, arguments.repeats + 1):
                results = results_root / f"{arguments.case}-{run}"
                shutil.rmtree(results, ignore_errors=True)
                command = snakemake_command(
                    arguments.case, str(results.relative_to(root)), arguments.cores
                )
                row = measure_once(command, root)
                writer.writerow({"case": arguments.case, "run": run, **row})
                handle.flush()
                shutil.rmtree(results, ignore_errors=True)
                print(
                    f"{arguments.case} run {run}: {row['wall_seconds']} s, "
                    f"exit {row['exit_status']}"
                )
                if row["exit_status"] != 0:
                    raise MeasureError(f"run {run} failed (exit {row['exit_status']})")
        sidecar = arguments.out.with_name("runtime_environment.json")
        sidecar.write_text(
            json.dumps(environment(root), indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    except (MeasureError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
