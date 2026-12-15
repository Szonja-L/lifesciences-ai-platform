"""The VEP snapshot: batching, cache, resume, rate limits, release checks. No network."""

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

import vep_snapshot as snap
from vep_snapshot import Response, SnapshotError, TransportError, Variant

RELEASE = 116
NOW = datetime(2026, 12, 15, 12, 0, 0, tzinfo=UTC)


class FakeVep:
    """A stand-in for rest.ensembl.org that records every call it receives."""

    def __init__(self, *, release: int = RELEASE) -> None:
        self.release = release
        self.calls: list[tuple[str, str, bytes | None]] = []
        self.faults: list[Response | TransportError] = []  # served first, in order
        self.reject: set[str] = set()  # a request containing one of these gets HTTP 400
        self.switch_release_after_posts: tuple[int, int] | None = None

    @property
    def posts(self) -> list[list[str]]:
        return [
            json.loads(body)["variants"]
            for method, _, body in self.calls
            if method == "POST" and body
        ]

    def __call__(self, method: str, url: str, body: bytes | None) -> Response:
        self.calls.append((method, url, body))
        if method == "GET":
            return self._info(url)
        if self.faults:
            fault = self.faults.pop(0)
            if isinstance(fault, TransportError):
                raise fault
            return fault
        lines = json.loads(body or b"{}")["variants"]
        if self.reject & set(lines):
            return Response(400, {}, b'{"error":"Unable to parse a variant"}')
        results = [{"input": line, "most_severe_consequence": "intron_variant"} for line in lines]
        headers = {"x-ratelimit-limit": "55000", "x-ratelimit-remaining": "54000"}
        return Response(200, headers, json.dumps(results).encode())

    def _info(self, url: str) -> Response:
        release = self.release
        if (
            self.switch_release_after_posts
            and len(self.posts) >= self.switch_release_after_posts[0]
        ):
            release = self.switch_release_after_posts[1]
        if url.endswith("/info/data"):
            payload: dict[str, object] = {"releases": [release]}
        elif url.endswith("/info/software"):
            payload = {"release": release}
        else:
            payload = {"release": "15.12"}
        return Response(200, {}, json.dumps(payload).encode())


def variants(count: int) -> list[Variant]:
    return [Variant(1000 + i, "A", "G") for i in range(count)]


def run(
    tmp_path: Path,
    server: FakeVep,
    items: list[Variant],
    *,
    sleeps: list[float] | None = None,
    max_requests: int | None = None,
) -> dict[str, Any] | None:
    recorded = sleeps if sleeps is not None else []
    return snap.take_snapshot(
        items,
        tmp_path / "snapshot",
        expected_release=RELEASE,
        set_description={"test": True},
        transport=server,
        sleep=recorded.append,
        clock=lambda: NOW,
        max_requests=max_requests,
    )


def cache_files(tmp_path: Path) -> list[Path]:
    return sorted((tmp_path / "snapshot" / "requests").glob("*.json.gz"))


# ---------------------------------------------------------------- what is sent


def test_at_most_200_variants_per_request_and_only_four_fields(tmp_path: Path) -> None:
    server = FakeVep()
    manifest = run(tmp_path, server, variants(450))
    assert [len(post) for post in server.posts] == [200, 200, 50]
    line = re.compile(r"^22 \d+ \. [ACGT]+ [ACGT]+ \. \. \.$")
    assert all(line.match(text) for post in server.posts for text in post)
    for _, _, body in server.calls:
        if body:
            assert set(json.loads(body)) == {"variants"}  # nothing else in the payload
    assert manifest is not None and manifest["variants"] == 450


def test_the_request_names_no_sample_and_the_client_name_is_generic() -> None:
    assert "@" not in snap.USER_AGENT
    assert snap.VEP_URL == "https://rest.ensembl.org/vep/homo_sapiens/region"
    assert Variant(30001, "AT", "A").vep_line() == "22 30001 . AT A . . ."


def test_variants_are_read_sorted_deduplicated_and_without_the_chr_prefix(tmp_path: Path) -> None:
    vcf = tmp_path / "in.vcf"
    vcf.write_text(
        "##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tHG001\n"
        "chr22\t30\t.\tA\tG\t.\t.\tAC=1\tGT\t0|1\n"
        "chr22\t10\t.\tCT\tC\t.\t.\tAC=1\tGT\t1|1\n"
        "chr22\t30\t.\tA\tG\t.\t.\tAC=1\tGT\t0|1\n",
        encoding="utf-8",
    )
    found, repeats = snap.read_variants(vcf)
    assert [v.vep_line() for v in found] == ["22 10 . CT C . . .", "22 30 . A G . . ."]
    assert repeats == 1


