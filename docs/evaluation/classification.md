# Document classification: TF-IDF baseline against an LLM (task 5.5)

Date: 2026-12-15. Task 5.5, [ADR 0024](../decisions/0024-document-classification-evaluation.md). Public paper titles only. Nothing here is clinical decision support.

## What this shows, in four sentences

1. On the 45 corpus papers, with the label taken from how each paper was selected and the title as the only text, Claude Haiku 5.5 named the right topic for all 45 titles (one run). The TF-IDF + logistic regression baseline got 41 of 45 in the headline repeat and 0.931 on average over ten repeats.
2. With the ten search phrases deleted from the titles, the baseline fell to 35 of 45 (mean 0.773) and Haiku to 38 of 45, six of the seven lost papers being `unclear` answers and not wrong labels. Here the two arms are not separable: 9 papers only Haiku got right, 6 only the baseline.
3. This is a check that the pipeline works and a measured ceiling on an easy, selection-made label. It is not evidence about how well either method understands plant science, and it does not rank the two methods in general.
4. The baseline's probabilities are under-confident under these fixed settings; Haiku's stated confidence is the model's own words, not a probability.

## What was compared

| | Baseline | LLM arm |
|---|---|---|
| Model | TF-IDF (word 1-2-grams, lower-cased, sublinear term frequency) + logistic regression (L2, `alpha = 1.0`, lbfgs) | `claude-haiku-5-5`, zero-shot, prompt `doc_topic@v1` (sha256 `c8c1ce79…f4e59`) |
| Text | Paper title | Paper title only: no label, no PMC id |
| Training | 5-fold stratified cross-validation, repeated 10 times, seed 2026; vectoriser fitted on the training fold only | None |
| Output | Class and probability | Label (`photosynthesis`, `plant-genomics` or `unclear`) and a stated confidence from 0 to 1 |
| Tuned? | No. Every setting was fixed before any corpus result | No. One prompt, written before any corpus call; one run |

**Data.** The 45 papers of the task 2.1 corpus (`data/corpus/manifest.json`, sha256 `c78d1fd3…e40f45`, computed with line endings read as LF), open-access with CC BY licences: photosynthesis 23, plant-genomics 22. **Labels** are the two search topics of `data/corpus/selection.csv`, not a reader's judgement. **Conditions:** `as_selected` is the title as it is; `masked` deletes ten search phrases (Rubisco, C4 photosynthesis, photosystem II, fluctuating light, genome assembly, genome-wide association, gene family, pan-genome, QTL mapping, DNA methylation) that the papers were found with. Seven titles contain none of them, so for those seven the two conditions are the same input.

**How things are counted.** Accuracy and macro F1 use all 45 papers: an `unclear` answer, or a call with no usable answer, counts as wrong. Accuracy has a 95% Wilson interval. Macro F1 is the mean of the two classes' F1, and a class never predicted scores 0. The baseline's headline is repeat 0 (each paper predicted once by a model that never saw it); the other nine repeats show how much the split alone moves the number.

## Results

Source: [`tables.md`](../../evaluation/classification/v1/tables.md) and [`results.csv`](../../evaluation/classification/v1/results.csv), rebuilt by `report`.

| Arm | Condition | Scope | Correct | Accuracy (95% Wilson interval) | Macro F1 | `unclear` |
|---|---|---|---|---|---|---|
| tfidf-logreg | as_selected | repeat 0 of 10 | 41/45 | 0.911 (0.793 to 0.965) | 0.910 | 0 |
| tfidf-logreg | masked | repeat 0 of 10 | 35/45 | 0.778 (0.637 to 0.875) | 0.772 | 0 |
| claude-haiku-5-5 | as_selected | single run | 45/45 | 1.000 (0.921 to 1.000) | 1.000 | 0 |
| claude-haiku-5-5 | masked | single run | 38/45 | 0.844 (0.712 to 0.923) | 0.902 | 6 |

Spread of the baseline over the ten repeats ([`baseline_repeats.csv`](../../evaluation/classification/v1/baseline_repeats.csv)), mean with minimum to maximum:

| Condition | Accuracy | Macro F1 |
|---|---|---|
| as_selected | 0.931 (0.889 to 0.956) | 0.930 (0.887 to 0.955) |
| masked | 0.773 (0.689 to 0.844) | 0.770 (0.688 to 0.843) |

Haiku's macro F1 under masking (0.902) is higher than its accuracy (0.844) because its `unclear` answers lower recall but not precision: it never named `photosynthesis` wrongly, and it named `plant-genomics` for 22 titles, 21 correctly.

### Who is right where

[`comparison.csv`](../../evaluation/classification/v1/comparison.csv), baseline repeat 0 against Haiku, same 45 papers:

| Condition | Both right | Only baseline right | Only Haiku right | Neither |
|---|---|---|---|---|
| as_selected | 41 | 0 | 4 | 0 |
| masked | 29 | 6 | 9 | 1 |

### Where the errors are

[`confusion.csv`](../../evaluation/classification/v1/confusion.csv). The baseline's four errors as selected are all `plant-genomics` papers called `photosynthesis`; under masking it makes 8 of those and 2 the other way. Haiku's one wrong label under masking is a `photosynthesis` paper called `plant-genomics`. Its six `unclear` answers are five `photosynthesis` papers and one `plant-genomics` paper (PMC10401618, PMC10602607, PMC10798372, PMC8231710, PMC8324835 and PMC12347161). The baseline has no way to abstain.

### Calibration

