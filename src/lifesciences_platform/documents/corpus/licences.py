"""Licence checks against what the sources themselves state. Pure functions, no network.

The rule is strict on purpose (ADR 0012): a paper is accepted only on a positive,
machine-readable CC BY statement. Silence, free text without a licence link and any
contradiction all reject it, with a reason.
"""

import re
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from dataclasses import dataclass

XLINK_HREF = "{http://www.w3.org/1999/xlink}href"
ALI_LICENSE_REF = "{http://www.niso.org/schemas/ali/1.0/}license_ref"

_CC_LICENCE_URL = re.compile(
    r"(?:https?://)?(?:www\.)?creativecommons\.org/licenses/"
    r"(?P<terms>[a-z+-]+)(?:/(?P<version>\d\.\d))?",
    re.IGNORECASE,
)
# Wording that contradicts a plain CC BY link. (A CC0 waiver for the data, common in
# BMC articles, restricts nothing and is not a contradiction.)
_RESTRICTIVE_WORDING = re.compile(r"non[\s-]?commercial|no[\s-]?deriv|share[\s-]?alike", re.I)


class LicenceRejected(Exception):
    """The source does not state, clearly and consistently, that this paper is CC BY."""


@dataclass(frozen=True)
class CcLicence:
    terms: str  # "by", "by-nc", ...
    version: str | None

    @property
    def url(self) -> str:
        return f"https://creativecommons.org/licenses/{self.terms}/{self.version}/"


def find_cc_licences(text: str) -> list[CcLicence]:
    return [
        CcLicence(match["terms"].lower(), match["version"])
        for match in _CC_LICENCE_URL.finditer(text)
    ]


def _normalised_text(element: ET.Element, skip: frozenset[str] = frozenset()) -> str:
    def parts(node: ET.Element) -> Iterator[str]:
        yield node.text or ""
        for child in node:
            if child.tag not in skip:
                yield from parts(child)
            yield child.tail or ""

    return " ".join("".join(parts(element)).split())


def licence_from_article_xml(article: ET.Element) -> CcLicence:
    """The article-level CC BY licence in a JATS file.

    Only `front/article-meta/permissions` counts: figures reused from elsewhere carry
    their own permissions blocks further down, which say nothing about the article.
    """
    permissions = article.find("front/article-meta/permissions")
    if permissions is None:
        raise LicenceRejected("article XML has no permissions block")
    statements: list[str] = []
    wording: list[str] = []
    for licence in permissions.findall("license"):
        wording.append(_normalised_text(licence, skip=frozenset({ALI_LICENSE_REF})))
        for node in licence.iter():
            if node.tag == ALI_LICENSE_REF:
                statements.append(node.text or "")
            if href := node.get(XLINK_HREF):
                statements.append(href)
    statements.extend((node.text or "") for node in permissions.findall(ALI_LICENSE_REF))

    found = [licence for statement in statements for licence in find_cc_licences(statement)]
    # Links written out in the licence text count against the paper too.
    found += [licence for text in wording for licence in find_cc_licences(text)]
    if not found:
        raise LicenceRejected("article XML has no Creative Commons licence link")
    if other := sorted({licence.terms for licence in found} - {"by"}):
        raise LicenceRejected(f"article XML links a more restrictive licence: {', '.join(other)}")
    if any(_RESTRICTIVE_WORDING.search(text) for text in wording):
        raise LicenceRejected("licence wording in the article XML mentions extra restrictions")
    versions = {licence.version for licence in found if licence.version}
    if len(versions) != 1:
        raise LicenceRejected(
            f"article XML does not name exactly one CC BY version (found {sorted(versions)})"
        )
    return CcLicence("by", versions.pop())


@dataclass(frozen=True)
class ArticleDetails:
    doi: str
    title: str
    authors: list[str]
    journal: str
    year: int


def article_details(article: ET.Element) -> ArticleDetails:
    """Bibliographic fields from the publisher's XML. A missing one rejects the paper."""
    if (kind := article.get("article-type")) != "research-article":
        raise LicenceRejected(f"not a primary research article (article-type {kind!r})")
    meta = article.find("front/article-meta")
    if meta is None:
        raise LicenceRejected("article XML has no article-meta block")
    doi = (meta.findtext("article-id[@pub-id-type='doi']") or "").strip()
    title_element = meta.find("title-group/article-title")
    title = (
        _normalised_text(title_element, skip=frozenset({"fn", "xref"}))
        if title_element is not None
        else ""
    )
    journal_element = article.find("front/journal-meta//journal-title")
    journal = _normalised_text(journal_element) if journal_element is not None else ""
    authors = _authors(meta)
    year = _publication_year(meta)
    missing = [
        name
        for name, value in (
            ("DOI", doi),
            ("title", title),
            ("journal", journal),
            ("authors", authors),
            ("publication year", year),
        )
        if not value
    ]
    if missing or year is None:
        raise LicenceRejected(f"article XML is missing: {', '.join(missing)}")
    return ArticleDetails(doi=doi, title=title, authors=authors, journal=journal, year=year)


def _authors(meta: ET.Element) -> list[str]:
    names: list[str] = []
    for contributor in meta.findall("contrib-group/contrib[@contrib-type='author']"):
        name = contributor.find(".//name")
        collaboration = contributor.find("collab")
        if name is not None:
            parts = (name.findtext("given-names"), name.findtext("surname"))
            names.append(" ".join(part.strip() for part in parts if part))
        elif collaboration is not None:
            names.append(_normalised_text(collaboration, skip=frozenset({"contrib-group"})))
    return [name for name in names if name]


def _publication_year(meta: ET.Element) -> int | None:
    """Year of first publication: the online date when there is one."""
    dates = meta.findall("pub-date")
    online = [
        date
        for date in dates
        if date.get("pub-type") == "epub"
        or (date.get("date-type") == "pub" and date.get("publication-format") == "electronic")
    ]
    for date in online + dates:
        text = (date.findtext("year") or "").strip()
        if text.isdigit():
            return int(text)
    return None
