# CV bullets, month 3 (drafts)

- Built a variant QC and annotation pipeline in Snakemake (bcftools, one conda environment per rule, Jinja HTML report, provenance manifest) and compared its consequence calls with Ensembl VEP on 10,773 public variants; the tools gave identical terms for 9,364 of 9,365 transcript features and 10,464 of 14,746 (71.0%) gene-level features, with the term mapping and counting rules fixed before any VEP answer was read.
- Set up GitHub Actions to run the pipeline on a 282-record public extract and compare 15 output hashes, with each of the nine rules also run alone from its declared inputs; the pipeline job took 110 s against a 5-minute limit, and a full-region run of 10,789 records took 56 to 59 s under WSL2.

Evidence for each number: [month-3.md](month-3.md), "What was measured". These are drafts; the final wording is done in the Job Scout workspace. Project figures there must come from real data, which these do (public 1000 Genomes genotypes), but the 110 s is one CI run and the 56 to 59 s is three runs on one machine, so say "in one CI run" if space allows.
