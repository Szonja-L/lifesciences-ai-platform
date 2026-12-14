# ADR 0021: How the intake KPIs are matched, measured and compared

- Status: accepted
- Date: 2026-12-06, human-time decision revised 2026-12-15
- Task: 5.3 (run ahead of its phase)

## Context

Spec section 11 lists the KPIs to measure on a synthetic batch (ADR 0013) and compare with a simulated manual baseline (ADR 0020). Both left open how issues are matched to labels, how processing time is measured, and which human minutes remain once checking is automated. The figures are read later by a dashboard (task 5.4), so the definitions have to be fixed first.

## Decisions

**One-to-one matching on file, row, column and code.** Every issue ends up in exactly one class. A leftover issue is a false positive wherever it sits, split into `unlabelled_location`, `wrong_code` and `extra_on_labelled`. This is stricter than the wording of spec section 11 ("cells with no planted error"), whose figure is the first of the three. The one exception: an uncatchable label has no expected code, so the first issue on its cell counts as catching it.

**Quality KPIs from the engine, not the database.** Pass rate, recall and false positives call `validate_manifest` with rule set v1, the batch's reference date and its row limit. They need no database, give the same bytes on every run and are checked in CI. The status rule (any error means `VALIDATION_FAILED`) is repeated in one line; the processing-time run checks that the workflow agrees.

**Processing time through the API, recorded rather than reproduced.** "Upload to final state" is only meaningful for the whole request, so a separate command uploads the batch to a running API with an empty database, once, one file at a time, without warm-up or retry, then reads every submission back and compares it with the engine. The result is committed as `processing_time.json` with its setup. Time differs between machines and runs, so tests check its consistency, never its values.

**Manual intervention means no final state.** A failed validation goes back to the client with a report (spec section 6), so it is counted as an exception, not an intervention. The write-up states the rate under the other reading too.

**The automated flow has its own assumptions, and the high level follows the baseline.** Four human activities (looking at a status, answering a failed submission, copying accepted rows, deciding on a warning), each with a low and a high level, all assumed. Without them "automated" would mean "free", and Phase 1 neither sends email nor stores samples as records, so both steps may well remain. At the high level an email and a copied row cost what the simulated baseline charges for them in the scenario compared, so a pair never sets an optimistic manual rate against a pessimistic automated one. The status look-up (2 minutes) and the decision on a warning (5 minutes) are assumed here and have no counterpart in the baseline. A submission that reaches no final state is charged the baseline's cost of checking that file, at both levels. Every comparison is one row per KPI and per baseline scenario (`comparison.csv`), because the automated human minutes differ by scenario. No saving or percentage-saved column is produced.

**Committed results are checked for freshness only.** ADR 0013 rejected a committed test comparing validator and labels, because it would force agreement. A test now compares `evaluation/kpis/v1/` with a fresh run, which does run that comparison. It asserts no score: whatever the numbers are, the committed file must be current. A changed validator therefore fails CI until the results are regenerated and the difference is read.

**What cannot be measured is listed.** Report time, rework rate and reviewer time appear with their reason and no value. Validation report generation is not substituted for report time.

## Trade-offs and known limitations

- The status rule exists in `workflows.validate_submission` and again in the KPI code.
- The freshness test makes every intended change of the validator also a change of committed results. For rule set v2, results go in a new folder.
- Processing time is one machine on loopback without concurrency.
- The human minutes are as unsupported as the simulated baseline's; a service provider's estimates should replace both.
- The first build used fixed high values (33.5 hours, above the simulated baseline at `all_low`) and was replaced on 2026-12-15 to follow the design agreed before the work. That was after its figures had been seen, so the change is recorded in `docs/evaluation/kpis.md` and in git (`6be25de`) rather than made silently.
- Sentences in `docs/evaluation/kpis.md` that quote figures are written by hand; only the tables are checked.

## Dependencies added

None. The `time` command uses `httpx`, already in the `dev` and `app` extras.

## Not decided here

The dashboard (task 5.4), and whether any uncatchable mistake becomes a rule.
