"""Command line for the classification evaluation (task 5.5, ADR 0023).

    python -m lifesciences_platform.documents.classification baseline
    python -m lifesciences_platform.documents.classification smoke
    python -m lifesciences_platform.documents.classification llm --ceiling-usd 1
    python -m lifesciences_platform.documents.classification report [--check] [--markdown]

`baseline` and `report` need no API and no database. `smoke` and `llm` make live calls
through the LLMClient: they need the database, `ANTHROPIC_API_KEY`, `LLM_MONTHLY_BUDGET_EUR`
and `LLM_EUR_PER_USD` in `.env`, and they send public paper titles only. Output names
counts, never titles, labels or keys.
"""

import argparse
import hashlib
import json
import platform
import sys
from collections import Counter
from collections.abc import Sequence
from decimal import Decimal
from importlib.metadata import version
from pathlib import Path

from sqlalchemy.orm import Session, sessionmaker

from lifesciences_platform.common.config import Settings
from lifesciences_platform.common.db import (
    DatabaseNotConfiguredError,
    create_db_engine,
    create_session_factory,
)
from lifesciences_platform.common.llm import LLMClient, LLMError
from lifesciences_platform.documents.classification.data import (
    CONDITION_AS_SELECTED,
    CONDITION_MASKED,
    CONDITIONS,
    SEARCH_PHRASES,
    ClassificationInputError,
    class_labels,
    load_documents,
)
from lifesciences_platform.documents.classification.llm_arm import (
    SMOKE_TITLE,
    CostCeilingReachedError,
    TopicAnswer,
    classify_documents,
    load_topic_prompt,
    logged_spend_eur,
)
from lifesciences_platform.documents.classification.predictions import (
    PredictionFileError,
    baseline_csv,
    llm_csv,
)
from lifesciences_platform.documents.classification.protocol import N_SPLITS
from lifesciences_platform.documents.classification.report import (
    BASELINE_FILE,
    LLM_PREFIX,
    build_report,
    load_evaluation,
    markdown_tables,
)
from lifesciences_platform.documents.corpus.manifest import write_bytes_atomically

DEFAULT_MANIFEST = Path("data/corpus/manifest.json")
DEFAULT_OUT = Path("evaluation/classification/v1")
CONFIG_FILE = "config.json"


def _baseline(args: argparse.Namespace) -> int:
    # Imported here: only this command needs scikit-learn (report and check do not).
    from lifesciences_platform.documents.classification.baseline import (
        baseline_settings,
        run_baseline,
    )

    documents = load_documents(args.manifest, min_per_class=N_SPLITS)
    classes = class_labels(documents)
    predictions = []
    for condition in CONDITIONS:
        predictions.extend(run_baseline(documents, condition))
    write_bytes_atomically(args.out / BASELINE_FILE, baseline_csv(predictions, classes))
    config = {
        "task": "5.5",
        "adr": "0023",
        "documents": len(documents),
        "classes": classes,
        "class_counts": dict(sorted(Counter(d.label for d in documents).items())),
        "manifest": str(args.manifest).replace("\\", "/"),
        "manifest_sha256": hashlib.sha256(args.manifest.read_bytes()).hexdigest(),
        "text": "paper title from the manifest (no abstract, no PDF text)",
        "conditions": {
            CONDITION_AS_SELECTED: "the title as it is",
            CONDITION_MASKED: "the title with these search phrases deleted",
        },
        "masked_phrases": list(SEARCH_PHRASES),
        "baseline": baseline_settings(),
        "versions_when_the_baseline_was_run": {
            "python": platform.python_version(),
            "scikit-learn": version("scikit-learn"),
            "numpy": version("numpy"),
            "scipy": version("scipy"),
        },
    }
    write_bytes_atomically(
        args.out / CONFIG_FILE, (json.dumps(config, indent=2) + "\n").encode("utf-8")
    )
    print(
        f"Baseline: {len(predictions)} out-of-fold predictions "
        f"({len(documents)} documents, {len(CONDITIONS)} conditions) written to {args.out}."
    )
    return 0


def _live_client(
    args: argparse.Namespace,
) -> tuple[Settings, str, LLMClient, sessionmaker[Session]]:
    """The settings, model id, LLMClient and session factory for a live run."""
    settings = Settings()
    model = settings.llm_default_model if args.model == "default" else settings.llm_comparison_model
    sessions = create_session_factory(create_db_engine(settings))
    return settings, model, LLMClient(settings, sessions), sessions


