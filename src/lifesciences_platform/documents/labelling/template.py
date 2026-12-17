"""Generate the empty label templates for one paper (task 2.5, ADR 0028).

A template holds the column names, the 7 field names and the stored text of page 1, and
nothing else. It deliberately imports only `columns` (constants): nothing here can read a
model record, the cost log or an earlier extraction, and a test checks that.
"""

import csv
import io
from collections.abc import Sequence
from pathlib import Path

from lifesciences_platform.documents.labelling.columns import (
    ABSTRACT_PAGE,
    ENTITY_COLUMNS,
    FIELD_COLUMNS,
    FIELD_NAMES,
)

FIELDS_FILE = "fields.csv"
ENTITIES_FILE = "entities.csv"
ABSTRACT_FILE = "abstract_page.txt"


class TemplateError(RuntimeError):
    """A template cannot be written. Never quotes the document."""


def _csv_text(header: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return buffer.getvalue()


def render_fields_template() -> str:
    """Header and one row per field with only the field name filled in."""
    blank = [""] * (len(FIELD_COLUMNS) - 1)
    return _csv_text(FIELD_COLUMNS, [[name, *blank] for name in FIELD_NAMES])


def render_entities_template() -> str:
    """Header only: spans are added by hand."""
    return _csv_text(ENTITY_COLUMNS, [])


def write_template(folder: Path, pages: Sequence[str]) -> list[Path]:
    """Write the three files into `folder`. Existing label files are never overwritten."""
    if len(pages) < ABSTRACT_PAGE or not pages[ABSTRACT_PAGE - 1].strip():
        raise TemplateError("page 1 has no text, so there is no abstract page to label")
    fields, entities = folder / FIELDS_FILE, folder / ENTITIES_FILE
    existing = [path.name for path in (fields, entities) if path.exists()]
    if existing:
        raise TemplateError(f"{', '.join(existing)} already exist and may hold labels")
    folder.mkdir(parents=True, exist_ok=True)
    fields.write_text(render_fields_template(), encoding="utf-8", newline="\n")
    entities.write_text(render_entities_template(), encoding="utf-8", newline="\n")
    abstract = folder / ABSTRACT_FILE
    abstract.write_bytes(pages[ABSTRACT_PAGE - 1].encode("utf-8"))
    return [fields, entities, abstract]
