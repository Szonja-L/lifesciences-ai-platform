"""The paper corpus: which papers, under which licence, and exactly which files (ADR 0012).

`pin` turns a hand-edited list of PMC ids into a checked manifest; `download` fetches the
files that manifest pins. Neither opens a PDF: ingestion is a later task.
"""
