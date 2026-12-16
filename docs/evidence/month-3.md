# Month 3 evidence: variant QC and annotation pipeline, Track C (v0.3)

Written 2026-12-16. Covers Track C, tasks 3.1 to 3.7. **Research and educational use only. Nothing here is clinical decision support:** no diagnosis, no treatment advice, no pathogenicity prediction, and no SIFT or PolyPhen scores (csq does not produce them and they were not compared). The data is real, openly published 1000 Genomes genotypes, not synthetic data; it is used for positions and alleles only, and no sample is named anywhere on this page.

Phase 2 (Track B) and task 5.5 work that was merged this month is not part of this evidence. One line about it is under "Next month".

Demo, 60 seconds: [month-3.gif](month-3.gif), a slideshow of 10 frames at 1 fps built on 2026-12-17 from the real fixture-run outputs (the report frames are screenshots of the real `report.html`; the manifest, tables, terminal and CI frames are rendered from the real files and results and say so on the frame). It is not a screen recording. How it was made: [month-3-demo.md](month-3-demo.md).

## What was built

- Two decision records that fixed the shape of the track: the dataset (1000 Genomes high-coverage GRCh38, one chr22 region, compared with GIAB HG001 and Arabidopsis 1001 Genomes from the providers' own terms) in [ADR 0009](../decisions/0009-variant-dataset.md), and Snakemake with a WSL2 route on Windows in [ADR 0010](../decisions/0010-workflow-engine.md).
- A versioned, validated config and a region download that checks what can be checked and writes a provenance record: [config.yaml](../../pipelines/variant_annotation/config/config.yaml), [download_region.py](../../pipelines/variant_annotation/workflow/scripts/download_region.py), [ADR 0011](../decisions/0011-pipeline-config-and-download-verification.md).
- A committed extract for CI, 282 records and 7 samples of public genotypes, with a README that says so: [tests/fixtures/variants/](../../tests/fixtures/variants/README.md).
- Input validation with line numbers, a sample-table check, `bcftools stats` before and after filtering, and config-driven filtering with a count per filter: [validate_vcf.py](../../pipelines/variant_annotation/workflow/scripts/validate_vcf.py), [validate_samples.py](../../pipelines/variant_annotation/workflow/scripts/validate_samples.py), [filter_variants.py](../../pipelines/variant_annotation/workflow/scripts/filter_variants.py), [ADR 0019](../decisions/0019-variant-qc-rules-filters-and-ci.md).
- Consequence annotation with `bcftools csq` against Ensembl release 116, a reference download with size, BSD sum and SHA-256 checks, and a small committed reference cut so CI annotates offline: [annotate_variants.py](../../pipelines/variant_annotation/workflow/scripts/annotate_variants.py), [download_reference.py](../../pipelines/variant_annotation/workflow/scripts/download_reference.py), [ADR 0022](../decisions/0022-variant-annotation-tool.md).
- Four summary tables, a provenance manifest (tool versions, parameters, input hashes, accession and retrieval time, or an explicit "no download record") and a self-contained HTML report with a research notice: [summary_tables.py](../../pipelines/variant_annotation/workflow/scripts/summary_tables.py), [provenance_manifest.py](../../pipelines/variant_annotation/workflow/scripts/provenance_manifest.py), [html_report.py](../../pipelines/variant_annotation/workflow/scripts/html_report.py), [report.html.j2](../../pipelines/variant_annotation/workflow/templates/report.html.j2), [ADR 0023](../decisions/0023-summary-tables-report-and-manifest.md).
- The Snakemake workflow with nine rules and one conda environment per rule: [Snakefile](../../pipelines/variant_annotation/workflow/Snakefile), [envs/](../../pipelines/variant_annotation/workflow/envs/).
- A CI job that dry-runs and then runs the extract and compares 15 output hashes, with a 5-minute limit: [ci.yml](../../.github/workflows/ci.yml), [expected_outputs.sha256](../../tests/fixtures/variants/expected_outputs.sha256), [output_hashes.py](../../pipelines/variant_annotation/workflow/scripts/output_hashes.py).
- Tests per rule: every script with a missing and an empty file for each input, and each rule run alone through Snakemake from only its declared inputs: [tests/unit/](../../tests/unit/) (`test_variant_*.py`), [test_variant_pipeline.py](../../tests/workflow/test_variant_pipeline.py).
- The one Windows route, WSL2, written from a clean Ubuntu 24.04 distribution and the decision that no container route is supported: [windows-wsl2.md](../../pipelines/variant_annotation/windows-wsl2.md), [ADR 0025](../decisions/0025-windows-route-wsl2-only.md).
- A reference comparison of `bcftools csq` with Ensembl VEP REST: a cached, resumable snapshot ([vep_snapshot.py](../../pipelines/variant_annotation/workflow/scripts/vep_snapshot.py)), a term mapping committed before any response was read ([consequence_mapping.py](../../pipelines/variant_annotation/workflow/scripts/consequence_mapping.py)), the comparison ([compare_consequences.py](../../pipelines/variant_annotation/workflow/scripts/compare_consequences.py)), a runtime and memory script ([measure_runtime.py](../../pipelines/variant_annotation/workflow/scripts/measure_runtime.py)), the results ([evaluation/variant_pipeline/v1/](../../evaluation/variant_pipeline/v1/)), the write-up ([variant-pipeline.md](../evaluation/variant-pipeline.md)) and [ADR 0026](../decisions/0026-reference-comparison.md).
- Eight decision records for the track: [docs/decisions/](../decisions/) (0009, 0010, 0011, 0019, 0022, 0023, 0025, 0026).

## What was measured

All numbers are copied from the files named in the last column. Each has its denominator. The comparison ran on 2026-12-15 on Ensembl release 116, read before and after the VEP calls.

### The comparison set and the reference snapshot

| Measure | Result | Source |
|---|---|---|
| Variants compared | 10,773 (9,242 SNVs, 1,531 indels), from 10,789 records of chr22:30,000,000-30,500,000; 16 structural variants set aside; 0 repeated keys | [variant-pipeline.md](../evaluation/variant-pipeline.md) ("What was compared"), [summary.json](../../evaluation/variant_pipeline/v1/summary.json) |
| Variants VEP answered | 10,773 of 10,773; 0 rejected | [tables.md](../../evaluation/variant_pipeline/v1/tables.md) |
| VEP requests | 54 requests of at most 200 variants, 1,732,135 bytes; only CHROM, POS, REF and ALT sent | [manifest.json](../../evaluation/variant_pipeline/v1/vep_snapshot/manifest.json) |
| Ensembl release | 116 before and after the calls | same |

### Coverage (denominator: 10,773 variants)

| Measure | Result | Source |
|---|---|---|
| csq gives any consequence | 9,166 of 10,773 (85.1%) | [tables.md](../../evaluation/variant_pipeline/v1/tables.md) "Coverage" |
| VEP gives a consequence csq can name | 9,118 of 10,773 (84.6%) | same |
| Both give a consequence | 9,118 of 10,773 (84.6%) | same |
| Only csq | 48 of 10,773 (0.4%) | same |
| Neither | 1,607 of 10,773 (14.9%); VEP names an upstream, downstream, intergenic or regulatory term for 1,607 of these 1,607 | same |

The 1,607 are a coverage gap: csq cannot produce those terms. They are not disagreements.

### Agreement per feature

A feature is a transcript, or for `intron` and `non_coding` a gene and biotype, because csq prints those two without a transcript. "Identical" means the two tools gave the same set of mapped terms, among features both report.

| Measure | Result | Source |
|---|---|---|
| Transcript features, identical | 9,364 of 9,365 (100.0%) | [tables.md](../../evaluation/variant_pipeline/v1/tables.md) "Agreement per feature" |
| Gene and biotype features, identical | 10,464 of 14,746 (71.0%) | same |
| All features, identical | 19,828 of 24,111 (82.2%) | same |
| csq `non_coding` against VEP `intron` | 4,163 of 14,746 gene and biotype features (28.2%) | same |
| Reported by one tool only: VEP | 3,845 of 28,757 features (13.4%) | same |
| Reported by one tool only: csq | 801 of 28,757 features (2.8%), all in two genes without a symbol | same, and [variant-pipeline.md](../evaluation/variant-pipeline.md) |
| Variants whose union of terms is identical | 4,110 of 9,166 (44.8%) | same |

### The CI window (a subset of the comparison)

| Measure | Result | Source |
|---|---|---|
| Variants that get a consequence from both tools | 263 of 277 (95.0%); neither 14 of 277 (5.1%) | [tables.md](../../evaluation/variant_pipeline/v1/tables.md), second half |
| Features, identical | 593 of 705 (84.1%) | same |
| csq output for these 277 variants, extract run against full-region run | 277 of 277 identical | [summary.json](../../evaluation/variant_pipeline/v1/summary.json) `fixture_run_consistency` |

### Runtime and memory

`snakemake --sdm conda --cores 2` on a new results folder, wrapped in GNU `/usr/bin/time -v`, from a clone in the WSL file system, rule environments already built, on 2026-12-15. Every run ended with exit status 0. Ranges are the lowest and highest of the repeats.

| Measure | Extract (282 records, 7 samples), 5 runs | Full region (10,789 records, 3,202 samples), 3 runs | Source |
|---|---|---|---|
| Wall time | 11.9 to 14.3 s | 55.9 to 59.2 s | [runtime.tsv](../../evaluation/variant_pipeline/v1/runtime.tsv) |
| Largest single process (`time -v`) | 88,736 to 89,076 kB | 88,812 to 88,964 kB | same |
| Peak of the whole process tree, sampled every 0.2 s (PSS) | 187,911 to 194,033 kB | 193,327 to 194,080 kB | same |
| Machine | Intel Core i5-10210U, 8 logical CPUs, 8.0 GB visible to WSL2, kernel 6.18.58.1-microsoft-standard-WSL2, Snakemake 9.27.2 | | [runtime_environment.json](../../evaluation/variant_pipeline/v1/runtime_environment.json) |

`time -v` gives the largest single process, not the sum of the processes. Snakemake, `bcftools` and Python run as separate processes, so the process-tree row is the one that says how much memory the whole run needs. It is a sample and can miss a short peak.

### Reproducibility and CI

| Measure | Result | Source |
|---|---|---|
| Output hashes compared in CI | 15 | [expected_outputs.sha256](../../tests/fixtures/variants/expected_outputs.sha256) |
| Hashes changed by the evidence task | 0 (no file under `pipelines/`, `tests/`, `evaluation/` or `src/` differs from `main`) | `git diff` of this pull request |
| CI on the merged `main` commit 4ff2f78 | both jobs green; `check` 92 s, `pipeline` 110 s (limit 300 s) | [CI run](https://github.com/Szonja-L/lifesciences-ai-platform/actions/runs/49635994255) |
| CI on this pull request | both jobs green on commit 4f4b716 (this branch merged with `main`); `check` 127 s, `pipeline` 107 s (limit 300 s) | [CI run](https://github.com/Szonja-L/lifesciences-ai-platform/actions/runs/49711879327) |
| Local checks on this branch (Windows, 2026-12-16) | ruff: all checks passed, 128 files formatted; mypy strict: no issues in 125 source files; pytest: 780 passed, 0 failed, 126 skipped in 303.7 s. The skips are the database tests (`DATABASE_URL` not set in this worktree) and the Snakemake workflow tests (Snakemake is not on the Windows PATH; they run in WSL and in CI) | run in this task, no log committed |

## What was learned

- The released FILTER column of the 1000 Genomes panel is `.`, not `PASS`. The usual habit of keeping `PASS` records would have removed every record, so the filter accepts both and an empty result stops the run.
- The headline figure depends on the unit and the vocabulary. Per transcript, the tools gave identical terms for 9,364 of 9,365 features. Per gene and biotype it was 71.0%, and most of the gap is the two tools using different words (`non_coding` and `intron`) for the same position in non-coding genes. The 82.2% overall figure is mostly a statement about vocabulary, not about gene models.
- Writing the counting rules down before reading any VEP answer kept the mapping from drifting towards a flattering number. When csq's own output showed that it prints `intron` and `non_coding` without a transcript, the unit of comparison changed, and that change is recorded as an amendment dated before the first request was sent.
- Tool documentation was incomplete. csq also writes `NMD_transcript`, which its manual does not list, and prints some terms per gene, not per transcript. This was found in its output and written into the decision records.
- Where the repository sits matters on Windows. One extract run took 738 s from `/mnt/c/` and 65 s from a clone in the Linux file system (one run each, 2026-12-15), so the runtime figures above are from the Linux file system only.
- Hashing the outputs works only if what depends on the machine is left out and named. Tool versions in the manifest and one marked block of the report are excluded; everything else is hashed, and a changed config still fails the comparison.
- Running each rule alone from only its declared inputs shows which rule is wrong and whether a rule needs a file it never declared. The two `bcftools stats` rules are one shell line each, so this is their only test.
- The provenance manifest says "no download record" for the committed extract instead of copying an accession from the config, so it does not claim a provenance the file does not have.
- Memory did not grow between the two inputs: about 89 MB in the largest process for 282 and for 10,789 records. Two sizes do not make a scaling law, and which process is the largest was not checked.

## Known limitations

The full list, with how each is known, is in [variant-pipeline.md](../evaluation/variant-pipeline.md).

- **Agreement between two tools is not proof of correctness.** The comparison is `bcftools csq` against Ensembl VEP REST, on one release (116) and one 500 kb window of one chromosome with 13 coding genes. Both could share a wrong gene model, and any difference may be VEP's as easily as csq's. The figures do not say how the tools agree elsewhere in the genome.
- **Coverage gaps are not disagreements.** csq cannot produce upstream, downstream, intergenic, regulatory or motif terms, so those VEP terms are counted as a gap and not scored.
- **The term mapping is my judgement.** The csq manual gives 21 names and no definitions. The `non_coding` against `intron` pair and the splice sub-terms carry most of the disagreement, and a different mapping would change it. A second mapping as a sensitivity analysis was not run.
- **Some causes are measured, not explained:** the gene-level features only VEP reports for `protein_coding` and other biotypes, and the 801 features only csq reports in two genes without a symbol. I did not read csq's source or query Ensembl further.
- **After seeing the headline figures I added a breakdown** by biotype, gene and VEP term. The headline numbers were checked identical before and after.
- **VEP was run at the server's defaults.** Other settings were not tried.
- **Not compared:** SIFT, PolyPhen, HGVS strings, amino-acid changes, and structural variants (csq does not support them; 16 were set aside).
- **Runtime and memory come from one machine** and were taken from the WSL file system with 5 and 3 repeats, so they are ranges of what that machine did on 2026-12-15, not a benchmark. The machine is uneven: an earlier first full run of that session took 167 s and is not in `runtime.tsv`. The memory peak of the process tree is sampled and is a lower bound.
- **The slice itself is not checked against the provider's MD5**, which covers the whole file. On 2026-12-16 a separate run with `--verify-parent-md5` streamed the whole 425 MB chromosome file through MD5 and it matched the provider's manifest (`a2653cc7a1c8d03a96ca4f14d0fabdd2`; `parent_md5_verified: true`), and the re-extracted region had the same content SHA-256 as the one in the fixture README (took 29 min on this connection). That shows the bytes on the server matched the manifest at that moment; the check and the extraction are still separate requests, and the committed run records and the CI fixture say `parent_md5_verified: false`.
- **The environment is not locked completely.** Only the main tools are version-pinned; library versions float within their pins, which is why tool versions are left out of the hash comparison.
- **The CI reference is a cut** of the real one, so the manifest reports `matches_pinned_release_file: false` for it. The cut gave output identical to the full reference on the extract.
- **Windows:** only WSL2 is supported, there is no container route, and the Ubuntu distribution on the development machine still runs as root. Editing the Linux clone from Windows tools was not checked.
- The pipeline has not been run on any machine other than the development machine, apart from CI and a clean Ubuntu 24.04 distribution on the same computer.

Not done in month 3:

- No task from the Phase 3 list was cut.
- No second dataset (GIAB or Arabidopsis) was run; they were only compared in ADR 0009.
- No review of the pipeline or the comparison by anyone outside the project is recorded.
- Nothing is deployed, and the pipeline is not yet called from the Track A service.

## Next month

- Phase 2 (Track B) was started ahead of this evidence: a pinned corpus of 45 open-access papers, an LLM client with cache, cost log and budget cap, and PDF ingestion are merged. Typed extraction, search and answers are not. `v0.2` was never tagged. Phase 2 continues at task 2.4, and none of it is counted above.
- Two open questions from the comparison, if wanted: a second term mapping reported next to the first, and reading csq's source to explain the two unexplained differences.
- From the plan (month 4, Track A platform core): a submission state machine and a worker that runs this pipeline per submission.
