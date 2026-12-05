# ADR 0011: Pipeline layout, config schema, region and download verification

- Status: accepted
- Date: 2026-12-04
- Task: 3.2

## Context

ADR 0009 chose one region of chr22 from the 1000 Genomes high-coverage GRCh38 panel and left the region to this task. ADR 0010 chose Snakemake, run through WSL2 on Windows. The input step has to fetch the region without downloading the chromosome file, check it against the provider's MD5 manifest, and record where it came from.

The facts about the data below were read on 2026-12-03 from the provider's `README_1kGP_phased_panel_110722.pdf` [D1], the manifest [D2], and the records of two 500 kb regions.

## Decisions

**Layout.** `pipelines/variant_annotation/` follows Snakemake's usual shape: `config/`, `workflow/envs/`, `workflow/scripts/`. The scripts are plain files, not part of the `lifesciences_platform` package, so the pipeline environment does not need the web application's dependencies. Ruff, mypy and pytest of the repository cover them through path settings in `pyproject.toml`.

**Config in YAML, validated by Pydantic.** YAML allows a comment beside each pinned value, and Snakemake reads it natively. Pydantic rather than JSON Schema: the repository already uses it, the scripts get typed objects that strict mypy checks, and rules that involve two fields (start before end, region contig against file name) are ordinary code. A JSON Schema can be exported from the models if Snakemake's `validate()` is wanted later. Filter settings are not in the schema yet; task 3.3 adds them.

**Region `chr22:30000000-30500000`.** Compared with UCSC's public annotation (RefSeq curated genes, `genomicSuperDups`) [D3]:

| Window (Mb) | Protein-coding genes | Segmental duplication |
|---|---|---|
| 21.0-21.5 | 8 | 79.1% |
| 26.5-27.0 | 4 | 0.2% |
| **30.0-30.5** | **13** | **0.0%** |
| 37.0-37.5 | 13 | 0.0% |
| 41.0-41.5 | 9 | 0.6% |
| 45.0-45.5 | 7 | 0.7% |

Many genes give annotation something to do; no segmental duplication avoids stretches where short reads map ambiguously. 30.0-30.5 Mb and 37.0-37.5 Mb tie on both, and the first has fewer records (10,789 against 14,095), so it is cheaper to annotate. Only these six windows were compared.

**Verification states its limits.** The manifest's MD5 covers the whole 425 MB file, so a region cannot be checked against it. Instead:

1. the manifest must still list the MD5 values pinned in the config;
2. the tabix index (37 KB) is downloaded whole, verified against the manifest, and that copy drives the query;
3. the server's file size must equal the pinned one, and size, `Last-Modified` and `ETag` must not change during extraction;
4. the extracted file must read to the end, hold only the region, and match the pinned record count;
5. the provenance record carries a SHA-256 of the decompressed content and `parent_md5_verified: false`.

`--verify-parent-md5` streams the whole file through MD5 without saving it. It is off by default.

**Sample table.** The manifest does not cover it, so its SHA-256 is pinned in the config from the copy retrieved on 2026-12-03.

**Fixture: seven samples, plain VCF.** `tests/fixtures/variants/` holds records of `chr22:30300000-30399999` for the NA12878 trio and one sample from each other superpopulation, keeping records where one of the seven carries an ALT allele plus all structural variants. All 3202 samples would add megabytes of genotypes to git without testing anything more. Plain text keeps it readable in diffs. Its INFO fields are left as published, so `AC`, `AN` and `AF` describe the full panel.

## Local route, confirmed

ADR 0010 left it to this task to confirm the Windows route by running it. On 2026-12-04, in WSL2 (WSL 3.0.5, Ubuntu 24.04) with Miniforge and the environment in `workflow/envs/download.yaml` (bcftools 1.25, htslib 1.25, Python 3.12.16):

- the download extracted 10,789 records and 3202 samples in 114 seconds, using the verified local index through htslib's `##idx##` syntax;
- a second run gave identical SHA-256 values for the compressed and decompressed VCF (same machine and tool versions);
- the repository was used from the Windows drive (`/mnt/c/...`). ADR 0010's advice to clone inside the WSL file system was not tested here.

Snakemake is not installed yet; that is task 3.3.

## Trade-offs and known limitations

- By default nothing proves the extracted records match the parent file's MD5. A server that changed data while keeping size, timestamps and index would not be noticed. This corrects ADR 0009's statement that the recorded MD5 would detect a changed file.
- A provider update makes the download fail until the pinned values are reviewed and the config version is raised. That is intended.
- CI does not run bcftools or touch the network: tests use fakes. The real command is only exercised by running it.
- Another dependency pair in the dev extra (`pyyaml`, `types-pyyaml`), and the pipeline's own versions are pinned separately in the conda file, so the two can drift.
- The README PDF states FILTER=PASS as a pre-phasing filter, but the released records have `.` in FILTER. Task 3.3 must not select on `PASS`.

## Sources

- D1. https://ftp.1000genomes.ebi.ac.uk/vol1/ftp/data_collections/1000G_2504_high_coverage/working/20220422_3202_phased_SNV_INDEL_SV/README_1kGP_phased_panel_110722.pdf
- D2. https://ftp.1000genomes.ebi.ac.uk/vol1/ftp/data_collections/1000G_2504_high_coverage/working/20220422_3202_phased_SNV_INDEL_SV/20220804_manifest.txt
- D3. https://api.genome.ucsc.edu/getData/track (genome `hg38`, tracks `ncbiRefSeqCurated` and `genomicSuperDups`)
