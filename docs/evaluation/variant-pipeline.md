# Variant pipeline: `bcftools csq` against Ensembl VEP (task 3.7)

Date: 2026-12-15. Task 3.7, [ADR 0026](../decisions/0026-reference-comparison.md). Public 1000 Genomes data only. **Research and educational use only. Nothing here is clinical decision support:** no diagnosis, no treatment advice, no pathogenicity or protein-function score (SIFT and PolyPhen are not compared, and csq does not produce them).

## What this shows, in four sentences

1. On 10,773 filtered, non-structural variants of chr22:30,000,000-30,500,000, both tools gave a consequence csq can name for 9,118 variants (84.6%), only csq for 48 (0.4%), and neither for 1,607 (14.9%), although VEP named upstream, downstream, intergenic or regulatory terms for every one of those 1,607, which csq cannot produce and which count as a coverage gap and not as disagreement.
2. Where both tools put a consequence on the same transcript, the term sets were identical for 9,364 of 9,365 transcript features, but for `intron` and `non_coding`, which csq reports per gene and biotype and not per transcript, they were identical for only 10,464 of 14,746 (71.0%), and 4,163 of the rest are csq `non_coding` against VEP `intron` in non-coding genes.
3. A further 4,646 features were reported by one tool only: 3,845 by VEP (381 of the 410 transcript ones involve VEP's splice polypyrimidine tract term, which I mapped to csq's `splice_region`) and 801 by csq, all in two genes without a symbol.
4. This is agreement between two tools on one Ensembl release (116) in one 500 kb window, not evidence that either is right, and the term mapping is a judgement; a full run of the pipeline took 56 to 59 s and the fixture run 12 to 14 s on this machine, with 89 MB in the largest single process.

## What was compared

| | `bcftools csq` (the pipeline) | Ensembl VEP REST (the reference) |
|---|---|---|
| Version | bcftools 1.25, `--local-csq --samples -` (ADR 0022) | Ensembl REST software release 116, API 15.12, read before and after the calls |
| Gene models | GFF3 and FASTA of Ensembl release 116, chromosome 22, pinned by SHA-256 | The server's own release 116 data |
| Input | `annotated.vcf.gz` of a full-region pipeline run | 54 POSTs of at most 200 variants, `https://rest.ensembl.org/vep/homo_sapiens/region`, server defaults |
| What was sent | n/a | `CHROM POS . REF ALT . . .` of each variant: no sample, genotype, identifier or frequency; client name `variant-reference-comparison/1 (research prototype)` |
| Retrieved | n/a | 2026-12-15, 15:11 to 15:29 UTC (the first request in a one-request trial at 15:11:30) |

The snapshot is committed ([`vep_snapshot/`](../../evaluation/variant_pipeline/v1/vep_snapshot/), 54 files, 1.73 MB) and all 10,773 variants were answered, none rejected. Its manifest records release 116 before and after the calls.

**Variant set.** The filtered, non-structural records of the pipeline's full bounded region, deduplicated by (CHROM, POS, REF, ALT): 10,789 records in the region, 16 structural variants set aside by the pipeline's filter, 0 repeated keys, so **10,773 variants** (9,242 SNVs, 1,531 indels). The CI fixture window is reported as a subset: its 277 non-structural records, 7 samples, a 100 kb window. csq's local mode ignores genotypes, and its output for those 277 keys is identical in the fixture run and in the full-region run (277 of 277, `fixture_run_consistency` in [`summary.json`](../../evaluation/variant_pipeline/v1/summary.json)).

**Term mapping and counting rules** were written down, and committed, before any VEP response existed ([ADR 0026](../decisions/0026-reference-comparison.md)). VEP's terms are mapped to csq's 21 names; terms csq cannot produce (upstream, downstream, intergenic, regulatory, motif) are a coverage gap; `NMD_transcript` in csq and `NMD_transcript_variant` in VEP are transcript properties and are set aside.

**The unit is a feature, which is what csq attaches a consequence to.** csq prints every term but `intron` and `non_coding` with a transcript id, so those are compared per (variant, transcript). It prints `intron` and `non_coding` with a gene and a biotype and no transcript (`intron|MTMR3||protein_coding`), so those are compared per (variant, gene, biotype); VEP's transcript entries are turned into the same features. Several terms or entries for one feature are collapsed into one set. A feature agrees when both tools report it and the two sets of mapped terms are equal. A feature one tool does not report is a *presence* difference, counted separately. Every figure below has its denominator.

