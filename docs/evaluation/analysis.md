# Variant burden by superpopulation (task 5.6)

Date: 2026-12-15. Task 5.6, [ADR 0027](../decisions/0027-variant-burden-analysis.md). Public 1000 Genomes data only.

**This is descriptive population structure in one region of public reference data. It says nothing about the health, disease risk or traits of any person or group, and nothing here is clinical decision support. "Protein-altering" is a software prediction about a sequence change, not a statement that the change is harmful.**

## What this shows, in four sentences

1. In one 500 kb region of chr22 (GRCh38), the 3202 samples of the 1000 Genomes high-coverage panel carry between 1 and 23 sites predicted to alter a protein (mean 10.65), out of 249 such records in the region.
2. On 648 held-out samples in 376 held-out families, the sample's superpopulation explained **3.6% of the between-sample variation** in that count (R^2 0.036, 95% interval 0.010 to 0.059): the group mean lowered the mean absolute error from 3.52 to 3.40 sites.
3. For the broader count defined in advance (any annotated site), superpopulation explained 20.6% (0.146 to 0.259), and for all non-reference sites 25.2% (0.192 to 0.306).
4. The data supports the statement that superpopulation explains a small, non-zero share of the protein-altering count in this region; it cannot say why, and it does not generalise to the genome.

## Question and data

