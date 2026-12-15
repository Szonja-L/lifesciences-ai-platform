# Variant fixture

**These are real, public genotypes from the 1000 Genomes Project, not synthetic data.**
They are openly published for reuse. For research and education only: nothing here is
clinical information about anyone.

## Files

| File | Contents | SHA-256 |
|---|---|---|
| `chr22_30300000_30399999.7samples.vcf` | 282 records, 7 samples, GRCh38 | `00bba610aa9ed44e7a23fc6ee88dfd92bfb5fd4068c91f291622373adbd2fba6` |
| `7samples_ped_population.txt` | Family, parents, sex and population of the 7 samples | `9060c2056b56cedcce11ae67852961128cca6eac4e8553d9a4383630025b4c5f` |

`reference/` holds the reference that CI annotates them with (section "Annotation
reference" below).

`expected_outputs.sha256` lists content hashes of the pipeline's outputs for these files
and the committed config; see
[the pipeline README](../../../pipelines/variant_annotation/README.md).

## Source

- Collection: `1000G_2504_high_coverage` (IGSR), folder
  `working/20220422_3202_phased_SNV_INDEL_SV`.
- Parent file: `1kGP_high_coverage_Illumina.chr22.filtered.SNV_INDEL_SV_phased_panel.vcf.gz`,
  445,701,977 bytes.
- Parent file MD5: `a2653cc7a1c8d03a96ca4f14d0fabdd2`, as listed in the provider's
  `20220804_manifest.txt`. It was **not** recomputed: only a region was fetched. The
  parent's tabix index was downloaded whole and matched its listed MD5
  (`33a3d517ba4d93fe40fd6db4b78329a7`).
- URL:
  https://ftp.1000genomes.ebi.ac.uk/vol1/ftp/data_collections/1000G_2504_high_coverage/working/20220422_3202_phased_SNV_INDEL_SV/1kGP_high_coverage_Illumina.chr22.filtered.SNV_INDEL_SV_phased_panel.vcf.gz
- Sample table: `20130606_g1k_3202_samples_ped_population.txt` in the collection folder,
  SHA-256 `4e164b717433fc9bfc16e29b20e5b4659b4216185b3275322d421fe3d323c132`.
- Retrieved: 2026-12-03 20:46 UTC.
- Intermediate region `chr22:30000000-30500000`: 10,789 records, 3202 samples, SHA-256
  of the decompressed VCF
  `3269182e3cbf7077ed46789d4f9b6b9061032c7a6eb0c12a38511dd84722ab8c`.
- Tools: bcftools 1.25, htslib 1.25 (Ubuntu 24.04 under WSL2).
- Cite: Byrska-Bishop et al., *Cell*, 2022 (PMID 36055201). Data reuse terms:
  https://ftp.1000genomes.ebi.ac.uk/vol1/ftp/data_collections/1000G_2504_high_coverage/20200526_1000G_2504plus698_high_cov_data_reuse_README.txt

## How it was made

From the repository root, in the environment of
`pipelines/variant_annotation/workflow/envs/download.yaml`:

```bash
python pipelines/variant_annotation/workflow/scripts/download_region.py

R=data/raw/variants/chr22_30000000_30500000
F=tests/fixtures/variants
SAMPLES=NA12878,NA12891,NA12892,HG01879,HG00551,HG00403,HG01583

bcftools view --no-version --targets chr22:30300000-30399999 --targets-overlap pos \
    --samples "$SAMPLES" --no-update --output-type u $R/chr22_30000000_30500000.vcf.gz |
  bcftools view --no-version --include 'GT="alt" || INFO/SVTYPE!="."' \
    --output-type v --output $F/chr22_30300000_30399999.7samples.vcf

awk -v ids="$SAMPLES" 'BEGIN { split(ids, a, ","); for (i in a) keep[a[i]] = 1 } NR == 1 || ($2 in keep)' \
    $R/20130606_g1k_3202_samples_ped_population.txt > $F/7samples_ped_population.txt
```

bcftools warns that `AC should be declared as Number=A`. That is how the provider's
header declares it; the header is left as published.

## What was selected, and why

- **Window** `chr22:30300000-30399999`: inside the configured region, with coding genes
  (SF3A1, TBC1D10A, RNF215, CCDC157, SEC14L2 among them).
- **Seven samples, not 3202:** the NA12878 trio (NA12878 with parents NA12891 and
  NA12892; NA12878 is also GIAB's HG001) and one sample from each other superpopulation:
  HG01879 (AFR), HG00551 (AMR), HG00403 (EAS), HG01583 (SAS). All samples would add
  megabytes of genotype columns without testing more.
- **Records:** those where at least one of the seven carries an ALT allele, plus every
  structural variant in the window.

## What is in it

- 5 structural variants (3 `DEL`, 1 `INS:ME:ALU`, 1 `DUP`). Only the deletion at
  30341526 is carried by one of the seven samples.
- 66 other records that are not single-nucleotide variants.
- 15 positions with more than one row (multiallelic sites, split by the provider).
- FILTER is `.` everywhere; the only genotype field is `GT`.

**INFO is as published.** `AC`, `AN`, `AF` and the population fields describe the full
3202-sample panel, not these seven samples. Do not check them against the genotypes in
this file.

## Rules

Do not edit these files by hand. To change them, rerun the commands, update the
checksums above, update `tests/unit/test_variant_fixture.py`, and rewrite
`expected_outputs.sha256` from a fresh pipeline run.

## Annotation reference

**Derived, not a real genome sequence.** Cut from Ensembl release 116 so that CI can run
`bcftools csq` without the network ([ADR 0022](../../../docs/decisions/0022-variant-annotation-tool.md)).
Ensembl "imposes no restrictions on access to, or use of, the data".

| File | Contents | SHA-256 |
|---|---|---|
| `reference/Homo_sapiens.GRCh38.dna.chromosome.22.fixture.fa.gz` | chr22 at its full GRCh38 length (50,818,468 bp); bases outside 30,290,990-30,426,303 replaced by N; gzip | `b54e3956cddfbbf1c56107d1dc49e4c526154a796f92ab06c59369e485b48cbb` |
| `reference/Homo_sapiens.GRCh38.116.chromosome.22.fixture.gff3` | Header, chromosome row and the 1,428 rows of the five genes that overlap the window (TBC1D10A, SF3A1, CCDC157, RNF215, SEC14L2) | `445228e9e4b1fc80cf2e0f9c3b1f07c55717366ea9a88f94082e70a994ad1be5` |

Source files, as pinned in `config/config.yaml` and fetched on 2026-12-15 with
`download_reference.py`:

- https://ftp.ensembl.org/pub/release-116/fasta/homo_sapiens/dna/Homo_sapiens.GRCh38.dna.chromosome.22.fa.gz,
  SHA-256 `974f97ac8ef7ffae971b63b47608feda327403be40c27e391ee4a1a78b800df5`
- https://ftp.ensembl.org/pub/release-116/gff3/homo_sapiens/Homo_sapiens.GRCh38.116.chromosome.22.gff3.gz,
  SHA-256 `5f7d3b2dc44a4fa77c0f395be359510a00490932fbcdda667f8da26a2d42a857`

Made with (from the repository root):

```bash
python pipelines/variant_annotation/workflow/scripts/download_reference.py
R=data/raw/reference/ensembl-116
python pipelines/variant_annotation/workflow/scripts/make_reference_fixture.py \
  --fasta $R/Homo_sapiens.GRCh38.dna.chromosome.22.fa.gz \
  --gff $R/Homo_sapiens.GRCh38.116.chromosome.22.gff3.gz \
  --window chr22:30300000-30399999 --margin 1000 --out-dir tests/fixtures/variants/reference
```

The cut keeps every gene overlapping the window whole, plus 1 kb on each side. On the
fixture VCF, `bcftools csq` 1.25 gave byte-identical output with this cut and with the
full release files (2026-12-15). Do not edit these files by hand; rerun the commands,
update the checksums above and rewrite `expected_outputs.sha256`.
