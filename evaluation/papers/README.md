# evaluation/papers/

The hand-labelled Track B papers (plan section 6.4) and the split they come from. Task 2.5, [ADR 0028](../../docs/decisions/0028-evaluation-labels-split-and-guide.md).

| File | Contents | Made by |
|---|---|---|
| `split.csv` | The 45 corpus papers: 30 `test`, 15 `development`, with `forced` marking the three papers placed by hand | `python -m lifesciences_platform.documents.labelling split` |
| `GUIDE.md` | How to label every field and entity span; the five guide decisions | By hand |
| `labelling/<PMCID>/` | `fields.csv` and `entities.csv` (filled by hand, committed), `abstract_page.txt` (generated, not committed) and `authors_from_manifest_UNVERIFIED.csv` (optional typing aid, not committed) | `... labelling template --all`, `... labelling suggest-authors --all` |
| `labels.jsonl` | One line per test paper: the field labels, in the `PaperRecord` shape | `... labelling build` (after labelling; `--fields-only` writes this file alone) |
| `entity_labels.jsonl` | One line per test paper: entity spans on PDF page 1, as character offsets | `... labelling build` (after labelling) |
| `example/` | One invented paper (SYNTHETIC-001) taken through the whole route, with its own split file and page text | By hand, then `build` |

`labels.jsonl` and `entity_labels.jsonl` do not exist until the 30 test papers are labelled. `labels.jsonl` can be built first with `build --fields-only`, because only task 2.7 needs it; `entity_labels.jsonl` follows from a full `build` once the entities are labelled (ADR 0028, amendment 1). The files in `example/` are synthetic and are never read by an evaluation.

## The split

- **Sizes.** 30 test and 15 development papers, both topics in proportion: test 15 photosynthesis and 15 plant-genomics, development 8 and 7 (largest remainder of 15/45).
- **Seed.** `20261216`, fixed in `documents/labelling/split.py` before the split was looked at.
- **Method.** Within each topic, papers are ordered by `sha256("20261216:<PMCID>")` and the first ones go to development until the topic's quota is full. The order comes from a hash, not from Python's `random`, so it cannot change with a Python version. A test rebuilds `split.csv` from `data/corpus/selection.csv` and the seed and compares it byte for byte.
- **Forced papers.** PMC9833042 (photosynthesis), PMC9883528 and PMC10804481 (plant-genomics) are in development because task 2.4's prompt work used them (ADR 0016). They count against their topic's quota, so the topic counts above do not change. What does change: the random draw for development is 12 papers (7 of 22 photosynthesis, 5 of 20 plant-genomics) instead of 15, and the three forced papers were chosen by hand, one of them the longest paper in the corpus (31 pages). The test set therefore has no 31-page paper (its longest is 25 pages) and every other paper's chance of landing in test is slightly higher than 30/45.
- **If `selection.csv` changes** (a paper is swapped), rerun `split`: the split changes, and labels already made for a paper that moves to development are not used.

Only public CC BY corpus papers are involved ([`data/README.md`](../../data/README.md) has the licence and attribution of each). Page text is read from the database and is not committed.