## Results

Source: [`tables.md`](../../evaluation/variant_pipeline/v1/tables.md) and [`summary.json`](../../evaluation/variant_pipeline/v1/summary.json), written by `compare_consequences.py`. Per-feature rows: [`pairs.csv.gz`](../../evaluation/variant_pipeline/v1/pairs.csv.gz) (28,757 rows) and [`disagreements.csv`](../../evaluation/variant_pipeline/v1/disagreements.csv).

### Coverage (denominator: 10,773 variants)

| | Variants | Share |
|---|---|---|
| csq gives any consequence | 9,166 | 85.1% |
| VEP gives any consequence | 10,773 | 100.0% (every variant got at least one entry) |
| VEP gives a consequence csq can name | 9,118 | 84.6% |
| Both give one | 9,118 | 84.6% |
| Only csq | 48 | 0.4% |
| Only VEP | 0 | 0.0% |
| Neither | 1,607 | 14.9% (VEP names an upstream, downstream, intergenic or regulatory term for all 1,607: checked in the snapshot; the script's own row counts any VEP entry) |

### Coverage gap: VEP terms csq cannot produce (not disagreements)

| VEP term | Variants | Entries |
|---|---|---|
| `downstream_gene_variant` | 5,863 | 29,972 |
| `upstream_gene_variant` | 5,017 | 22,320 |
| `regulatory_region_variant` | 1,359 | 1,365 |
| `intergenic_variant` | 441 | 441 |
| `TF_binding_site_variant` | 65 | 80 |
| `TFBS_ablation` | 1 | 2 |

Set aside as transcript properties: csq `NMD_transcript` 2,491 entries, VEP `NMD_transcript_variant` 18,902 and `non_coding_transcript_variant` 16,265. No term was outside both vocabularies.

### Agreement

| Feature kind | Reported by both | Identical term sets | VEP has extra | csq has extra | Different | Only VEP | Only csq |
|---|---|---|---|---|---|---|---|
| Transcript (every term but the two below) | 9,365 of 10,011 (93.5%) | 9,364 of 9,365 (100.0%) | 0 | 1 | 0 | 410 of 10,011 (4.1%) | 236 of 10,011 (2.4%) |
| Gene and biotype (`intron`, `non_coding`) | 14,746 of 18,746 (78.7%) | 10,464 of 14,746 (71.0%) | 119 | 0 | 4,163 (28.2%) | 3,435 of 18,746 (18.3%) | 565 of 18,746 (3.0%) |
| Both kinds | 24,111 of 28,757 (83.8%) | 19,828 of 24,111 (82.2%) | 119 | 1 | 4,163 | 3,845 of 28,757 (13.4%) | 801 of 28,757 (2.8%) |

The columns "Identical", "VEP has extra", "csq has extra" and "Different" divide the features reported by both; "Only VEP" and "Only csq" divide all features either tool reports. At variant level, comparing the union of mapped terms over all of a variant's features, the sets are identical for 4,110 of 9,166 variants (44.8%): a variant has many features and one difference of any kind is enough.

**Fixture window** (277 variants, a subset of the above): both tools give a consequence for 263 (95.0%) and neither for 14 (5.1%). Transcript features: 223 of 242 reported by both, all 223 identical; gene and biotype: 482 of 679 reported by both, 370 identical (76.8%); both kinds: 593 of 705 identical (84.1%). Everything is in the second half of `tables.md`.

### The disagreements, by kind

Counts are features. "Where" is from the `breakdown` in `summary.json`, derived from `pairs.csv.gz`.

| Kind | Features | What it is | Where | Example |
|---|---|---|---|---|
| csq `non_coding` against VEP `intron` | 4,163 (+119 where VEP gives both terms) | Same gene and biotype, different term | lncRNA 2,588, retained_intron 1,569, processed_pseudogene 6. All VEP terms are `intron_variant` | 22:30009238:C:A in HORMAD2-AS1 (lncRNA): csq `non_coding`, VEP `intron_variant` |
| Gene-level feature only VEP reports | 3,435 | VEP says `intron` (2,994), `non_coding` (407) or both (34), csq gives nothing for that gene and biotype | protein_coding 1,138, protein_coding_CDS_not_defined 994, NMD 506, retained_intron 466, lncRNA 297, TEC 34 | 22:30004017:C:T in MTMR3, biotype protein_coding_CDS_not_defined: VEP `non_coding_transcript_exon_variant`, csq nothing |
| Transcript feature only VEP reports | 410 | VEP gives a splice term, csq gives none for that transcript | `splice_polypyrimidine_tract_variant` alone 369 and with `splice_region_variant` 12, `splice_region_variant` alone 20, `splice_donor_region_variant` 5, `splice_acceptor_variant` 2, `splice_donor_5th_base_variant` 2 | 22:30002869:C:G in ENST00000323630 (MTMR3): VEP `splice_polypyrimidine_tract_variant`, csq nothing |
| Feature only csq reports | 801 (236 transcript, 565 gene and biotype) | csq gives `3_prime_utr` (131), `missense` (53), `synonymous` (37) and others on a transcript, or `intron` on a gene; VEP gives nothing | **All in two genes without a symbol, ENSG00000249590 and ENSG00000248751** | 22:30285246:C:A in ENST00000330168 (ENSG00000248751): csq `3_prime_utr`, VEP nothing |
| csq has more terms on one transcript | 1 | csq `frameshift` and `stop_retained`, VEP `stop_retained` | MTFP1 | 22:30428672:T:TA in ENST00000355143 |

What can and cannot be said about the causes:

- **`non_coding` against `intron` is a difference in what the terms cover.** In all 4,163 features the gene is non-coding (lncRNA, retained intron, processed pseudogene) and VEP's only term is `intron_variant`. That fits csq using `non_coding` for a variant anywhere in a non-coding transcript, introns included, while VEP separates exon and intron. The data does not prove it, and I did not read csq's source. My mapping puts VEP's `non_coding_transcript_exon_variant` on `non_coding` and `intron_variant` on `intron`, as the Ensembl and bcftools term lists suggest; a different mapping would remove most of this category and was not allowed after the fact (ADR 0026).
- **The splice rows are the weak point of the mapping that the ADR predicted.** 381 of the 410 transcript features involve `splice_polypyrimidine_tract_variant` (369 with only that term), which reaches 17 bases into the intron, and I mapped it to csq's single `splice_region`. csq reports none of them. Without that mapping row these would be a coverage gap.
- **csq never writes two biotypes that VEP uses.** `protein_coding_CDS_not_defined` (526 transcripts in the pinned GFF3 of chromosome 22) and `TEC` (10) do not occur in csq's output at all, which fits 1,028 of the gene-level VEP-only features. For the 1,138 `protein_coding` ones, and for the `NMD`, `retained_intron` and `lncRNA` ones, I have no explanation.
- **The two unnamed genes** are in the GFF3 csq read and give csq consequences, but VEP's response has no transcript of theirs for these variants. Both tools use release 116, so I cannot say why. I did not query Ensembl further.

## Runtime and memory

Source: [`runtime.tsv`](../../evaluation/variant_pipeline/v1/runtime.tsv) and [`runtime_environment.json`](../../evaluation/variant_pipeline/v1/runtime_environment.json), written by `measure_runtime.py`. Each run is `snakemake --sdm conda --cores 2` on a new results folder, wrapped in GNU `/usr/bin/time -v`, in a clone in the WSL file system (ext family, not `/mnt/c`; ADR 0025) with the rule environments already built. The fixture was run 5 times and the full region 3 times, one after the other, on 2026-12-15, exit status 0 each time.

| | Fixture (282 records, 7 samples) | Full region (10,789 records, 3,202 samples) |
|---|---|---|
| Wall time, range (median) | 11.9 to 14.3 s (13.1 s) | 55.9 to 59.2 s (56.2 s) |
| CPU time, user + system, range | 14.8 to 17.7 s | 70.4 to 74.3 s |
| Largest single process (`time -v`) | 88,736 to 89,076 kB | 88,812 to 88,964 kB |
| Sampled peak of the whole process tree (PSS) | 187,911 to 194,033 kB | 193,327 to 194,080 kB |
| Sampled peak of one process (PSS) | 81,288 to 85,076 kB | 82,916 to 83,931 kB |

How to read it:

- **`time -v` reports the largest single process, not the sum.** Snakemake, `bcftools` and Python run as separate processes. The second memory row is a sum over the process tree from `/proc` every 0.2 s (proportional set size: shared pages counted once). It can miss a short peak, so it is a lower bound of the real peak, and it is the figure to use for "how much memory does the whole run need": about 190 MB.
- **Memory did not grow between the two cases**, although the full region has 38 times the records and 457 times the sample columns. It does not tell which process is the largest. A fixed size across the two inputs says that the largest process is not one whose size follows the input, which is consistent with Snakemake itself, but I did not check that. Two sizes do not make a scaling law.
- **Time grew 4.3 times for 38 times the records.** Much of a fixture run is fixed cost: starting Snakemake and activating the rule environments.
- This machine: Intel Core i5-10210U, 8 logical CPUs, 8.0 GB memory visible to WSL2, kernel 6.18.58.1-microsoft-standard-WSL2, Snakemake 9.27.2. It is uneven: one earlier fixture run from `/mnt/c` took 738 s (task 3.6, `PROGRESS.md`), and the first full run of this session, before the repeats and not in the file, took 167 s against 56 to 59 s for the three above. The ranges are what this machine did on 2026-12-15, not a benchmark.

## Limitations

- **One window of one chromosome**, 500 kb with 13 coding genes. The figures do not say how csq and VEP agree elsewhere in the genome.
- **Two tools on one release agree or differ; neither is a truth.** Both could share a wrong gene model, and every disagreement above may be VEP's difference as easily as csq's.
- **The term mapping is my judgement.** The csq manual lists 21 names and gives no definitions; pairs were matched on name and on Ensembl's description of the VEP term. The three splice sub-terms and the `non_coding` and `intron` pair carry most of the disagreement and depend on it. A second reader might map differently.
- **csq's manual is incomplete.** csq also writes `NMD_transcript`, which is not in its list, and prints `intron` and `non_coding` without a transcript. Both were found in csq's own output before any VEP response existed and are recorded in ADR 0026, amendment 1. The biotype `nonsense_mediated_decay` is printed `NMD` by csq; the match applies that one alias. A biotype spelled differently elsewhere would show as a one-sided feature.
- **Causes are not established** for the protein_coding gene-level differences or for the two genes only csq annotates. They are measured, not explained.
- **After seeing the headline figures I added** the breakdown by biotype, gene and VEP term (columns `vep_terms_raw` and `summary.json["breakdown"]`). The headline numbers were checked identical before and after. The mapping, the pipeline and the config were not changed.
- **VEP defaults.** Parameters were left at the server's defaults (including upstream and downstream distance and transcript sets); I did not test other settings.
- **Not compared:** SIFT, PolyPhen, regulatory or motif terms beyond counting them, HGVS strings, amino-acid changes, and structural variants (csq does not support them; 16 were set aside).
- **Reproducibility.** The snapshot is committed, so the comparison reruns without the network. The VEP server itself would give a different answer after the next Ensembl release, which is why the manifest records the release.

## How to reproduce

In WSL2 (see [the pipeline README](../../pipelines/variant_annotation/windows-wsl2.md)), in a clone in the Linux file system, with the Snakemake environment on PATH and the inputs downloaded:

```bash
# 1. The full-region run (downloads: pipelines/variant_annotation/README.md)
snakemake --snakefile pipelines/variant_annotation/workflow/Snakefile \
  --directory pipelines/variant_annotation --sdm conda --cores 2
RESULTS=pipelines/variant_annotation/results/chr22_30000000_30500000

# 2. The comparison from the committed snapshot (no network)
python pipelines/variant_annotation/workflow/scripts/compare_consequences.py \
  --annotated $RESULTS/annotated/annotated.vcf.gz \
  --snapshot evaluation/variant_pipeline/v1/vep_snapshot --out evaluation/variant_pipeline/v1 \
  --fixture-vcf tests/fixtures/variants/chr22_30300000_30399999.7samples.vcf

# 3. Runtime and memory
python pipelines/variant_annotation/workflow/scripts/measure_runtime.py \
  --case fixture --repeats 5 --out evaluation/variant_pipeline/v1/runtime.tsv
python pipelines/variant_annotation/workflow/scripts/measure_runtime.py \
  --case full --repeats 3 --out evaluation/variant_pipeline/v1/runtime.tsv
```

Step 2 gives byte-identical files when the annotated VCF has the same content hash (`inputs` in `summary.json`). A new snapshot is `vep_snapshot.py` (step 1 of the [README section](../../pipelines/variant_annotation/README.md#reference-comparison-task-37)); it stops if Ensembl is not on release 116. The tests (`pytest tests/unit/test_variant_*`) need no network and no pipeline run.
