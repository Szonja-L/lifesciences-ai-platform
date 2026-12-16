# Variant annotation pipeline (Track C)

**Research and educational prototype. Not clinical decision support: no diagnoses, no
treatment recommendations, no controlled-access data.**

It fetches the input, validates it, collects QC statistics, filters it and predicts the
consequence of each variant with `bcftools csq` against Ensembl release 116
([ADR 0022](../../docs/decisions/0022-variant-annotation-tool.md)), then writes summary
tables, an HTML report and a provenance manifest
([ADR 0023](../../docs/decisions/0023-summary-tables-report-and-manifest.md)).
Consequences are predictions from gene models, not clinical interpretations.

## Layout

| Path | Contents |
|---|---|
| `config/config.yaml` | Versioned settings: source file, pinned checksums, region, filters, output folder |
| `workflow/Snakefile` | The rules |
| `windows-wsl2.md` | The one route on Windows 11: WSL2, Miniforge, Snakemake environment, fixture run, tests |
| `workflow/envs/` | One conda environment per rule; `snakemake.yaml` runs Snakemake itself, `download.yaml` the download |
| `workflow/scripts/validate_vcf.py`, `validate_samples.py` | Input checks |
| `workflow/scripts/filter_variants.py` | Config-driven filtering with a count per filter |
| `workflow/scripts/annotate_variants.py` | Consequence annotation with `bcftools csq` and its report |
| `workflow/scripts/summary_tables.py` | Four TSV tables from the reports and statistics |
| `workflow/scripts/provenance_manifest.py` | Tool versions, parameters, input hashes, accession, retrieval time |
| `workflow/scripts/html_report.py`, `workflow/templates/report.html.j2` | The HTML report (Jinja) |
| `workflow/scripts/output_hashes.py` | Content hashes of the outputs |
| `workflow/scripts/pipeline_io.py` | Helpers shared by the rules |
| `workflow/scripts/variant_config.py` | Schema of the config |
| `workflow/scripts/provenance.py` | Checksums, MD5 manifest, provenance record |
| `workflow/scripts/download_region.py` | Command-line download of one region |
| `workflow/scripts/download_reference.py` | Command-line download of the Ensembl FASTA and GFF3 |
| `workflow/scripts/make_reference_fixture.py` | Cuts the small reference that CI uses |
| `workflow/scripts/vep_snapshot.py` | Cached, resumable VEP REST snapshot of the comparison set (task 3.7; not a rule) |
| `workflow/scripts/consequence_mapping.py` | The frozen mapping between VEP and csq terms |
| `workflow/scripts/compare_consequences.py` | Coverage and agreement of csq against the snapshot |
| `workflow/scripts/measure_runtime.py` | Runtime and memory of whole runs, repeated |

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
           sample_table=tests/fixtures/variants/7samples_ped_population.txt \
           reference_fasta=tests/fixtures/variants/reference/Homo_sapiens.GRCh38.dna.chromosome.22.fixture.fa.gz \
           reference_gff=tests/fixtures/variants/reference/Homo_sapiens.GRCh38.116.chromosome.22.fixture.gff3
```

Without `--config` the input is the downloaded region below `data/raw/variants/` and the
downloaded reference below `data/raw/reference/` (see the two download sections). Add
`--dry-run` to see the jobs without running them.

| `--config` key | Meaning | Default |
|---|---|---|
| `input_vcf`, `sample_table` | Input, relative to the repository root; give both or neither | The downloaded region |
| `reference_fasta`, `reference_gff` | Reference for annotation; give both or neither | The downloaded Ensembl files |
| `results_dir` | Where outputs go | `pipelines/variant_annotation/results/<VCF name>/` |
| `pipeline_config` | Another config file | `config/config.yaml` |

Any other key is an error. Pass `--directory pipelines/variant_annotation` so that
Snakemake's log stays in an ignored folder.

**On Windows 11:** [windows-wsl2.md](windows-wsl2.md) is the one route, from installing WSL2 to a
passing fixture run ([ADR 0025](../../docs/decisions/0025-windows-route-wsl2-only.md)). Clone the
repository inside Ubuntu, not below `/mnt/c/`.

If Miniforge was installed without `conda init`, nothing needs to be changed in the shell or the
conda configuration. Load the three variables in each terminal (the note explains them):

```bash
export PATH="$HOME/miniforge3/envs/lsp-variant-snakemake/bin:$HOME/miniforge3/condabin:$PATH"
export CONDA_CHANNEL_PRIORITY=strict
export SNAKEMAKE_CONDA_PREFIX="$HOME/.snakemake-conda"   # keeps environments off a Windows drive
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
| `annotate_variants` | `bcftools csq` on the kept records; counts per consequence and gene | `annotated/annotated.vcf.gz` and `.tbi`, `annotated/annotation_report.json` |
| `summary_tables` | QC counts before and after, filter steps, records per consequence, per gene and consequence | `tables/qc_counts.tsv`, `filter_steps.tsv`, `consequences.tsv`, `consequences_per_gene.tsv` |
| `provenance_manifest` | What produced the results (below) | `provenance/manifest.json` |
| `html_report` | One self-contained page: notice, tables, provenance, limitations | `report/report.html` |

