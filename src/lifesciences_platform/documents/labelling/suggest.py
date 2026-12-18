"""Author suggestions from the corpus manifest (ADR 0028, amendment 1).

The manifest lists each paper's authors from its public bibliographic record (PMC and Crossref
listing data, written in task 2.1). It is not model output. The names are a typing aid, not a
label: they are written to their own file, `authors_from_manifest_UNVERIFIED.csv`, which no
validator or build reads. Szonja pastes the rows into `fields.csv` after checking every name
against the PDF as printed (GUIDE section 3: initials, diacritics and order may differ from the
listing).

The rows have the `fields.csv` layout without a header, `authors,found,<name>,1,`, so they paste
straight in. Page 1 is the usual place of the author list; the validator does not check the page
of an author row (its quote may be empty), so confirm it while checking the names.

This module imports only constants and the manifest reader: nothing here can read a model
record, the cost log or an earlier extraction, and a test checks that.
"""

import csv
import io
from collections.abc import Sequence
from pathlib import Path

from lifesciences_platform.documents.labelling.columns import FIELD_COLUMNS

SUGGESTION_FILE = "authors_from_manifest_UNVERIFIED.csv"
AUTHORS_FIELD = "authors"
SUGGESTED_PAGE = "1"


class SuggestError(RuntimeError):
    """Suggestions cannot be written. Never quotes a name."""


def render_author_rows(authors: Sequence[str]) -> str:
    """One `fields.csv` row per author, no header, in the order the manifest gives them."""
    names = [name.strip() for name in authors]
    if not names or any(not name for name in names):
        raise SuggestError("the manifest has no usable author list for this paper")
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    status_column = FIELD_COLUMNS.index("status")
    for name in names:
        row = [""] * len(FIELD_COLUMNS)
        row[FIELD_COLUMNS.index("field")] = AUTHORS_FIELD
        row[status_column] = "found"
        row[FIELD_COLUMNS.index("value")] = name
        row[FIELD_COLUMNS.index("page")] = SUGGESTED_PAGE
        writer.writerow(row)
    return buffer.getvalue()


def write_author_suggestions(folder: Path, authors: Sequence[str]) -> Path:
    """Write the suggestion file into `folder`. An existing file is never overwritten."""
    path = folder / SUGGESTION_FILE
    if path.exists():
        raise SuggestError(f"{SUGGESTION_FILE} already exists")
    text = render_author_rows(authors)
    folder.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path
