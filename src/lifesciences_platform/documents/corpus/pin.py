"""Turn the hand-edited selection list into the pinned manifest, checking every source.

For each PMC id: PMC's metadata, the publisher's article XML and the DOI registry
(Crossref) must agree that this is a CC BY research article; the PDF is then fetched,
compared with PMC's MD5 and hashed. One rejected paper means no manifest is written, so
the corpus never shrinks without someone deciding it should.
"""

import argparse
import csv
import difflib
import hashlib
import json
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from lifesciences_platform.documents.corpus.attribution import replace_table
from lifesciences_platform.documents.corpus.download import (
    Clock,
    Retrieval,
    RetrievalLog,
    load_log,
    save_log,
    utc_now,
)
from lifesciences_platform.documents.corpus.fetch import Fetcher, FetchError, https_fetch
from lifesciences_platform.documents.corpus.licences import (
    CcLicence,
    LicenceRejected,
    article_details,
    find_cc_licences,
    licence_from_article_xml,
)
from lifesciences_platform.documents.corpus.manifest import (
    MAX_PDF_BYTES,
    PMC_BUCKET_URL,
    PMCID_PATTERN,
    TOPIC_PATTERN,
    Manifest,
    Paper,
    article_url_for,
    duplicates,
    load_manifest,
    pdf_url_for,
    sha256_hex,
    write_bytes_atomically,
    write_text_atomically,
)

MAX_METADATA_BYTES = 5 * 1024 * 1024
MIN_TITLE_SIMILARITY = 0.9


