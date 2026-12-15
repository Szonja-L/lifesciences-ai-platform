# Document classification results

Results of task 5.5: a TF-IDF + logistic regression baseline against an LLM, classifying the 45 corpus papers into their two topics. The write-up with the numbers, the method and what they cannot show is [docs/evaluation/classification.md](../../docs/evaluation/classification.md); the design decisions are in [ADR 0024](../../docs/decisions/0024-document-classification-evaluation.md).

The labels are the topics in `data/corpus/selection.csv` (photosynthesis 23, plant-genomics 22). They came from how the papers were selected, not from a reader. Read the write-up before quoting any number from here.

## Folders

`v1/` is the first and only version. A change to the prompt, the settings, the conditions or the corpus makes a `v2/`; nothing in `v1/` is edited by hand.

| File in `v1/` | What it is | Made by |
|---|---|---|
| `config.json` | Documents, class counts, corpus manifest hash, text conditions, masked phrases, every baseline setting and seed, library versions | `baseline` |
| `baseline_predictions.csv` | Every out-of-fold prediction of the baseline: 2 conditions x 10 repeats x 45 papers, with class probabilities | `baseline` |
| `llm_<model>.csv` | One row per paper and condition for one model: status, label, stated confidence, prompt version and hash, request id, cost | `llm` |
| `results.csv` | Headline numbers per arm and condition, with the scope of each | `report` |
| `baseline_repeats.csv` | The baseline's accuracy, macro F1, Brier score and ECE in each of the 10 repeats | `report` |
| `confusion.csv`, `calibration.csv`, `comparison.csv`, `per_fold.csv`, `runs_llm.csv` | Long-form tables behind the write-up | `report` |
| `tables.md` | The same tables as markdown | `report` |
| `figures/calibration_*.svg` | One reliability diagram per arm and condition | `report` |

The prediction files hold PMC ids, labels, probabilities and call provenance. They hold no titles, no prompt text and no keys.

## Commands

Run from the repository root with the `dev` extra installed (`make install`).

```
python -m lifesciences_platform.documents.classification baseline
python -m lifesciences_platform.documents.classification report [--markdown] [--check]
```

`baseline` needs no API and no database (about 20 seconds). It rewrites `config.json` and `baseline_predictions.csv`. `report` rebuilds everything else from the prediction files alone: no API, no database and no scikit-learn. `report --check` exits with 1 if a committed file is stale; the tests run it.

The LLM arm needs the database (migration 0002), `ANTHROPIC_API_KEY`, `LLM_MONTHLY_BUDGET_EUR` and `LLM_EUR_PER_USD` in `.env`, and sends public paper titles only:

```
python -m lifesciences_platform.documents.classification smoke
python -m lifesciences_platform.documents.classification llm --ceiling-usd 1
```

`smoke` makes one call on a made-up title. `llm` stops before any call once the logged spend for the task's prompt reaches the ceiling. A rerun with the same model, prompt and titles is answered from the cache at no cost, but the cache lives in each machine's database: the committed `llm_<model>.csv` is the record of the run, not something a fresh checkout reproduces bit for bit.

## What reproduces and what does not

- The baseline is deterministic: fixed folds, fixed seed, no tuning. `tests/unit/test_classification_committed.py` reruns it and compares with the committed predictions (labels exactly, probabilities to 1e-4).
- Every table and figure is rebuilt from the prediction files and checked byte for byte.
- The LLM predictions are one recorded run of a service that is not deterministic. Run-to-run variation is not measured.
