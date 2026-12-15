# ADR 0019: Variant QC rules, filters and running the pipeline in CI

- Status: accepted
- Date: 2026-12-05
- Task: 3.3

## Context

ADR 0010 chose Snakemake with one conda environment per rule. ADR 0011 left the filter settings to this task. The plan (7.2) asks for format and sample metadata validation, QC statistics and config-driven filtering, and (7.4) for a reproducibility check by comparing hashes in CI.

What the data allows, from ADR 0011 and the task 3.2 notes: FILTER is `.` on every record, QUAL is `.`, the only genotype field is `GT`, structural variants carry `INFO/SVTYPE`, multiallelic sites are split into rows, and `INFO/AF` describes the 3202-sample panel. The provider had already filtered on genotype missingness, Hardy-Weinberg, Mendelian errors and minor allele count of at least 2.

## Decisions

### Rules

`validate_vcf`, `validate_samples`, `qc_stats` (run before and after filtering) and `filter_variants`, each with its own file in `workflow/envs/`. Rules call plain Python scripts or `bcftools` through `shell:`, so the scripts can be tested without Snakemake. The Snakefile loads and validates `config/config.yaml` before it builds any job, so bad settings also fail a dry run, and it rejects unknown `--config` keys.

### Validation: own checks first, then bcftools

The Python checks give line numbers and enforce what the pipeline relies on. A full `bcftools view` parse follows as an independent reader. Three requirements are stricter than the VCF specification:

- one ALT allele per row, because a variant is CHROM, POS, REF and ALT and a frequency bound applies per row;
- `INFO/SVTYPE` on every symbolic ALT, because that is how structural variants are found;
- every record on the configured contig and inside the configured region, with the contig length in the header equal to `region.contig_length` (a guard against another genome build).

Breakend ALT notation and ALT `.` are rejected too. A `.vcf.gz` must be bgzip-compressed and end with the BGZF end marker, because a file cut between two blocks otherwise reads as a shorter, valid file.

The sample table must list exactly the samples of the VCF. Parents named in the table but not listed are counted, not rejected: the published 3202-sample table names 5 fathers and 4 mothers it does not list.

An existing validator (`vcf-validator`) was not tried. The checks needed here are few, and two of them are specific to this pipeline.

### Filters

Measured with bcftools 1.25 on 2026-12-05 on the committed fixture and on the full configured region. Frequency rows count records without `SVTYPE`, using the panel's `INFO/AF` per row.

| Filter | Setting | Fixture removes (of 282) | Region removes (of 10,789) |
|---|---|---|---|
| FILTER value not in `allowed_filter_values` | `[".", "PASS"]` | 0 | 0 |
| Structural variants (`INFO/SVTYPE`) | `set_aside` | 5 | 16 |
| Minor allele frequency below 0.001 | off | 3 | 5,734 |
| below 0.005 | off | 13 | 8,042 |
| below 0.01 | off | 13 | 8,544 |
| below 0.05 | off | 58 | 9,585 |
| No sample in the file carries the ALT | not offered | 4, all structural | 0 |

- **Structural variants are set aside**, into `structural.vcf.gz`, as ADR 0009 requires some handling before annotation. Selection is by `SVTYPE`, not length: 1 fixture record and 14 region records without `SVTYPE` differ in length by more than 50 bp.
- **The FILTER list** removes nothing here. It protects against an input whose caller flagged records. `["PASS"]` alone would remove everything.
- **Frequency bounds exist but are off.** The panel is already quality filtered, so a cut would be a research question and not QC. At 0.01 it would remove 79% of the region's sequence variants and shrink the set that task 3.7 compares. Both keys must be written out, as `null` or a number. Records equal to a bound stay.
- **Explicit failures:** a bound with a record lacking `AF`, and a filter run that leaves no records.
- No filter on QUAL, depth, genotype quality or missingness: the data has nothing for them to act on.

`schema_version` is now 2 and `config_version` 2.0.0, because older config files no longer validate.

### CI runs the fixture, not only a dry run

A dry run never executes a rule. A second job, `pipeline`, does the dry run, builds the rule environments, then runs `tests/workflow/test_variant_pipeline.py`: a real run on the fixture, comparison with `tests/fixtures/variants/expected_outputs.sha256`, a second run compared with the first, and runs that must fail (bad VCF, sample mismatch, bad settings). It has a five-minute limit. The rule environments are cached, and saved as soon as they are built: a save at the end of the job would never happen if a cold run exceeded the limit, so every later run would start cold too. The job uses `conda-incubator/setup-miniconda`, pinned to the commit of v4.1.0.

Hashes cover decompressed VCFs, the JSON reports, and the `bcftools stats` reports without their comment and `ID` lines, which hold the version, command and file paths. Compressed bytes and indexes are not compared.

## Dependencies

None in `pyproject.toml`. In conda only: `snakemake-minimal` 9.27.2 with `pydantic`, `pyyaml` and `pytest` in `workflow/envs/snakemake.yaml`; `bcftools` and `htslib` 1.25 with Python, `pydantic` and `pyyaml` as needed in the rule files.

## Trade-offs and known limitations

- The five-minute limit is untested: CI had not run when this was written. On the development machine (WSL2) one fixture run with built environments took 101 s and the eleven end-to-end tests 610 s, which says little about a GitHub runner.
- Only `snakemake-minimal`, `bcftools` and `htslib` are pinned to a version; Python, `pydantic`, `pyyaml`, `pytest` and all transitive packages float within their pins. "Same environment" is therefore approximate. Conda lock files would close this and were not added.
- The expected hashes must be regenerated, deliberately, after any change to the fixture, the filter settings, a report layout or a tool version.
- REF alleles are not compared with a reference genome.
- The bcftools parse fails only on what htslib treats as fatal. Its warnings, such as `AC should be declared as Number=A` on this call set, go to the log.
- `INFO` values are not checked against their declared types by the Python checks.
- The runner environment installs the latest Miniforge in CI, so conda itself floats.
- Snakemake opens its log file before the Snakefile's `workdir` applies, so commands pass `--directory pipelines/variant_annotation` to keep it out of the repository root.
