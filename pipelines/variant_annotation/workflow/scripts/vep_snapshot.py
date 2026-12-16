"""A cached snapshot of Ensembl VEP consequences for the comparison set (task 3.7).

Reads the pipeline's `filtered.vcf.gz` and sends **only CHROM, POS, REF and ALT** of each
record, 200 at a time, to the VEP REST endpoint for human. Each request is stored as one
file, so a stopped run resumes where it stopped and a finished one makes no request at all.
`manifest.json` is written last and records the Ensembl release read before and after the
calls, the retrieval times, the parameters and the SHA-256 of every file.

    python pipelines/variant_annotation/workflow/scripts/vep_snapshot.py \
        --vcf <results>/filtered/filtered.vcf.gz --out evaluation/variant_pipeline/v1/vep_snapshot

This is the only step of the project that uses the network for annotation (ADR 0022, 0026).
No sample, genotype, identifier or personal detail is sent, and the client name is generic.
Standard library and the pipeline's own modules only. Research and education only.

Politeness: at most one request a second (the published limit is 55,000 an hour), `429`
answers wait for `Retry-After`, server errors back off, and five failures in a row stop the
run. VEP REST has no release parameter, so if the server is not on the expected release the
run stops before sending anything.
"""

import argparse
import gzip
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pipeline_io import PipelineError, vcf_lines
from variant_config import ConfigError, load_config

REPO_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_CONFIG = REPO_ROOT / "pipelines" / "variant_annotation" / "config" / "config.yaml"

SERVER = "https://rest.ensembl.org"
VEP_URL = f"{SERVER}/vep/homo_sapiens/region"
BATCH_SIZE = 200  # the documented maximum for one POST
MIN_INTERVAL_SECONDS = 1.0
MAX_ATTEMPTS = 5
MAX_WAIT_SECONDS = 300.0
LOW_REMAINING = 100  # wait for the rate-limit window to reset below this many requests
USER_AGENT = "variant-reference-comparison/1 (research prototype)"
SCHEMA_VERSION = 1
# No parameter beyond the defaults is set; the manifest says so, and which defaults apply
# is whatever the server's release does.
PARAMETERS: dict[str, object] = {"endpoint": VEP_URL, "options": "server defaults"}
NOTE = (
    "Research and educational use only. Consequences are predictions from gene models; "
    "they are not clinical interpretations."
)


class SnapshotError(PipelineError):
    """The snapshot cannot be taken or is not usable."""


class TransportError(Exception):
    """The request did not get an answer (no connection, timeout)."""


@dataclass(frozen=True)
class Response:
    status: int
    headers: Mapping[str, str]  # keys in lower case
    body: bytes


Transport = Callable[[str, str, bytes | None], Response]
Sleep = Callable[[float], None]
Clock = Callable[[], datetime]


