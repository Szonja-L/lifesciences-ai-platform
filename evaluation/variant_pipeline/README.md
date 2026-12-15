# evaluation/variant_pipeline/

What the reference comparison of task 3.7 reads and writes. The method and the results are in
[`docs/evaluation/variant-pipeline.md`](../../docs/evaluation/variant-pipeline.md) and
[ADR 0026](../../docs/decisions/0026-reference-comparison.md). **Research and educational use only. Nothing here is
clinical decision support.**

## `v1/`

| Path | Contents | Written by |
|---|---|---|
| `vep_snapshot/` | The Ensembl VEP REST answers for 10,773 variants: 54 gzipped request files and `manifest.json` (release before and after, retrieval times, parameters, SHA-256 of every file) | `vep_snapshot.py` |
| `summary.json`, `tables.md`, `pairs.csv.gz`, `disagreements.csv` | Every figure of the comparison with its denominator, the same as tables, one row per feature, and the rows where the tools differ | `compare_consequences.py` |
| `runtime.tsv`, `runtime_environment.json` | Wall time, CPU time and memory of 5 fixture runs and 3 full-region runs, and the machine they ran on | `measure_runtime.py` |

## Sources and terms

- **The variants** are positions, reference and alternate alleles from the 1000 Genomes 30x high-coverage
  call set on GRCh38 (chr22:30,000,000-30,500,000; [ADR 0009](../../docs/decisions/0009-variant-dataset.md)),
  openly published for reuse. **Only CHROM, POS, REF and ALT were sent to Ensembl**: no sample, genotype,
  identifier or frequency.
- **The responses** are from `https://rest.ensembl.org/vep/homo_sapiens/region`, Ensembl release 116,
  retrieved on 2026-12-15. Ensembl states that it "imposes no restrictions on access to, or use of, the
  data" (ADR 0022). Cite Ensembl release 116 and Dyer et al., *Nucleic Acids Research* 53(D1), 2025
  (PMID 39656687).
- The files are compared and hashed byte for byte, so `.gitattributes` keeps them LF and the `.gz` files binary.