@pytest.mark.parametrize("alt", ["G,T", "<DEL>"])
def test_a_record_with_several_or_symbolic_alleles_is_refused(tmp_path: Path, alt: str) -> None:
    vcf = tmp_path / "in.vcf"
    vcf.write_text(f"#CHROM\tPOS\tID\tREF\tALT\nchr22\t30\t.\tA\t{alt}\n", encoding="utf-8")
    with pytest.raises(SnapshotError, match="one plain allele"):
        snap.read_variants(vcf)


def test_an_empty_vcf_is_refused(tmp_path: Path) -> None:
    vcf = tmp_path / "in.vcf"
    vcf.write_text("#CHROM\tPOS\tID\tREF\tALT\n", encoding="utf-8")
    with pytest.raises(SnapshotError, match="no records"):
        snap.read_variants(vcf)


# ---------------------------------------------------------------- cache and resume


def test_a_finished_snapshot_is_served_from_the_cache_with_no_post(tmp_path: Path) -> None:
    run(tmp_path, FakeVep(), variants(250))
    again = FakeVep()
    manifest = run(tmp_path, again, variants(250))
    assert again.posts == []
    assert manifest is not None
    assert manifest["requests_this_run"] == 0
    assert manifest["requests_from_cache_this_run"] == 2


def test_a_stopped_run_resumes_and_sends_each_request_once(tmp_path: Path) -> None:
    server = FakeVep()
    assert run(tmp_path, server, variants(650), max_requests=2) is None  # 4 batches needed
    assert not (tmp_path / "snapshot" / "manifest.json").exists()
    assert len(cache_files(tmp_path)) == 2
    manifest = run(tmp_path, server, variants(650))
    assert len(server.posts) == 4  # two before, two after: none repeated
    assert len({tuple(post) for post in server.posts}) == 4
    assert manifest is not None and manifest["requests_from_cache_this_run"] == 2


def test_no_temporary_file_is_left_and_the_manifest_hashes_match(tmp_path: Path) -> None:
    run(tmp_path, FakeVep(), variants(250))
    folder = tmp_path / "snapshot"
    assert [p.name for p in folder.rglob("*.tmp")] == []
    manifest = snap.verify_snapshot(folder)
    assert len(manifest["files"]) == 2


def test_a_changed_cache_file_is_noticed_by_the_check(tmp_path: Path) -> None:
    run(tmp_path, FakeVep(), variants(10))
    cache_files(tmp_path)[0].write_bytes(b"changed")
    with pytest.raises(SnapshotError, match="differs from the manifest"):
        snap.verify_snapshot(tmp_path / "snapshot")


def test_a_damaged_cache_file_stops_the_run_instead_of_being_guessed_at(tmp_path: Path) -> None:
    run(tmp_path, FakeVep(), variants(10))
    cache_files(tmp_path)[0].write_bytes(b"not gzip")
    with pytest.raises(SnapshotError, match="damaged"):
        run(tmp_path, FakeVep(), variants(10))


def test_the_same_variants_always_give_the_same_file_names(tmp_path: Path) -> None:
    first = snap.request_key(["22 1 . A G . . ."])
    assert first == snap.request_key(["22 1 . A G . . ."])
    assert first != snap.request_key(["22 2 . A G . . ."])


# ---------------------------------------------------------------- rate limits and errors


def test_a_429_waits_for_retry_after_then_succeeds(tmp_path: Path) -> None:
    server = FakeVep()
    server.faults = [Response(429, {"retry-after": "7"}, b"")]
    sleeps: list[float] = []
    run(tmp_path, server, variants(5), sleeps=sleeps)
    assert 7.0 in sleeps
    assert len(server.posts) == 2  # the refused one and the accepted one
    assert len(cache_files(tmp_path)) == 1  # the refusal is not cached as an answer


def test_a_retry_after_longer_than_the_limit_stops_the_run_with_nothing_stored(
    tmp_path: Path,
) -> None:
    server = FakeVep()
    server.faults = [Response(429, {"retry-after": "3600"}, b"")]
    with pytest.raises(SnapshotError, match="rate limited"):
        run(tmp_path, server, variants(5))
    assert cache_files(tmp_path) == []


