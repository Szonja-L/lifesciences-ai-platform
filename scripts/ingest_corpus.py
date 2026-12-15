"""Ingest the downloaded corpus PDFs (data/raw/corpus/) into the database, page by page.

    python scripts/ingest_corpus.py

Needs the package installed (`make install`), DATABASE_URL set and `alembic upgrade head`
run. See data/README.md.
"""

from pathlib import Path

from lifesciences_platform.documents.corpus.ingest_corpus import main

raise SystemExit(main(root=Path(__file__).resolve().parents[1]))
