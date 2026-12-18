"""Command line for the bulk run (task 2.6). Started by scripts/extract_bulk.py.

    plan     what a run would do and reserve, per model. No key, no API call, no spend.
    run      submit, wait, collect and store one model's batches. Needs --live.
    collect  collect batches that were submitted and not yet collected.
    report   cost, tokens and time per model, and what became of every paper.

Exit code: 0 done, 1 a failure, a stopped run or a batch still running, 2 unusable setup.
"""

import argparse
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from sqlalchemy import Engine, inspect, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from lifesciences_platform.common.config import Settings, get_settings
from lifesciences_platform.common.db import (
    DatabaseNotConfiguredError,
    create_db_engine,
    create_session_factory,
)
from lifesciences_platform.common.llm import LLMClient, LLMError, load_prompt
from lifesciences_platform.documents.extraction.bulk import (
    DEFAULT_BATCH_SIZE,
    DEFAULT_SPEND_LIMIT_USD,
    BulkError,
    ModelPlan,
    Paper,
    RunSummary,
    collect_open,
    committed_usd,
    load_papers,
    plan_model,
    read_split,
    run_model,
    split_sha256,
)
from lifesciences_platform.documents.extraction.bulk_report import (
    development_records,
    format_development_records,
    gather,
    render,
)
from lifesciences_platform.documents.extraction.extract import PROMPT_NAME, PROMPT_VERSION

SPLIT_RELATIVE = Path("evaluation/papers/split.csv")
REPORT_RELATIVE = Path("docs/evaluation/bulk-extraction.md")


def database_problem(engine: Engine) -> str | None:
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
            tables = inspect(connection)
            missing = [t for t in ("paper_records", "llm_batches") if not tables.has_table(t)]
    except OperationalError:
        return "PostgreSQL is not reachable at DATABASE_URL (is the container running?)"
    if missing:
        return f"missing table(s) {missing}: run `alembic upgrade head` first"
    return None


def models_of(settings: Settings) -> dict[str, str]:
    return {"default": settings.llm_default_model, "comparison": settings.llm_comparison_model}


def format_plan(plan: ModelPlan, limit: Decimal) -> list[str]:
    eur = [b.worst_case_eur for b in plan.batches]
    total_eur = None if any(e is None for e in eur) else sum((e for e in eur if e), Decimal(0))
    lines = [
        f"{plan.model}: {plan.papers} papers, {plan.already_stored} already have a record, "
        f"{plan.cache_hits} cache hits, {plan.new_requests} new calls",
        f"  {len(plan.batches)} batch(es) of "
        f"{', '.join(str(b.papers) for b in plan.batches)} papers",
        f"  worst-case reservation, all batches: {plan.worst_case_usd:.4f} USD"
        + ("" if total_eur is None else f" = {total_eur:.4f} EUR"),
        f"  largest single batch reserves {plan.largest_batch_usd:.4f} USD "
        f"(spend limit {limit} USD)",
        f"  expected cost (an estimate from the 2.4 token ratios, not a bound): "
        f"{plan.expected_usd:.4f} USD",
    ]
    return lines


def report_text(
    sessions: sessionmaker[Session],
    settings: Settings,
    root: Path,
    papers: Sequence[Paper],
    problems: Sequence[str],
    show_development: bool,
) -> str:
    prompt = load_prompt(PROMPT_NAME, PROMPT_VERSION)
    models = list(models_of(settings).values())
    split_hash = split_sha256(root / SPLIT_RELATIVE)
    with sessions() as session:
        data = gather(session, papers, models, prompt, split_hash, problems)
        body = render(data, generated_on=datetime.now(UTC).date())
        if show_development:
            body += "\n## Development papers: record contents (terminal only)\n"
            for model in models:
                records = development_records(session, papers, model)
                body += f"\n### {model}\n\n```\n{format_development_records(records)}\n```\n"
    return body


