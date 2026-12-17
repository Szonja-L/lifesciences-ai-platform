"""Dev/test split and hand-label tooling for Track B (task 2.5, ADR 0028).

    python -m lifesciences_platform.documents.labelling split
    python -m lifesciences_platform.documents.labelling template --all
    python -m lifesciences_platform.documents.labelling validate
    python -m lifesciences_platform.documents.labelling build

Labels are written by a person and are never pre-filled from model output: nothing in this
package reads `paper_records` or `llm_calls`, and the template code imports nothing from
`extraction` or `common.llm` (a test checks it).
"""
