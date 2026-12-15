"""Input loading, title masking and the cross-validated baseline, on synthetic titles only.

No corpus title is used here: every test runs on made-up words, so no test depends on the
data the evaluation reports (ADR 0023).
"""

import hashlib
import json
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any, ClassVar

import pytest

from lifesciences_platform.documents.classification import baseline
from lifesciences_platform.documents.classification.baseline import (
    baseline_settings,
    run_baseline,
)
from lifesciences_platform.documents.classification.data import (
    CONDITION_AS_SELECTED,
    CONDITION_MASKED,
    ClassificationInputError,
    LabelledDocument,
    class_labels,
    load_documents,
    manifest_sha256,
    mask_search_phrases,
    text_for,
)
from lifesciences_platform.documents.classification.predictions import BaselinePrediction
from lifesciences_platform.documents.classification.protocol import (
    FOLD_SEED,
    N_REPEATS,
    N_SPLITS,
)
from lifesciences_platform.documents.corpus.manifest import (
    Manifest,
    Paper,
    article_url_for,
    pdf_url_for,
)

KELP = ["kelp", "frond", "reef", "tide", "luminous", "lagoon"]
GRANITE = ["granite", "quarry", "ridge", "sediment", "basalt", "scree"]


def synthetic_documents(per_class: int = 12) -> list[LabelledDocument]:
    documents: list[LabelledDocument] = []
    for number in range(per_class):
        kelp_words = f"{KELP[number % 6]} {KELP[(number + 1) % 6]} study {number}"
        granite_words = f"{GRANITE[number % 6]} {GRANITE[(number + 2) % 6]} study {number}"
        documents.append(LabelledDocument(f"PMC1{number:03d}", kelp_words, "kelp"))
        documents.append(LabelledDocument(f"PMC2{number:03d}", granite_words, "granite"))
    return documents


# ---------------------------------------------------------------- loading


def paper_fields(number: int, topic: str, title: str = "Synthetic study") -> dict[str, Any]:
    pmcid = f"PMC99900{number:04d}"
    content = f"%PDF-1.7 synthetic {number}".encode()
    return {
        "pmcid": pmcid,
        "version": 1,
        "doi": f"10.5555/synthetic.{number}",
        "title": title,
        "authors": ["Ada Example"],
        "journal": "Synthetic Journal",
        "year": 2023,
        "topic": topic,
        "licence": "CC BY 4.0",
        "licence_url": "https://creativecommons.org/licenses/by/4.0/",
        "crossref_licence": "cc-by",
        "licence_checked_on": date(2026, 1, 5),
        "article_url": article_url_for(pmcid),
        "pdf_url": pdf_url_for(pmcid, 1),
        "pdf_md5": hashlib.md5(content, usedforsecurity=False).hexdigest(),
        "sha256": hashlib.sha256(content).hexdigest(),
        "size_bytes": len(content),
        "pinned_on": date(2026, 1, 5),
    }


def write_manifest(path: Path, topics: list[str]) -> None:
    papers = [Paper(**paper_fields(n, topic)) for n, topic in enumerate(topics, start=1)]
    path.write_text(Manifest(papers=papers).model_dump_json(), encoding="utf-8")


def test_documents_load_sorted_by_pmc_id(tmp_path: Path) -> None:
    path = tmp_path / "manifest.json"
    write_manifest(path, ["b-topic"] * 5 + ["a-topic"] * 5)

    documents = load_documents(path, min_per_class=5)

    assert [d.pmcid for d in documents] == sorted(d.pmcid for d in documents)
    assert class_labels(documents) == ["a-topic", "b-topic"]
    assert len(documents) == 10


def test_the_manifest_hash_is_the_same_with_unix_or_windows_line_endings(tmp_path: Path) -> None:
    unix, windows = tmp_path / "unix.json", tmp_path / "windows.json"
    unix.write_bytes(b'{\n  "a": 1\n}\n')
    windows.write_bytes(b'{\r\n  "a": 1\r\n}\r\n')

    assert manifest_sha256(unix) == manifest_sha256(windows)
    assert manifest_sha256(unix) == hashlib.sha256(unix.read_bytes()).hexdigest()


def test_a_missing_or_invalid_manifest_is_a_clear_error(tmp_path: Path) -> None:
    with pytest.raises(ClassificationInputError, match="Cannot read"):
        load_documents(tmp_path / "missing.json", min_per_class=1)

    broken = tmp_path / "broken.json"
    broken.write_text(json.dumps({"schema_version": 1, "papers": [{"pmcid": "x"}]}))
    with pytest.raises(ClassificationInputError, match="invalid"):
        load_documents(broken, min_per_class=1)


def test_one_topic_or_a_tiny_class_is_refused(tmp_path: Path) -> None:
    one_topic = tmp_path / "one.json"
    write_manifest(one_topic, ["only"] * 6)
    with pytest.raises(ClassificationInputError, match="at least two topics"):
        load_documents(one_topic, min_per_class=5)

    tiny = tmp_path / "tiny.json"
    write_manifest(tiny, ["big"] * 6 + ["small"] * 2)
    with pytest.raises(ClassificationInputError, match="small"):
        load_documents(tiny, min_per_class=5)