def test_server_errors_and_lost_connections_back_off_then_succeed(tmp_path: Path) -> None:
    server = FakeVep()
    server.faults = [Response(503, {}, b""), TransportError("timeout")]
    sleeps: list[float] = []
    run(tmp_path, server, variants(5), sleeps=sleeps)
    backoffs = [s for s in sleeps if s > snap.MIN_INTERVAL_SECONDS]
    assert backoffs == sorted(backoffs) and len(backoffs) == 2
    assert len(cache_files(tmp_path)) == 1


def test_five_failures_in_a_row_stop_the_run_and_store_nothing(tmp_path: Path) -> None:
    server = FakeVep()
    server.faults = [Response(500, {}, b"")] * snap.MAX_ATTEMPTS
    with pytest.raises(SnapshotError, match="HTTP 500"):
        run(tmp_path, server, variants(5))
    assert cache_files(tmp_path) == []


def test_requests_are_spaced_by_at_least_the_minimum_interval(tmp_path: Path) -> None:
    sleeps: list[float] = []
    run(tmp_path, FakeVep(), variants(450), sleeps=sleeps)
    assert sleeps.count(snap.MIN_INTERVAL_SECONDS) == 3


def test_a_low_rate_limit_allowance_pauses_until_the_window_resets(tmp_path: Path) -> None:
    server = FakeVep()
    server.faults = [
        Response(
            200,
            {"x-ratelimit-remaining": "3", "x-ratelimit-reset": "42"},
            json.dumps([{"input": variants(1)[0].vep_line()}]).encode(),
        )
    ]
    sleeps: list[float] = []
    run(tmp_path, server, variants(1), sleeps=sleeps)
    assert 42.0 in sleeps


def test_a_rejected_variant_is_isolated_and_the_others_are_answered(tmp_path: Path) -> None:
    items = variants(7)
    server = FakeVep()
    server.reject = {items[3].vep_line()}
    manifest = run(tmp_path, server, items)
    assert manifest is not None
    assert manifest["variants_rejected_by_vep"] == [items[3].vep_line()]
    answered = set()
    for path in cache_files(tmp_path):
        entry = snap._read_entry(path)
        if entry["status"] == 200:
            answered |= {r["input"] for r in entry["response"]}
    assert answered == {v.vep_line() for v in items} - server.reject
    # Resuming repeats nothing, the 400 answers included.
    again = FakeVep()
    again.reject = server.reject
    run(tmp_path, again, items)
    assert again.posts == []


def test_an_unexpected_status_is_an_error_not_a_guess(tmp_path: Path) -> None:
    server = FakeVep()
    server.faults = [Response(403, {}, b"forbidden")]
    with pytest.raises(SnapshotError, match="HTTP 403"):
        run(tmp_path, server, variants(5))


# ---------------------------------------------------------------- the Ensembl release


def test_another_release_before_the_calls_sends_nothing(tmp_path: Path) -> None:
    server = FakeVep(release=117)
    with pytest.raises(SnapshotError, match="Nothing was sent"):
        run(tmp_path, server, variants(5))
    assert server.posts == []
    assert not (tmp_path / "snapshot").exists()


def test_a_release_change_during_the_calls_is_recorded_and_stops_the_run(tmp_path: Path) -> None:
    server = FakeVep()
    server.switch_release_after_posts = (1, 117)
    with pytest.raises(SnapshotError, match="after the calls"):
        run(tmp_path, server, variants(5))
    manifest = json.loads((tmp_path / "snapshot" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["ensembl_before"]["software_release"] == RELEASE
    assert manifest["ensembl_after"]["software_release"] == 117


def test_the_manifest_records_what_was_asked_and_when(tmp_path: Path) -> None:
    manifest = run(tmp_path, FakeVep(), variants(5))
    assert manifest is not None
    assert manifest["ensembl_before"] == manifest["ensembl_after"]
    assert manifest["ensembl_before"]["data_releases"] == [RELEASE]
    assert manifest["retrieval_started"] == "2026-12-15T12:00:00Z"
    assert manifest["parameters"] == snap.PARAMETERS
    assert manifest["batch_size"] == 200
    assert "Research and educational" in str(manifest["note"])


def test_the_command_line_stops_with_one_error_line_on_a_missing_input(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = snap.main(
        ["--vcf", str(tmp_path / "missing.vcf.gz"), "--out", str(tmp_path / "out")],
        transport=FakeVep(),
    )
    captured = capsys.readouterr()
    assert code == 1
    assert captured.err.startswith("error:") and captured.err.count("\n") == 1
    assert "Traceback" not in captured.err