A failed check stops the run and the later rules do not start. The pipeline asks for
more than the VCF format does: one ALT allele per row, `INFO/SVTYPE` on every symbolic
ALT, records sorted, on the configured contig and inside the configured region, and a
contig length that matches `region.contig_length`. A `.vcf.gz` must be bgzip-compressed.

## Report and provenance manifest

The report starts with the research and educational notice, shows the four tables, the
provenance and the tool versions, and lists the limitations. It loads nothing from outside
and holds no run time (times are in Snakemake's log), so equal inputs give an identical file.

The manifest records the tool versions (bcftools, htslib, Python, pydantic, pyyaml,
Snakemake), the parameters (config file name, `config_version`, config SHA-256, filter and
annotation settings), the SHA-256 of the input VCF as a file and as decompressed text, of the
sample table and of both reference files, and the content hashes of the filtered and
annotated VCFs. What it says about where the input came from depends on the input:

| Input | Accession and retrieval time |
|---|---|
| The download (no `--config input_vcf`) | Read from the download's `provenance.json`. The run fails if that record describes another VCF (content SHA-256 differs). |
| A local file given with `input_vcf` (the CI fixture) | `"download": {"available": false, "retrieved_at": null, "reason": ...}`. Nothing is taken from the config, which describes the full call set and not this file. |

The reference is handled the same way (`reference_fasta` given or not), and the manifest
states whether each reference file equals the release file pinned in the config
(`matches_pinned_release_file`; `false` for the committed CI reference, which is a cut).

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

## Annotation

`bcftools csq --local-csq --samples -`: each record on its own, genotypes ignored, which is
how Ensembl VEP predicts. Each affected transcript adds one `INFO/BCSQ` entry,
`consequence|gene|transcript|biotype|strand|amino_acid_change|dna_change`, except that
`intron` and `non_coding` come once per gene and biotype with the transcript and the later
fields empty (`intron|MTMR3||protein_coding`), and that entries on transcripts of biotype
`NMD` carry `&NMD_transcript` (found in task 3.7, [ADR 0026](../../docs/decisions/0026-reference-comparison.md)).
Records outside every transcript get none. On the fixture, 263 of the 277 kept records get a consequence,
in 5 genes.

- The VCF says `chr22`, Ensembl `22`; `--unify-chr-names chr,-,-` handles that.
- csq stops when a REF allele differs from the reference where it reads the sequence, so a
  reference of another build fails the run. It does not check every record.
- Structural variants stay set aside: csq does not support symbolic alleles.
- Not predicted: SIFT, PolyPhen, regulatory, upstream/downstream and intergenic terms.

The release and both files are pinned in `config/config.yaml` (`annotation:`). Moving to
another release means new pins, a new `config_version` and new expected hashes.

## Tests

Two layers (task 3.6). On any system, with a fake bcftools: `pytest tests/unit` runs each
script's tests, including a missing and an empty file for every input of every script (each must
end in one `error:` line, no traceback, no output left behind). With the real tools, in the
Snakemake environment:

```bash
pytest --noconftest tests/workflow/test_variant_pipeline.py
```

