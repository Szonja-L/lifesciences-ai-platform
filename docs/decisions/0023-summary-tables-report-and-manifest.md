# ADR 0023: Summary tables, HTML report and provenance manifest

- Status: accepted
- Date: 2026-12-15
- Task: 3.5

## Context

Plan section 7.2 asks the pipeline for "summary tables and an HTML report" and a "provenance manifest: tool versions, parameters, input hashes, accession, retrieval date". Section 7.4 asks for identical outputs from the same inputs (hash comparison in CI) and for "completeness of provenance manifest and report". ADR 0019 set how hashes are taken; ADR 0022 added the annotation outputs.

Two facts shape the design:

- The CI run uses the committed fixture as input, so there is no download `provenance.json` for it, and no accession or retrieval time that is true of that file.
- Some things that belong in a provenance record depend on the machine: Python and library versions float within their pins, so two correct environments can differ.

## Decisions

### Three rules, one environment file

`summary_tables`, `provenance_manifest` and `html_report` are three rules because each has its own inputs and can fail on its own. They share `workflow/envs/report.yaml` (Python, `jinja2`, `bcftools` and `htslib` 1.25, `pydantic`, `pyyaml`), as the two `qc_stats` rules share one file. Three files would add two more environment builds to a cold CI run for no isolation that matters: none of the three installs anything the others do not.

### Tables

Four TSV files, sorted, without times, built only from outputs of earlier rules. A missing value stops the run; it is not filled in.

| File | Source |
|---|---|
| `tables/qc_counts.tsv` | `SN` lines (the all-samples block) and `TSTV` of the two `bcftools stats` reports |
| `tables/filter_steps.tsv` | `filtered/filter_report.json`. Cells that do not apply (the setting of the input row) are empty, not 0 |
| `tables/consequences.tsv` | `annotated/annotation_report.json` |
| `tables/consequences_per_gene.tsv` | The `BCSQ` tags of `annotated.vcf.gz`, parsed with the same function as the annotation rule. The genes and per-gene record counts must equal the annotation report's, so two runs cannot be mixed |

All four are in the report. Per-sample counts (`PSC` lines) stay out: 3202 rows on the full region, and nothing in the report would use them.

### Report: Jinja, a template file, no clinical wording

`report/report.html` is rendered with Jinja2 from `workflow/templates/report.html.j2`: autoescape on, `StrictUndefined`, no JavaScript, no external resource. Gene names, file names and sample group names come from files, so they are escaped (a unit test puts `<script>` in a gene name). `StrictUndefined` turns a missing manifest value into a failed run and not an empty cell. The first element is the research and educational notice. The text says "predicted" and "consequence", never a verdict about a variant, and a test fails on words such as "pathogenic" or "benign".

`jinja2` is in the conda file only. `pyproject.toml` already pins `jinja2>=3.1` for the API's validation report (ADR 0008); that entry belongs to the application and is not touched. The pipeline's environment is separate on purpose, so the pipeline runs in WSL or CI without the application's dependencies.

### Manifest: say what is not known

`provenance/manifest.json` is built from Pydantic models (`extra=forbid`). It holds:

- **Tool versions:** bcftools, htslib, Python, pydantic, pyyaml, Snakemake (passed in from the Snakefile), and the platform.
- **Parameters:** config file name, `config_version`, config SHA-256, region, filter and annotation settings.
- **Input hashes:** the VCF as a file and as decompressed text (a compressed file's bytes depend on the htslib build), the sample table, both reference files, and the content hashes of the filtered and annotated VCFs.
- **Accession and retrieval time:** from the download's `provenance.json`, when the input is the download.

When the input is given with `--config input_vcf` there is no download record. The manifest then holds `"download": {"available": false, "retrieved_at": null, "reason": ...}`. It does not copy the config's dataset fields, because those describe the full 1000 Genomes file and the fixture is a 7-sample subset of one region. The same holds for the reference. The manifest also records whether each reference file equals the release file pinned in the config (`false` for the committed CI reference, with an explanation).

The manifest refuses to attach a record to the wrong input. The download record carries the content SHA-256 of its VCF; if it differs from the input's, the rule fails. The reports it reads (VCF validation, sample table) must carry the hash of the file given, or the rule fails: it would otherwise describe two runs.

There is no run time, no user name and no absolute path anywhere in the manifest.

### What the hash comparison leaves out

| Output | Hashed | Left out, and why |
|---|---|---|
| `tables/*.tsv` (4) | whole file | nothing |
| `provenance/manifest.json` | the file, re-serialised with sorted keys | the `tool_versions` object: Python, pydantic, pyyaml and the platform differ between a cached and a fresh environment |
| `report/report.html` | the file | the block between `<!-- hash-exclude:start -->` and `<!-- hash-exclude:end -->`, which holds the tool versions. The rule fails if the report does not contain exactly one block |

This follows ADR 0019, which already leaves the version and command lines out of the `bcftools stats` reports. A tool upgrade is still noticed, through the VCFs and the statistics. The nine hashes that existed before this task did not change, because no existing rule's output changed: only the helper that hashes decompressed VCF text moved to `pipeline_io.py`.

### Checked on 2026-12-15 (WSL2, bcftools 1.25, Snakemake 9.27.2)

- A fixture run, including building the new environment, took 256 s. The fixture tables show 282 input records, 277 kept, 13 missense, 5 synonymous, 2 splice region and 1 in-frame deletion, as ADR 0022 recorded.
- `expected_outputs.sha256` grew from nine lines to fifteen. `git diff` shows six added lines and none changed, so the nine earlier hashes are the same.
- The manifest of the fixture run holds `"download": {"available": false, ...}`, no home folder path and no run time. The report is 11 KB.
- A dry run with the default input and made-up download files shows `--download-record` and `--reference-record` in the manifest command, and none of them on the fixture. That test found a real mistake: the two record paths were not converted to paths relative to the working folder, so a default-input run would have failed with a missing file.
- Pipeline tests: 18 passed. Unit tests: 416 passed. ruff and mypy: clean.
- CI on the pull request (commit 3fcc703, every rule environment built cold because the cache key changed): `pipeline` job 106 s against the five-minute limit, `check` job 83 s; both green.

## Dependencies

None in `pyproject.toml`. One new conda file, `workflow/envs/report.yaml`, with the same pins as the other rule files plus `jinja2=3.*` (pure Python with `markupsafe`). A new environment file changes the CI cache key, so the first run of this change rebuilds every rule environment.

## Trade-offs and known limitations

- **Environment-dependent parts are not hash-checked.** Two runs that differ only in Python or library patch versions compare equal. The manifest still records them.
- **The tool-version block in the report is found by two marker comments.** A template edit that removes them fails the run, which is intended, but the markers are a convention between two files.
- **A default-input run needs both `provenance.json` files.** A downloaded VCF whose record was deleted will not run; give it with `--config input_vcf` and the manifest says no record was read, even though the file is the downloaded one.
- **The config SHA-256 depends on line endings.** `.gitattributes` forces LF for `pipelines/**`, so the value is the same on Windows, in WSL and in CI.
- **Content hashes read the whole VCF.** On the full region (10,789 records, 3202 samples) the manifest rule decompresses the input and the annotated file once each. Memory is constant (line by line); the time was not measured on the full region.
- **Not clinical.** The report and the manifest describe a computation. They interpret nothing.
