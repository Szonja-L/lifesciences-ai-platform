"""Pinning against fake sources: no network. Every identifier and document is synthetic."""

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from lifesciences_platform.documents.corpus import pin
from lifesciences_platform.documents.corpus.attribution import TABLE_END, TABLE_START
from lifesciences_platform.documents.corpus.download import load_log
from lifesciences_platform.documents.corpus.fetch import FetchError
from lifesciences_platform.documents.corpus.manifest import PMC_BUCKET_URL, load_manifest

FIRST = datetime(2026, 1, 5, 10, 0, tzinfo=UTC)
LATER = datetime(2026, 2, 9, 12, 0, tzinfo=UTC)
CC_BY = "https://creativecommons.org/licenses/by/4.0/"


def md5(content: bytes) -> str:
    return hashlib.md5(content, usedforsecurity=False).hexdigest()


class FakeSources:
    """PMC bucket and Crossref for synthetic papers, built from editable dictionaries."""

    def __init__(self, *numbers: int, version: int = 1) -> None:
        self.responses: dict[str, bytes | FetchError] = {}
        self.requested: list[str] = []
        for number in numbers:
            self.add(number, version=version)

    def add(
        self,
        number: int,
        *,
        version: int = 1,
        metadata: dict[str, Any] | None = None,
        crossref: dict[str, Any] | None = None,
        pdf: bytes | None = None,
        xml_doi: str | None = None,
    ) -> str:
        pmcid = f"PMC99900{number:04d}"
        stem = f"{pmcid}.{version}"
        doi = f"10.5555/synthetic.{number}"
        title = f"Synthetic study number {number} of leaf light use"
        pdf = pdf if pdf is not None else f"%PDF-1.7 synthetic {number}".encode()
        xml = f"""<article article-type="research-article"
            xmlns:ali="http://www.niso.org/schemas/ali/1.0/"><front>
            <journal-meta><journal-title-group><journal-title>Synthetic Journal</journal-title>
            </journal-title-group></journal-meta><article-meta>
            <article-id pub-id-type="doi">{xml_doi or doi}</article-id>
            <title-group><article-title>{title}</article-title></title-group>
            <contrib-group><contrib contrib-type="author">
            <name><surname>Example</surname><given-names>Ada</given-names></name>
            </contrib></contrib-group>
            <pub-date pub-type="epub"><year>2023</year></pub-date>
            <permissions><license><ali:license_ref>{CC_BY}</ali:license_ref></license>
            </permissions></article-meta></front></article>""".encode()
        record = {
            "pmcid": pmcid,
            "doi": doi,
            "license_code": "CC BY",
            "is_pmc_openaccess": True,
            "is_retracted": False,
            "is_manuscript": False,
            "xml_url": f"s3://pmc-oa-opendata/{stem}/{stem}.xml?md5={md5(xml)}",
            "pdf_url": f"s3://pmc-oa-opendata/{stem}/{stem}.pdf?md5={md5(pdf)}",
        } | (metadata or {})
        message = {"DOI": doi, "title": [title], "license": [{"URL": CC_BY}]} | (crossref or {})
        listing = f"<r><CommonPrefixes><Prefix>{stem}/</Prefix></CommonPrefixes></r>"
        self.responses |= {
            f"{PMC_BUCKET_URL}/?list-type=2&prefix={pmcid}.&delimiter=/": listing.encode(),
            f"{PMC_BUCKET_URL}/metadata/{stem}.json": json.dumps(record).encode(),
            f"{PMC_BUCKET_URL}/{stem}/{stem}.xml": xml,
            f"{PMC_BUCKET_URL}/{stem}/{stem}.pdf": pdf,
            f"https://api.crossref.org/works/10.5555%2Fsynthetic.{number}": json.dumps(
                {"message": message}
            ).encode(),
        }
        return pmcid

    def replace(self, suffix: str, response: bytes | FetchError) -> None:
        (url,) = [url for url in self.responses if url.endswith(suffix)]
        self.responses[url] = response

    def __call__(self, url: str, max_bytes: int) -> bytes:
        self.requested.append(url)
        response = self.responses.get(url, FetchError(f"HTTP 404 from {url}", status=404))
        if isinstance(response, FetchError):
            raise response
        return response


