"""Column layouts and constants shared by the templates and the validators.

Plain constants only, no imports: the template code uses this module and must stay free of
anything that touches model output (ADR 0028).
"""

GUIDE_VERSION = "1"

PAPER_LABEL_FORMAT = "paper-labels-v1"
ENTITY_LABEL_FORMAT = "entity-labels-v1"

# The abstract page is PDF page 1 for every paper (the keyword "abstract" is missing from the
# first four pages of 17 of the 45 papers, so it cannot be searched for).
ABSTRACT_PAGE = 1

# Same names and order as `documents.schema.FIELD_NAMES`; a test keeps the two equal.
FIELD_NAMES: tuple[str, ...] = (
    "title",
    "authors",
    "year",
    "organisms",
    "techniques",
    "data_accessions",
    "key_findings",
)

FIELD_COLUMNS: tuple[str, ...] = ("field", "status", "value", "page", "quote")
ENTITY_COLUMNS: tuple[str, ...] = ("entity_type", "text", "which", "start", "end")

ENTITY_TYPES: tuple[str, ...] = ("gene", "organism", "technique")
NO_ENTITIES = "none"

# A label file never carries what a model produced. A header with one of these names (or a
# name that starts like one) is refused with its own error, not just "unexpected column".
MODEL_SHAPED_COLUMNS = frozenset(
    {
        "verification",
        "verified",
        "unverified",
        "reason",
        "found_on_pages",
        "loose_match",
        "evidence_check_version",
        "evidence",
        "model",
        "schema_name",
        "confidence",
    }
)
MODEL_SHAPED_PREFIXES: tuple[str, ...] = ("prompt", "llm_", "source_llm", "model_")
