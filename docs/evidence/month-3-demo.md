# Month 3 demo: 60-second GIF

For evidence package 3. Record it yourself with ScreenToGif and save it as `docs/evidence/month-3.gif`; [month-3.md](month-3.md) already links that name, so the link is broken until the file is committed. Not recorded or checked by Claude: the steps below were written from the repository, and the screens were not opened in this task.

The pipeline runs in WSL2 (Ubuntu), in a clone inside the Linux file system ([windows-wsl2.md](../../pipelines/variant_annotation/windows-wsl2.md), [ADR 0025](../decisions/0025-windows-route-wsl2-only.md)). Everything except the first step is a file you open in a Windows browser or editor.

## Prepare (not recorded)

In Ubuntu, from the repository clone, with the Snakemake environment on PATH (the three `export` lines in [the pipeline README](../../pipelines/variant_annotation/README.md#run-the-pipeline-linux-or-wsl2)). The rule environments must already be built, or the first run takes minutes.

```bash
rm -rf pipelines/variant_annotation/results/chr22_30300000_30399999.7samples
snakemake --snakefile pipelines/variant_annotation/workflow/Snakefile \
  --directory pipelines/variant_annotation --sdm conda --cores 2 \
  --config input_vcf=tests/fixtures/variants/chr22_30300000_30399999.7samples.vcf \
           sample_table=tests/fixtures/variants/7samples_ped_population.txt \
           reference_fasta=tests/fixtures/variants/reference/Homo_sapiens.GRCh38.dna.chromosome.22.fixture.fa.gz \
           reference_gff=tests/fixtures/variants/reference/Homo_sapiens.GRCh38.116.chromosome.22.fixture.gff3
python pipelines/variant_annotation/workflow/scripts/output_hashes.py \
  pipelines/variant_annotation/results/chr22_30300000_30399999.7samples \
  --expected tests/fixtures/variants/expected_outputs.sha256 && echo "all 15 hashes match"
```

A run took 11.9 to 14.3 s on 2026-12-15 with the environments built (5 runs, [runtime.tsv](../../evaluation/variant_pipeline/v1/runtime.tsv)). Before recording, open these in separate windows or tabs so no time is spent searching:

1. `pipelines/variant_annotation/results/chr22_30300000_30399999.7samples/report/report.html` in a browser (from Windows: `\\wsl.localhost\Ubuntu\...`; not checked on this machine).
2. `provenance/manifest.json` from the same folder, in an editor with JSON folding.
3. [tables.md](../../evaluation/variant_pipeline/v1/tables.md) in a Markdown preview.
4. The [CI run](https://github.com/Szonja-L/lifesciences-ai-platform/actions/runs/49635994255) in a browser.

Set the recording region to the page content. Leave out the address bar, bookmarks, the Windows user name, other windows and any path that shows your account. The report says it holds no local paths, but the address bar of a local file does.

## Record (about 60 seconds)

| Time | Screen | Action | What must be visible |
|---|---|---|---|
| 0-8 s | HTML report, top | Pause, then scroll to "Overview" | The research and educational notice, then the counts for this run |
| 8-20 s | HTML report | Scroll through "Quality control before and after filtering" and "Filters" | Input and Filtered columns side by side; the count each filter removed |
| 20-30 s | HTML report | Scroll to "Predicted consequences" | The per-consequence table; no clinical wording |
| 30-40 s | `manifest.json` | Switch to the editor, fold to the top-level keys, then open the input hash and the download block | Tool versions, parameters, input hashes, and the explicit "no download record" for this extract |
| 40-52 s | `tables.md` preview | Show the "Coverage" table, then "Agreement per feature" | 9,118 of 10,773 (84.6%); 9,364 of 9,365 transcript features; 10,464 of 14,746 (71.0%) gene and biotype features; the first line saying agreement between two tools is not evidence that either is right |
| 52-60 s | Terminal, then CI | Show `all 15 hashes match`, then the CI run page | Two green jobs, `check` and `pipeline` |

Do not say or caption anything as a clinical result. If a caption is wanted, use: "Public 1000 Genomes genotypes. Research and educational use only."

## Before you save

- Check the first frame and the last frame of the GIF for a user name or a path.
- GitHub shows images in a Markdown page up to about 10 MB; lower the frame rate (about 10 fps) or the region size if the file is larger.
- The numbers on screen come from the files linked in the table above and must match [month-3.md](month-3.md).
- Then change nothing else: the link in [month-3.md](month-3.md) is already in place.
