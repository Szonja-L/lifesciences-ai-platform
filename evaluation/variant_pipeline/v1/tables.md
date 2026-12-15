# Reference comparison: bcftools csq against VEP (generated; do not edit)

Research and educational use only. Agreement between two tools on one Ensembl release is not evidence that either is right. Consequences are predictions from gene models, not clinical interpretations.

Inputs: {"annotated_vcf_content_sha256": "20e6b9de1e7ceed9da23d53f5aee355b1cc3604c6db373ae51e7107be04691ef", "ensembl_release_after": 116, "ensembl_release_before": 116, "snapshot_manifest_sha256": "0ec0dd3f4ff579c491c639d40c9637cc630077cee4d1ff69b75da977e6ce9a18", "snapshot_variants_sha256": "f78dd5125517a751af505ba120879583bfeac2c71c761adf99572bd53bcac292", "term_mapping_sha256": "0c8310e20b53ddb216cbb6055e2eb0ea2c2657de19c1ef5a3fc4d9efff772137"}

## Full set

10,773 variants; VEP answered 10,773 and gave no answer for 0.

### Coverage (first four rows: all variants; the rest: variants VEP answered)

| | Variants | Of | Share |
|---|---|---|---|
| csq: any consequence | 9,166 | 10,773 | 85.1% |
| csq: a consequence VEP's vocabulary maps onto | 9,166 | 10,773 | 85.1% |
| VEP: any consequence | 10,773 | 10,773 | 100.0% |
| VEP: a consequence csq can name | 9,118 | 10,773 | 84.6% |
| Both give a mapped consequence | 9,118 | 10,773 | 84.6% |
| Only csq | 48 | 10,773 | 0.4% |
| Only VEP | 0 | 10,773 | 0.0% |
| Neither (concordant absence) | 1,607 | 10,773 | 14.9% |
| of those, VEP still names an upstream, downstream, intergenic or regulatory term | 1,607 | 1,607 | 100.0% |

### Agreement per feature

| Feature and rule | Count | Of | Share |
|---|---|---|---|
| transcript (every term but intron and non_coding): identical term sets | 9,364 | 9,365 | 100.0% |
|   VEP has extra terms (csq's set is inside VEP's) | 0 | 9,365 | 0.0% |
|   csq has extra terms (VEP's set is inside csq's) | 1 | 9,365 | 0.0% |
|   different terms on both sides | 0 | 9,365 | 0.0% |
|   feature reported by both tools | 9,365 | 10,011 | 93.5% |
|     only by VEP | 410 | 10,011 | 4.1% |
|     only by csq | 236 | 10,011 | 2.4% |
| gene and biotype (intron, non_coding): identical term sets | 10,464 | 14,746 | 71.0% |
|   VEP has extra terms (csq's set is inside VEP's) | 119 | 14,746 | 0.8% |
|   csq has extra terms (VEP's set is inside csq's) | 0 | 14,746 | 0.0% |
|   different terms on both sides | 4,163 | 14,746 | 28.2% |
|   feature reported by both tools | 14,746 | 18,746 | 78.7% |
|     only by VEP | 3,435 | 18,746 | 18.3% |
|     only by csq | 565 | 18,746 | 3.0% |
| both kinds together: identical term sets | 19,828 | 24,111 | 82.2% |
|   VEP has extra terms (csq's set is inside VEP's) | 119 | 24,111 | 0.5% |
|   csq has extra terms (VEP's set is inside csq's) | 1 | 24,111 | 0.0% |
|   different terms on both sides | 4,163 | 24,111 | 17.3% |
|   feature reported by both tools | 24,111 | 28,757 | 83.8% |
|     only by VEP | 3,845 | 28,757 | 13.4% |
|     only by csq | 801 | 28,757 | 2.8% |
| Variant: union of terms over all features identical | 4,110 | 9,166 | 44.8% |

### Coverage gap: VEP terms csq cannot produce (not disagreements)

| VEP term | Variants | Entries |
|---|---|---|
| `TFBS_ablation` | 1 | 2 |
| `TF_binding_site_variant` | 65 | 80 |
| `downstream_gene_variant` | 5,863 | 29,972 |
| `intergenic_variant` | 441 | 441 |
| `regulatory_region_variant` | 1,359 | 1,365 |
| `upstream_gene_variant` | 5,017 | 22,320 |

