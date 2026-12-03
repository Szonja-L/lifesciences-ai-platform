# ADR 0012: Corpus source, licence verification and file pinning

- Status: accepted
- Date: 2026-12-03
- Task: 2.1

## Context

Track B needs 40 to 50 CC BY papers on plant genomics or photosynthesis (PROJECT_PLAN.md section 6.2). Every later number (extraction F1, citation correctness, cost per document) is only meaningful if the same files can be fetched again, and every paper must really be reusable. Constraints: no PDF in git, no invented identifiers, tests without a network, and a topic that may still change after the mentor conversation.

PMC announced that its FTP article packages and OA Web Service would give way to the PMC Cloud Service in August 2026 ([NLM Technical Bulletin](https://www.nlm.nih.gov/pubs/techbull/jf26/jf26_Changes_to_PMC_ArtDsDistribServs_2026.html)).

## Decisions

**Source: the PMC Article Datasets bucket on AWS, over plain HTTPS.** It needs no account and no AWS SDK, and gives each article version a PDF, the publisher's JATS XML and a metadata record with a licence code and MD5 sums. Scraping publisher or PMC web pages would be brittle and against their terms; Europe PMC is used only to find candidates.

**The paper list is data.** `data/corpus/selection.csv` holds a PMC id and a topic label, nothing else. `scripts/build_corpus_manifest.py` derives every other field from the sources into `data/corpus/manifest.json`. Changing the topic means editing one CSV and rebuilding, with no code change.

**A licence is accepted only on positive, agreeing statements.** The publisher's XML must link CC BY (one version, no NC, ND or SA) in the article-level permissions; PMC metadata must say `CC BY`, open access, not retracted, not an author manuscript; Crossref must hold the DOI under a matching title with no retraction and no conflicting Creative Commons licence. Crossref stating no licence is allowed and recorded as `not stated`, because the publisher's own statement is already required. Only article-level permissions count, since figures carry their own.

**All or nothing.** If any selected paper is rejected, no manifest is written. The corpus cannot shrink or change without someone editing the selection.

**Pin by SHA-256.** The PDF is compared with the MD5 PMC publishes (transfer integrity), then its SHA-256 and size go into the manifest. A download that differs is not saved. A file that PMC replaces upstream therefore fails loudly; accepting the new one is a deliberate rebuild, which reports it as re-pinned and shows in the git diff.

**Two kinds of date.** The committed manifest records `licence_checked_on` and `pinned_on`. Each machine's `retrieved_at` goes in `data/raw/corpus/retrieval_log.json`, which is ignored by git, so that downloading never changes tracked files. Unknown dates are null.

**Standard library only** for HTTP (`urllib`), hashing, XML and CSV; Pydantic, already a dependency, validates the manifest. HTTP is restricted to the bucket and Crossref hosts, size-capped and retried, and passed in as a function so tests use fakes. Code lives in `src/lifesciences_platform/documents/corpus/` (type-checked and tested); `scripts/` holds two thin entry points.

## Consequences

- Strictness can reject a paper that is really CC BY but has thin metadata. Replacing it is cheaper than a licence mistake.
- A CC BY article may include third-party figures under other terms. Not detected; documented in `data/README.md`.
- Licences are checked as of a date. A later retraction or correction shows up only when the manifest is rebuilt.
- PDFs over 20 MB are rejected, keeping files manageable for ingestion and for native PDF input (plan section 5.4). Page counts are not checked, because this task does not open PDFs.
- If PMC changes the bucket layout, `pin.py` and the manifest's URL rule need to change; the pinned SHA-256 values stay valid for the same files from any source.