def selection(*numbers: int) -> list[pin.Selected]:
    return [pin.Selected(pmcid=f"PMC99900{n:04d}", topic="synthetic-topic") for n in numbers]


def run(sources: FakeSources, directory: Path, *numbers: int, **options: Any) -> pin.PinResult:
    options.setdefault("now", lambda: FIRST)
    return pin.pin_corpus(selection(*numbers), directory, sources, **options)


def test_pins_a_checked_paper_with_its_checksum_and_retrieval_date(tmp_path: Path) -> None:
    result = run(FakeSources(1), tmp_path, 1)

    assert result.manifest is not None and not result.rejected
    (paper,) = result.manifest.papers
    content = (tmp_path / paper.filename).read_bytes()
    assert paper.sha256 == hashlib.sha256(content).hexdigest()
    assert paper.size_bytes == len(content)
    assert (paper.doi, paper.licence, paper.licence_url) == (
        "10.5555/synthetic.1",
        "CC BY 4.0",
        CC_BY,
    )
    assert paper.crossref_licence == "cc-by"
    assert paper.licence_checked_on == paper.pinned_on == FIRST.date()
    assert load_log(tmp_path).files[paper.filename].retrieved_at == FIRST


def test_uses_the_newest_version_of_an_article(tmp_path: Path) -> None:
    sources = FakeSources(1, version=2)
    pmcid = "PMC999000001"
    sources.replace(
        "&delimiter=/",
        f"<r><Prefix>{pmcid}.1/</Prefix><Prefix>{pmcid}.2/</Prefix></r>".encode(),
    )

    result = run(sources, tmp_path, 1)

    assert result.manifest is not None
    assert result.manifest.papers[0].version == 2


def test_crossref_saying_nothing_is_recorded_as_not_stated(tmp_path: Path) -> None:
    sources = FakeSources()
    sources.add(1, crossref={"license": [{"URL": "https://publisher.example/tdm-terms"}]})

    result = run(sources, tmp_path, 1)

    assert result.manifest is not None
    assert result.manifest.papers[0].crossref_licence == "not stated"


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"metadata": {"license_code": "CC BY-NC"}}, "PMC licence code"),
        ({"metadata": {"license_code": None}}, "PMC licence code"),
        ({"metadata": {"is_retracted": True}}, "retracted"),
        ({"metadata": {"is_retracted": None}}, "retracted"),
        ({"metadata": {"is_manuscript": True}}, "manuscript"),
        ({"metadata": {"is_pmc_openaccess": False}}, "Open Access"),
        ({"metadata": {"pdf_url": None}}, "no usable pdf_url"),
        ({"metadata": {"pmcid": "PMC1"}}, "different article"),
        ({"xml_doi": "10.5555/synthetic.other"}, "different DOIs"),
        ({"crossref": {"title": ["An unrelated paper about something else"]}}, "title differs"),
        ({"crossref": {"DOI": "10.5555/synthetic.other"}}, "no matching record"),
        (
            {"crossref": {"license": [{"URL": "http://creativecommons.org/licenses/by-nc/4.0/"}]}},
            "contradicts",
        ),
        ({"crossref": {"updated-by": [{"type": "retraction"}]}}, "retraction"),
        ({"pdf": b"<html>not a pdf</html>"}, "not a PDF"),
    ],
)
def test_rejects_a_paper_when_a_source_disagrees(
    tmp_path: Path, changes: dict[str, Any], reason: str
) -> None:
    sources = FakeSources()
    pmcid = sources.add(1, **changes)

    result = run(sources, tmp_path, 1)

    assert result.manifest is None
    assert reason in result.rejected[pmcid]
    assert not list(tmp_path.glob("*.pdf"))


@pytest.mark.parametrize(
    ("suffix", "response", "reason"),
    [
        (".1.xml", b"<article/>", "XML does not match the MD5"),
        (".1.pdf", b"%PDF-1.7 something else", "PDF does not match the MD5"),
        (".1.json", b"not json", "unreadable JSON"),
        ("synthetic.1", FetchError("HTTP 404", status=404), "not registered with Crossref"),
        ("synthetic.1", FetchError("could not fetch: timed out"), "timed out"),
        ("&delimiter=/", b"<r></r>", "not in the PMC open data bucket"),
    ],
)
def test_rejects_a_paper_when_a_source_fails_or_is_tampered_with(
    tmp_path: Path, suffix: str, response: bytes | FetchError, reason: str
) -> None:
    sources = FakeSources(1)
    sources.replace(suffix, response)

    result = run(sources, tmp_path, 1)

    assert result.manifest is None
    assert reason in result.rejected["PMC999000001"]


