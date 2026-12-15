# ADR 0026: Reference comparison with Ensembl VEP: variant set, units and term mapping

- Status: accepted
- Date: 2026-12-15
- Task: 3.7

## Context

Plan section 7.4 asks for "annotation coverage and agreement with Ensembl's published consequences for a documented variant set", and for runtime and memory on the fixture and on the full bounded dataset. ADR 0022 chose `bcftools csq` for annotation so that this comparison is between two tools on one Ensembl release, and left three choices to this task: which variants, how a comparison is counted, and how VEP's terms map to csq's. They are fixed here, **before any VEP response was fetched**, and are not changed afterwards to improve agreement. A mistake found later is added to the evaluation page as an erratum; the mapping and the numbers are not edited.

## Decision

### 1. The variant set

**The filtered, non-structural records of the full region chr22:30,000,000-30,500,000**, deduplicated by (CHROM, POS, REF, ALT): 10,773 records (10,789 in the region, 16 set aside as structural variants by the pipeline's filter, 0 duplicate keys; counted on the downloaded file on 2026-12-15, to be recomputed from the pipeline's `filtered.vcf.gz`). 9,242 are SNVs and 1,531 are indels.

- **Why this set.** It is what the pipeline annotates, it contains every gene of the region (13 coding genes, ADR 0011) and the indels, and it is small: 54 VEP requests. A hand-picked set (for example only coding variants) would measure the picking.
- **Why not the structural variants.** csq does not support symbolic alleles (ADR 0022) and the pipeline sets them aside, so they have no csq answer to compare. They are not sent to VEP.
- **The CI fixture window** (chr22:30,300,000-30,399,999, 277 filtered records, a 100 kb window; the 135 kb in ADR 0022 is the cut of the reference) is reported as a **subset** of the same comparison, selected by key. csq's local mode ignores genotypes, so a record's annotation does not depend on which samples are in the file; the comparison checks this by also annotating the fixture and requiring the same consequences for those 277 keys.
- **What goes to Ensembl.** Only CHROM, POS, REF and ALT of each variant. No sample, genotype, identifier or allele frequency.

### 2. The unit of comparison (amended: see Amendment 1)

Both tools report a consequence **per transcript**, with the Ensembl transcript id, so the transcript is the natural unit. Three levels are reported, each with its denominator:

| Level | Counted | Agreement means |
|---|---|---|
| Variant × transcript (primary) | each pair (variant, transcript) for which **both** tools give at least one mapped term | The two sets of mapped csq terms are equal |
| Transcript presence | each pair for which **either** tool gives at least one mapped term | Both tools report the transcript |
| Variant (secondary) | each variant for which either tool gives a mapped term on some transcript | The unions of mapped terms over all transcripts are equal |

- **Several terms for one entry** (`a&b`, in both tools) and **several entries for one pair** are collapsed into one set of terms per pair. The number of pairs for which an entry was collapsed is reported.
- Transcript ids are compared without a version suffix.
- A pair with only gap terms or modifiers in one tool counts as "no mapped term" for that tool.
- A variant that neither tool places on any transcript is **concordant absence**: counted and shown, but in no agreement denominator, because it says nothing about the terms.

### 3. Coverage and gaps

Per tool, with 10,773 as the denominator:

1. variants with any consequence at all (for VEP this is trivially all, since it returns at least an intergenic term; shown so that nobody has to wonder);
2. variants with a **mapped** transcript consequence (the fair coverage figure);
3. variants for which the other tool, and only that tool, gives a mapped consequence.

Terms csq cannot produce (upstream, downstream, intergenic, regulatory, motif, transcript ablation or amplification, feature truncation) are a **coverage gap**: counted per term, never a disagreement. VEP terms that describe the transcript and not the consequence (NMD, non-coding or coding transcript, sequence variant) are counted and set aside. A VEP term that is in neither list is `unknown`: counted and reported, so a new term in a later release cannot vanish.

### 4. The term mapping (amended: see Amendment 1)

Written in `consequence_mapping.py`, from the 41 terms of the Ensembl release 116 table and the 21 names of the bcftools 1.25 manual, both read on 2026-12-15:

| VEP term | csq term |
|---|---|
| `splice_acceptor_variant`, `splice_donor_variant` | `splice_acceptor`, `splice_donor` |
| `stop_gained`, `stop_lost`, `start_lost` | the same name |
| `frameshift_variant` | `frameshift` |
| `inframe_insertion`, `inframe_deletion`, `feature_elongation` | the same name |
| `missense_variant`, `synonymous_variant` | `missense`, `synonymous` |
| `protein_altering_variant` | `inframe_altering` |
| `splice_region_variant`, `splice_donor_5th_base_variant`, `splice_donor_region_variant`, `splice_polypyrimidine_tract_variant` | `splice_region` |
| `start_retained_variant`, `stop_retained_variant` | `start_retained`, `stop_retained` |
| `coding_sequence_variant`, `incomplete_terminal_codon_variant` | `coding_sequence` |
| `non_coding_transcript_exon_variant`, `mature_miRNA_variant` | `non_coding` |
| `5_prime_UTR_variant`, `3_prime_UTR_variant`, `intron_variant` | `5_prime_utr`, `3_prime_utr`, `intron` |
| Gap: `upstream_gene_variant`, `downstream_gene_variant`, `intergenic_variant`, `regulatory_region_*`, `TF_binding_site_variant`, `TFBS_*`, `transcript_ablation`, `transcript_amplification`, `feature_truncation` | none |
| Modifier: `NMD_transcript_variant`, `non_coding_transcript_variant`, `coding_transcript_variant`, `sequence_variant` | none |