def _smoke(args: argparse.Namespace) -> int:
    _settings, model, client, sessions = _live_client(args)
    result = client.parse(
        prompt=load_topic_prompt(),
        document_text=SMOKE_TITLE,
        output_model=TopicAnswer,
        model=model,
    )
    print(
        f"Smoke call on {result.model} with {result.prompt_ref}: label={result.output.label}, "
        f"confidence={result.output.confidence}, cache_hit={result.cache_hit}, "
        f"cost_eur={result.cost_eur}, request_id={result.request_id}."
    )
    print(f"Logged spend for this task's prompt so far: {logged_spend_eur(sessions)} EUR.")
    return 0


def _llm(args: argparse.Namespace) -> int:
    settings, model, client, sessions = _live_client(args)
    if settings.llm_eur_per_usd is None:
        raise ClassificationInputError(
            "LLM_EUR_PER_USD is not set, so the USD ceiling cannot be applied."
        )
    ceiling_eur = Decimal(str(args.ceiling_usd)) * Decimal(str(settings.llm_eur_per_usd))
    documents = load_documents(args.manifest, min_per_class=N_SPLITS)
    prompt = load_topic_prompt()
    predictions = []
    for condition in args.conditions:
        predictions.extend(
            classify_documents(
                client,
                documents,
                condition,
                model=model,
                prompt=prompt,
                spent_eur=lambda: logged_spend_eur(sessions),
                ceiling_eur=ceiling_eur,
            )
        )
    write_bytes_atomically(args.out / f"{LLM_PREFIX}{model}.csv", llm_csv(predictions))
    answered = sum(p.status in ("answered", "unclear") for p in predictions)
    print(
        f"LLM arm on {model} with {prompt.ref}: {len(predictions)} predictions "
        f"({answered} with a label, {len(predictions) - answered} without), "
        f"{sum(p.cache_hit for p in predictions)} from the cache, written to {args.out}."
    )
    print(
        f"Logged spend for this task's prompt: {logged_spend_eur(sessions)} EUR "
        f"(ceiling {ceiling_eur} EUR = {args.ceiling_usd} USD at LLM_EUR_PER_USD)."
    )
    return 0


def _report(args: argparse.Namespace) -> int:
    files = build_report(args.out)
    if args.check:
        stale = sorted(
            name
            for name, content in files.items()
            if not (args.out / name).exists() or (args.out / name).read_bytes() != content
        )
        if stale:
            print(f"Out of date: {', '.join(stale)}. Run `report` and read the difference.")
            return 1
        print(f"All {len(files)} generated files in {args.out} are up to date.")
        return 0
    for name, content in files.items():
        write_bytes_atomically(args.out / name, content)
    print(f"Wrote {len(files)} files to {args.out} from the prediction files.")
    if args.markdown:
        print("\n" + markdown_tables(load_evaluation(args.out)))
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m lifesciences_platform.documents.classification", description=__doc__
    )
    commands = parser.add_subparsers(dest="command", required=True)

    def add_paths(command: argparse.ArgumentParser, *, manifest: bool) -> None:
        if manifest:
            command.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
        command.add_argument("--out", type=Path, default=DEFAULT_OUT)

    baseline = commands.add_parser("baseline", help="TF-IDF + logistic regression, no API")
    add_paths(baseline, manifest=True)
    baseline.set_defaults(handler=_baseline)

    def add_model(command: argparse.ArgumentParser) -> None:
        command.add_argument(
            "--model",
            choices=["comparison", "default"],
            default="comparison",
            help="which configured model: LLM_COMPARISON_MODEL (default) or LLM_DEFAULT_MODEL",
        )

    smoke = commands.add_parser("smoke", help="one live call on a synthetic title")
    add_model(smoke)
    smoke.set_defaults(handler=_smoke)

    llm = commands.add_parser("llm", help="the LLM arm: live calls through the LLMClient")
    add_paths(llm, manifest=True)
    add_model(llm)
    llm.add_argument(
        "--conditions", nargs="+", choices=CONDITIONS, default=list(CONDITIONS), metavar="NAME"
    )
    llm.add_argument(
        "--ceiling-usd",
        type=float,
        required=True,
        help="stop before a call once the task's logged spend reaches this many US dollars",
    )
    llm.set_defaults(handler=_llm)

    report = commands.add_parser("report", help="rebuild results, tables and figures")
    add_paths(report, manifest=False)
    report.add_argument("--check", action="store_true", help="fail if the files on disk are stale")
    report.add_argument("--markdown", action="store_true", help="also print the tables")
    report.set_defaults(handler=_report)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return int(args.handler(args))
    except (
        ClassificationInputError,
        PredictionFileError,
        LLMError,
        CostCeilingReachedError,
        DatabaseNotConfiguredError,
    ) as error:
        # Input, budget, configuration and ceiling problems. Messages never carry keys,
        # titles or labels.
        print(f"{type(error).__name__}: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
