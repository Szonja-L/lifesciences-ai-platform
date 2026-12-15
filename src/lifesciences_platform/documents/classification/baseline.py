"""TF-IDF + logistic regression with repeated stratified cross-validation (ADR 0024).

Every setting is fixed before any corpus result exists and none is tuned, so no data is
needed for choosing settings and the cross-validated predictions are an honest estimate of
this one configuration:

- word 1-2-grams, lower-cased, sublinear term frequency (`1 + log tf`), no stop-word list;
- logistic regression, L2 penalty, `alpha = 1.0` (scikit-learn 1.10's name for the
  regularisation strength; `alpha = 1 / C`, so this is the old default `C = 1.0`), default
  solver (lbfgs, deterministic);
- 5 folds, stratified by topic, repeated 10 times with `FOLD_SEED`.

The vectoriser is part of the pipeline that is fitted on each training fold only, so the
IDF weights never see a test title. Every document is predicted by a model that did not
train on it, once per repeat.
"""

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import RepeatedStratifiedKFold
from sklearn.pipeline import Pipeline

from lifesciences_platform.documents.classification.data import (
    ClassificationInputError,
    LabelledDocument,
    class_labels,
    text_for,
)
from lifesciences_platform.documents.classification.predictions import BaselinePrediction
from lifesciences_platform.documents.classification.protocol import (
    ARM_NAME,
    FOLD_SEED,
    N_REPEATS,
    N_SPLITS,
)

TFIDF_NGRAM_RANGE = (1, 2)
LOGREG_ALPHA = 1.0
LOGREG_MAX_ITER = 1000


def baseline_settings() -> dict[str, object]:
    """The fixed settings, recorded next to the results."""
    return {
        "arm": ARM_NAME,
        "n_splits": N_SPLITS,
        "n_repeats": N_REPEATS,
        "fold_seed": FOLD_SEED,
        "cross_validation": "RepeatedStratifiedKFold, stratified by topic",
        "tfidf": {
            "lowercase": True,
            "ngram_range": list(TFIDF_NGRAM_RANGE),
            "sublinear_tf": True,
            "stop_words": None,
            "min_df": 1,
            "fitted_on": "each training fold only",
        },
        "logistic_regression": {
            "penalty": "l2",
            "alpha": LOGREG_ALPHA,
            "alpha_note": "alpha = 1 / C; equal to the former default C = 1.0",
            "solver": "lbfgs",
            "max_iter": LOGREG_MAX_ITER,
            "class_weight": None,
        },
        "tuning": "none: no setting was chosen using the corpus",
    }


def _new_model() -> Pipeline:
    return Pipeline(
        [
            (
                "tfidf",
                TfidfVectorizer(
                    lowercase=True,
                    ngram_range=TFIDF_NGRAM_RANGE,
                    sublinear_tf=True,
                    min_df=1,
                ),
            ),
            ("logreg", LogisticRegression(alpha=LOGREG_ALPHA, max_iter=LOGREG_MAX_ITER)),
        ]
    )


def _index_of_largest(values: list[float]) -> int:
    """First index of the largest value (ties go to the earlier class)."""
    return values.index(max(values))


def run_baseline(documents: list[LabelledDocument], condition: str) -> list[BaselinePrediction]:
    """Out-of-fold predictions for every document in every repeat, in a fixed order."""
    classes = class_labels(documents)
    texts = [text_for(document, condition) for document in documents]
    labels = [document.label for document in documents]
    splitter = RepeatedStratifiedKFold(
        n_splits=N_SPLITS, n_repeats=N_REPEATS, random_state=FOLD_SEED
    )
    predictions: list[BaselinePrediction] = []
    for split_number, (train_index, test_index) in enumerate(splitter.split(texts, labels)):
        repeat, fold = divmod(split_number, N_SPLITS)
        model = _new_model()
        try:
            model.fit([texts[i] for i in train_index], [labels[i] for i in train_index])
        except ValueError:
            # scikit-learn raises ValueError for an empty vocabulary; never a silent fallback.
            raise ClassificationInputError(
                f"No usable words in the training titles under condition {condition!r}."
            ) from None
        if [str(label) for label in model.classes_] != classes:
            raise ClassificationInputError("A training fold is missing one of the classes.")
        probabilities: list[list[float]] = model.predict_proba(
            [texts[i] for i in test_index]
        ).tolist()
        for index, row in zip(test_index.tolist(), probabilities, strict=True):
            document = documents[index]
            best = _index_of_largest(row)
            predictions.append(
                BaselinePrediction(
                    condition=condition,
                    repeat=repeat,
                    fold=fold,
                    pmcid=document.pmcid,
                    true_label=document.label,
                    predicted_label=classes[best],
                    probabilities=tuple(float(p) for p in row),
                )
            )
    return predictions