**What this rests on, and where it is weak.** The csq manual lists names and no definitions, so each pair is matched on its name and on Ensembl's description of the VEP term: a judgement. Three rows are the weakest. (a) The three newer splice sub-terms fall into csq's single `splice_region`, whose extent I did not read; the polypyrimidine tract reaches 17 bases into the intron, so differences there are likely and are reported as disagreements, not hidden. (b) `protein_altering_variant` to `inframe_altering` rests on the names. (c) `incomplete_terminal_codon_variant` to `coding_sequence` rests on VEP describing it as an incompletely annotated transcript. csq's own `intergenic` is in the manual's list but the pipeline gives records outside every transcript no entry; if csq writes one, it is counted and takes part in no transcript comparison.

### 5. The VEP snapshot

- **Request.** One POST per 200 variants to `https://rest.ensembl.org/vep/homo_sapiens/region`, each variant as a VCF-style line (`22 POS . REF ALT . . .`), so that VEP itself normalises indels. The contig is sent as `22`.
- **Parameters** are recorded in the manifest, with Ensembl release and software versions read before and after the calls. VEP REST has no release parameter (ADR 0022); if the release is not 116 at either reading, the fetch stops and the pins are not touched by this task.
- **Cache.** One file per request, named from a hash of the parameters and the variants, written atomically; a rerun skips files that exist. A manifest lists every file with its SHA-256.
- **Politeness.** One request a second at most (about 3,600 an hour against a published 55,000), `Retry-After` honoured on `429`, exponential back-off on `5xx` and timeouts, five attempts, then stop.
- **Size.** Responses are stored gzipped. If the whole snapshot is larger than 5 MB, a trimmed copy with only the compared fields is committed instead, and the page says so.
- **No dependency.** The standard library's `urllib` is enough. Tests use a fake transport.

## Amendment 1 (2026-12-15, before any VEP request was sent)

Running the pipeline on the full region (the step that produces the variant set) showed two properties of csq's *own* output that sections 2 and 4 did not allow for. No VEP response existed when this was written: the snapshot folder was empty. Counts are from `annotated.vcf.gz` of that run (24,961 BCSQ entries on 10,773 records).

1. **`intron` and `non_coding` entries have no transcript id.** csq prints them with gene and biotype only (`intron|MTMR3||protein_coding`: 10,700 and 4,611 entries). Every entry that has a transcript id carries another term, and none carries `intron` or `non_coding`. "Variant and transcript" therefore cannot be the unit for those two terms. **New unit: a feature**, which is the transcript for every term except these two and the (gene, biotype) pair for these two. VEP's transcript entries are turned into the same features: its terms other than `intron` and `non_coding` stay on the transcript; those two are grouped by (gene symbol, or gene id when there is no symbol, and biotype as csq prints it). Agreement is reported for each kind and for both together, each with its denominator. The variant-level view is unchanged.
2. **csq appends `NMD_transcript` to the terms of transcripts of biotype `NMD`** (for example `3_prime_utr&NMD_transcript`; 4,566 `intron` entries are on the NMD biotype). It is not among the 21 names of the manual. It is csq's counterpart of VEP's `NMD_transcript_variant`, so it is treated the same way: a transcript property, counted and set aside (`CSQ_MODIFIERS`). csq also prints the Ensembl biotype `nonsense_mediated_decay` as `NMD`; the matching of (gene, biotype) features applies that one alias (`BIOTYPE_ALIASES`). The other biotypes seen in csq's output (`protein_coding`, `lncRNA`, `retained_intron`, `processed_pseudogene`, `snRNA`, `miRNA`) are Ensembl's own names. A biotype whose spelling differs in a way not seen here will appear as a feature reported by one tool only; the evaluation page says if that happens.

The mapping table of section 4 is otherwise unchanged. This amendment changes how the comparison is counted because of what csq prints, not in response to any agreement figure.

## What agreement does and does not mean

Agreement here is agreement between two tools on one Ensembl release and one gene model set. It is not evidence that either is right: both could share a wrong transcript model, and a disagreement may be VEP's error as easily as csq's. The numbers describe 10,773 variants of one 500 kb window of chromosome 22 and do not generalise to the genome. Consequences are predictions from gene models, for research and education; nothing here is clinical decision support, and no pathogenicity score (SIFT, PolyPhen, CADD) is compared.

## Alternatives not taken

- **Compare only the most severe consequence per variant.** Simpler, but it hides which transcript was meant and rewards agreeing on the easy one. Transcript level is reported; variant level is secondary.
- **Compare VEP's `--pick` or canonical transcript only.** Needs a choice of canonical transcript that csq does not make.
- **Hand-pick the variants** to annotated regions. Would measure the picking.
- **A rule in the DAG.** It would need the network and change the pipeline's outputs and hashes; the comparison is a separate step run on the pipeline's outputs.

## Consequences

- No config, fixture or rule output changes: the 15 hashes in `expected_outputs.sha256` stay.
- The comparison needs the full-region annotated VCF, which is not committed (it is a pipeline result, below `data/raw/` and `results/`). The comparison script reads it and the committed snapshot; the committed results record the SHA-256 of the annotated VCF's content that they came from.

## Sources

- Ensembl, "Predicted data" (consequence table, release 116 archive): https://www.ensembl.org/info/genome/variation/prediction/predicted_data.html, read 2026-12-15.
- bcftools 1.25 manual, section `csq`, "Supported consequence types": https://samtools.github.io/bcftools/bcftools.html, read 2026-12-15.
- VEP region POST: https://rest.ensembl.org/documentation/info/vep_region_post (ADR 0022, E3).
- Danecek and McCarthy, *Bioinformatics* 33(13):2037-2039, 2017 (PMID 28205675).
