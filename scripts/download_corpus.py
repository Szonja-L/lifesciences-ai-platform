"""Download the pinned CC BY paper corpus into data/raw/corpus/ and verify every checksum.

    python scripts/download_corpus.py

Needs the package installed (`make install`). See data/README.md.
"""

from pathlib import Path

from lifesciences_platform.documents.corpus.download import main

raise SystemExit(main(root=Path(__file__).resolve().parents[1]))