That file runs the fixture, then **each rule alone** through Snakemake (`--allowed-rules`) from
only the files it declares as inputs, copied from the full run, and compares what it wrote with the
committed hashes. It also checks that a rule given an empty file fails with a message and leaves
no output; the two `qc_stats` rules have no script, so this is their only test. The table
`RULE_FILES` in the test file lists each rule's inputs and outputs and must follow the Snakefile.

The full run is compared with `tests/fixtures/variants/expected_outputs.sha256`.
Three outputs depend on the machine's environment and are hashed without it: in
`provenance/manifest.json` the `tool_versions` object, and in `report/report.html` the block
between `<!-- hash-exclude:start -->` and `<!-- hash-exclude:end -->`; the comment lines of the
`bcftools stats` reports are left out as before. Everything else in them is hashed.
After a deliberate change of fixture, filter settings, report layout or tool version,
rewrite that file from a fresh fixture run:

```bash
python pipelines/variant_annotation/workflow/scripts/output_hashes.py \
  pipelines/variant_annotation/results/chr22_30300000_30399999.7samples \
  > tests/fixtures/variants/expected_outputs.sha256
```

## Reference comparison (task 3.7)

None of this is a rule: it runs after the pipeline, on its outputs, and changes no output hash. The
method, the term mapping and the counting rules are in
[ADR 0026](../../docs/decisions/0026-reference-comparison.md); the results are on
[the evaluation page](../../docs/evaluation/variant-pipeline.md). From a full-region run (the
Snakemake environment on PATH, as above):

```bash
RESULTS=pipelines/variant_annotation/results/chr22_30000000_30500000

# 1. The only network use: 54 POSTs of at most 200 variants (CHROM, POS, REF, ALT only).
#    Resumable; a finished snapshot makes no request. Stops if Ensembl is not on release 116.
python pipelines/variant_annotation/workflow/scripts/vep_snapshot.py \
  --vcf $RESULTS/filtered/filtered.vcf.gz --out evaluation/variant_pipeline/v1/vep_snapshot

# 2. The comparison, from the snapshot and the annotated VCF (no network).
python pipelines/variant_annotation/workflow/scripts/compare_consequences.py \
  --annotated $RESULTS/annotated/annotated.vcf.gz \
  --snapshot evaluation/variant_pipeline/v1/vep_snapshot --out evaluation/variant_pipeline/v1 \
  --fixture-vcf tests/fixtures/variants/chr22_30300000_30399999.7samples.vcf

# 3. Runtime and memory, in the Linux file system, rule environments already built.
python pipelines/variant_annotation/workflow/scripts/measure_runtime.py \
  --case fixture --repeats 5 --out evaluation/variant_pipeline/v1/runtime.tsv
python pipelines/variant_annotation/workflow/scripts/measure_runtime.py \
  --case full --repeats 3 --out evaluation/variant_pipeline/v1/runtime.tsv
```

The snapshot is committed, so step 2 and the tests need no network.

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

## Download the reference (any system with Python)

```bash
conda run --no-capture-output -n lsp-variant-download \
  python pipelines/variant_annotation/workflow/scripts/download_reference.py
```

It needs only Python, pydantic and pyyaml, so the download environment works. It writes
`Homo_sapiens.GRCh38.dna.chromosome.22.fa.gz` (11 MB), `Homo_sapiens.GRCh38.116.chromosome.22.gff3.gz`
(2.5 MB), the two Ensembl `CHECKSUMS` files and `provenance.json` to
`data/raw/reference/ensembl-116/`. Each file must match its size, the BSD `sum` that
Ensembl lists (which must equal the pin) and the pinned SHA-256. Ensembl publishes only
BSD sums, which catch damage but not a deliberate change; the SHA-256 pin closes that.
Ran on 2026-12-15 in WSL2 in 67 s. `--force` replaces an earlier download.

The CI reference in `tests/fixtures/variants/reference/` is cut from this download with
`make_reference_fixture.py`; see [the fixture README](../../tests/fixtures/variants/README.md).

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

Run once with the option on 2026-12-16 (WSL2, 29 min): the parent file's MD5 matched the manifest and the re-extracted region had the same content SHA-256 as before.