Set aside as transcript properties: `csq:NMD_transcript` 2,491, `vep:NMD_transcript_variant` 18,902, `vep:non_coding_transcript_variant` 16,265

Terms in neither tool's vocabulary: none

### Disagreements: gene_biotype/different (4,163 features; 1 most common)

| csq says | VEP says (mapped) | Features |
|---|---|---|
| `non_coding` | `intron` | 4,163 |

### Disagreements: gene_biotype/only_csq (565 features; 1 most common)

| csq says | VEP says (mapped) | Features |
|---|---|---|
| `intron` | `(none)` | 565 |

### Disagreements: gene_biotype/only_vep (3,435 features; 3 most common)

| csq says | VEP says (mapped) | Features |
|---|---|---|
| `(none)` | `intron` | 2,994 |
| `(none)` | `non_coding` | 407 |
| `(none)` | `intron+non_coding` | 34 |

### Disagreements: gene_biotype/vep_superset (119 features; 1 most common)

| csq says | VEP says (mapped) | Features |
|---|---|---|
| `non_coding` | `intron+non_coding` | 119 |

### Disagreements: transcript/csq_superset (1 features; 1 most common)

| csq says | VEP says (mapped) | Features |
|---|---|---|
| `frameshift+stop_retained` | `stop_retained` | 1 |

### Disagreements: transcript/only_csq (236 features; 8 most common)

| csq says | VEP says (mapped) | Features |
|---|---|---|
| `3_prime_utr` | `(none)` | 131 |
| `missense` | `(none)` | 53 |
| `synonymous` | `(none)` | 37 |
| `splice_region` | `(none)` | 8 |
| `3_prime_utr+splice_region` | `(none)` | 4 |
| `frameshift` | `(none)` | 1 |
| `splice_region+synonymous` | `(none)` | 1 |
| `stop_lost` | `(none)` | 1 |

### Disagreements: transcript/only_vep (410 features; 2 most common)

| csq says | VEP says (mapped) | Features |
|---|---|---|
| `(none)` | `splice_region` | 408 |
| `(none)` | `splice_acceptor` | 2 |

### Where the disagreements are (top entries; biotype as csq prints it)

- `gene_biotype/different`
  - biotype: lncRNA 2,588, retained_intron 1,569, processed_pseudogene 6
  - gene: HORMAD2-AS1 1,280, SEC14L2 509, ENSG00000225676 466, ENSG00000307561 334, SF3A1 314, ENSG00000181123 305
  - vep_terms_raw: intron_variant 4,163
- `gene_biotype/only_csq`
  - biotype: NMD 404, protein_coding 161
  - gene: ENSG00000249590 323, ENSG00000248751 242
  - vep_terms_raw: (none) 565
- `gene_biotype/only_vep`
  - biotype: protein_coding 1,138, protein_coding_CDS_not_defined 994, NMD 506, retained_intron 466, lncRNA 297, TEC 34
  - gene: SEC14L2 920, TBC1D10A 795, CCDC157 614, RNF215 192, HORMAD2-AS1 185, CASTOR1 164
  - vep_terms_raw: intron_variant 2,994, non_coding_transcript_exon_variant 407, intron_variant+non_coding_transcript_exon_variant 34
- `gene_biotype/vep_superset`
  - biotype: lncRNA 91, retained_intron 28
  - gene: ENSG00000181123 42, ENSG00000307561 24, SF3A1 10, RNF215 9, LIF-AS1 8, ENSG00000225676 7
  - vep_terms_raw: intron_variant+non_coding_transcript_exon_variant 119
- `transcript/csq_superset`
  - biotype: protein_coding 1
  - gene: MTFP1 1
  - vep_terms_raw: stop_retained_variant 1
- `transcript/only_csq`
  - biotype: NMD 155, protein_coding 81
  - gene: ENSG00000248751 170, ENSG00000249590 66
  - vep_terms_raw: (none) 236
- `transcript/only_vep`
  - biotype: protein_coding 202, nonsense_mediated_decay 119, retained_intron 43, lncRNA 32, protein_coding_CDS_not_defined 12, processed_pseudogene 2
  - gene: CASTOR1 104, CCDC157 62, MTMR3 56, SEC14L4 39, TBC1D10A 28, SEC14L2 20
  - vep_terms_raw: splice_polypyrimidine_tract_variant 369, splice_region_variant 20, splice_polypyrimidine_tract_variant+splice_region_variant 12, splice_donor_region_variant 5, splice_acceptor_variant 2, splice_donor_5th_base_variant 2

