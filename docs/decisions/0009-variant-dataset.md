# ADR 0009: Variant dataset for Track C

- Status: proposed
- Date: 2026-12-03
- Task: 3.1

## Context

Track C (plan section 7) needs one public variant dataset. Section 7.3 lists three candidates and four criteria: fully open access, documented, small enough for a CI fixture, and annotatable with Ensembl resources. The pipeline also has to validate sample metadata (7.2) and record an accession, version, checksum and retrieval date in its provenance manifest.

All facts below were checked on 2026-12-03 against the official source given in brackets, numbered as in the Sources list. File sizes come from the official server's directory listings. Header facts (VCF version, chromosome names, sample count) come from reading only the first few hundred kilobytes of each file. Nothing was saved to the repository. A fact that could not be confirmed from an official source is marked **unverified**.

## Candidates compared

| | 1000 Genomes, GRCh38 high-coverage panel (NYGC) | GIAB HG001 v4.2.1 | Arabidopsis 1001 Genomes v3.1 |
|---|---|---|---|
| File | `1kGP_high_coverage_Illumina.chr22.filtered.SNV_INDEL_SV_phased_panel.vcf.gz`, one file per chromosome [S5] | `HG001_GRCh38_1_22_v4.2.1_benchmark.vcf.gz` plus `.bed` of benchmark regions [S9] | `1001genomes_snp-short-indel_only_ACGTN.vcf.gz`, one genome-wide file [S13] |
| Format | VCFv4.2, contigs named `chr22` [S5] | VCFv4.2, contigs named `chr1`… [S9] | VCFv4.1, no `##contig` lines in the header [S13] |
| Genome build | GRCh38 (contig lengths match GRCh38 [S5]) | GRCh38, `human_GRCh38_no_alt_analysis_set` [S9]; a GRCh37 version also exists [S8] | TAIR10 per Ensembl [S18]; the VCF header does not name a build (**unverified** from the provider) |
| Samples | 3202 in the VCF header [S5] | 1 (`HG001`) [S9] | 1135 in the VCF header, numeric accession IDs [S13] |
| Sample metadata | `20130606_g1k_3202_samples_ped_population.txt`: family, father, mother, sex, population, superpopulation. Its 3202 IDs match the VCF header exactly [S6] | None needed (one sample). IDs at NIST, Coriell, PGP and NCBI are in a table the README links to [S10] | An accessions table exists on the site [S12]; its columns were not checked (**unverified**) |
| Size | chr22: 425 MB, index 37 KB [S5] | VCF 120 MB, BED 15 MB, index 1.5 MB [S9] | 18 GB (a 132 GB variant with reference calls also exists) [S13] |
| Region subset without full download | Yes: tabix `.tbi` for each file [S5]; IGSR documents remote `tabix -h <url> <region>` [S3] | Yes: `.tbi` provided [S9] | No: only a `.vcfidx` (not a tabix index) is published [S13]. The file is bgzip-compressed (BGZF header bytes seen), so a local tabix index could be built, but only after an 18 GB download |
| Checksums | MD5 manifest `20220804_manifest.txt`, e.g. chr22 VCF `a2653cc7a1c8d03a96ca4f14d0fabdd2` [S7] | `md5.in` in the release folder [S8] | One `.md5` file per VCF [S13] |
| Access terms | Open. "Data from the 1000 Genomes Project is now available without embargo" [S1]; "IGSR provides open data" [S2]. Cite as the data reuse statement says, which points to the Byrska-Bishop et al. bioRxiv preprint [S4] | NIST works are "not subject to copyright protection in the United States", with a royalty-free worldwide grant where NIST holds foreign copyright [S11]. That the GIAB release folder falls under this NIST-wide statement is my reading, not stated in the README (**unverified**). README asks users to cite the benchmark papers [S10] | Restricted. Users "agree not to publish any articles containing analyses ... on a whole genome or chromosome scale prior to publication by MPI", and "the data should not be redistributed or repackaged without permission from MPI" while in the waiting period [S14]. Whether that period has ended is not stated on the page (**unverified**) |
| Ensembl annotation | Ensembl REST serves GRCh38.p14 at release 116 [S15, S16]. A test VEP call for `chr22:10516173 G` returned a consequence, and so did the same call written as `22` [S17] | Same as 1000 Genomes (same build and naming) | Ensembl REST knows `arabidopsis_thaliana` as TAIR10 [S18]. A test VEP call returned consequences in about 26 s [S19] |
| Intended use | Population reference panel | Benchmark for small-variant call accuracy, to be used with the BED of confident regions [S10] | Population genomics of *A. thaliana* |

