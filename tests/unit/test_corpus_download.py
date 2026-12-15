"""Manifest validation, checksum-verified download and the fetch guard rails. No network."""

import hashlib
import io
import time
import urllib.error
import urllib.request
from datetime import UTC, date, datetime
from email.message import Message
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from lifesciences_platform.documents.corpus.download import (
    LOG_NAME,
    download_corpus,
    load_log,
    main,
)
from lifesciences_platform.documents.corpus.fetch import FetchError, https_fetch
from lifesciences_platform.documents.corpus.manifest import (
    Manifest,
    Paper,
    article_url_for,
    pdf_url_for,
)

FIRST = datetime(2026, 1, 5, 10, 0, tzinfo=UTC)
LATER = datetime(2026, 2, 9, 12, 0, tzinfo=UTC)


def content_of(number: int) -> bytes:
    return f"%PDF-1.7 synthetic {number}".encode()


def fields(number: int = 1, **changes: Any) -> dict[str, Any]:
    pmcid = f"PMC99900{number:04d}"
    content = content_of(number)
    return {
        "pmcid": pmcid,
        "version": 1,
        "doi": f"10.5555/synthetic.{number}",
        "title": "Synthetic study",
        "authors": ["Ada Example"],
        "journal": "Synthetic Journal",
        "year": 2023,
        "topic": "synthetic-topic",
        "licence": "CC BY 4.0",
        "licence_url": "https://creativecommons.org/licenses/by/4.0/",
        "crossref_licence": "cc-by",
        "licence_checked_on": date(2026, 1, 5),
        "article_url": article_url_for(pmcid),
        "pdf_url": pdf_url_for(pmcid, 1),
        "pdf_md5": hashlib.md5(content, usedforsecurity=False).hexdigest(),
        "sha256": hashlib.sha256(content).hexdigest(),
        "size_bytes": len(content),
        "pinned_on": date(2026, 1, 5),
    } | changes


def manifest(*numbers: int) -> Manifest:
    return Manifest(papers=[Paper(**fields(number)) for number in numbers])


class Server:
    def __init__(self, **overrides: bytes | FetchError) -> None:
        self.overrides = overrides
        self.requested: list[str] = []

    def __call__(self, url: str, max_bytes: int) -> bytes:
        self.requested.append(url)
        pmcid = url.rsplit("/", 1)[1].split(".")[0]
        response = self.overrides.get(pmcid, content_of(int(pmcid[-4:])))
        if isinstance(response, FetchError):
            raise response
        return response


