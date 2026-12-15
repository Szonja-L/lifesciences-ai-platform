"""Document classification evaluation: TF-IDF + logistic regression vs an LLM (task 5.5).

The labels are the corpus topics from `data/corpus/selection.csv`. They came from how
the papers were selected, not from a reader's judgement, so this package measures how well
two classifiers recover that selection, not how well either understands plant science.
ADR 0023 and docs/evaluation/classification.md say what the numbers can and cannot show.

Run it with `python -m lifesciences_platform.documents.classification --help`.
"""
