# ADR 0022: Variant annotation with bcftools csq against an Ensembl release

- Status: accepted
- Date: 2026-12-15
- Task: 3.4

## Context

Plan section 7.2 allows two routes for annotation: "Ensembl VEP REST with caching and rate limiting, or `bcftools csq` with a GFF". ADR 0009 left the choice to this task. The input is `filtered/filtered.vcf.gz` from task 3.3: GRCh38, contig `chr22`, one ALT per row, phased `GT` only, structural variants already set aside. The rule must run in CI's `pipeline` job, which has a five-minute limit (it took 92 s on `main` at 68a905e) and must not depend on the network. Task 3.7 will compare our consequences with "Ensembl's published consequences" (plan 7.4), and the hash comparison of 7.4 needs a rerun to give identical outputs.

Facts below were checked on 2026-12-15 against the sources at the end, or by running the commands named.

## Options compared

| | Ensembl VEP REST | bcftools csq with Ensembl FASTA and GFF3 |
|---|---|---|
| CI without network | Only by replaying committed responses; the real HTTP path is exercised by fakes alone | Fully offline: the real tool runs on a committed reference cut (below) |
| Reference comparison, task 3.7 | Circular: VEP's output compared with VEP's published consequences agrees by construction | Independent: a second tool on the same Ensembl release, so disagreements are tool differences, not data differences |
| Windows / WSL2 | Needs an HTTP client in a new environment and network from WSL | `bcftools` 1.25 is already in the rule environments; a one-off download of about 14 MB |
| Terms and limits | 55,000 requests per hour, `429` with `Retry-After` [E4]; at most 200 variants per POST and no parameter to choose a release [E3]. Retry, back-off and caching code to write and test | None at run time. Ensembl "imposes no restrictions on access to, or use of, the data" [E5] |
| Hash-identical rerun | Holds only from a cache. A fresh call returns whatever release the server has (116 today [E6]), and it cannot be pinned | Deterministic for the same FASTA, GFF3 and bcftools version; `--no-version` keeps the command line and paths out of the header |
| What it predicts | VEP's full set: regulatory, upstream/downstream, intergenic, plugins | Transcript consequences only: no SIFT/PolyPhen, no regulatory or upstream/downstream terms. Symbolic (structural) alleles are not supported [B1] |

## Decision

**`bcftools csq` 1.25 against the chromosome 22 DNA FASTA and GFF3 of Ensembl release 116**, in a new rule `annotate_variants` with its own environment.

- **Mode:** `--local-csq --samples -`: one record at a time, genotypes ignored. That is VEP's model, so task 3.7 compares like with like. csq's distinctive haplotype-aware mode (consecutive variants in one codon, which this phased data would allow) is left as a later option; the config accepts only `mode: local` for now.
- **Chromosome names:** the VCF says `chr22`, Ensembl says `22`. `--unify-chr-names chr,-,-` strips the prefix on the VCF side only; the output keeps `chr22`.
- **FASTA:** Ensembl publishes plain gzip, which htslib cannot index. The rule decompresses it into its staging folder, where csq writes the `.fai` itself.
- **Output:** `annotated/annotated.vcf.gz` with `INFO/BCSQ` (`consequence|gene|transcript|biotype|strand|amino_acid_change|dna_change`) and `annotated/annotation_report.json`: records with and without a consequence, records per consequence term and per gene, release, reference file names and hashes, and a research-only note. Both are in `expected_outputs.sha256`. Of the seven earlier hashes, six did not change; `filter_report.json` changed only because it records `config_version` (3.0.0 now): with 2.0.0 put back, it hashes to the old value.
- **Structural variants** stay in `structural.vcf.gz`, unannotated.
- **VEP REST** is still used, once, in task 3.7: a cached, committed snapshot of the documented comparison set (a few POSTs), with the release recorded. That is where caching and rate limiting belong.

### Getting the reference: `download_reference.py`

The config pins path, size, BSD `sum` and SHA-256 of both files. Ensembl's `CHECKSUMS` files list only BSD `sum` values (a 16-bit checksum and a block count) [E1, E2], which catch damage but not a deliberate change, so the SHA-256 of the copy retrieved on 2026-12-15 is pinned too. The script checks: listed sum equals the pin, server size equals the pin, then computed sum and SHA-256 of the downloaded bytes; it writes `provenance.json` last. It ran on 2026-12-15 in WSL2 in 67 s.

### CI: a cut of the reference, committed

`make_reference_fixture.py` cuts, from the downloaded files:

