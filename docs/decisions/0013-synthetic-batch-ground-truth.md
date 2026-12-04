# ADR 0013: Synthetic batch and independent ground truth

- Status: accepted
- Date: 2026-12-03
- Task: 5.1 (run ahead of its phase)

## Context

Month 5 measures the intake workflow on about 200 synthetic submissions: planted errors caught, false positives and the other KPIs in spec section 11. The measurement is only worth something if the answers do not come from the thing being measured, and if anyone can rebuild the same batch.

## Decisions

**Labels come from planting.** The code that changes a cell records the file, line, column and expected code at that moment. The validator is never run to make or fix a label.

**The generator restates the spec.** `analytics/synthetic_batch/` imports nothing from `common/validation/`; its column list, allowed values, limits and codes are copied from the spec. A test starts a fresh interpreter and checks that importing the generator loads no validation module.

**Tests read the spec a second time.** A small checker in the test file, sharing no code with generator or validator, checks that each file holds exactly the labelled mistakes and no others. It never writes a label.

**No committed test compares the validator with the labels.** Such a test would force agreement in CI and turn the later evaluation into a restatement of it. A one-off comparison was run during task 5.1.

**Exact counts, not probabilities.** The mix is fixed in code and shuffled by the seed, so planted rates are known exactly for every seed.

**No interacting mistakes.** One per cell, one file-level fault per file, and cells that another mistake depends on are protected, so no spec cascade (such as section 8.1) hides a label.

**Some mistakes rule set v1 cannot catch.** 30 realistic ones are planted and labelled in a separate file with no expected code. Without them every planted error is one the rules were written for. A separate file keeps them from being mixed into rule recall by accident.

**Labels and checksums are committed, manifests are not** (plan section 5.3). `submissions.csv` holds each manifest's SHA-256 and a test regenerates the batch and compares, so drift fails CI.

**Reproducible by construction.** One `random.Random(seed)`, a fixed reference date, no clock and explicit bytes and line endings; `.gitattributes` keeps the committed files LF.

## Trade-offs and known limitations

- The schema exists twice (`rules.py` and the generator), and a third time in the test checker. A new rule set needs a new batch version. That is the price of independence.
- Independence is of code, not of reading: all copies come from the same spec and the same author, so a shared misreading would not show.
- The rates, batch sizes and kinds of mistake are assumptions. Results describe this batch only.
- Which uncatchable mistakes were planted is itself a choice; recall over "all mistakes" depends directly on how many there are.
- Python does not promise that every `random` method is stable across versions. The committed comparison would show a change.

## Dependencies added

None.

## Not decided here

The simulated manual baseline (task 5.2), how KPIs are computed and matched (5.3), and whether any uncatchable mistake becomes a rule in a later rule set.