Other 1000 Genomes call sets checked:

- **Phase 3 on GRCh37** (`release/20130502`): chr22 is 196 MB with tabix indexes, and 2504 samples in the `.panel` file [S20]. It was released on the older build, so annotation would need the GRCh37 REST server (`grch37.rest.ensembl.org`, GRCh37.p13 [S15]). The known-issues README still says the callset "should therefore not be considered final" [S21].
- **2019 GRCh38 biallelic SNV and INDEL set**: chr22 is 177 MB with an index, and the header has 2548 samples [S22]. 45 of these samples are not in the 3202-sample metadata table [S6], so sample metadata validation would have gaps. Its README title says "N=5248", which does not match the 2548 samples in the header [S23].

## Decision

**Use the 1000 Genomes 30x high-coverage phased panel on GRCh38 (NYGC, IGSR collection `1000G_2504_high_coverage`, folder `working/20220422_3202_phased_SNV_INDEL_SV`), restricted to one region of chr22.** Task 3.2 picks the exact region, records the URL, MD5 and retrieval date, and cuts the tiny CI fixture from it.

Reasons, against the plan's criteria:

1. **Open access.** IGSR states the data are without embargo and open [S1, S2]. No application and no login are needed: every listing in this ADR was read anonymously over HTTPS.
2. **Documented metadata that the pipeline can validate.** A table with sex, population and family IDs matches the VCF samples one to one [S6]. Track A's "validate sample metadata" step has something real to check, including trios (the table has father and mother columns).
3. **Small without a bulk download.** Per-file tabix indexes [S5] mean `bcftools view -r chr22:start-end <https url>` reads only the bytes for that region. The repository never stores more than the fixture.
4. **Annotatable on the current Ensembl build.** GRCh38 is the default on `rest.ensembl.org` at release 116 [S15, S16], and the VCF's `chr22` naming was accepted by the VEP endpoint [S17].
5. **A link to a benchmark later.** HG001 is NA12878, which is one of the 3202 samples [S5, S10]. A later task can compare our NA12878 calls in the region with the GIAB benchmark, without changing datasets.

## Why not the others

- **GIAB HG001:** well documented and cleanly licensed, but a single sample. There is no population or sample metadata to validate, and the files are built to measure calling accuracy, not to serve as a variant set for annotation. It stays as a possible truth set for the later comparison above.
- **Arabidopsis 1001 Genomes:** the policy restricts redistribution and genome-scale publication while in the waiting period, and its current status is unverified [S14]. That is a problem for committing a fixture cut from it. It also has no tabix index, so even a small region means downloading 18 GB first [S13].

## Trade-offs and known limitations

- The chosen files are in a folder named `working/`, not `release/` [S5]. A file there could change. The MD5 recorded in 3.2 will detect that, and the provenance manifest will carry the full URL.
- The file name says it contains SNVs, indels **and SVs** [S5]. The filtering config in 3.3 has to drop or set aside structural variants before annotation. Whether the file contains multi-allelic records was not checked (**unverified**).
- The VCF is about 2.4 times the size of the phase 3 chr22 file (425 MB vs 196 MB [S5, S20]). This only matters if someone downloads the whole chromosome, which the plan avoids.
- The data reuse statement points to a preprint as the marker paper [S4]. Whether a peer-reviewed version is the citation IGSR now prefers was not checked (**unverified**). Task 3.2 should look at the IGSR data portal entry for the collection.
- The README for this call set is a PDF (`README_1kGP_phased_panel_110722.pdf`) and was not read in this task. Task 3.2 should read it before choosing filters.
- The fixture will contain real genotypes of public reference samples. These are open, consented data published for reuse [S1, S4]. They are still not synthetic, so the fixture's README must say where they came from.
- Ensembl REST allows 55,000 requests per hour, about 15 per second, and returns `429` with `Retry-After` when exceeded [S24]. The VEP POST endpoint accepts at most 200 variants per request [S25]. Task 3.4 has to design caching and batching around both.

## Not decided here

The exact region, the VEP REST route versus `bcftools csq`, the fixture size, the CI download step. These belong to tasks 3.2 to 3.4.