def print_summary(summary: RunSummary) -> int:
    print(
        f"{summary.model}: {summary.stored} records stored "
        f"({summary.cache_hits} from the cache), {len(summary.failures)} without a record"
    )
    for pmcid, status, stop in summary.failures:
        print(f"  {pmcid}: {status}" + (f" (stop_reason {stop})" if stop else ""))
    if summary.stopped_because:
        print(f"stopped: {summary.stopped_because}")
    return 1 if summary.failures or summary.stopped_because else 0


def main(argv: Sequence[str] | None = None, *, root: Path = Path()) -> int:
    parser = argparse.ArgumentParser(description="Bulk extraction with Message Batches.")
    parser.add_argument("command", choices=["plan", "run", "collect", "report"])
    parser.add_argument("--arm", choices=["default", "comparison"], help="model for run/collect")
    parser.add_argument("--live", action="store_true", help="run: really call the API")
    parser.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE)
    parser.add_argument("--spend-limit-usd", type=Decimal, default=DEFAULT_SPEND_LIMIT_USD)
    parser.add_argument("--poll-seconds", type=float, default=60.0)
    parser.add_argument("--timeout-seconds", type=float, default=3600.0)
    parser.add_argument("--write", action="store_true", help=f"report: write {REPORT_RELATIVE}")
    parser.add_argument("--show-development", action="store_true", help="report: dev contents")
    args = parser.parse_args(argv)
    if args.command in ("run", "collect") and args.arm is None:
        print("error: --arm default|comparison is required", file=sys.stderr)
        return 2
    if args.command == "run" and not args.live:
        print(
            "error: `run` spends money; add --live (use `plan` to see what it would do)",
            file=sys.stderr,
        )
        return 2

    settings = get_settings()
    try:
        engine = create_db_engine(settings)
    except DatabaseNotConfiguredError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    try:
        if (problem := database_problem(engine)) is not None:
            print(f"error: {problem}", file=sys.stderr)
            return 2
        sessions = create_session_factory(engine)
        try:
            split = read_split(root / SPLIT_RELATIVE)
        except (BulkError, OSError, KeyError) as error:
            print(f"error: cannot read {SPLIT_RELATIVE}: {type(error).__name__}", file=sys.stderr)
            return 2
        papers, problems = load_papers(sessions, split)
        for problem_line in problems:
            print(f"warning: {problem_line}", file=sys.stderr)
        client = LLMClient(settings, sessions)
        prompt = load_prompt(PROMPT_NAME, PROMPT_VERSION)
        models = models_of(settings)

        if args.command == "plan":
            print(
                f"{len(papers)} papers: "
                f"{sum(p.split == 'development' for p in papers)} development, "
                f"{sum(p.split == 'test' for p in papers)} test; prompt {prompt.ref}; "
                f"logged spend so far {committed_usd(sessions):.4f} USD"
            )
            for model in models.values():
                plan = plan_model(
                    client,
                    sessions,
                    papers,
                    prompt=prompt,
                    model=model,
                    batch_size=args.batch_size,
                )
                print("\n".join(format_plan(plan, args.spend_limit_usd)))
            return 0

        if args.command == "report":
            body = report_text(sessions, settings, root, papers, problems, args.show_development)
            print(body)
            if args.write:
                with (root / REPORT_RELATIVE).open("w", encoding="utf-8", newline="\n") as handle:
                    handle.write(report_text(sessions, settings, root, papers, problems, False))
                print(f"wrote {REPORT_RELATIVE}")
            return 0

        model = models[args.arm]
        try:
            if args.command == "run":
                summary = run_model(
                    client,
                    sessions,
                    papers,
                    prompt=prompt,
                    model=model,
                    batch_size=args.batch_size,
                    spend_limit_usd=args.spend_limit_usd,
                    poll_seconds=args.poll_seconds,
                    timeout_seconds=args.timeout_seconds,
                )
            else:
                summary = collect_open(client, sessions, papers, prompt=prompt, model=model)
        except (LLMError, BulkError) as error:
            # Messages carry ids and statuses, never the prompt or document text.
            print(f"{type(error).__name__}: {error}", file=sys.stderr)
            return 1
        print(f"logged spend now {committed_usd(sessions):.4f} USD")
        return print_summary(summary)
    finally:
        engine.dispose()
