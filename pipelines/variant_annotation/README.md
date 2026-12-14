# Variant annotation pipeline (Track C)

**Research and educational prototype. Not clinical decision support: no diagnoses, no
treatment recommendations, no controlled-access data.**

It fetches the input, validates it, collects QC statistics and filters it. Annotation
comes in task 3.4.

## Layout

| Path | Contents |
|---|---|
| `config/config.yaml` | Versioned settings: source file, pinned checksums, region, filters, output folder |
| `workflow/Snakefile` | The rules |
| `workflow/envs/` | One conda environment per rule; `snakemake.yaml` runs Snakemake itself, `download.yaml` the download |
| `workflow/scripts/validate_vcf.py`, `validate_samples.py` | Input checks |
| `workflow/scripts/filter_variants.py` | Config-driven filtering with a count per filter |
| `workflow/scripts/output_hashes.py` | Content hashes of the outputs |
| `workflow/scripts/pipeline_io.py` | Helpers shared by the rules |
| `workflow/scripts/variant_config.py` | Schema of the config |
| `workflow/scripts/provenance.py` | Checksums, MD5 manifest, provenance record |
| `workflow/scripts/download_region.py` | Command-line download of one region |

Downloaded data goes below `data/raw/`, which git ignores. A tiny committed cut of it
is in [tests/fixtures/variants/](../../tests/fixtures/variants/).

## Run the pipeline (Linux or WSL2)

Once, from the repository root: create the environment that runs Snakemake.

```bash
conda env create -f pipelines/variant_annotation/workflow/envs/snakemake.yaml
conda activate lsp-variant-snakemake    # or put its bin/ and conda's condabin/ on PATH
```

On the committed fixture (the rule environments are built on the first run):

```bash
snakemake --snakefile pipelines/variant_annotation/workflow/Snakefile \
  --directory pipelines/variant_annotation --sdm conda --cores 2 \
  --config input_vcf=tests/fixtures/variants/chr22_30300000_30399999.7samples.vcf \
           sample_table=tests/fixtures/variants/7samples_ped_population.txt
```

Without `--config` the input is the downloaded region below `data/raw/`. Add `--dry-run`
to see the jobs without running them.

| `--config` key | Meaning | Default |
|---|---|---|
| `input_vcf`, `sample_table` | Input, relative to the repository root; give both or neither | The downloaded region |
| `results_dir` | Where outputs go | `pipelines/variant_annotation/results/<VCF name>/` |
| `pipeline_config` | Another config file | `config/config.yaml` |

Any other key is an error. Pass `--directory pipelines/variant_annotation` so that
Snakemake's log stays in an ignored folder.

If Miniforge was installed without `conda init`, nothing needs to be changed in the
shell or the conda configuration:

```bash
export PATH=~/miniforge3/envs/lsp-variant-snakemake/bin:~/miniforge3/condabin:$PATH
export CONDA_CHANNEL_PRIORITY=strict
export SNAKEMAKE_CONDA_PREFIX=~/snakemake-conda   # keeps environments off a Windows drive
```

conda honours the priority variable, but Snakemake 9.27.2 still printed its warning
about strict channel priority with it set.

## Rules and outputs

| Rule | Does | Output below the results folder |
|---|---|---|
| `validate_vcf` | Own checks with line numbers, then a full `bcftools view` parse | `validation/vcf.json` |
| `validate_samples` | The sample table lists exactly the samples of the VCF | `validation/samples.json` |
| `qc_stats_input`, `qc_stats_filtered` | `bcftools stats` with per-sample counts, before and after filtering | `qc/input.stats.txt`, `qc/filtered.stats.txt` |
| `filter_variants` | Applies the config and counts what each filter removes | `filtered/filtered.vcf.gz` and `.tbi`, `filtered/structural.vcf.gz`, `filtered/filter_report.json` |

A failed check stops the run and the later rules do not start. The pipeline asks for
more than the VCF format does: one ALT allele per row, `INFO/SVTYPE` on every symbolic
ALT, records sorted, on the configured contig and inside the configured region, and a
contig length that matches `region.contig_length`. A `.vcf.gz` must be bgzip-compressed.

## Filters

Set in `config/config.yaml`; raise `config_version` when changing a value. Counts for the
committed settings and the alternatives are in
[ADR 0019](../../docs/decisions/0019-variant-qc-rules-filters-and-ci.md).

