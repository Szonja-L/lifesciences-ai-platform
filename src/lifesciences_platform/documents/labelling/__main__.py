"""Command line for the split and the label workflow (task 2.5, ADR 0028).

    python -m lifesciences_platform.documents.labelling split [--check]
    python -m lifesciences_platform.documents.labelling template --all
    python -m lifesciences_platform.documents.labelling template --pmcid PMC...
    python -m lifesciences_platform.documents.labelling validate [--fields-only]
    python -m lifesciences_platform.documents.labelling build [--require-all] [--fields-only]
    python -m lifesciences_platform.documents.labelling suggest-authors --all
    python -m lifesciences_platform.documents.labelling suggest-authors --pmcid PMC...

`template`, `validate` and `build` read the stored page text from the database
(`DATABASE_URL`, corpus ingested with `scripts/ingest_corpus.py`) unless `--pages-json` names
a file. `--fields-only` checks `fields.csv` alone and, for `build`, writes `labels.jsonl` alone
(ADR 0028, amendment 1). `suggest-authors` reads only the corpus manifest. None of them calls
the API. Output names PMCIDs, file names, row numbers and codes,
never label text or paper text.

Exit code: 0 all good, 1 problems found, 2 the split, database or settings are unusable.
"""

import argparse
import sys
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from lifesciences_platform.common.config import get_settings
from lifesciences_platform.common.db import DatabaseNotConfiguredError, create_db_engine
from lifesciences_platform.documents.corpus.manifest import load_manifest
from lifesciences_platform.documents.labelling.build import (
    ENTITY_LABELS_FILE,
    BuildReport,
    check_all,
    write_jsonl,
)
from lifesciences_platform.documents.labelling.pages import (
    DbPageSource,
    JsonPageSource,
    PageSource,
    PageSourceError,
)
from lifesciences_platform.documents.labelling.split import (
    SplitError,
    SplitRow,
    make_split,
    pmcids_in_test_set,
    read_selection,
    read_split,
    render_split_csv,
)
from lifesciences_platform.documents.labelling.suggest import (
    SuggestError,
    write_author_suggestions,
)
from lifesciences_platform.documents.labelling.template import TemplateError, write_template

ROOT = Path(__file__).resolve().parents[4]
SELECTION = ROOT / "data" / "corpus" / "selection.csv"
MANIFEST = ROOT / "data" / "corpus" / "manifest.json"
PAPERS_DIR = ROOT / "evaluation" / "papers"


class SetupError(RuntimeError):
    """Something the command needs is missing or unusable (exit code 2)."""


@contextmanager
def open_page_source(pages_json: Path | None) -> Iterator[PageSource]:
    if pages_json is not None:
        yield JsonPageSource(pages_json)
        return
    try:
        engine = create_db_engine(get_settings())
    except DatabaseNotConfiguredError as error:
        raise SetupError(str(error)) from error
    try:
        with Session(engine) as session:
            yield DbPageSource(session)
    finally:
        engine.dispose()


def _add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--split", type=Path, default=PAPERS_DIR / "split.csv")
    parser.add_argument("--labelling-dir", type=Path, default=PAPERS_DIR / "labelling")
    parser.add_argument("--pages-json", type=Path, help="page text from a file, not the database")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Dev/test split and label tooling (task 2.5).")
    commands = parser.add_subparsers(dest="command", required=True)

    split = commands.add_parser("split", help="make (or check) evaluation/papers/split.csv")
    split.add_argument("--selection", type=Path, default=SELECTION)
    split.add_argument("--out", type=Path, default=PAPERS_DIR / "split.csv")
    split.add_argument("--check", action="store_true", help="compare, write nothing")

    template = commands.add_parser("template", help="write empty label templates")
    _add_common(template)
    template.add_argument("--pmcid", action="append", default=[], help="repeat for several")
    template.add_argument("--all", action="store_true", help="every test paper")

    for name, text in (("validate", "check filled files"), ("build", "check and write JSONL")):
        command = commands.add_parser(name, help=text)
        _add_common(command)
        command.add_argument("--require-all", action="store_true", help="fail unless all are valid")
        command.add_argument(
            "--fields-only",
            action="store_true",
            help="check fields.csv only; build then writes labels.jsonl only",
        )
        if name == "build":
            command.add_argument("--out-dir", type=Path, default=PAPERS_DIR)

    suggest = commands.add_parser(
        "suggest-authors", help="write an UNVERIFIED author list from the corpus manifest"
    )
    suggest.add_argument("--split", type=Path, default=PAPERS_DIR / "split.csv")
    suggest.add_argument("--labelling-dir", type=Path, default=PAPERS_DIR / "labelling")
    suggest.add_argument("--manifest", type=Path, default=MANIFEST)
    suggest.add_argument("--pmcid", action="append", default=[], help="repeat for several")
    suggest.add_argument("--all", action="store_true", help="every test paper")
    return parser


