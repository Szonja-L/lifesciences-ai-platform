"""Extract evidence-checked paper records for at most 3 named corpus papers (task 2.4).

    python scripts/extract_papers.py --pmcid PMC9833042 --pmcid PMC9883528

Makes one Claude API call per paper through LLMClient (cache, cost log, budget cap). Needs
DATABASE_URL, `alembic upgrade head`, the corpus ingested (scripts/ingest_corpus.py),
ANTHROPIC_API_KEY, LLM_MONTHLY_BUDGET_EUR and LLM_EUR_PER_USD. Development papers only
(ADR 0016).
"""

from lifesciences_platform.documents.extraction.run import main

raise SystemExit(main())