## Fixture window (a subset of the same comparison)

277 variants; VEP answered 277 and gave no answer for 0.

### Coverage (first four rows: all variants; the rest: variants VEP answered)

| | Variants | Of | Share |
|---|---|---|---|
| csq: any consequence | 263 | 277 | 95.0% |
| csq: a consequence VEP's vocabulary maps onto | 263 | 277 | 95.0% |
| VEP: any consequence | 277 | 277 | 100.0% |
| VEP: a consequence csq can name | 263 | 277 | 95.0% |
| Both give a mapped consequence | 263 | 277 | 95.0% |
| Only csq | 0 | 277 | 0.0% |
| Only VEP | 0 | 277 | 0.0% |
| Neither (concordant absence) | 14 | 277 | 5.1% |
| of those, VEP still names an upstream, downstream, intergenic or regulatory term | 14 | 14 | 100.0% |

### Agreement per feature

| Feature and rule | Count | Of | Share |
|---|---|---|---|
| transcript (every term but intron and non_coding): identical term sets | 223 | 223 | 100.0% |
|   VEP has extra terms (csq's set is inside VEP's) | 0 | 223 | 0.0% |
|   csq has extra terms (VEP's set is inside csq's) | 0 | 223 | 0.0% |
|   different terms on both sides | 0 | 223 | 0.0% |
|   feature reported by both tools | 223 | 242 | 92.2% |
|     only by VEP | 19 | 242 | 7.8% |
|     only by csq | 0 | 242 | 0.0% |
| gene and biotype (intron, non_coding): identical term sets | 370 | 482 | 76.8% |
|   VEP has extra terms (csq's set is inside VEP's) | 4 | 482 | 0.8% |
|   csq has extra terms (VEP's set is inside csq's) | 0 | 482 | 0.0% |
|   different terms on both sides | 108 | 482 | 22.4% |
|   feature reported by both tools | 482 | 679 | 71.0% |
|     only by VEP | 197 | 679 | 29.0% |
|     only by csq | 0 | 679 | 0.0% |
| both kinds together: identical term sets | 593 | 705 | 84.1% |
|   VEP has extra terms (csq's set is inside VEP's) | 4 | 705 | 0.6% |
|   csq has extra terms (VEP's set is inside csq's) | 0 | 705 | 0.0% |
|   different terms on both sides | 108 | 705 | 15.3% |
|   feature reported by both tools | 705 | 921 | 76.5% |
|     only by VEP | 216 | 921 | 23.4% |
|     only by csq | 0 | 921 | 0.0% |
| Variant: union of terms over all features identical | 105 | 263 | 39.9% |

### Coverage gap: VEP terms csq cannot produce (not disagreements)

| VEP term | Variants | Entries |
|---|---|---|
| `TF_binding_site_variant` | 2 | 2 |
| `downstream_gene_variant` | 149 | 718 |
| `regulatory_region_variant` | 32 | 32 |
| `upstream_gene_variant` | 205 | 1,268 |

Set aside as transcript properties: `csq:NMD_transcript` 78, `vep:NMD_transcript_variant` 1,045, `vep:non_coding_transcript_variant` 231

Terms in neither tool's vocabulary: none

### Disagreements: gene_biotype/different (108 features; 1 most common)

| csq says | VEP says (mapped) | Features |
|---|---|---|
| `non_coding` | `intron` | 108 |

### Disagreements: gene_biotype/only_vep (197 features; 3 most common)

| csq says | VEP says (mapped) | Features |
|---|---|---|
| `(none)` | `intron` | 179 |
| `(none)` | `non_coding` | 15 |
| `(none)` | `intron+non_coding` | 3 |

### Disagreements: gene_biotype/vep_superset (4 features; 1 most common)

| csq says | VEP says (mapped) | Features |
|---|---|---|
| `non_coding` | `intron+non_coding` | 4 |

### Disagreements: transcript/only_vep (19 features; 1 most common)

| csq says | VEP says (mapped) | Features |
|---|---|---|
| `(none)` | `splice_region` | 19 |