def test_one_rejection_withholds_the_manifest_but_checks_the_rest(tmp_path: Path) -> None:
    sources = FakeSources(1, 3)
    sources.add(2, metadata={"license_code": "CC BY-NC"})

    result = run(sources, tmp_path, 1, 2, 3)

    assert result.manifest is None
    assert list(result.rejected) == ["PMC999000002"]
    assert len(list(tmp_path.glob("*.pdf"))) == 2


def test_rebuilding_reuses_the_local_file_and_keeps_both_dates(tmp_path: Path) -> None:
    first = run(FakeSources(1), tmp_path, 1)
    sources = FakeSources(1)

    second = run(sources, tmp_path, 1, previous=first.manifest, now=lambda: LATER)

    assert second.manifest is not None and not second.changed
    (paper,) = second.manifest.papers
    assert (paper.pinned_on, paper.licence_checked_on) == (FIRST.date(), LATER.date())
    assert not [url for url in sources.requested if url.endswith(".pdf")]
    entry = load_log(tmp_path).files[paper.filename]
    assert (entry.retrieved_at, entry.verified_at) == (FIRST, LATER)


def test_a_file_replaced_upstream_is_re_pinned_and_reported(tmp_path: Path) -> None:
    first = run(FakeSources(1), tmp_path, 1)
    sources = FakeSources()
    sources.add(1, pdf=b"%PDF-1.7 corrected edition")

    second = run(sources, tmp_path, 1, previous=first.manifest, now=lambda: LATER)

    assert second.manifest is not None
    assert second.changed == ["PMC999000001"]
    assert second.manifest.papers[0].pinned_on == LATER.date()


@pytest.mark.parametrize(
    "rows",
    [
        "",
        "PMC1,topic\nPMC1,topic\n",
        "10.5555/not-a-pmcid,topic\n",
        "PMC1,Not A Label\n",
        "PMC1,topic,unexpected\n",
    ],
)
def test_a_bad_selection_list_is_refused(tmp_path: Path, rows: str) -> None:
    path = tmp_path / "selection.csv"
    path.write_text(f"pmcid,topic\n{rows}", encoding="utf-8")

    with pytest.raises(ValueError):
        pin.read_selection(path)


def project(root: Path, *numbers: int) -> Path:
    corpus = root / "data" / "corpus"
    corpus.mkdir(parents=True)
    rows = "".join(f"{item.pmcid},{item.topic}\n" for item in selection(*numbers))
    (corpus / "selection.csv").write_text(f"pmcid,topic\n{rows}", encoding="utf-8")
    (root / "data" / "README.md").write_text(
        f"Intro.\n\n{TABLE_START}\n{TABLE_END}\n\nOutro.\n", encoding="utf-8"
    )
    return corpus / "manifest.json"


def test_the_command_writes_the_manifest_and_the_attribution_table(tmp_path: Path) -> None:
    manifest_path = project(tmp_path, 1, 2)

    assert pin.main([], root=tmp_path, fetch=FakeSources(1, 2)) == 0

    assert len(load_manifest(manifest_path).papers) == 2
    readme = (tmp_path / "data" / "README.md").read_text(encoding="utf-8")
    assert readme.startswith("Intro.") and readme.endswith("Outro.\n")
    assert "[10.5555/synthetic.2](https://doi.org/10.5555/synthetic.2)" in readme


def test_the_command_writes_nothing_when_a_paper_is_rejected(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    manifest_path = project(tmp_path, 1, 2)
    before = (tmp_path / "data" / "README.md").read_text(encoding="utf-8")

    assert pin.main([], root=tmp_path, fetch=FakeSources(1)) == 1

    assert not manifest_path.exists()
    assert (tmp_path / "data" / "README.md").read_text(encoding="utf-8") == before
    assert "PMC999000002: REJECTED" in capsys.readouterr().out


def test_the_command_reports_a_missing_selection_list(tmp_path: Path) -> None:
    assert pin.main([], root=tmp_path, fetch=FakeSources()) == 2
