"""Licence rules on article XML. All XML here is synthetic and tiny; no network."""

import xml.etree.ElementTree as ET

import pytest

from lifesciences_platform.documents.corpus.licences import (
    LicenceRejected,
    article_details,
    licence_from_article_xml,
)

CC_BY = "https://creativecommons.org/licenses/by/4.0/"


def licence_block(url: str = CC_BY, text: str = "Open access article.") -> str:
    return (
        f"<license><ali:license_ref>{url}</ali:license_ref><license-p>{text}</license-p></license>"
    )


def article(
    licences: str | None = None,
    *,
    body: str = "",
    kind: str = "research-article",
    doi: str = '<article-id pub-id-type="doi">10.5555/synthetic.1</article-id>',
    dates: str = '<pub-date pub-type="epub"><year>2023</year></pub-date>',
) -> ET.Element:
    permissions = f"<permissions>{licence_block() if licences is None else licences}</permissions>"
    return ET.fromstring(
        f"""<article xmlns:xlink="http://www.w3.org/1999/xlink"
                     xmlns:ali="http://www.niso.org/schemas/ali/1.0/" article-type="{kind}">
          <front>
            <journal-meta><journal-title-group>
              <journal-title>Synthetic Journal</journal-title>
            </journal-title-group></journal-meta>
            <article-meta>
              {doi}
              <title-group>
                <article-title>Light use in <italic>Synthetica</italic> leaves<xref>1</xref>
                </article-title>
              </title-group>
              <contrib-group>
                <contrib contrib-type="author">
                  <name><surname>Example</surname><given-names>Ada</given-names></name>
                </contrib>
                <contrib contrib-type="author"><collab>The Synthetic Consortium</collab></contrib>
                <contrib contrib-type="editor">
                  <name><surname>Editor</surname><given-names>Ed</given-names></name>
                </contrib>
              </contrib-group>
              {dates}
              {permissions}
            </article-meta>
          </front>
          <body>{body}</body>
        </article>"""
    )


def test_accepts_a_cc_by_licence_reference() -> None:
    licence = licence_from_article_xml(article())

    assert (licence.terms, licence.version, licence.url) == ("by", "4.0", CC_BY)


@pytest.mark.parametrize(
    "block",
    [
        f'<license xlink:href="{CC_BY}"><license-p>Open access.</license-p></license>',
        '<license><license-p>See <ext-link xlink:href="http://creativecommons.org/licenses/by/4.0/">'
        "the licence</ext-link>.</license-p></license>",
        "<license><license-p>Licensed under http://creativecommons.org/licenses/by/4.0/."
        "</license-p></license>",
    ],
)
def test_accepts_the_link_wherever_the_publisher_puts_it(block: str) -> None:
    assert licence_from_article_xml(article(block)).url == CC_BY


def test_a_cc0_waiver_for_the_data_is_not_a_contradiction() -> None:
    text = (
        "The Creative Commons Public Domain Dedication waiver "
        "(http://creativecommons.org/publicdomain/zero/1.0/) applies to the data."
    )

    assert licence_from_article_xml(article(licence_block(text=text))).version == "4.0"


@pytest.mark.parametrize("terms", ["by-nc", "by-nc-nd", "by-nc-sa", "by-sa", "by-nd"])
def test_rejects_every_other_creative_commons_licence(terms: str) -> None:
    url = f"https://creativecommons.org/licenses/{terms}/4.0/"

    with pytest.raises(LicenceRejected, match="more restrictive"):
        licence_from_article_xml(article(licence_block(url)))


def test_rejects_a_restrictive_link_in_the_text_beside_a_cc_by_reference() -> None:
    text = "Reuse follows https://creativecommons.org/licenses/by-nc/4.0/."

    with pytest.raises(LicenceRejected, match="more restrictive"):
        licence_from_article_xml(article(licence_block(text=text)))


def test_rejects_restrictive_wording_beside_a_cc_by_link() -> None:
    text = "Permits non-commercial use only."

    with pytest.raises(LicenceRejected, match="extra restrictions"):
        licence_from_article_xml(article(licence_block(text=text)))


@pytest.mark.parametrize(
    ("licences", "reason"),
    [
        ("<license><license-p>Distributed under CC BY.</license-p></license>", "no Creative"),
        ("<copyright-year>2023</copyright-year>", "no Creative"),
        (
            licence_block() + licence_block("https://creativecommons.org/licenses/by/3.0/"),
            "exactly one CC BY version",
        ),
        (licence_block("https://creativecommons.org/licenses/by/"), "exactly one CC BY version"),
    ],
)
def test_rejects_a_missing_or_unclear_statement(licences: str, reason: str) -> None:
    with pytest.raises(LicenceRejected, match=reason):
        licence_from_article_xml(article(licences))


def test_rejects_an_article_without_a_permissions_block() -> None:
    with pytest.raises(LicenceRejected, match="no permissions block"):
        licence_from_article_xml(ET.fromstring("<article><front><article-meta/></front></article>"))


def figure(url: str) -> str:
    return f"<fig><permissions>{licence_block(url)}</permissions></fig>"


def test_a_figure_licence_never_stands_in_for_the_article_licence() -> None:
    with pytest.raises(LicenceRejected):
        licence_from_article_xml(article("", body=figure(CC_BY)))


def test_a_reused_figure_does_not_change_the_article_licence() -> None:
    restricted = figure("https://creativecommons.org/licenses/by-nc/4.0/")

    assert licence_from_article_xml(article(body=restricted)).terms == "by"


def test_reads_bibliographic_details_from_the_article() -> None:
    details = article_details(article())

    assert details.doi == "10.5555/synthetic.1"
    assert details.title == "Light use in Synthetica leaves"
    assert details.authors == ["Ada Example", "The Synthetic Consortium"]
    assert (details.journal, details.year) == ("Synthetic Journal", 2023)


def test_the_year_is_the_online_publication_year() -> None:
    dates = (
        '<pub-date pub-type="collection"><year>2024</year></pub-date>'
        '<pub-date date-type="pub" publication-format="electronic"><year>2023</year></pub-date>'
    )

    assert article_details(article(dates=dates)).year == 2023


@pytest.mark.parametrize(
    ("changes", "reason"),
    [({"doi": ""}, "missing: DOI"), ({"dates": ""}, "missing: publication year")],
)
def test_a_missing_field_rejects_instead_of_being_filled(
    changes: dict[str, str], reason: str
) -> None:
    with pytest.raises(LicenceRejected, match=reason):
        article_details(article(**changes))


def test_only_primary_research_articles_are_accepted() -> None:
    with pytest.raises(LicenceRejected, match="not a primary research article"):
        article_details(article(kind="review-article"))