# ---------------------------------------------------------------- masking


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Rubisco activity in wheat", "activity in wheat"),
        ("Producing fast and active RUBISCO in tobacco", "Producing fast and active in tobacco"),
        (
            "Lessons from relatives: C4 photosynthesis enhances CO2",
            "Lessons from relatives: enhances CO2",
        ),
        ("A pan-genome of rice and a gene family", "A of rice and a"),
        ("Fluctuating Light and DNA methylation", "and"),
        ("Photosystem I under stress", "Photosystem I under stress"),  # not "photosystem II"
        ("Photosynthesis in leaves", "Photosynthesis in leaves"),  # the topic word itself stays
        ("Rubiscos and subrubisco", "Rubiscos and subrubisco"),  # whole phrases only
    ],
)
def test_masking_deletes_only_whole_search_phrases(title: str, expected: str) -> None:
    assert mask_search_phrases(title) == expected


def test_a_title_made_only_of_search_phrases_becomes_empty() -> None:
    assert mask_search_phrases("Rubisco") == ""


def test_text_for_follows_the_condition() -> None:
    document = LabelledDocument("PMC1", "Rubisco in wheat", "x")

    assert text_for(document, CONDITION_AS_SELECTED) == "Rubisco in wheat"
    assert text_for(document, CONDITION_MASKED) == "in wheat"
    with pytest.raises(ValueError, match="Unknown condition"):
        text_for(document, "other")


# ---------------------------------------------------------------- cross-validation


def test_every_document_is_predicted_once_per_repeat_with_balanced_stratified_folds() -> None:
    documents = synthetic_documents()

    predictions = run_baseline(documents, CONDITION_AS_SELECTED)

    assert len(predictions) == len(documents) * N_REPEATS
    for repeat in range(N_REPEATS):
        in_repeat = [p for p in predictions if p.repeat == repeat]
        assert Counter(p.pmcid for p in in_repeat) == Counter(d.pmcid for d in documents)
        for fold in range(N_SPLITS):
            in_fold = [p for p in in_repeat if p.fold == fold]
            assert len(in_fold) in (4, 5)
            assert {p.true_label for p in in_fold} == {"kelp", "granite"}


def test_the_run_is_reproducible() -> None:
    documents = synthetic_documents()

    assert run_baseline(documents, CONDITION_AS_SELECTED) == run_baseline(
        documents, CONDITION_AS_SELECTED
    )


def test_separable_synthetic_titles_are_classified_correctly_with_sensible_probabilities() -> None:
    predictions = run_baseline(synthetic_documents(), CONDITION_AS_SELECTED)

    assert all(p.predicted_label == p.true_label for p in predictions)
    for p in predictions:
        assert sum(p.probabilities) == pytest.approx(1.0)
        assert p.confidence == max(p.probabilities)
        assert 0.5 <= p.confidence <= 1.0


class RecordingModel:
    """Stands in for the scikit-learn pipeline and records what it was given."""

    fits: ClassVar[list[list[str]]] = []
    predicts: ClassVar[list[list[str]]] = []
    classes_: ClassVar[list[str]] = ["granite", "kelp"]

    def fit(self, texts: list[str], labels: list[str]) -> "RecordingModel":
        RecordingModel.fits.append(list(texts))
        return self

    def predict_proba(self, texts: list[str]) -> Any:
        import numpy as np

        RecordingModel.predicts.append(list(texts))
        return np.full((len(texts), 2), 0.5)


def test_a_model_never_sees_the_titles_it_predicts(monkeypatch: pytest.MonkeyPatch) -> None:
    RecordingModel.fits, RecordingModel.predicts = [], []
    monkeypatch.setattr(baseline, "_new_model", RecordingModel)
    documents = synthetic_documents()

    run_baseline(documents, CONDITION_AS_SELECTED)

    assert len(RecordingModel.fits) == len(RecordingModel.predicts) == N_SPLITS * N_REPEATS
    for trained_on, predicted in zip(RecordingModel.fits, RecordingModel.predicts, strict=True):
        assert set(trained_on).isdisjoint(predicted)  # titles are unique in this set
        assert len(trained_on) + len(predicted) == len(documents)


def test_masked_condition_changes_the_text_the_model_reads(monkeypatch: pytest.MonkeyPatch) -> None:
    RecordingModel.fits, RecordingModel.predicts = [], []
    monkeypatch.setattr(baseline, "_new_model", RecordingModel)
    documents = [
        LabelledDocument(f"PMC{n}", f"Rubisco kelp study {n}", "kelp") for n in range(6)
    ] + [
        LabelledDocument(f"PMC9{n}", f"gene family granite study {n}", "granite") for n in range(6)
    ]

    run_baseline(documents, CONDITION_MASKED)

    seen = {title for batch in RecordingModel.fits + RecordingModel.predicts for title in batch}
    assert seen
    assert not any("rubisco" in title.lower() or "gene family" in title.lower() for title in seen)


def test_no_usable_words_is_reported_not_hidden() -> None:
    documents = [LabelledDocument(f"PMC{n}", "Rubisco", "kelp") for n in range(6)] + [
        LabelledDocument(f"PMC9{n}", "gene family", "granite") for n in range(6)
    ]

    with pytest.raises(ClassificationInputError, match="No usable words"):
        run_baseline(documents, CONDITION_MASKED)


def test_a_prediction_exposes_its_top_label_confidence() -> None:
    prediction = BaselinePrediction("c", 0, 0, "PMC1", "a", "a", (0.7, 0.3))

    assert prediction.confidence == 0.7


def test_the_recorded_settings_name_the_seed_and_say_nothing_was_tuned() -> None:
    settings = baseline_settings()

    assert settings["fold_seed"] == FOLD_SEED
    assert settings["n_splits"] == 5
    assert settings["n_repeats"] == 10
    assert "none" in str(settings["tuning"])
