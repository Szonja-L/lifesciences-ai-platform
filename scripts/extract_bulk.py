"""Extract records for all 45 corpus papers with Message Batches (task 2.6).

    python scripts/extract_bulk.py plan
    python scripts/extract_bulk.py run --arm comparison --live
    python scripts/extract_bulk.py collect --arm comparison
    python scripts/extract_bulk.py report [--write] [--show-development]

`plan` and `report` make no API call. `run` needs --live, ANTHROPIC_API_KEY,
LLM_MONTHLY_BUDGET_EUR and LLM_EUR_PER_USD, `alembic upgrade head` and the corpus ingested
(scripts/ingest_corpus.py). Test-set record contents are never printed (ADR 0014, task 2.6).
"""

from pathlib import Path

from lifesciences_platform.documents.extraction.bulk_cli import main

raise SystemExit(main(root=Path(__file__).resolve().parents[1]))