| Setting | Committed value | On the fixture |
|---|---|---|
| `allowed_filter_values` | `[".", "PASS"]` | Removes 0 of 282 |
| `structural_variants` | `set_aside` | Moves 5 to `structural.vcf.gz` |
| `panel_allele_frequency.min` / `.max` | `null` / `null` | Off |

The frequency is `INFO/AF` of the 3202-sample panel, not of the samples in the file.
Records equal to a bound stay.

## Tests

On any system, with a fake bcftools: `pytest tests/unit`. With the real tools, in the
Snakemake environment:

```bash
pytest --noconftest tests/workflow/test_variant_pipeline.py
```

It compares the fixture's outputs with `tests/fixtures/variants/expected_outputs.sha256`.
After a deliberate change of fixture, filter settings, report layout or tool version,
rewrite that file from a fresh fixture run:

```bash
python pipelines/variant_annotation/workflow/scripts/output_hashes.py \
  pipelines/variant_annotation/results/chr22_30300000_30399999.7samples \
  > tests/fixtures/variants/expected_outputs.sha256
```

## Input

One region of chr22 from the 1000 Genomes 30x high-coverage phased panel on GRCh38
([ADR 0009](../../docs/decisions/0009-variant-dataset.md)): `chr22:30000000-30500000`,
3202 samples. Cite Byrska-Bishop et al., *Cell*, 2022 (PMID 36055201).

What the provider's `README_1kGP_phased_panel_110722.pdf` and the data itself mean for
later steps:

- Applied before phasing: FILTER=PASS, genotype missingness < 5%, Hardy-Weinberg,
  Mendelian error rate <= 5%, minor allele count >= 2. There are no singletons.
- The FILTER column of the released file is `.`, **not** `PASS`. Selecting only `PASS`
  records would remove everything.
- The only genotype field is `GT`. There is no depth or genotype quality to filter on.
- Multiallelic sites are split into one row per ALT allele, so positions repeat. A
  variant is identified by CHROM, POS, REF and ALT.
- Structural variants are mixed in. They carry `INFO/SVTYPE` and a symbolic ALT such as
  `<DEL>`. Some ordinary indels are also longer than 50 bp, so select by `SVTYPE`, not
  by length.

## Download the input (Linux or WSL2)

Bioconda has no Windows packages, so this does not run on native Windows
([ADR 0010](../../docs/decisions/0010-workflow-engine.md)).

```bash
# once, from the repository root (conda from Miniforge)
conda env create -f pipelines/variant_annotation/workflow/envs/download.yaml

conda run --no-capture-output -n lsp-variant-download \
  python pipelines/variant_annotation/workflow/scripts/download_region.py
```

If `conda` is not on PATH (Miniforge installed without `conda init`), call it as
`~/miniforge3/bin/conda`.

Confirmed on 2026-12-04 on Windows 11 with WSL2 (Ubuntu 24.04), Miniforge and bcftools
1.25, run from the repository on the Windows drive (`/mnt/c/...`): 10,789 records,
4.3 MB compressed, 114 seconds including all checks. A second run produced the same
SHA-256 for both the compressed and the decompressed VCF. Memory use was not measured.

Output in `data/raw/variants/chr22_30000000_30500000/`:

| File | Contents |
|---|---|
| `chr22_30000000_30500000.vcf.gz` and `.tbi` | The extracted region and its index |
| `provenance.json` | Source, checksums, region, command, tool versions, retrieval time |
| `...vcf.gz.tbi` (long name) | The provider's index of the whole file, as verified |
| `20220804_manifest.txt` | The provider's MD5 list, as retrieved |
| `20130606_g1k_3202_samples_ped_population.txt` | Sex, family and population per sample |

Options: `--force` replaces an earlier download. `--verify-parent-md5` also streams the
whole 425 MB chromosome file through MD5 without saving it.

## What the checksums do and do not prove

| Check | Proves |
|---|---|
| Manifest MD5 values equal the ones pinned in the config | The provider has not re-listed the files |
| MD5 of the downloaded index equals the manifest | The index used for the query is the published one |
| Server size equals the config, and is unchanged after extraction | The file was not obviously replaced |
| Record count equals the config, every record inside the region | The extraction is complete and bounded |
| `--verify-parent-md5` | The bytes on the server match the manifest at that moment |

Without the last option, the extracted records are **not** checked against the
manifest's MD5 of the parent file, and `provenance.json` says so
(`parent_md5_verified: false`). Even with it, the check and the extraction are separate
requests. See [ADR 0011](../../docs/decisions/0011-pipeline-config-and-download-verification.md).
