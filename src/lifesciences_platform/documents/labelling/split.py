"""The seeded development/test split of the 45 corpus papers (task 2.5, ADR 0028).

Method, written down so anyone can redo it without this code:

1. Each topic gets a development quota by largest remainder: `dev_total * topic_size /
   total`, rounded down, and the leftover places go to the topics with the largest
   remainders (ties: topic name). Everything else is test.
2. Papers in `FORCED_DEV` are placed in development first (they were used for the 2.4
   prompt work, ADR 0016). They count against their topic's quota.
3. The rest of each topic's quota is filled from the unforced papers, ordered by
   `sha256("{seed}:{pmcid}")` (hex, ascending): the first ones go to development.

The order comes from a hash, not from Python's `random` module, so it cannot change with a
Python version. The seed is fixed before the split is looked at and is not tuned.
"""

import csv
import hashlib
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

SEED = 20261216
FORCED_DEV: tuple[str, ...] = ("PMC9833042", "PMC9883528", "PMC10804481")
DEV_TOTAL = 15

TEST = "test"
DEV = "development"
SPLIT_COLUMNS = ("pmcid", "topic", "set", "forced")


class SplitError(ValueError):
    """The split cannot be made or read as asked."""


@dataclass(frozen=True)
class SplitRow:
    pmcid: str
    topic: str
    set: str  # TEST or DEV
    forced: bool


def read_selection(path: Path) -> list[tuple[str, str]]:
    """(pmcid, topic) in file order, from data/corpus/selection.csv."""
    with path.open(encoding="utf-8", newline="") as handle:
        rows = [(row["pmcid"].strip(), row["topic"].strip()) for row in csv.DictReader(handle)]
    if len({pmcid for pmcid, _ in rows}) != len(rows):
        raise SplitError("selection.csv lists a PMCID twice")
    return rows


def development_quotas(topic_sizes: dict[str, int], dev_total: int) -> dict[str, int]:
    """How many papers of each topic go to development (largest remainder)."""
    total = sum(topic_sizes.values())
    if not 0 < dev_total < total:
        raise SplitError("the development size must be between 0 and the number of papers")
    floors = {topic: dev_total * size // total for topic, size in topic_sizes.items()}
    remainders = {topic: dev_total * size % total for topic, size in topic_sizes.items()}
    leftover = dev_total - sum(floors.values())
    for topic in sorted(topic_sizes, key=lambda name: (-remainders[name], name))[:leftover]:
        floors[topic] += 1
    return floors


def _rank(seed: int, pmcid: str) -> str:
    return hashlib.sha256(f"{seed}:{pmcid}".encode()).hexdigest()


def make_split(
    selection: list[tuple[str, str]],
    *,
    seed: int = SEED,
    forced_dev: tuple[str, ...] = FORCED_DEV,
    dev_total: int = DEV_TOTAL,
) -> list[SplitRow]:
    """Assign every paper to test or development. Rows keep the order of `selection`."""
    topic_of = dict(selection)
    unknown = [pmcid for pmcid in forced_dev if pmcid not in topic_of]
    if unknown:
        raise SplitError(f"forced papers not in the selection: {', '.join(unknown)}")
    sizes = Counter(topic for _, topic in selection)
    quotas = development_quotas(dict(sizes), dev_total)
    forced_by_topic = Counter(topic_of[pmcid] for pmcid in forced_dev)
    for topic, count in forced_by_topic.items():
        if count > quotas[topic]:
            raise SplitError(f"{count} forced papers exceed the development quota of {topic}")

    development = set(forced_dev)
    unforced: dict[str, list[str]] = defaultdict(list)
    for pmcid, topic in selection:
        if pmcid not in development:
            unforced[topic].append(pmcid)
    for topic, pool in unforced.items():
        places = quotas[topic] - forced_by_topic[topic]
        development.update(sorted(pool, key=lambda pmcid: _rank(seed, pmcid))[:places])

    return [
        SplitRow(pmcid, topic, DEV if pmcid in development else TEST, pmcid in forced_dev)
        for pmcid, topic in selection
    ]


def render_split_csv(rows: list[SplitRow]) -> str:
    lines = [",".join(SPLIT_COLUMNS)]
    lines += [f"{r.pmcid},{r.topic},{r.set},{'yes' if r.forced else 'no'}" for r in rows]
    return "\n".join(lines) + "\n"


def read_split(path: Path) -> list[SplitRow]:
    """Read a split file. Raises SplitError when it is not a split file."""
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != SPLIT_COLUMNS:
            raise SplitError("the split file does not have the columns " + ",".join(SPLIT_COLUMNS))
        rows = [SplitRow(r["pmcid"], r["topic"], r["set"], r["forced"] == "yes") for r in reader]
    bad = [r.pmcid for r in rows if r.set not in (TEST, DEV)]
    if bad or len({r.pmcid for r in rows}) != len(rows):
        raise SplitError("the split file has an unknown set or a repeated PMCID")
    return rows


def pmcids_in_test_set(rows: list[SplitRow]) -> list[str]:
    return [row.pmcid for row in rows if row.set == TEST]


def write_split(selection_path: Path, out_path: Path) -> list[SplitRow]:
    rows = make_split(read_selection(selection_path))
    out_path.write_text(render_split_csv(rows), encoding="utf-8", newline="\n")
    return rows