Reliability diagrams: [`figures/`](../../evaluation/classification/v1/figures/) (four SVG files, one per arm and condition, each with the same numbers as a table in `tables.md`). Open them in VS Code (they preview as images) or in any browser. Hollow circles mark bins with fewer than five answers.

| Arm | Condition | Brier (top label) | ECE (5 bins) |
|---|---|---|---|
| tfidf-logreg, repeat 0 | as_selected | 0.182 | 0.330 |
| tfidf-logreg, repeat 0 | masked | 0.218 | 0.225 |
| claude-haiku-5-5 | as_selected | 0.016 | 0.106 |
| claude-haiku-5-5 | masked | 0.043 | 0.135 |

- **Baseline:** almost every probability sits between 0.4 and 0.8 (33 of 45 as selected in the 0.4 to 0.6 bin, where 88% were right). It is under-confident. That is a property of these fixed settings (few training titles, default regularisation), not of TF-IDF or logistic regression in general. I did not calibrate it, because that would hide the finding.
- **Haiku:** the confidence is what the model wrote, not a probability from the model, so these numbers are not comparable with the baseline's. As selected, 43 answers sit at a mean stated confidence of 0.905 and all were right (under-confident again). Under masking, 31 answers in the top bin were all right, and 7 of the 8 in the 0.6 to 0.8 bin were right; the single wrong label is in that lower bin. Eight answers cannot show that the model's confidence is calibrated.
- Answers of `unclear` carry no confidence and are left out of Brier, ECE and the reliability bins, so Haiku's masked calibration is over 39 answers while its accuracy is over 45.

### Cost

From the `llm_calls` table, the only source: 91 calls logged (1 smoke call on a made-up title, 83 live calls, 7 answered from the cache), 0.007241 EUR in total, about 0.0078 USD at the configured rate of 0.925 EUR per USD. The estimate in the ADR was about 0.01 USD. The ceiling was 1 USD and was never close. Model `claude-haiku-5-5`, effort left at the client default (medium), `LLM_MAX_TOKENS=512`. The per-file cost is in [`runs_llm.csv`](../../evaluation/classification/v1/runs_llm.csv); the request id of every call is in `llm_claude-haiku-5-5.csv`.

## What the data cannot show

- **Understanding.** The labels come from search terms. Two topics found with different search terms can be separable by a single word in the title. The baseline did not fully find such a separation (four errors as selected, with 36 training titles per fold), and deleting ten phrases cost it about 15 points (mean 0.931 to 0.773), so those phrases carry much of what it learns from so few titles. That is a statement about how much each classifier leans on the selection terms; it does not say how well either reads plant science, and the data cannot say why the remaining errors happen. The masked condition is a partial probe only: words such as "photosynthesis" and "genome" stay, and the prompt itself names topics close to the masked phrases ("genome assembly", "gene families").
- **A ranking of the two methods.** As selected, Haiku scored 4 papers higher than the baseline's headline repeat and above the best of its ten repeats (43 of 45). That is what happened in this run. It rests on one run of one prompt on one model, 45 papers (one paper is 2.2 points of accuracy), and intervals that overlap. Under masking, 38 against 35, with 9 papers one way and 6 the other, and Haiku's 0.844 equal to the best baseline repeat: no difference is supported either way. I make no claim that the LLM beats the baseline or the reverse, and no significance test is run (with these counts, a p-value would suggest more than the data can show).
- **Run-to-run variation of the LLM.** There is one recorded run. The spread I can report is the baseline's, from changing the split; the LLM's is unmeasured.
- **Abstaining.** Haiku answered correctly on 38 of the 39 masked titles it labelled (0.974). That figure leaves out the six titles it declined, so it is not comparable with the baseline, which must always choose. It does show that the abstentions were the main cost of masking for Haiku.
- **Memorisation.** These are published open-access papers and the model may know some of them. This cannot be controlled here.
- **Other text.** Only titles were used. The manifest holds no abstracts, and task 2.2 (PDF text) does not exist yet.

## What would make it informative

A label from a reader instead of the selection (the plan's field labels in task 2.5 are not classes; a study-type label would be, about 9 papers per class at 45), abstract text from task 2.2, several LLM runs at a different time, an Opus arm (about 0.30 USD more), and more than 45 papers. Any of these changes the corpus, prompt or settings, so it makes a `v2/` and both versions are reported.

## How to reproduce

From the repository root with `make install` done. Every number above is rebuilt by one of these:

```
python -m lifesciences_platform.documents.classification report --check    # committed tables are current
python -m lifesciences_platform.documents.classification report --markdown  # prints every table above
python -m lifesciences_platform.documents.classification baseline           # reruns the baseline (~20 s)
python -m pytest tests/unit/test_classification_committed.py                # baseline rerun and tables compared with the commit
```

- **Reproduces exactly:** the baseline (fixed folds and seed; labels equal, probabilities to 1e-4) and every table and figure (rebuilt from the prediction files with no API, database or scikit-learn).
- **Does not reproduce bit for bit:** the LLM predictions. They are one recorded run, in `evaluation/classification/v1/llm_claude-haiku-5-5.csv`. A rerun with `llm --ceiling-usd 1` needs your own database, key and budget, costs about 0.01 USD, and may differ. The response cache that would replay it lives in each machine's database.
- Environment: Windows 11, Python 3.12.10, scikit-learn 1.10.0, numpy 2.5.5, scipy 1.18.1; PostgreSQL 16.
- No label, key or title appears in a log, and the prediction files hold PMC ids, labels, probabilities and call provenance only.
