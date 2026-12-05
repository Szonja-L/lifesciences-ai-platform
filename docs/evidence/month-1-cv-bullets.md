# CV bullets, month 1 (drafts)

- Built a sample-manifest intake service in Python (FastAPI, PostgreSQL, SQLAlchemy, Streamlit) that validates uploads against a versioned rule set and produces CSV and HTML reports; all 13 deliberately introduced problems in a 12-row file were reported with the expected code and location.
- Set up automated quality gates with GitHub Actions, ruff, strict mypy and pytest against a PostgreSQL service container; all 213 tests pass with none skipped, and all five intake file cases reach their expected outcome from upload onwards.

Evidence for each number: [month-1.md](month-1.md), "What was measured".