- the GFF3 rows of the five genes that overlap the fixture window (TBC1D10A, SF3A1, CCDC157, RNF215, SEC14L2), with all their transcripts, exons, CDS and UTRs: 1,436 lines, 228 KB, plain text;
- the chromosome at its real length (50,818,468 bp), with every base more than 1 kb outside those genes replaced by N: 195 KB gzipped. Coordinates stay real, so the same VCF and the same rule work on both.

On the fixture, 263 of the 277 filtered records get a consequence, in all five genes (13 missense, 5 synonymous, 2 splice region, 1 in-frame deletion; the rest intronic, UTR or non-coding). A full fixture run including building the new environment took 243 s in WSL2. On the fixture VCF, csq gave byte-identical output with the cut and with the full release files (checked with `cmp` on 2026-12-15). The cut is deterministic (gzip without a time stamp).

## Trade-offs and known limitations

- **The REF check is partial.** csq stops on a REF allele that differs from the FASTA, but only where it reads the sequence: with bases swapped across the window, the first error was at 30,304,618, not at the first record. It is a guard against the wrong build, not a full REF validation.
- **No SIFT, PolyPhen, regulatory, upstream/downstream or intergenic terms.** Records outside transcripts get no `BCSQ`. Task 3.7 has to map VEP terms to csq terms and report the ones csq does not produce as a coverage gap, not as disagreement.
- **Release drift.** VEP REST serves only the current release. If Ensembl publishes 117 before task 3.7 takes its snapshot, either the pins move to 117 (new `config_version`, new hashes) or 3.7 records the mismatch.
- **Only Ensembl GFF3** is accepted by csq; other annotation sources need conversion [B1].
- **CI cache.** A new environment file changes the cache key, so the first run of this change rebuilds every rule environment.
- **The fixture is derived data**, not a real genome: it is N outside 135 kb. Its README says so and how to rebuild it.
- **Not a clinical tool.** Consequences are predictions from gene models, for research and education. The report says so.
- **Erratum (task 3.7, 2026-12-15).** "Each affected transcript adds one `BCSQ` entry" is true only for the terms that have a transcript. csq prints `intron` and `non_coding` once per gene and biotype, without a transcript id, and appends `NMD_transcript` to terms on `NMD`-biotype transcripts (a term its manual does not list). Seen in the full-region output; ADR 0026, amendment 1.

## Dependencies

None in `pyproject.toml`. One conda file, `workflow/envs/annotate_variants.yaml`, with the same pins as the other rules (`bcftools` and `htslib` 1.25). The reference download uses the standard library.

## Citation

Ensembl asks users to "cite the most recent overview article and the Ensembl release you retrieved your data from" [E7]: Dyer et al., "Ensembl 2025", *Nucleic Acids Research* 53(D1):D948-D957, 2025 (PMID 39656687), and release 116. bcftools csq: Danecek and McCarthy, "BCFtools/csq: haplotype-aware variant consequences", *Bioinformatics* 33(13):2037-2039, 2017 (PMID 28205675, doi 10.1093/bioinformatics/btx100) [B2].

## Sources

All retrieved 2026-12-15.

- B1. `bcftools csq --help`, bcftools 1.25 (run locally), and https://samtools.github.io/bcftools/bcftools.html (section csq; read in part)
- B2. Europe PMC record for PMID 28205675: https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=EXT_ID:28205675%20AND%20SRC:MED&format=json
- E1. https://ftp.ensembl.org/pub/release-116/fasta/homo_sapiens/dna/ and its `CHECKSUMS` (`31309 11123 Homo_sapiens.GRCh38.dna.chromosome.22.fa.gz`)
- E2. https://ftp.ensembl.org/pub/release-116/gff3/homo_sapiens/ and its `CHECKSUMS` (`59078 2537 Homo_sapiens.GRCh38.116.chromosome.22.gff3.gz`)
- E3. https://rest.ensembl.org/documentation/info/vep_region_post (maximum POST size 200; no release parameter)
- E4. https://github.com/Ensembl/ensembl-rest/wiki/Rate-Limits (repository archived on 2026-10-16; the figures may be out of date)
- E5. https://www.ensembl.org/info/about/legal/disclaimer.html (redirects to https://jun2026.archive.ensembl.org/info/about/legal/disclaimer.html)
- E6. https://rest.ensembl.org/info/data/?content-type=application/json (`{"releases":[116]}`)
- E7. https://www.ensembl.org/info/about/publications.html (redirects to https://jun2026.archive.ensembl.org/info/about/publications.html)
