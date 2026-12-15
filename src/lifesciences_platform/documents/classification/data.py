"""The labelled documents and the two text conditions (ADR 0024).

A document is a corpus paper: its PMC id, its title from the pinned manifest and its topic
label. Titles are the only text the manifest holds (no abstract), and PDF text (task 2.2)
does not exist yet, so a title is all both classifiers read.

Two conditions are evaluated:

- `as_selected`: the title as it is.
- `masked`: the title with the search phrases that were used to find the papers removed
  (`data/README.md`, "Candidates were found with ..."). It is a partial probe, not a clean
  test: other topic words such as "photosynthesis" or "genome" stay in the title.

The phrase list below was fixed from `data/README.md` before any classifier ran.
"""

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from lifesciences_platform.documents.corpus.manifest import load_manifest

CONDITION_AS_SELECTED = "as_selected"
CONDITION_MASKED = "masked"
CONDITIONS = (CONDITION_AS_SELECTED, CONDITION_MASKED)

# The title terms named in data/README.md as the Europe PMC search terms for the corpus.
SEARCH_PHRASES = (
    "Rubisco",
    "C4 photosynthesis",
    "photosystem II",
    "fluctuating light",
    "genome assembly",
    "genome-wide association",
    "gene family",
    "pan-genome",
    "QTL mapping",
    "DNA methylation",
)

_PHRASE_PATTERN = re.compile(
    r"\b(?:" + "|".join(re.escape(phrase) for phrase in SEARCH_PHRASES) + r")\b",
    flags=re.IGNORECASE,
)
_WHITESPACE = re.compile(r"\s+")


class ClassificationInputError(Exception):
    """The input of the evaluation is missing, malformed or too small to evaluate."""


@dataclass(frozen=True)
class LabelledDocument:
    pmcid: str
    title: str
    label: str


def manifest_sha256(manifest_path: Path) -> str:
    """SHA-256 of the manifest with CRLF read as LF, the same on every checkout.

    A Windows checkout may turn the committed LF line endings into CRLF, which would change
    a plain hash of the file's bytes. The committed blob is LF.
    """
    return hashlib.sha256(manifest_path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def load_documents(manifest_path: Path, *, min_per_class: int) -> list[LabelledDocument]:
    """Every manifest paper with its topic label, sorted by PMC id.

    Raises ClassificationInputError if the manifest cannot be read or is invalid, has fewer
    than two topics, or a topic has fewer than `min_per_class` papers (stratified folds
    need at least one test paper of each class per fold).
    """
    try:
        manifest = load_manifest(manifest_path)
    except OSError as error:
        raise ClassificationInputError(
            f"Cannot read the manifest {manifest_path}: {error.strerror or 'read error'}"
        ) from None
    except ValidationError as error:
        raise ClassificationInputError(
            f"The manifest {manifest_path} is invalid ({error.error_count()} error(s))."
        ) from None
    documents = sorted(
        (LabelledDocument(paper.pmcid, paper.title, paper.topic) for paper in manifest.papers),
        key=lambda document: document.pmcid,
    )
    counts: dict[str, int] = {}
    for document in documents:
        counts[document.label] = counts.get(document.label, 0) + 1
    if len(counts) < 2:
        raise ClassificationInputError(
            f"Classification needs at least two topics; the manifest has {len(counts)}."
        )
    too_small = sorted(label for label, count in counts.items() if count < min_per_class)
    if too_small:
        raise ClassificationInputError(
            f"Each topic needs at least {min_per_class} papers; too few for: "
            f"{', '.join(too_small)}."
        )
    return documents


def class_labels(documents: list[LabelledDocument]) -> list[str]:
    """The topic labels in a fixed (sorted) order."""
    return sorted({document.label for document in documents})


def mask_search_phrases(title: str) -> str:
    """The title with every search phrase deleted and whitespace tidied.

    Deleted, not replaced by a marker: a marker's presence would itself tell a classifier
    which phrase family the title belonged to.
    """
    return _WHITESPACE.sub(" ", _PHRASE_PATTERN.sub(" ", title)).strip()


def text_for(document: LabelledDocument, condition: str) -> str:
    """What the classifiers read for this document under this condition (may be empty)."""
    if condition == CONDITION_AS_SELECTED:
        return document.title
    if condition == CONDITION_MASKED:
        return mask_search_phrases(document.title)
    raise ValueError(f"Unknown condition {condition!r}; expected one of {CONDITIONS}.")