@pytest.mark.parametrize(
    "changes",
    [
        {"licence": "CC BY-NC 4.0"},
        {"licence_url": "https://creativecommons.org/licenses/by-nc/4.0/"},
        {"licence": "CC BY 3.0"},
        {"pdf_url": "https://elsewhere.example/paper.pdf"},
        {"article_url": "https://elsewhere.example/"},
        {"pmcid": "../../etc/passwd"},
        {"sha256": "abc"},
        {"doi": "not-a-doi"},
        {"authors": []},
        {"size_bytes": 0},
    ],
)
def test_the_manifest_refuses_an_invalid_entry(changes: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        Paper(**fields(**changes))


def test_the_manifest_refuses_the_same_doi_twice() -> None:
    first = Paper(**fields(1, doi="10.5555/Synthetic.X"))
    second = Paper(**fields(2, doi="10.5555/synthetic.x"))

    with pytest.raises(ValidationError, match="duplicate DOI"):
        Manifest(papers=[first, second])


def test_downloads_verifies_and_records_the_retrieval_date(tmp_path: Path) -> None:
    outcomes = download_corpus(manifest(1, 2), tmp_path, Server(), now=lambda: FIRST)

    assert [outcome.status for outcome in outcomes] == ["downloaded", "downloaded"]
    assert (tmp_path / "PMC999000001.1.pdf").read_bytes() == content_of(1)
    entry = load_log(tmp_path).files["PMC999000001.1.pdf"]
    assert (entry.retrieved_at, entry.verified_at) == (FIRST, FIRST)
    assert entry.source_url == pdf_url_for("PMC999000001", 1)


@pytest.mark.parametrize(
    ("response", "reason"),
    [
        (b"%PDF-1.7 tampered", "checksum mismatch"),
        (content_of(1)[:-3], "checksum mismatch"),  # a download cut short
        (FetchError("HTTP 503 from the bucket", status=503), "HTTP 503"),
    ],
)
def test_a_bad_download_is_not_saved_and_the_others_continue(
    tmp_path: Path, response: bytes | FetchError, reason: str
) -> None:
    server = Server(PMC999000001=response)

    first, second = download_corpus(manifest(1, 2), tmp_path, server, now=lambda: FIRST)

    assert first.status == "failed" and reason in first.detail
    assert second.status == "downloaded"
    assert sorted(path.name for path in tmp_path.iterdir()) == ["PMC999000002.1.pdf", LOG_NAME]
    assert list(load_log(tmp_path).files) == ["PMC999000002.1.pdf"]


def test_a_verified_file_is_not_fetched_again_and_keeps_its_date(tmp_path: Path) -> None:
    download_corpus(manifest(1), tmp_path, Server(), now=lambda: FIRST)
    server = Server()

    (outcome,) = download_corpus(manifest(1), tmp_path, server, now=lambda: LATER)

    assert outcome.status == "already present" and not server.requested
    entry = load_log(tmp_path).files["PMC999000001.1.pdf"]
    assert (entry.retrieved_at, entry.verified_at) == (FIRST, LATER)


def test_the_retrieval_date_of_a_file_of_unknown_origin_stays_unknown(tmp_path: Path) -> None:
    (tmp_path / "PMC999000001.1.pdf").write_bytes(content_of(1))

    download_corpus(manifest(1), tmp_path, Server(), now=lambda: LATER)

    assert load_log(tmp_path).files["PMC999000001.1.pdf"].retrieved_at is None


def test_a_damaged_local_file_is_set_aside_and_fetched_again(tmp_path: Path) -> None:
    path = tmp_path / "PMC999000001.1.pdf"
    path.write_bytes(b"damaged")

    (outcome,) = download_corpus(manifest(1), tmp_path, Server(), now=lambda: FIRST)

    assert outcome.status == "downloaded" and "renamed" in outcome.detail
    assert path.read_bytes() == content_of(1)
    assert (tmp_path / "PMC999000001.1.pdf.rejected").read_bytes() == b"damaged"


def test_a_damaged_local_file_never_stays_in_place(tmp_path: Path) -> None:
    path = tmp_path / "PMC999000001.1.pdf"
    path.write_bytes(b"damaged")
    server = Server(PMC999000001=FetchError("offline"))

    (outcome,) = download_corpus(manifest(1), tmp_path, server, now=lambda: FIRST)

    assert outcome.status == "failed" and not path.exists()


def write_manifest(root: Path, content: str) -> None:
    (root / "data" / "corpus").mkdir(parents=True)
    (root / "data" / "corpus" / "manifest.json").write_text(content, encoding="utf-8")


def test_the_command_succeeds_when_every_file_verifies(tmp_path: Path) -> None:
    write_manifest(tmp_path, manifest(1).model_dump_json())

    assert main([], root=tmp_path, fetch=Server()) == 0
    assert (tmp_path / "data" / "raw" / "corpus" / "PMC999000001.1.pdf").exists()


def test_the_command_fails_when_a_file_does_not_verify(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_manifest(tmp_path, manifest(1, 2).model_dump_json())

    assert main([], root=tmp_path, fetch=Server(PMC999000002=b"wrong")) == 1
    assert "1 of 2 files verified" in capsys.readouterr().out


@pytest.mark.parametrize("content", ["not json", '{"schema_version": 1, "papers": []}'])
def test_the_command_refuses_an_invalid_manifest(tmp_path: Path, content: str) -> None:
    write_manifest(tmp_path, content)
    server = Server()

    assert main([], root=tmp_path, fetch=server) == 2
    assert not server.requested


def test_the_command_does_not_overwrite_a_damaged_retrieval_log(tmp_path: Path) -> None:
    write_manifest(tmp_path, manifest(1).model_dump_json())
    log = tmp_path / "data" / "raw" / "corpus" / LOG_NAME
    log.parent.mkdir(parents=True)
    log.write_text("{broken", encoding="utf-8")

    assert main([], root=tmp_path, fetch=Server()) == 2
    assert log.read_text(encoding="utf-8") == "{broken"


# ------------------------------------------------------------------ fetch

ALLOWED = "https://api.crossref.org/works/x"


class Response(io.BytesIO):
    def __init__(self, body: bytes, url: str = ALLOWED) -> None:
        super().__init__(body)
        self.url = url

    def geturl(self) -> str:
        return self.url


def network(monkeypatch: pytest.MonkeyPatch, *results: Response | Exception) -> list[str]:
    """Replace urlopen with a script of results and skip the back-off waits."""
    remaining = list(results)
    opened: list[str] = []

    def urlopen(request: urllib.request.Request, timeout: float) -> Response:
        opened.append(request.full_url)
        result = remaining.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(time, "sleep", lambda seconds: None)
    return opened


def http_error(code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(ALLOWED, code, "synthetic", Message(), None)


@pytest.mark.parametrize(
    "url", ["http://api.crossref.org/works/x", "https://elsewhere.example/a", "file:///etc/hosts"]
)
def test_refuses_an_unexpected_address(monkeypatch: pytest.MonkeyPatch, url: str) -> None:
    opened = network(monkeypatch)

    with pytest.raises(FetchError, match="refused"):
        https_fetch(url, 10)
    assert not opened


def test_refuses_a_redirect_off_the_allowed_hosts(monkeypatch: pytest.MonkeyPatch) -> None:
    network(monkeypatch, Response(b"x", url="https://elsewhere.example/a"))

    with pytest.raises(FetchError, match="refused"):
        https_fetch(ALLOWED, 10)


def test_refuses_a_response_over_the_size_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    network(monkeypatch, Response(b"x" * 11))

    with pytest.raises(FetchError, match="larger than 10"):
        https_fetch(ALLOWED, 10)


def test_retries_a_temporary_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    opened = network(monkeypatch, TimeoutError("slow"), http_error(503), Response(b"ok"))

    assert https_fetch(ALLOWED, 10) == b"ok"
    assert len(opened) == 3


def test_gives_up_after_three_attempts(monkeypatch: pytest.MonkeyPatch) -> None:
    opened = network(monkeypatch, *[urllib.error.URLError("offline")] * 3)

    with pytest.raises(FetchError, match="could not fetch"):
        https_fetch(ALLOWED, 10)
    assert len(opened) == 3


def test_does_not_retry_a_missing_page(monkeypatch: pytest.MonkeyPatch) -> None:
    opened = network(monkeypatch, http_error(404))

    with pytest.raises(FetchError) as caught:
        https_fetch(ALLOWED, 10)
    assert caught.value.status == 404 and len(opened) == 1
