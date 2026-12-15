# Variant burden by superpopulation: tables (task 5.6)

Rebuilt by `python -m lifesciences_platform.analysis.variant_burden analyse` from `per_sample_counts.csv` and `split.csv`. Do not edit by hand.

Descriptive population structure in one region of public reference data. Nothing here is about the health, risk or traits of any person or group.

Samples: 3202 (2554 train in 1503 families, 648 test in 376 families).

Model: training-set superpopulation mean. Baseline: training-set overall mean. Intervals: 95% percentile, cluster bootstrap of test families within superpopulation, training means fixed, 2000 resamples, seed 2026.

Protein-altering terms: `frameshift`, `inframe_altering`, `inframe_deletion`, `inframe_insertion`, `missense`, `start_lost`, `stop_gained`, `stop_lost`.

## Protein-altering sites per sample (`protein_altering_sites`, primary)

Definition: records where the sample carries the ALT allele and a bcftools csq consequence is protein-altering (terms in settings).

All 3202 samples: mean 10.65, SD 4.16, range 1 to 23, 0 samples with 0. Training-set overall mean: 10.65.

| Metric | Value | Interval |
|---|---|---|
| R^2 against the baseline (variation explained) | 0.036 | 0.010 to 0.059 |
| MAE, baseline (overall mean) | 3.52 | 3.32 to 3.72 |
| MAE, model (superpopulation mean) | 3.40 | 3.21 to 3.60 |
| MAE ratio, model / baseline | 0.967 | 0.953 to 0.981 |
| RMSE, baseline | 4.21 | 4.00 to 4.42 |
| RMSE, model | 4.13 | 3.93 to 4.35 |

| Superpopulation | Train n | Train mean (SD) | Test n (families) | Test mean (SD) | Test mean minus train overall mean | Interval |
|---|---|---|---|---|---|---|
| AFR | 719 | 11.01 (4.02) | 174 (94) | 11.00 (4.07) | 0.35 | -0.39 to 1.13 |
| AMR | 390 | 10.33 (4.11) | 100 (40) | 10.90 (4.38) | 0.25 | -0.72 to 1.38 |
| EAS | 469 | 10.16 (4.20) | 116 (87) | 9.44 (3.77) | -1.21 | -1.94 to -0.46 |
| EUR | 503 | 11.57 (4.45) | 130 (78) | 12.01 (4.80) | 1.36 | 0.57 to 2.13 |
| SAS | 473 | 9.85 (3.72) | 128 (77) | 9.81 (3.52) | -0.83 | -1.56 to -0.07 |

## Annotated sites per sample (`annotated_sites`, broader burden, defined in advance)

Definition: records where the sample carries the ALT allele and bcftools csq gives any consequence.

All 3202 samples: mean 515.24, SD 98.05, range 133 to 781, 0 samples with 0. Training-set overall mean: 515.19.

| Metric | Value | Interval |
|---|---|---|
| R^2 against the baseline (variation explained) | 0.206 | 0.146 to 0.259 |
| MAE, baseline (overall mean) | 77.29 | 72.96 to 81.75 |
| MAE, model (superpopulation mean) | 70.23 | 66.18 to 74.17 |
| MAE ratio, model / baseline | 0.909 | 0.871 to 0.948 |
| RMSE, baseline | 98.37 | 93.15 to 103.63 |
| RMSE, model | 87.64 | 82.74 to 92.41 |

| Superpopulation | Train n | Train mean (SD) | Test n (families) | Test mean (SD) | Test mean minus train overall mean | Interval |
|---|---|---|---|---|---|---|
| AFR | 719 | 578.03 (75.55) | 174 (94) | 575.61 (77.61) | 60.43 | 47.03 to 73.35 |
| AMR | 390 | 503.44 (91.18) | 100 (40) | 510.53 (87.74) | -4.66 | -22.51 to 12.92 |
| EAS | 469 | 457.13 (95.96) | 116 (87) | 443.97 (98.83) | -71.22 | -89.16 to -53.49 |
| EUR | 503 | 476.97 (94.70) | 130 (78) | 489.07 (103.19) | -26.12 | -42.91 to -8.18 |
| SAS | 473 | 527.57 (80.74) | 128 (77) | 529.02 (70.46) | 13.83 | 0.21 to 26.96 |

## All non-reference sites per sample (`nonref_sites`, computed first under the earlier brief; reported, not selected)

Definition: records where the sample carries the ALT allele (SNVs and indels after the task 3.3 filters).

All 3202 samples: mean 595.7, SD 110.5, range 160 to 901, 0 samples with 0. Training-set overall mean: 596.0.