## Sources

All retrieved 2026-12-03. Pages were read directly over HTTPS unless marked otherwise.

- S1. IGSR data disclaimer: https://www.internationalgenome.org/IGSR_disclaimer/
- S2. IGSR data page: https://www.internationalgenome.org/data/
- S3. IGSR FAQ, region sub-sections with tabix: https://www.internationalgenome.org/faq/how-do-i-get-a-genomic-region-sub-section-of-your-files/
- S4. High-coverage data reuse README: https://ftp.1000genomes.ebi.ac.uk/vol1/ftp/data_collections/1000G_2504_high_coverage/20200526_1000G_2504plus698_high_cov_data_reuse_README.txt
- S5. High-coverage phased panel folder and chr22 VCF header: https://ftp.1000genomes.ebi.ac.uk/vol1/ftp/data_collections/1000G_2504_high_coverage/working/20220422_3202_phased_SNV_INDEL_SV/
- S6. 3202-sample metadata table: https://ftp.1000genomes.ebi.ac.uk/vol1/ftp/data_collections/1000G_2504_high_coverage/20130606_g1k_3202_samples_ped_population.txt
- S7. MD5 manifest: https://ftp.1000genomes.ebi.ac.uk/vol1/ftp/data_collections/1000G_2504_high_coverage/working/20220422_3202_phased_SNV_INDEL_SV/20220804_manifest.txt
- S8. GIAB HG001 release folder (`latest` is v4.2.1): https://ftp-trace.ncbi.nlm.nih.gov/ReferenceSamples/giab/release/NA12878_HG001/latest/
- S9. GIAB HG001 GRCh38 folder and VCF header: https://ftp-trace.ncbi.nlm.nih.gov/ReferenceSamples/giab/release/NA12878_HG001/latest/GRCh38/
- S10. GIAB v4.2.1 README: https://ftp-trace.ncbi.nlm.nih.gov/ReferenceSamples/giab/release/NA12878_HG001/latest/README_v4.2.1.txt
- S11. NIST copyright and licensing statement (redirected from https://www.nist.gov/open/license): https://www.nist.gov/open/copyright-fair-use-and-licensing-statements-srd-data-software-and-technical-series-publications
- S12. 1001 Genomes accessions page link, from the home page: https://1001genomes.org/
- S13. 1001 Genomes v3.1 release folder, README and VCF header: https://1001genomes.org/data/GMI-MPI/releases/v3.1/
- S14. 1001 Genomes data usage policy: https://1001genomes.org/policy/
- S15. Ensembl REST assembly info, GRCh38 and GRCh37: https://rest.ensembl.org/info/assembly/homo_sapiens and https://grch37.rest.ensembl.org/info/assembly/homo_sapiens
- S16. Ensembl REST release: https://rest.ensembl.org/info/data/ (returned release 116)
- S17. VEP test calls: https://rest.ensembl.org/vep/homo_sapiens/region/chr22:10516173-10516173:1/G and the same with `22:`
- S18. Ensembl REST assembly info, Arabidopsis: https://rest.ensembl.org/info/assembly/arabidopsis_thaliana
- S19. VEP test call, Arabidopsis: https://rest.ensembl.org/vep/arabidopsis_thaliana/region/1:10000-10000:1/A
- S20. 1000 Genomes phase 3 release folder and `.panel` file: https://ftp.1000genomes.ebi.ac.uk/vol1/ftp/release/20130502/
- S21. Phase 3 known issues: https://ftp.1000genomes.ebi.ac.uk/vol1/ftp/release/20130502/README_known_issues_20200731
- S22. 2019 GRCh38 biallelic SNV and INDEL folder and chr22 header: https://ftp.1000genomes.ebi.ac.uk/vol1/ftp/data_collections/1000_genomes_project/release/20190312_biallelic_SNV_and_INDEL/
- S23. 2019 set README: https://ftp.1000genomes.ebi.ac.uk/vol1/ftp/data_collections/1000_genomes_project/release/20190312_biallelic_SNV_and_INDEL/20190312_biallelic_SNV_and_INDEL_README.txt
- S24. Ensembl REST rate limits: https://github.com/Ensembl/ensembl-rest/wiki/Rate-Limits (the same limits were seen in live `X-RateLimit-*` response headers)
- S25. VEP region POST documentation: https://rest.ensembl.org/documentation/info/vep_region_post