class Selected(BaseModel):
    """One line of `selection.csv`: the only part of the corpus that is chosen by hand."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    pmcid: str = Field(pattern=PMCID_PATTERN)
    topic: str = Field(pattern=TOPIC_PATTERN)


def read_selection(path: Path) -> list[Selected]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        selection = [Selected.model_validate(row) for row in csv.DictReader(handle)]
    if not selection:
        raise ValueError(f"{path} lists no papers")
    if repeated := duplicates(item.pmcid for item in selection):
        raise ValueError(f"{path} lists a paper twice: {', '.join(repeated)}")
    return selection


# ------------------------------------------------------------------ sources


def _latest_version(pmcid: str, fetch: Fetcher) -> int:
    url = f"{PMC_BUCKET_URL}/?list-type=2&prefix={pmcid}.&delimiter=/"
    listing = fetch(url, MAX_METADATA_BYTES).decode("utf-8")
    versions = [int(v) for v in re.findall(rf"<Prefix>{pmcid}\.(\d+)/</Prefix>", listing)]
    if not versions:
        raise LicenceRejected("not in the PMC open data bucket")
    return max(versions)


def _json_object(content: bytes, source: str) -> dict[str, Any]:
    try:
        data = json.loads(content)
    except ValueError as error:
        raise LicenceRejected(f"{source} returned unreadable JSON") from error
    if not isinstance(data, dict):
        raise LicenceRejected(f"{source} returned something other than a JSON object")
    return data


def _check_pmc_metadata(metadata: dict[str, Any], pmcid: str) -> None:
    if metadata.get("pmcid") != pmcid:
        raise LicenceRejected("PMC metadata is for a different article")
    if metadata.get("license_code") != "CC BY":
        raise LicenceRejected(f"PMC licence code is {metadata.get('license_code')!r}, not 'CC BY'")
    # `is not` rather than falsiness: a missing flag must reject, not pass.
    if metadata.get("is_pmc_openaccess") is not True:
        raise LicenceRejected("not marked as part of the PMC Open Access subset")
    if metadata.get("is_retracted") is not False:
        raise LicenceRejected("retracted, or retraction status not stated")
    if metadata.get("is_manuscript") is not False:
        raise LicenceRejected("an author manuscript, or manuscript status not stated")


def _published_md5(metadata: dict[str, Any], field: str, key: str) -> str:
    """The MD5 PMC publishes for one object, from a URL like `s3://bucket/<key>?md5=...`."""
    expected = rf"s3://pmc-oa-opendata/{re.escape(key)}\?md5=([0-9a-f]{{32}})"
    match = re.fullmatch(expected, str(metadata.get(field)))
    if match is None:
        raise LicenceRejected(f"PMC metadata has no usable {field}")
    return match[1]


def _md5(content: bytes) -> str:
    return hashlib.md5(content, usedforsecurity=False).hexdigest()


def _comparable_title(title: str) -> str:
    without_markup = re.sub(r"<[^>]+>", "", title)
    decomposed = unicodedata.normalize("NFKD", without_markup).casefold()
    return "".join(char for char in decomposed if char.isalnum())


def check_crossref(
    record: dict[str, Any], doi: str, title: str, licence: CcLicence
) -> Literal["cc-by", "not stated"]:
    """Confirm the DOI is registered for this title and nothing there contradicts CC BY."""
    message = record.get("message")
    if not isinstance(message, dict) or str(message.get("DOI", "")).lower() != doi.lower():
        raise LicenceRejected("Crossref has no matching record for the DOI")
    registered = " ".join(str(part) for part in message.get("title") or [])
    ours, theirs = _comparable_title(title), _comparable_title(registered)
    similarity = difflib.SequenceMatcher(None, ours, theirs, autojunk=False).ratio()
    if similarity < MIN_TITLE_SIMILARITY:
        raise LicenceRejected(f"Crossref title differs from the article title: {registered!r}")
    for update in message.get("updated-by") or []:
        if str(update.get("type", "")).lower() in {"retraction", "withdrawal", "removal"}:
            raise LicenceRejected("Crossref records a retraction or withdrawal")
    stated = [
        found
        for entry in message.get("license") or []
        for found in find_cc_licences(str(entry.get("URL", "")))
    ]
    if not stated:
        return "not stated"
    if any(found.terms != "by" or found.version != licence.version for found in stated):
        listed = sorted({f"{found.terms} {found.version}" for found in stated})
        raise LicenceRejected(
            f"Crossref licence ({', '.join(listed)}) contradicts CC BY {licence.version}"
        )
    return "cc-by"


# ------------------------------------------------------------------ pinning


@dataclass(frozen=True)
class Pinned:
    paper: Paper
    content: bytes
    retrieved: bool  # False when an identical local copy was reused


def pin_paper(item: Selected, directory: Path, fetch: Fetcher, today: date) -> Pinned:
    """Raise LicenceRejected or FetchError if this paper cannot be pinned."""
    version = _latest_version(item.pmcid, fetch)
    stem = f"{item.pmcid}.{version}"
    metadata = _json_object(
        fetch(f"{PMC_BUCKET_URL}/metadata/{stem}.json", MAX_METADATA_BYTES), "PMC metadata"
    )
    _check_pmc_metadata(metadata, item.pmcid)
    xml_md5 = _published_md5(metadata, "xml_url", f"{stem}/{stem}.xml")
    pdf_md5 = _published_md5(metadata, "pdf_url", f"{stem}/{stem}.pdf")

    xml = fetch(f"{PMC_BUCKET_URL}/{stem}/{stem}.xml", MAX_METADATA_BYTES)
    if _md5(xml) != xml_md5:
        raise LicenceRejected("article XML does not match the MD5 PMC publishes for it")
    try:
        article = ET.fromstring(xml)
    except ET.ParseError as error:
        raise LicenceRejected(f"article XML cannot be parsed: {error}") from error
    licence = licence_from_article_xml(article)
    details = article_details(article)
    if str(metadata.get("doi", "")).lower() != details.doi.lower():
        raise LicenceRejected("PMC metadata and article XML give different DOIs")

    try:
        registry = fetch(
            f"https://api.crossref.org/works/{quote(details.doi, safe='')}", MAX_METADATA_BYTES
        )
    except FetchError as error:
        if error.status == 404:
            raise LicenceRejected(f"DOI {details.doi} is not registered with Crossref") from error
        raise
    crossref = check_crossref(
        _json_object(registry, "Crossref"), details.doi, details.title, licence
    )

    local = directory / f"{stem}.pdf"
    content = local.read_bytes() if local.exists() else b""
    retrieved = _md5(content) != pdf_md5
    if retrieved:
        content = fetch(pdf_url_for(item.pmcid, version), MAX_PDF_BYTES)
        if _md5(content) != pdf_md5:
            raise LicenceRejected("PDF does not match the MD5 PMC publishes for it")
    if not content.startswith(b"%PDF-"):
        raise LicenceRejected("the downloaded file is not a PDF")

    paper = Paper(
        pmcid=item.pmcid,
        version=version,
        doi=details.doi,
        title=details.title,
        authors=details.authors,
        journal=details.journal,
        year=details.year,
        topic=item.topic,
        licence=f"CC BY {licence.version}",
        licence_url=licence.url,
        crossref_licence=crossref,
        licence_checked_on=today,
        article_url=article_url_for(item.pmcid),
        pdf_url=pdf_url_for(item.pmcid, version),
        pdf_md5=pdf_md5,
        sha256=sha256_hex(content),
        size_bytes=len(content),
        pinned_on=today,
    )
    return Pinned(paper=paper, content=content, retrieved=retrieved)


@dataclass(frozen=True)
class PinResult:
    manifest: Manifest | None  # None if any paper was rejected
    rejected: dict[str, str]
    changed: list[str]  # papers whose checksum differs from the previous manifest


def pin_corpus(
    selection: Sequence[Selected],
    directory: Path,
    fetch: Fetcher,
    previous: Manifest | None = None,
    now: Clock = utc_now,
    report: Callable[[str], None] = lambda line: None,
) -> PinResult:
    directory.mkdir(parents=True, exist_ok=True)
    log = load_log(directory)
    before = {paper.pmcid: paper for paper in previous.papers} if previous else {}
    papers: list[Paper] = []
    rejected: dict[str, str] = {}
    changed: list[str] = []
    for item in selection:
        moment = now()
        try:
            pinned = pin_paper(item, directory, fetch, moment.date())
        except (LicenceRejected, FetchError, ValidationError) as error:
            rejected[item.pmcid] = str(error)
            report(f"{item.pmcid}: REJECTED {error}")
            continue
        paper = pinned.paper
        if old := before.get(paper.pmcid):
            if old.sha256 == paper.sha256:
                paper = paper.model_copy(update={"pinned_on": old.pinned_on})
            else:
                changed.append(paper.pmcid)
        _store(pinned, directory, log, moment)
        papers.append(paper)
        report(f"{paper.pmcid}: {paper.licence}, Crossref {paper.crossref_licence}")
    manifest = None
    if not rejected:
        manifest = Manifest(papers=sorted(papers, key=lambda p: (p.topic, int(p.pmcid[3:]))))
    return PinResult(manifest=manifest, rejected=rejected, changed=changed)


def _store(pinned: Pinned, directory: Path, log: RetrievalLog, now: datetime) -> None:
    """Keep the pinned file and note when it was retrieved."""
    paper = pinned.paper
    retrieved_at: datetime | None
    if pinned.retrieved:
        write_bytes_atomically(directory / paper.filename, pinned.content)
        retrieved_at = now
    else:
        entry = log.files.get(paper.filename)
        retrieved_at = entry.retrieved_at if entry and entry.sha256 == paper.sha256 else None
    log.files[paper.filename] = Retrieval(
        sha256=paper.sha256, source_url=paper.pdf_url, retrieved_at=retrieved_at, verified_at=now
    )
    save_log(directory, log)


def main(
    argv: Sequence[str] | None = None, *, root: Path = Path(), fetch: Fetcher = https_fetch
) -> int:
    parser = argparse.ArgumentParser(
        description="Check licences and pin the files for every paper in the selection list."
    )
    parser.add_argument("--selection", type=Path, default=root / "data/corpus/selection.csv")
    parser.add_argument("--manifest", type=Path, default=root / "data/corpus/manifest.json")
    parser.add_argument("--readme", type=Path, default=root / "data/README.md")
    parser.add_argument("--out", type=Path, default=root / "data/raw/corpus")
    arguments = parser.parse_args(argv)

    try:
        selection = read_selection(arguments.selection)
        previous = load_manifest(arguments.manifest) if arguments.manifest.exists() else None
        readme = arguments.readme.read_text(encoding="utf-8")
        load_log(arguments.out)
    except (OSError, ValueError) as error:  # pydantic's ValidationError is a ValueError
        print(f"error: {error}", file=sys.stderr)
        return 2

    result = pin_corpus(
        selection, arguments.out, fetch, previous, report=lambda line: print(line, flush=True)
    )
    if result.manifest is None:
        print(
            f"{len(result.rejected)} of {len(selection)} papers rejected; the manifest was not "
            "written. Fix or remove them in the selection list and run again.",
            file=sys.stderr,
        )
        return 1
    try:
        updated_readme = replace_table(readme, result.manifest)
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    write_text_atomically(arguments.manifest, result.manifest.model_dump_json(indent=2) + "\n")
    write_text_atomically(arguments.readme, updated_readme)
    if result.changed:
        print(f"re-pinned, the file changed upstream: {', '.join(result.changed)}")
    print(f"pinned {len(result.manifest.papers)} papers in {arguments.manifest}")
    return 0