def run_split(selection: Path, out: Path, check: bool) -> int:
    rendered = render_split_csv(make_split(read_selection(selection)))
    if check:
        current = out.read_bytes().replace(b"\r\n", b"\n").decode("utf-8") if out.exists() else ""
        print(
            "split.csv is up to date" if current == rendered else "split.csv differs from the seed"
        )
        return 0 if current == rendered else 1
    out.write_text(rendered, encoding="utf-8", newline="\n")
    tested = len(pmcids_in_test_set(read_split(out)))
    print(f"wrote {out.name}: {tested} test, {len(rendered.splitlines()) - 1 - tested} development")
    return 0


def run_template(split: list[SplitRow], arguments: argparse.Namespace, source: PageSource) -> int:
    test_ids = pmcids_in_test_set(split)
    if arguments.all == bool(arguments.pmcid):
        raise SetupError("give either --all or at least one --pmcid")
    wanted = test_ids if arguments.all else list(dict.fromkeys(arguments.pmcid))
    failures = 0
    for pmcid in wanted:
        if pmcid not in test_ids:
            print(f"{pmcid}: not a test paper in the split, no template")
            failures += 1
            continue
        pages = source.page_texts(pmcid)
        if pages is None:
            print(f"{pmcid}: not ingested, no template")
            failures += 1
            continue
        try:
            write_template(arguments.labelling_dir / pmcid, pages)
        except TemplateError as error:
            print(f"{pmcid}: {error}")
            failures += 1
            continue
        print(f"{pmcid}: template written ({len(pages)} pages)")
    print(f"{len(wanted) - failures} of {len(wanted)} templates written")
    return 1 if failures else 0


def run_suggest_authors(split: list[SplitRow], arguments: argparse.Namespace) -> int:
    test_ids = pmcids_in_test_set(split)
    if arguments.all == bool(arguments.pmcid):
        raise SetupError("give either --all or at least one --pmcid")
    wanted = test_ids if arguments.all else list(dict.fromkeys(arguments.pmcid))
    try:
        papers = {paper.pmcid: paper for paper in load_manifest(arguments.manifest).papers}
    except (OSError, ValueError) as error:  # pydantic's ValidationError is a ValueError
        raise SetupError(f"cannot read the manifest {arguments.manifest.name}") from error
    failures = 0
    for pmcid in wanted:
        if pmcid not in test_ids:
            print(f"{pmcid}: not a test paper in the split, no suggestions")
            failures += 1
        elif pmcid not in papers:
            print(f"{pmcid}: not in the manifest, no suggestions")
            failures += 1
        else:
            try:
                write_author_suggestions(arguments.labelling_dir / pmcid, papers[pmcid].authors)
            except SuggestError as error:
                print(f"{pmcid}: {error}")
                failures += 1
            else:
                print(f"{pmcid}: {len(papers[pmcid].authors)} names written (UNVERIFIED)")
    print(f"{len(wanted) - failures} of {len(wanted)} files written")
    return 1 if failures else 0


def print_report(report: BuildReport) -> None:
    for outcome in report.outcomes:
        if outcome.state == "not_started":
            print(f"{outcome.pmcid}: not started")
        elif outcome.state == "ok":
            print(f"{outcome.pmcid}: ok")
        else:
            print(f"{outcome.pmcid}: {len(outcome.problems)} problem(s)")
            for file_name, problem in outcome.problems:
                print(f"    {file_name + ' ' if file_name else ''}{problem}")
    started = [o for o in report.outcomes if o.state != "not_started"]
    print(f"{len(report.ok)} of {len(report.outcomes)} papers valid, {len(started)} started")


def main(argv: Sequence[str] | None = None) -> int:
    arguments = _build_parser().parse_args(argv)
    try:
        if arguments.command == "split":
            return run_split(arguments.selection, arguments.out, arguments.check)
        split = read_split(arguments.split)
        if arguments.command == "suggest-authors":
            return run_suggest_authors(split, arguments)
        fields_only: bool = getattr(arguments, "fields_only", False)
        if (
            arguments.command == "build"
            and fields_only
            and (arguments.out_dir / ENTITY_LABELS_FILE).exists()
        ):
            raise SetupError(
                f"{ENTITY_LABELS_FILE} already exists: a fields-only build would leave it "
                "out of step with labels.jsonl, so run a full build instead"
            )
        with open_page_source(arguments.pages_json) as source:
            if arguments.command == "template":
                return run_template(split, arguments, source)
            report = check_all(
                arguments.labelling_dir, split, source, include_entities=not fields_only
            )
        print_report(report)
        if fields_only:
            print("fields only: entities.csv was not checked")
        if arguments.command == "build":
            for path in write_jsonl(report, arguments.out_dir, include_entities=not fields_only):
                print(f"wrote {path.name}")
        incomplete = arguments.require_all and len(report.ok) != len(report.outcomes)
        return 1 if report.has_problems or incomplete else 0
    except (SetupError, SplitError, PageSourceError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    except OperationalError:
        print("error: PostgreSQL is not reachable at DATABASE_URL", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
