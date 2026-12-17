"""The seeded dev/test split (task 2.5, ADR 0028): counts, forcing, repeatability, file."""

from collections import Counter
from pathlib import Path

import pytest

from lifesciences_platform.documents.labelling.split import (
    DEV,
    DEV_TOTAL,
    FORCED_DEV,
    SEED,
    TEST,
    SplitError,
    development_quotas,
    make_split,
    pmcids_in_test_set,
    read_selection,
    read_split,
    render_split_csv,
)

ROOT = Path(__file__).resolve().parents[2]
SELECTION = ROOT / "data" / "corpus" / "selection.csv"
COMMITTED_SPLIT = ROOT / "evaluation" / "papers" / "split.csv"


def toy_selection(photo: int = 6, genomics: int = 6) -> list[tuple[str, str]]:
    return [(f"PMC{i}", "photosynthesis") for i in range(1, photo + 1)] + [
        (f"PMC{100 + i}", "plant-genomics") for i in range(1, genomics + 1)
    ]


def test_split_has_30_test_and_15_development_papers() -> None:
    rows = make_split(read_selection(SELECTION))
    assert Counter(row.set for row in rows) == {TEST: 30, DEV: 15}
    assert len(rows) == len({row.pmcid for row in rows}) == 45


def test_split_is_stratified_by_topic() -> None:
    rows = make_split(read_selection(SELECTION))
    counts = Counter((row.topic, row.set) for row in rows)
    assert counts == {
        ("photosynthesis", TEST): 15,
        ("photosynthesis", DEV): 8,
        ("plant-genomics", TEST): 15,
        ("plant-genomics", DEV): 7,
    }


def test_the_three_prompt_papers_are_forced_into_development() -> None:
    assert set(FORCED_DEV) == {"PMC9833042", "PMC9883528", "PMC10804481"}
    rows = {row.pmcid: row for row in make_split(read_selection(SELECTION))}
    for pmcid in FORCED_DEV:
        assert rows[pmcid].set == DEV
        assert rows[pmcid].forced
    assert sum(row.forced for row in rows.values()) == 3
    assert all(pmcid not in pmcids_in_test_set(list(rows.values())) for pmcid in FORCED_DEV)


def test_the_split_is_repeatable_and_keeps_the_selection_order() -> None:
    selection = read_selection(SELECTION)
    first, second = make_split(selection), make_split(selection)
    assert first == second
    assert [row.pmcid for row in first] == [pmcid for pmcid, _ in selection]


def test_another_seed_gives_another_split() -> None:
    selection = read_selection(SELECTION)
    assert make_split(selection, seed=SEED) != make_split(selection, seed=SEED + 1)


def test_the_committed_split_is_what_the_script_makes_from_the_seed() -> None:
    expected = render_split_csv(make_split(read_selection(SELECTION)))
    committed = COMMITTED_SPLIT.read_bytes().replace(b"\r\n", b"\n").decode("utf-8")
    assert committed == expected
    assert SEED == 20261216
    assert len(read_split(COMMITTED_SPLIT)) == 45


def test_quotas_use_the_largest_remainder() -> None:
    assert development_quotas({"a": 23, "b": 22}, 15) == {"a": 8, "b": 7}
    assert development_quotas({"b": 4, "a": 4}, 3) == {"a": 2, "b": 1}  # tie: topic name


def test_a_forced_paper_that_is_not_in_the_selection_is_an_error() -> None:
    with pytest.raises(SplitError, match="not in the selection"):
        make_split(toy_selection(), forced_dev=("PMC999",), dev_total=4)


def test_too_many_forced_papers_for_one_topic_is_an_error() -> None:
    with pytest.raises(SplitError, match="exceed the development quota"):
        make_split(toy_selection(), forced_dev=("PMC1", "PMC2", "PMC3"), dev_total=4)


def test_default_sizes_are_those_of_the_task() -> None:
    assert DEV_TOTAL == 15


def test_a_split_file_with_the_wrong_columns_is_refused(tmp_path: Path) -> None:
    bad = tmp_path / "split.csv"
    bad.write_text("pmcid,set\nPMC1,test\n", encoding="utf-8")
    with pytest.raises(SplitError, match="columns"):
        read_split(bad)


def test_a_split_file_with_an_unknown_set_is_refused(tmp_path: Path) -> None:
    bad = tmp_path / "split.csv"
    bad.write_text("pmcid,topic,set,forced\nPMC1,a,holdout,no\n", encoding="utf-8")
    with pytest.raises(SplitError, match="unknown set"):
        read_split(bad)
