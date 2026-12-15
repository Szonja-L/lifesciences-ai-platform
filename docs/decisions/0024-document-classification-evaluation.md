# ADR 0024: Document classification evaluation

- Status: accepted, on Szonja's approval of the design and of the merge on 2026-12-15
- Date: 2026-12-15
- Task: 5.5 (run ahead of Phase 5, with approval for this task only)
- Number: written as 0023 on the task branch; 3.5 merged first with 0023, so this record became 0024.

## Context

Plan section 13 asks for classification accuracy, macro F1 and calibration of a cheap baseline against an LLM, "whether a cheap baseline suffices". Task 5.5 asks for TF-IDF + logistic regression against an LLM on the labelled corpus, with stratified cross-validation, a confusion matrix and a calibration curve.

What the repository holds today limits what that can show:

- The only class labels are the two topics in `data/corpus/selection.csv`: photosynthesis 23, plant-genomics 22, 45 papers. They came from the search terms used to find the papers (`data/README.md`), not from a reader's judgement, and the topic is provisional until the mentor conversation. The labels planned in task 2.5 are paper-field labels, not classes.
- The manifest holds titles, not abstracts. Task 2.2 (PDF text) does not exist yet.
- The LLMClient (ADR 0014) is on a branch; its live path has not been exercised.

## Decisions

**The label is the selection topic, the text is the title.** Nothing better exists today. The result is reported as a check of the pipeline and a measured ceiling, not as evidence of how well either method understands plant science. A reader's label and abstract text are the follow-up that would make the comparison informative; they need task 2.2 and an hour or more of Szonja's reading.

**Two conditions.** `as_selected` is the title as it is. `masked` deletes the search phrases named in `data/README.md` (ten phrases such as "Rubisco", "gene family", "DNA methylation"), fixed from that file before any classifier ran. It is a partial probe of how much each classifier leans on the selection terms: words like "photosynthesis" and "genome" stay. Phrases are deleted, not replaced by a marker, so a marker's presence cannot carry information. A title left empty is not sent to the LLM and is recorded as `no_text`.

**Nothing is tuned.** Every setting was fixed before any corpus result existed: TF-IDF over word 1-2-grams, lower-cased, sublinear term frequency; logistic regression with L2 and `alpha = 1.0` (scikit-learn 1.10's name for the strength that used to be `C = 1.0`); the LLM prompt `doc_topic@v1`. With nothing chosen using the 45 papers there is no need for a held-out set or nested cross-validation, and the cross-validated predictions are an honest estimate of this one configuration. Any later change makes a `v2` and both versions are reported. Unit tests use made-up titles only.

**Cross-validation.** Stratified 5-fold, repeated 10 times, seed 2026 (`RepeatedStratifiedKFold`). The vectoriser is part of the fitted pipeline, so IDF weights come from the training fold only. Each paper is predicted once per repeat by a model that never trained on it. The headline numbers are repeat 0 (45 predictions); the other nine repeats show how much the split alone moves the result.

**The LLM arm.** Zero-shot, through `LLMClient.parse` only, so it is cached, costed and capped (CLAUDE.md rule 13). The model id comes from `LLM_COMPARISON_MODEL` (claude-haiku-5-5, the cheap arm) or `LLM_DEFAULT_MODEL` with `--model default`; no model id appears in the code. Sonnet has no entry in `pricing.py`, and adding one means changing the client. The prompt names the two topics with a one-line gloss each and a third answer, `unclear`. Only the title is sent: no label, no PMC id. The answer is a label and a stated confidence.

**Confidence is the model's own statement.** Claude returns no token probabilities, so the LLM's confidence is verbalised, not a probability, and is not comparable with the baseline's `predict_proba`. Calibration is measured for both, with that caveat in the write-up.

**Uncertain output is counted, not dropped.** `unclear` and any call without a usable label (refusal, cut-off, invalid answer, context error, service failure) count as wrong in accuracy and macro F1, and are listed separately. An `unclear` or missing answer is left out of the calibration table. Problems that make the whole run meaningless (no budget, budget exceeded, no key, unknown price) stop it. Answers already received are cached, so a rerun costs nothing.

**Metrics are written out** in `metrics.py` with no scikit-learn: accuracy with a 95% Wilson interval, per-class precision/recall/F1 and macro F1 (a class never predicted scores 0, not skipped), the confusion matrix with `unclear` and `no answer` columns, a five-bin reliability table, top-label Brier score and ECE. The paired comparison gives counts of papers where only one arm is right. No significance test is run: with 45 papers and these counts a p-value would suggest more than the data can show.

**Reproducibility has two tiers.** The prediction files are committed and carry no titles. `report` rebuilds every table and figure from them with no API, database or scikit-learn, and a test checks the committed files byte for byte. The baseline is deterministic and a test reruns it. The LLM predictions are one recorded run; run-to-run variation is not measured and the cache that would reproduce it is per machine.

**Dependency and tooling.** `scikit-learn>=1.10` in the `dev` extra, like `pyyaml` for the pipelines, so `make install` and CI need no change. It pulls in numpy, scipy, joblib, threadpoolctl and cloudpickle. It ships no `py.typed`, so mypy gets one `ignore_missing_imports` override for `sklearn.*`, and the code that calls it is confined to `baseline.py`. No plotting library: the calibration diagram is a small SVG written with the standard library, next to a table with the same numbers and a text description. The confusion matrices are tables.

**Spend.** One pass over 45 titles on Haiku 5.5 is estimated at 0.004 USD (about 500 input and 60 output tokens per call at 0.10 / 0.50 USD per million tokens, prices checked 2026-12-03 in `pricing.py`), both conditions about 0.01 USD. Ceiling for the task: 1 USD, enforced from `llm_calls` before each call. These token counts are estimates until measured.

## Known weaknesses

- Two classes selected by search terms are probably separable by single title words, so a high score may reflect the selection and not understanding. The design author read all 45 titles and labels while planning and saw that one keyword rule written afterwards matches them all; that is a description of the data, not a result, and no setting was chosen with it.
- 45 papers: one paper is 2.2 points of accuracy, and a reliability bin holds a handful of papers.
- Titles are short and the LLM may know some of these papers from training. Not controllable here.
- The LLM arm is one run of one prompt on one model.
- Under the fixed settings the baseline's probabilities cluster near 0.5 (few training titles, default regularisation). That is a property of this configuration, not of TF-IDF or logistic regression in general, and it was not tuned away.

## Consequences

- The report can be rebuilt and checked in CI without an API key or a database.
- A prompt change costs a new `v2` folder and a new, small API spend, and keeps `v1` readable.
- If a reader's label or abstract text arrives later, `data.py` is the one place that changes; the baseline, metrics and report are label-agnostic apart from the prompt's two topic names.

## Alternatives considered

- **A reader's label now** (for example study type, about 9 papers per class): 1 to 1.5 hours of Szonja's time for folds with one or two papers per class. Not worth it before abstracts exist.
- **Nested cross-validation to tune the baseline:** there is nothing worth tuning on 45 titles, and tuning would use the data that reports the result.
- **Calibrating the baseline** (for example `CalibratedClassifierCV`): hides the under-confidence this evaluation is meant to show.
- **Opus as a second arm:** about 0.30 USD more for both conditions. Optional, not in the first run; 45 papers could not separate two near-equal arms.
- **A plotting library:** not needed for one diagram and tables; plotly is only in the `app` extra.