def http_transport(method: str, url: str, body: bytes | None) -> Response:
    """One real HTTP call. Any HTTP status is an answer; a missing answer is an error."""
    request = urllib.request.Request(
        url,
        data=body,
        method=method,
        headers={
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=120) as reply:
            return Response(reply.status, _lower(reply.headers.items()), reply.read())
    except urllib.error.HTTPError as error:
        return Response(error.code, _lower(error.headers.items()), error.read())
    except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
        raise TransportError(str(error)) from error


def _lower(items: Sequence[tuple[str, str]] | Any) -> dict[str, str]:
    return {key.lower(): value for key, value in items}


# ------------------------------------------------------------------ the variant set


@dataclass(frozen=True, order=True)
class Variant:
    pos: int
    ref: str
    alt: str
    chrom: str = "22"

    def vep_line(self) -> str:
        """VCF-style line with nothing but the four fields; VEP normalises indels itself."""
        return f"{self.chrom} {self.pos} . {self.ref} {self.alt} . . ."


def read_variants(vcf: Path) -> tuple[list[Variant], int]:
    """The distinct (CHROM, POS, REF, ALT) of a VCF, sorted, and how many were repeats."""
    seen: set[Variant] = set()
    repeats = 0
    for line in vcf_lines(vcf):
        if line.startswith("#"):
            continue
        fields = line.rstrip("\r\n").split("\t")
        if len(fields) < 5:
            raise SnapshotError(f"{vcf}: a record has fewer than 5 columns")
        chrom, pos, _id, ref, alt = fields[:5]
        if "," in alt or alt.startswith("<"):
            raise SnapshotError(f"{vcf}: {chrom}:{pos} has ALT {alt!r}; one plain allele needed")
        try:
            variant = Variant(int(pos), ref, alt, chrom.removeprefix("chr"))
        except ValueError as error:
            raise SnapshotError(f"{vcf}: bad POS {pos!r}") from error
        if variant in seen:
            repeats += 1
        seen.add(variant)
    if not seen:
        raise SnapshotError(f"{vcf} has no records")
    return sorted(seen), repeats


def batches(variants: Sequence[Variant], size: int = BATCH_SIZE) -> list[list[str]]:
    lines = [variant.vep_line() for variant in variants]
    return [lines[start : start + size] for start in range(0, len(lines), size)]


# ------------------------------------------------------------------ the cache


def request_key(lines: Sequence[str]) -> str:
    """Name of a request's cache file: a hash of what is sent and where."""
    payload = json.dumps({"parameters": PARAMETERS, "variants": list(lines)}, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:20]


def _write_gzip_json(path: Path, value: object) -> None:
    """Atomic and byte-stable: a temporary file, no time stamp in the gzip header."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    text = json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n"
    with temporary.open("wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as packed:
        packed.write(text.encode("utf-8"))
    os.replace(temporary, path)


def read_entry(path: Path) -> dict[str, Any]:
    try:
        with gzip.open(path, "rt", encoding="utf-8") as handle:
            entry = json.load(handle)
    except (OSError, EOFError, ValueError) as error:
        raise SnapshotError(
            f"cache file {path} is damaged ({error}); delete it to refetch"
        ) from error
    if not isinstance(entry, dict) or "status" not in entry or "request" not in entry:
        raise SnapshotError(f"cache file {path} is not a snapshot entry; delete it to refetch")
    return entry


# ------------------------------------------------------------------ the fetch


def _retry_wait(headers: Mapping[str, str]) -> float:
    for name in ("retry-after", "x-ratelimit-reset"):
        try:
            return max(float(headers[name]), 0.0)
        except (KeyError, ValueError):
            continue
    return 60.0


def _json_get(transport: Transport, sleep: Sleep, path: str) -> Any:
    response = _send_with_retries(transport, "GET", f"{SERVER}{path}", None, sleep)
    if response.status != 200:
        raise SnapshotError(f"GET {path} answered HTTP {response.status}")
    try:
        return json.loads(response.body)
    except ValueError as error:
        raise SnapshotError(f"GET {path} did not answer JSON") from error


def _send_with_retries(
    transport: Transport, method: str, url: str, body: bytes | None, sleep: Sleep
) -> Response:
    """Send until there is a definite answer. 429 waits for Retry-After; 5xx backs off."""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        last = attempt == MAX_ATTEMPTS
        try:
            response = transport(method, url, body)
        except TransportError as error:
            if last:
                raise SnapshotError(
                    f"no answer from {url} after {attempt} attempts: {error}"
                ) from error
            sleep(min(2.0**attempt * 2, 60.0))
            continue
        if response.status == 429:
            wait = _retry_wait(response.headers)
            if last or wait > MAX_WAIT_SECONDS:
                raise SnapshotError(
                    f"rate limited (HTTP 429, Retry-After {wait:.0f} s); stopping, "
                    "run again later to resume"
                )
            sleep(wait)
        elif response.status >= 500:
            if last:
                raise SnapshotError(f"{url} answered HTTP {response.status} {attempt} times")
            sleep(min(2.0**attempt * 2, 60.0))
        else:
            return response
    raise AssertionError("unreachable")  # pragma: no cover


@dataclass
class Counters:
    posts: int = 0  # requests actually sent in this run
    cached: int = 0  # requests answered from the cache in this run


def _fetch_request(
    lines: list[str],
    out_dir: Path,
    transport: Transport,
    sleep: Sleep,
    clock: Clock,
    counters: Counters,
    budget: int | None,
) -> list[dict[str, Any]]:
    """Entries for these variants: one if the server accepted them, more if it did not.

    A `400` means some line was malformed. The answer is stored, then the lines are split
    in halves until the bad one stands alone and is recorded as rejected.
    """
    path = out_dir / "requests" / f"{request_key(lines)}.json.gz"
    if path.is_file():
        entry = read_entry(path)
        counters.cached += 1
    else:
        if budget is not None and counters.posts >= budget:
            raise _BudgetReached
        body = json.dumps({"variants": lines}).encode("utf-8")
        response = _send_with_retries(transport, "POST", VEP_URL, body, sleep)
        counters.posts += 1
        entry = _entry_from(response, lines, clock)
        _write_gzip_json(path, entry)
        sleep(MIN_INTERVAL_SECONDS)
        remaining = response.headers.get("x-ratelimit-remaining")
        if remaining is not None and remaining.isdigit() and int(remaining) < LOW_REMAINING:
            sleep(min(_retry_wait(response.headers), MAX_WAIT_SECONDS))
    status = entry["status"]
    if status == 200:
        return [entry]
    if status == 400 and len(lines) > 1:
        half = len(lines) // 2
        return [
            entry,
            *_fetch_request(lines[:half], out_dir, transport, sleep, clock, counters, budget),
            *_fetch_request(lines[half:], out_dir, transport, sleep, clock, counters, budget),
        ]
    if status == 400:
        return [entry]  # one variant VEP rejects: recorded, not an error
    raise SnapshotError(f"VEP answered HTTP {status} for a request of {len(lines)} variants")


class _BudgetReached(Exception):
    pass


def _entry_from(response: Response, lines: list[str], clock: Clock) -> dict[str, Any]:
    try:
        parsed: Any = json.loads(response.body)
    except ValueError:
        parsed = None
    if response.status == 200 and not isinstance(parsed, list):
        raise SnapshotError("VEP answered 200 but not with a list of results")
    keep = ("x-ratelimit-limit", "x-ratelimit-remaining", "x-ratelimit-reset", "x-ratelimit-period")
    return {
        "request": {"url": VEP_URL, "variants": lines},
        "status": response.status,
        "retrieved_at": clock().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "rate_limit": {name: response.headers[name] for name in keep if name in response.headers},
        "response": parsed,
    }


def read_release(transport: Transport, sleep: Sleep) -> dict[str, Any]:
    """What the server says about its release and software, now."""
    data = _json_get(transport, sleep, "/info/data")
    software = _json_get(transport, sleep, "/info/software")
    rest = _json_get(transport, sleep, "/info/rest")
    if not isinstance(data, dict) or not isinstance(software, dict) or not isinstance(rest, dict):
        raise SnapshotError("the info endpoints did not answer JSON objects")
    return {
        "data_releases": data.get("releases"),
        "software_release": software.get("release"),
        "rest_api_version": rest.get("release"),
    }


def _release_matches(info: Mapping[str, Any], expected: int) -> bool:
    return bool(info["data_releases"] == [expected] and info["software_release"] == expected)


def take_snapshot(
    variants: Sequence[Variant],
    out_dir: Path,
    *,
    expected_release: int,
    set_description: Mapping[str, object],
    transport: Transport = http_transport,
    sleep: Sleep = time.sleep,
    clock: Clock = lambda: datetime.now(UTC),
    max_requests: int | None = None,
) -> dict[str, Any] | None:
    """Fetch what is missing and write the manifest. None if `max_requests` was reached."""
    release_before = read_release(transport, sleep)
    started = clock()
    if not _release_matches(release_before, expected_release):
        raise SnapshotError(
            f"Ensembl serves {release_before}, not release {expected_release}. Nothing was sent. "
            "Either the pins move to the new release (new config version and hashes) or the "
            "mismatch is recorded: that is Szonja's decision (ADR 0022)."
        )
    counters = Counters()
    entries: list[dict[str, Any]] = []
    try:
        for lines in batches(variants):
            entries.extend(
                _fetch_request(lines, out_dir, transport, sleep, clock, counters, max_requests)
            )
    except _BudgetReached:
        print(
            f"stopped after {counters.posts} new requests ({counters.cached} from the cache); "
            "run again to continue",
            file=sys.stderr,
        )
        return None
    release_after = read_release(transport, sleep)
    finished = clock()
    manifest = _manifest(
        entries,
        out_dir,
        variants,
        expected_release,
        set_description,
        release_before,
        release_after,
        started,
        finished,
        counters,
    )
    path = out_dir / "manifest.json"
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
    if not _release_matches(release_after, expected_release):
        raise SnapshotError(
            f"Ensembl served {release_after} after the calls, not release {expected_release}. "
            "The manifest records both readings; the snapshot must not be used until Szonja "
            "decides (ADR 0022)."
        )
    return manifest


def _manifest(
    entries: Sequence[Mapping[str, Any]],
    out_dir: Path,
    variants: Sequence[Variant],
    expected_release: int,
    set_description: Mapping[str, object],
    release_before: Mapping[str, Any],
    release_after: Mapping[str, Any],
    started: datetime,
    finished: datetime,
    counters: Counters,
) -> dict[str, Any]:
    files = []
    for path in sorted((out_dir / "requests").glob("*.json.gz")):
        files.append(
            {
                "file": f"requests/{path.name}",
                "bytes": path.stat().st_size,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
        )
    answered = [e for e in entries if e["status"] == 200]
    rejected = [
        e["request"]["variants"][0]
        for e in entries
        if e["status"] == 400 and len(e["request"]["variants"]) == 1
    ]
    lines = "\n".join(v.vep_line() for v in variants) + "\n"
    return {
        "schema_version": SCHEMA_VERSION,
        "note": NOTE,
        "client": USER_AGENT,
        "expected_ensembl_release": expected_release,
        "ensembl_before": dict(release_before),
        "ensembl_after": dict(release_after),
        "retrieval_started": started.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "retrieval_finished": finished.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "parameters": PARAMETERS,
        "sent_fields": "CHROM POS REF ALT of each variant, as '<chrom> <pos> . <ref> <alt> . . .'",
        "batch_size": BATCH_SIZE,
        "variant_set": dict(set_description),
        "variants": len(variants),
        "variants_sha256": hashlib.sha256(lines.encode("utf-8")).hexdigest(),
        "requests_answered": len(answered),
        "requests_this_run": counters.posts,
        "requests_from_cache_this_run": counters.cached,
        "variants_rejected_by_vep": rejected,
        "total_bytes": sum(f["bytes"] for f in files),
        "files": files,
    }


def verify_snapshot(out_dir: Path) -> dict[str, Any]:
    """Check the committed snapshot against its manifest; return the manifest."""
    path = out_dir / "manifest.json"
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise SnapshotError(f"cannot read {path}: {error}") from error
    listed = {entry["file"]: entry for entry in manifest["files"]}
    present = {f"requests/{p.name}" for p in (out_dir / "requests").glob("*.json.gz")}
    if present != set(listed):
        raise SnapshotError("the request files and the manifest list different files")
    for name, entry in listed.items():
        data = (out_dir / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != entry["sha256"] or len(data) != entry["bytes"]:
            raise SnapshotError(f"{name} differs from the manifest")
    return manifest  # type: ignore[no-any-return]


def main(argv: Sequence[str] | None = None, *, transport: Transport = http_transport) -> int:
    parser = argparse.ArgumentParser(description="Take a cached VEP REST snapshot.")
    parser.add_argument("--vcf", type=Path, required=True, help="the pipeline's filtered.vcf.gz")
    parser.add_argument("--out", type=Path, required=True, help="snapshot folder")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG, help="pipeline config")
    parser.add_argument("--max-requests", type=int, help="stop after this many new requests")
    arguments = parser.parse_args(argv)
    try:
        release = load_config(arguments.config).annotation.ensembl_release
        variants, repeats = read_variants(arguments.vcf)
        manifest = take_snapshot(
            variants,
            arguments.out,
            expected_release=release,
            set_description={
                "source": "filtered/filtered.vcf.gz of a pipeline run",
                "repeated_keys_removed": repeats,
            },
            transport=transport,
            max_requests=arguments.max_requests,
        )
    except (ConfigError, PipelineError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    if manifest is None:
        return 0
    print(
        f"{manifest['variants']} variants, {manifest['requests_answered']} answered requests "
        f"({manifest['requests_this_run']} sent now, {manifest['requests_from_cache_this_run']} "
        f"from the cache), {manifest['total_bytes']} bytes, release {release} before and after"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
