"""Check licences at source for data/corpus/selection.csv and rewrite the pinned manifest.

    python scripts/build_corpus_manifest.py

Run this only when the paper list changes. To fetch the existing corpus, use
download_corpus.py. See data/README.md.
"""

from pathlib import Path

from lifesciences_platform.documents.corpus.pin import main

raise SystemExit(main(root=Path(__file__).resolve().parents[1]))