### Where the disagreements are (top entries; biotype as csq prints it)

- `gene_biotype/different`
  - biotype: retained_intron 108
  - gene: CCDC157 41, SF3A1 38, RNF215 20, SEC14L2 9
  - vep_terms_raw: intron_variant 108
- `gene_biotype/only_vep`
  - biotype: protein_coding_CDS_not_defined 56, protein_coding 53, NMD 44, retained_intron 44
  - gene: CCDC157 96, TBC1D10A 49, RNF215 25, SEC14L2 24, SF3A1 3
  - vep_terms_raw: intron_variant 179, non_coding_transcript_exon_variant 15, intron_variant+non_coding_transcript_exon_variant 3
- `gene_biotype/vep_superset`
  - biotype: retained_intron 4
  - gene: RNF215 2, SF3A1 2
  - vep_terms_raw: intron_variant+non_coding_transcript_exon_variant 4
- `transcript/only_vep`
  - biotype: protein_coding 9, nonsense_mediated_decay 7, retained_intron 3
  - gene: CCDC157 17, TBC1D10A 2
  - vep_terms_raw: splice_polypyrimidine_tract_variant 18, splice_polypyrimidine_tract_variant+splice_region_variant 1

## Examples of disagreements

- `transcript/only_vep`: 22:30002869:C:G in ENST00000323630 (MTMR3): csq `-`, VEP `splice_region`
- `transcript/only_vep`: 22:30002869:C:G in ENST00000333027 (MTMR3): csq `-`, VEP `splice_region`
- `transcript/only_vep`: 22:30002869:C:G in ENST00000351488 (MTMR3): csq `-`, VEP `splice_region`
- `gene_biotype/only_vep`: 22:30002946:T:C in MTMR3|protein_coding (MTMR3): csq `-`, VEP `intron`
- `gene_biotype/only_vep`: 22:30004017:C:T in MTMR3|protein_coding_CDS_not_defined (MTMR3): csq `-`, VEP `non_coding`
- `gene_biotype/only_vep`: 22:30004074:G:T in MTMR3|protein_coding_CDS_not_defined (MTMR3): csq `-`, VEP `intron`
- `gene_biotype/different`: 22:30009238:C:A in HORMAD2-AS1|lncRNA (HORMAD2-AS1): csq `non_coding`, VEP `intron`
- `gene_biotype/different`: 22:30009460:A:G in HORMAD2-AS1|lncRNA (HORMAD2-AS1): csq `non_coding`, VEP `intron`
- `gene_biotype/different`: 22:30009489:C:T in HORMAD2-AS1|lncRNA (HORMAD2-AS1): csq `non_coding`, VEP `intron`
- `gene_biotype/vep_superset`: 22:30018648:A:C in HORMAD2-AS1|lncRNA (HORMAD2-AS1): csq `non_coding`, VEP `intron+non_coding`
- `gene_biotype/vep_superset`: 22:30018689:C:A in HORMAD2-AS1|lncRNA (HORMAD2-AS1): csq `non_coding`, VEP `intron+non_coding`
- `gene_biotype/vep_superset`: 22:30018696:C:T in HORMAD2-AS1|lncRNA (HORMAD2-AS1): csq `non_coding`, VEP `intron+non_coding`
- `transcript/only_csq`: 22:30285246:C:A in ENST00000330168 (ENSG00000248751): csq `3_prime_utr`, VEP `-`
- `transcript/only_csq`: 22:30285246:C:A in ENST00000434291 (ENSG00000248751): csq `3_prime_utr`, VEP `-`
- `transcript/only_csq`: 22:30285246:C:A in ENST00000434987 (ENSG00000248751): csq `3_prime_utr`, VEP `-`
- `gene_biotype/only_csq`: 22:30289802:A:AC in ENSG00000248751|NMD (ENSG00000248751): csq `intron`, VEP `-`
- `gene_biotype/only_csq`: 22:30289802:A:AC in ENSG00000248751|protein_coding (ENSG00000248751): csq `intron`, VEP `-`
- `gene_biotype/only_csq`: 22:30289828:C:T in ENSG00000248751|NMD (ENSG00000248751): csq `intron`, VEP `-`
- `transcript/csq_superset`: 22:30428672:T:TA in ENST00000355143 (MTFP1): csq `frameshift+stop_retained`, VEP `stop_retained`