| Metric | Value | Interval |
|---|---|---|
| R^2 against the baseline (variation explained) | 0.252 | 0.192 to 0.306 |
| MAE, baseline (overall mean) | 88.1 | 83.3 to 93.0 |
| MAE, model (superpopulation mean) | 76.3 | 71.8 to 80.8 |
| MAE ratio, model / baseline | 0.867 | 0.828 to 0.908 |
| RMSE, baseline | 111.3 | 105.5 to 117.2 |
| RMSE, model | 96.3 | 90.7 to 101.7 |

| Superpopulation | Train n | Train mean (SD) | Test n (families) | Test mean (SD) | Test mean minus train overall mean | Interval |
|---|---|---|---|---|---|---|
| AFR | 719 | 676.4 (82.5) | 174 (94) | 672.8 (84.8) | 76.8 | 61.9 to 90.4 |
| AMR | 390 | 578.7 (101.9) | 100 (40) | 584.2 (98.5) | -11.9 | -32.1 to 8.5 |
| EAS | 469 | 524.0 (102.5) | 116 (87) | 509.5 (105.5) | -86.5 | -105.9 to -67.7 |
| EUR | 503 | 553.0 (104.0) | 130 (78) | 562.4 (115.5) | -33.6 | -52.2 to -13.2 |
| SAS | 473 | 605.4 (87.5) | 128 (77) | 605.4 (77.3) | 9.4 | -5.6 to 24.0 |

## By population, all samples (descriptive only)

Mean (SD) of each count. No model was fitted to this table and no choice was made from it.

| Superpopulation | Population | n | Protein-altering | Annotated | Non-reference |
|---|---|---|---|---|---|
| AFR | ACB | 116 | 11.41 (4.53) | 568.3 (88.0) | 664.5 (94.9) |
| AFR | ASW | 74 | 10.93 (3.98) | 556.2 (74.5) | 654.7 (82.2) |
| AFR | ESN | 149 | 10.87 (3.67) | 566.7 (72.5) | 665.4 (77.4) |
| AFR | GWD | 178 | 10.79 (3.84) | 589.7 (63.3) | 689.6 (70.6) |
| AFR | LWK | 99 | 11.99 (4.49) | 588.2 (79.2) | 683.6 (85.8) |
| AFR | MSL | 99 | 10.90 (3.87) | 588.2 (73.5) | 686.6 (80.7) |
| AFR | YRI | 178 | 10.63 (3.93) | 577.5 (79.0) | 675.9 (87.7) |
| AMR | CLM | 132 | 11.08 (4.04) | 513.7 (87.7) | 589.0 (96.7) |
| AMR | MXL | 97 | 9.80 (3.75) | 496.0 (88.9) | 572.8 (97.0) |
| AMR | PEL | 122 | 8.98 (3.85) | 495.8 (92.0) | 560.2 (104.8) |
| AMR | PUR | 139 | 11.58 (4.41) | 510.7 (92.3) | 593.1 (102.8) |
| EAS | CDX | 93 | 10.17 (4.19) | 462.0 (103.9) | 528.5 (112.5) |
| EAS | CHB | 103 | 9.95 (4.17) | 465.1 (88.4) | 532.8 (93.5) |
| EAS | CHS | 163 | 10.44 (4.12) | 457.7 (94.4) | 523.7 (99.3) |
| EAS | JPT | 104 | 8.91 (3.57) | 424.9 (99.1) | 490.8 (106.6) |
| EAS | KHV | 122 | 10.34 (4.38) | 460.8 (94.8) | 528.2 (102.5) |
| EUR | CEU | 179 | 11.04 (4.59) | 462.6 (95.1) | 536.3 (105.7) |
| EUR | FIN | 99 | 10.83 (4.38) | 498.8 (81.5) | 575.9 (91.5) |
| EUR | GBR | 91 | 11.33 (4.55) | 462.8 (112.2) | 533.5 (125.1) |
| EUR | IBS | 157 | 12.43 (4.49) | 482.5 (96.7) | 560.0 (104.5) |
| EUR | TSI | 107 | 12.62 (4.30) | 499.5 (91.1) | 577.8 (98.9) |
| SAS | BEB | 131 | 9.45 (3.84) | 524.5 (84.7) | 602.2 (91.8) |
| SAS | GIH | 103 | 9.83 (3.16) | 527.9 (76.3) | 608.8 (84.5) |
| SAS | ITU | 107 | 10.04 (3.93) | 536.1 (74.5) | 612.1 (82.2) |
| SAS | PJL | 146 | 10.20 (3.86) | 532.8 (82.1) | 609.8 (86.6) |
| SAS | STU | 114 | 9.66 (3.43) | 517.8 (72.4) | 594.1 (79.6) |