**Question (fixed in Szonja's brief).** In the 1000 Genomes high-coverage chr22 region that Track C uses, how much of the between-sample variation in the number of protein-altering variants per sample is explained by the sample's superpopulation, measured on samples the model has not seen? Compare the held-out error of "predict the group mean" with "predict the overall mean", with an interval.

**Outcomes, all defined before any of their counts existed** (ADR 0027 has the full rules and the order of events). Each counts records of the filtered region (10,773 SNV and indel records after the task 3.3 filters, `config_version` 3.0.0; 16 structural variants set aside) where the sample carries the record's non-reference allele, once per record whatever the number of copies:

| Outcome | Role | A record counts when |
|---|---|---|
| Protein-altering sites | Primary | A `bcftools csq` consequence on any transcript is `missense`, `stop_gained`, `stop_lost`, `start_lost`, `frameshift`, `inframe_insertion`, `inframe_deletion` or `inframe_altering` (249 records) |
| Annotated sites | Broader, defined in advance | `bcftools csq` gives any consequence (9166 records) |
| All non-reference sites | Computed first under an earlier brief; reported, not selected | Always (10,773 records) |

**Is the primary count too sparse?** No sample has 0 and the mean is 10.65, so the count can be measured. The reporting rule was fixed in advance anyway: both the primary and the broader outcome are always reported.

**Data and where it came from.**

- Call set: 1000 Genomes 30x high-coverage phased panel on GRCh38 (NYGC; IGSR collection `1000G_2504_high_coverage`, folder `working/20220422_3202_phased_SNV_INDEL_SV`), chosen in [ADR 0009](../decisions/0009-variant-dataset.md). Cite Byrska-Bishop et al., *Cell*, 2022 (PMID 36055201).
- Region downloaded on 2026-12-15 with `download_region.py`: index MD5 verified against the provider's manifest; parent file MD5 not recomputed (see the pipeline README). 10,789 records, 3202 samples; SHA-256 of the extracted VCF `44b7d9b0…f747`.
- Sample table `20130606_g1k_3202_samples_ped_population.txt`, SHA-256 `4e164b71…c132`, equal to the pin in the pipeline config.
- Consequences: `bcftools csq` 1.25 in local mode against Ensembl release 116 (chromosome 22 FASTA and GFF3, size, BSD sum and SHA-256 verified on download), as in [ADR 0022](../decisions/0022-variant-annotation-tool.md). Cite Ensembl 2025 (PMID 39656687) and Danecek and McCarthy, 2017 (PMID 28205675).
- Every hash is in [`inputs.json`](../../evaluation/variant_burden/v1/inputs.json).

**Groups.** The superpopulations of the sample table, as 1000 Genomes labels its samples: AFR 893, AMR 490, EAS 585, EUR 633, SAS 601. These are sampling labels, not biological categories.

## Method

| | |
|---|---|
| Split | 20% of families held out within each superpopulation, seed 2026, made from the metadata alone before any count existed ([`split.csv`](../../evaluation/variant_burden/v1/split.csv)) |
| Train / test | 2554 samples in 1503 families / 648 samples in 376 families |
| Model | Training-set mean of the sample's superpopulation |
| Baseline | Training-set overall mean |
| Effect size | Test-set R^2 = 1 - SSE(model) / SSE(baseline), the share of the baseline's squared error that the group mean removes |
| Error comparison | Test-set MAE, MAE ratio model / baseline, RMSE |
| Intervals | 95% percentile, cluster bootstrap of test families within superpopulation, 2000 resamples, seed 2026; training means held fixed; the same resamples for all three outcomes |
| Tuned? | No. Every choice above was fixed before any count was computed |

**Why families, and how leakage is checked.** The panel holds 602 complete trios and other related samples, and relatives share variants, so whole families go to one side. `test_committed_split_has_no_overlap_and_is_reproducible` fails if any sample or family is on both sides, or if `split.csv` differs from what the seeded split gives for the metadata. `extract` refuses to run before a split exists. The split was written at 11:02 UTC, before the pipeline run that produced the first counts finished at 11:09 UTC.

**How the counts are checked.** The non-reference count is computed from the genotypes and must equal the PSC lines of `bcftools stats` for every sample. The annotated VCF must have been made from this filtered VCF (hash check). An independent count with `bcftools query` and `awk` gave identical annotated and protein-altering counts for all 3202 samples; this check was run once and is not part of CI.

## Results

Source: [`tables.md`](../../evaluation/variant_burden/v1/tables.md) and [`results.json`](../../evaluation/variant_burden/v1/results.json), rebuilt by `analyse`.

### Variation explained, all three outcomes

| Outcome | Mean per sample (SD), all samples | R^2 (95% interval) | MAE baseline | MAE model | MAE ratio (95% interval) |
|---|---|---|---|---|---|
| Protein-altering sites (primary) | 10.65 (4.16) | 0.036 (0.010 to 0.059) | 3.52 | 3.40 | 0.967 (0.953 to 0.981) |
| Annotated sites (broader) | 515.24 (98.05) | 0.206 (0.146 to 0.259) | 77.29 | 70.23 | 0.909 (0.871 to 0.948) |
| All non-reference sites | 595.7 (110.5) | 0.252 (0.192 to 0.306) | 88.1 | 76.3 | 0.867 (0.828 to 0.908) |

- **Primary.** The interval of R^2 excludes 0 and its upper end is about 6%. Superpopulation lowered the absolute error by 3.3% (1.9% to 4.7%). At least 94% of the variation is left unexplained by the group mean.
- **Broader and all sites.** Superpopulation explains about a fifth to a quarter of the variation, with intervals that do not overlap the primary one.

### Protein-altering sites by superpopulation

| Superpopulation | Train n | Train mean (SD) | Test n (families) | Test mean (SD) | Test mean minus train overall mean | 95% interval |
|---|---|---|---|---|---|---|
| AFR | 719 | 11.01 (4.02) | 174 (94) | 11.00 (4.07) | 0.35 | -0.39 to 1.13 |
| AMR | 390 | 10.33 (4.11) | 100 (40) | 10.90 (4.38) | 0.25 | -0.72 to 1.38 |
| EAS | 469 | 10.16 (4.20) | 116 (87) | 9.44 (3.77) | -1.21 | -1.94 to -0.46 |
| EUR | 503 | 11.57 (4.45) | 130 (78) | 12.01 (4.80) | 1.36 | 0.57 to 2.13 |
| SAS | 473 | 9.85 (3.72) | 128 (77) | 9.81 (3.52) | -0.83 | -1.56 to -0.07 |

- The training means of the five groups span 9.85 to 11.57 sites. The standard deviation within each group is 3.5 to 4.8 sites, more than twice that span.
- On the test set, EUR lies above the training overall mean and EAS and SAS below it, with intervals that exclude 0; for AFR and AMR the intervals include 0.
- The groups are not in the same order as for the broader counts: for annotated and all non-reference sites, AFR is highest and EAS lowest. This analysis does not test why.

The tables for the broader and all-sites outcomes, and the per-population table (26 populations, mean and SD of each count, descriptive only), are in [`tables.md`](../../evaluation/variant_burden/v1/tables.md). Population means of the protein-altering count range from 8.91 (JPT) to 12.62 (TSI).

## Limitations

- **Intervals cover test sampling only.** The training means are fixed in the bootstrap; their own uncertainty is not included.
- **Relatives across families.** Only declared families are kept together. Undeclared relatives may sit on both sides.
- **One small region.** 500 kb of chr22 with 13 coding genes and 249 protein-altering records. A sample's count may depend strongly on the few haplotypes it carries there; this was not tested.
- **Predicted consequences.** One tool (`bcftools csq`, local mode), one gene-model release (Ensembl 116), any transcript including NMD transcripts. Another tool or release would count differently; task 3.7 compares with VEP.
- **Presence, not dosage.** A homozygous and a heterozygous carrier count the same.
- **The model is as simple as possible.** A group mean is the trivial step up from the overall mean. It measures the size of a group difference; it is not a predictive tool for anything.

## What the data cannot show

- **Anything about health, risk or traits.** A predicted protein-altering change is not a harmful change, and a count of them is not a measure of disease risk. No statement about the health of any person or group follows from these numbers.
- **Why the groups differ.** Counts relative to the reference depend on population history, on the reference genome (assembled mostly from a few donors), on how the panel was called and filtered, and on the gene models. This data cannot separate these causes, and it cannot explain why the group order differs between the protein-altering and the broader counts.
- **Anything about the genome as a whole.** Another region could give another order or another share explained.
- **The world's populations.** The 26 populations are the 1000 Genomes sampling design, not a representative sample of human diversity.
- **Individuals.** With at least 94% of the variation unexplained, the group mean says next to nothing about any one sample.

## How to reproduce

From the repository root, with `make install` done.

**From the committed files (about 30 s, any system):**

```
python -m lifesciences_platform.analysis.variant_burden check      # "up to date"
python -m lifesciences_platform.analysis.variant_burden analyse    # rewrites results.json and tables.md
python -m pytest tests/unit/test_variant_burden.py
```

**From the pinned public sources (WSL2 or Linux, about 15 minutes, network):**

```bash
# 1. Region, sample table and reference (pipelines/variant_annotation/README.md)
conda run --no-capture-output -n lsp-variant-download \
  python pipelines/variant_annotation/workflow/scripts/download_region.py
conda run --no-capture-output -n lsp-variant-download \
  python pipelines/variant_annotation/workflow/scripts/download_reference.py
# 2. Pipeline up to annotation (paths are relative to --directory)
R=results/chr22_30000000_30500000
snakemake --snakefile pipelines/variant_annotation/workflow/Snakefile \
  --directory pipelines/variant_annotation --sdm conda --cores 2 \
  $R/validation/vcf.json $R/validation/samples.json $R/qc/input.stats.txt \
  $R/qc/filtered.stats.txt $R/filtered/filter_report.json \
  $R/annotated/annotated.vcf.gz $R/annotated/annotation_report.json
```

```
# 3. Back in the Windows (or Linux) virtual environment
python -m lifesciences_platform.analysis.variant_burden split      # "exists and matches"
python -m lifesciences_platform.analysis.variant_burden extract    # counts and inputs.json
python -m lifesciences_platform.analysis.variant_burden analyse
git diff --stat evaluation/variant_burden/                         # expect no change
```

- **Reproduces exactly:** the split, the counts (given the same downloads) and every number above.
- **Timings on 2026-12-15:** region download 3 min 54 s, reference download 1 min 57 s, pipeline to QC 5 min 53 s and annotation 4 min 20 s in WSL2; `extract` 36 s and `analyse` 15 s on Windows.
- **Could differ:** the counts, if the provider changes files in its `working/` folder or Ensembl moves a file. The pinned hashes in `inputs.json` and the pipeline config would show that.
- **Environment:** Windows 11, Python 3.12.10, standard library only; WSL2 Ubuntu 24.04, Snakemake 9.27.2, bcftools 1.25.
- No genotype, sex or parent ID is in a committed file or a log.
