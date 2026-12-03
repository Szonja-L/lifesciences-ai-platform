"""A seeded batch of synthetic submissions with planted, labelled mistakes (task 5.1).

Nothing in this package imports `common.validation`. The schema and codes are restated from
docs/architecture/track-a-spec.md and every label is written by the code that planted the
mistake, so measuring the validator against the labels is not circular (ADR 0013).
"""
