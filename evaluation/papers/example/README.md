# Synthetic example (not a real paper)

`SYNTHETIC-001` is an invented paper written for the label tooling (task 2.5). Its title, authors, organisms (`Fictus exemplaris`, `Imagina minor`), gene (`SYN1`) and accessions (`PRJNA000000`, `SRR0000001-SRR0000004`, `GCA_000000000`) do not exist. No real paper was labelled, and nothing here may be used as an evaluation label.

| File | What it is |
|---|---|
| `pages.json` | The three pages of the invented paper (page text the tool reads instead of the database) |
| `split.csv` | A split with one test paper, `SYNTHETIC-001` |
| `labelling/SYNTHETIC-001/fields.csv`, `entities.csv` | The filled label files, as a labeller would leave them |
| `labels.jsonl`, `entity_labels.jsonl` | What `build` wrote from them |

It shows the guide's decisions at work: the reused reference accession `GCA_000000000` and the comparison species `Imagina minor` are on the pages but are not in the `data_accessions` or `organisms` labels, while `Imagina minor` is an entity span; the accession range is one item; the year is the online year; "Hi-C scaffolding" is a span even though a line break splits it.

Run it again (from the repository root):

```
python -m lifesciences_platform.documents.labelling build --require-all --split evaluation/papers/example/split.csv --pages-json evaluation/papers/example/pages.json --labelling-dir evaluation/papers/example/labelling --out-dir evaluation/papers/example
```

`tests/unit/test_label_cli.py` runs the same route in a temporary folder (template, validate, build) and compares the result with these JSONL files byte for byte.
