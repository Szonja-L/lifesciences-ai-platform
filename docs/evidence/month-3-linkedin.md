I built a variant annotation pipeline in Snakemake and compared it with Ensembl's own annotation service.

It validates a VCF, collects QC statistics, filters from a versioned config, predicts consequences with bcftools csq on Ensembl release 116, and writes summary tables, an HTML report and a provenance manifest with tool versions and input hashes. A small public extract runs in GitHub Actions, where 15 output hashes are compared on every change. Public 1000 Genomes data only, for research and education.

One measured result: on 10,773 variants in a 500 kb region of chromosome 22, the two tools gave identical terms for 9,364 of 9,365 transcript features. For gene-level features it was 10,464 of 14,746 (71.0%), mostly because they use different words for non-coding genes.

That is agreement between two tools on one release, not proof that either is right. I fixed the term mapping before reading any answer from Ensembl, and I counted terms csq cannot produce, such as upstream and downstream, as a coverage gap and not as disagreement.

A full-region run took 56 to 59 seconds on my development machine under WSL2 (3 runs).

Next: back to reading scientific papers into structured fields.

#bioinformatics #snakemake #genomics
