# ADR 0027: Variant burden by superpopulation, the analytical question of task 5.6

- Status: accepted (Szonja, 2026-12-17, on merging pull request #15)
- Date: 2026-12-15
- Task: 5.6 (run ahead of its phase, with Szonja's approval for this task only)

## Context

Task 5.6 asks for one analytical question with train/test separation, a trivial baseline and a limitations note. Szonja fixed the question in her brief: in the 1000 Genomes high-coverage chr22 region that Track C uses (ADR 0009, 0022), how much of the between-sample variation in the number of protein-altering variants per sample is explained by superpopulation, measured on held-out samples, against the overall mean, with the split made by family. If protein-altering variants are too few, a broader burden defined in advance is reported as well.

What the data allows:

- The committed CI fixture (7 samples) has one sample per superpopulation except one CEU trio. No group comparison with an interval is possible on it.
- The task 3.5 tables count records over the whole VCF and have no sample dimension.
- The region pinned by ADR 0009 and 0011 (chr22:30,000,000-30,500,000, GRCh38) has 3202 samples in 1879 families: AFR 893, AMR 490, EAS 585, EUR 633, SAS 601, with 602 complete trios (counted from the metadata table) and families of two, four and six. The pipeline writes per-sample counts (`qc_stats_filtered`) and `bcftools csq` consequences per record (`annotate_variants`, ADR 0022).

**How the brief arrived.** An earlier brief left the question open. I proposed all non-reference sites per sample and built that version: split, counts and one analysis run. The fixed brief then asked for protein-altering variants. Szonja approved keeping the earlier count as a third, labelled outcome, because dropping a result already seen would be a selection. The split predates every count of all three outcomes.

## Decision

**Three outcomes, all defined before any of their counts existed.** Each counts records of the filtered region (SNVs and indels; pipeline `config_version` 3.0.0; 16 structural variants set aside, 10,773 records left) where the sample's genotype carries the record's non-reference allele.

| Outcome | Role | A record counts when |
|---|---|---|
| `protein_altering_sites` | Primary | At least one `BCSQ` entry has a term in: `missense`, `stop_gained`, `stop_lost`, `start_lost`, `frameshift`, `inframe_insertion`, `inframe_deletion`, `inframe_altering` |
| `annotated_sites` | Broader burden, defined in advance | At least one `BCSQ` entry of any term |
| `nonref_sites` | Computed first under the earlier brief; reported, not selected | Always |

- Compound terms are split on `&`, and a leading `*` (a consequence downstream of a stop) is removed. Excluded on purpose: synonymous, `stop_retained`, `start_retained`, splice terms, UTR, intron, `non_coding`, `NMD_transcript`.
- Every record in the region has one ALT allele, so each `BCSQ` entry refers to that allele. A multi-allelic record with `BCSQ` is an error, not a guess.
- A record counts once per sample, whether the sample carries one or two copies, and whether one or many transcripts are affected.
- Reporting rule, fixed in advance: both the primary and the broader outcome are always reported, so no result decides which one is shown.

**Fixed for all three:**

| Choice | Value |
|---|---|
| Unit | One sample |
| Groups | The five superpopulations of the metadata table |
| Split | 20% of families held out within each superpopulation; families sorted, shuffled with `random.Random(2026)`, superpopulations in the order AFR, AMR, EAS, EUR, SAS |
| Model | Training-set mean of the sample's superpopulation |
| Baseline | Training-set overall mean |
| Effect size | Test-set R^2 = 1 - SSE(model) / SSE(baseline): the share of between-sample variation the group mean explains on unseen samples |
| Error comparison | Test-set MAE of each, MAE ratio model / baseline, RMSE |
| Per group | Test mean minus training overall mean |
| Interval | 95% percentile interval, cluster bootstrap of test families within superpopulation, 2000 resamples, seed 2026, training means held fixed; the same resamples for every outcome |
| Descriptive only | Per-population table (26 populations, all samples): mean and SD of each count |

Nothing is tuned, so there is no validation set and no nested procedure.

**Why families.** Relatives share long stretches of their genomes, so a split by sample would put part of a parent's genotypes into the child's test row. Each family lies within one superpopulation (checked when the table is read), so stratifying by superpopulation and splitting by family are compatible.

**Order, as it happened (2026-12-15, UTC).**

1. 11:02: the split written from the metadata table alone (`split.csv`, sha256 `4f8ffa1e5c00968742bf6f36c9cc54abeaabf5121f63cd8c0239d49223f3409b`).
2. 11:09: pipeline run to filtering and QC statistics finished; then `nonref_sites` extracted and analysed once.
3. The fixed brief arrived. The protein-altering and annotated definitions above were written and approved before the reference download and the annotation run.
4. Annotation, extraction of all three counts, and one analysis run. The `nonref_sites` results of this run are identical to those of step 2.

`extract` refuses to run when `split.csv` is missing, and every later step checks that `split.csv` is exactly what `make_split` gives for the sample metadata.

**One correction before any count was seen.** The design first named PSC `nNonRefHom + nHets` as the non-reference count. On the 7-sample fixture those PSC columns turned out to count SNPs only (the PSC header says so); indels are `nIndels`. The definition did not change, only the columns that add up to it: `nNonRefHom + nHets + nIndels`.

**Checks on the counts.**

- `extract` counts genotypes directly from the annotated VCF and fails if `nonref_sites` differs from the PSC sum for any sample. They agreed for all 3202.
- It fails if the annotation report's input hash differs from the filtered VCF's decompressed SHA-256.
- An independent route, `bcftools query` with an `awk` filter on the same term list, gave identical annotated and protein-altering counts for all 3202 samples (run once in WSL2 on 2026-12-15; not part of CI).

**Where the code lives.** `src/lifesciences_platform/analysis/variant_burden/`, with a command line (`split`, `extract`, `analyse`, `check`). It runs on Windows Python, because `extract` parses files the pipeline wrote in WSL. No pipeline rule, config value or committed hash of an earlier task changed.

**What is committed.** `evaluation/variant_burden/v1/`:
- `split.csv`;
- `per_sample_counts.csv`: sample, family, population, superpopulation and the counts; no sex, parents or genotypes;
- `inputs.json`: hashes of the sample table, the decompressed filtered and annotated VCFs, the stats file, the annotation report, the reference files, the split and the counts, plus the config version, Ensembl release and term list;
- `results.json` and `tables.md`.

These are public 1000 Genomes identifiers and population labels, the same kind of data the committed fixture already holds.

## Dependencies

None. Means, MAE, the bootstrap and percentiles take a few lines of the standard library (`random`, `statistics`, `math`). numpy and scikit-learn are on `main` since task 5.5, but nothing here needs them, and the whole analysis runs in about 15 s.

## Trade-offs and known limitations

- **Intervals show test-sampling spread only.** The training means are held fixed in the bootstrap, so their own uncertainty is not in the interval.
- **Cryptic relatedness.** Splitting by family removes declared relatives only.
- **Predicted consequences, one model of them.** The terms come from `bcftools csq` in local mode against Ensembl 116 gene models, for any transcript, including NMD transcripts. Another tool, release or transcript set would give other counts. Task 3.7 compares against VEP.
- **One region.** 500 kb of chr22, 13 coding genes. A sample's count may depend strongly on a few local haplotypes; this was not tested.
- **Reference and call-set effects.** Counts relative to the reference depend on the reference's donors and on how the panel was called and filtered; differences between groups mix population history with these technical choices.
- **Sampling labels.** Superpopulations are the 1000 Genomes sampling labels, not biological categories.
- **Not reproducible in CI from the source.** CI reruns the analysis from the committed counts. Rebuilding the counts needs the WSL pipeline, the region and the reference downloads (`docs/evaluation/analysis.md`).
- **Nothing here is about health.** "Protein-altering" is a prediction about a sequence change, not a statement that anything is harmful. Nothing in this analysis bears on the health, risk or traits of any person or group.

## Not decided here

A genome-wide or multi-region version, a dosage-weighted count (two copies counted twice), haplotype-aware consequences, and any other grouping.
