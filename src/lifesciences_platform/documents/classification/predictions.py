"""The prediction files: what each classifier said about each document (ADR 0023).

They are the committed record of a run. `report` rebuilds every number from them, with no
API, no database and no scikit-learn, so a reader can check the results without trusting
the code that produced the predictions.

Files hold ids, labels, probabilities and call provenance (model, prompt version, request
id, cost). They never hold titles, prompt text or keys.
"""

import csv
import io
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

from lifesciences_platform.documents.classification.metrics import NO_ANSWER, UNCLEAR, Outcome

PROBABILITY_PREFIX = "p_"
BASELINE_FIELDS = ("condition", "repeat", "fold", "pmcid", "true_label", "predicted_label")
LLM_FIELDS = (
    "condition",
    "pmcid",
    "true_label",
    "status",
    "predicted_label",
    "confidence",
    "model",
    "prompt_ref",
    "prompt_sha256",
    "cache_hit",
    "request_id",
    "cost_eur",
)

# `status` of an LLM prediction. Anything but the first two means there is no usable label.
STATUS_ANSWERED = "answered"
STATUS_UNCLEAR = "unclear"
STATUS_NO_TEXT = "no_text"  # the condition left the title empty; nothing was sent
STATUS_REFUSED = "refused"
STATUS_TRUNCATED = "truncated"
STATUS_CONTEXT_TOO_LONG = "context_exceeded"
STATUS_INVALID_OUTPUT = "invalid_output"
STATUS_UNEXPECTED_STOP = "unexpected_stop"
STATUS_SERVICE_ERROR = "service_error"
STATUSES = (
    STATUS_ANSWERED,
    STATUS_UNCLEAR,
    STATUS_NO_TEXT,
    STATUS_REFUSED,
    STATUS_TRUNCATED,
    STATUS_CONTEXT_TOO_LONG,
    STATUS_INVALID_OUTPUT,
    STATUS_UNEXPECTED_STOP,
    STATUS_SERVICE_ERROR,
)


class PredictionFileError(Exception):
    """A prediction file is missing, malformed or inconsistent."""


@dataclass(frozen=True)
class BaselinePrediction:
    """One out-of-fold prediction. `probabilities` follow the sorted class order."""

    condition: str
    repeat: int
    fold: int  # the test fold of that repeat this document was in
    pmcid: str
    true_label: str
    predicted_label: str
    probabilities: tuple[float, ...]

    @property
    def confidence(self) -> float:
        """Probability of the predicted label (the top-label confidence)."""
        return max(self.probabilities)


@dataclass(frozen=True)
class LLMPrediction:
    """One LLM answer (or the reason there is none) for one document and condition."""

    condition: str
    pmcid: str
    true_label: str
    status: str
    predicted_label: str  # a class, "unclear", or "" when there is no usable answer
    confidence: float | None
    model: str
    prompt_ref: str
    prompt_sha256: str
    cache_hit: bool
    request_id: str  # Anthropic's request id; "" on a cache hit or when none was received
    cost_eur: Decimal | None  # None for a failed call: its cost is in llm_calls, not known here


def _csv_bytes(header: list[str], rows: list[list[str]]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8")


def _read_rows(path: Path, required: tuple[str, ...]) -> tuple[list[str], list[dict[str, str]]]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as error:
        raise PredictionFileError(f"Cannot read {path}: {error.strerror or 'read error'}") from None
    reader = csv.DictReader(io.StringIO(text))
    header = list(reader.fieldnames or [])
    missing = [name for name in required if name not in header]
    if missing:
        raise PredictionFileError(f"{path} lacks the column(s): {', '.join(missing)}.")
    rows = list(reader)
    if not rows:
        raise PredictionFileError(f"{path} has no rows.")
    return header, rows


def _parse_int(path: Path, value: str, column: str) -> int:
    try:
        return int(value)
    except ValueError:
        raise PredictionFileError(f"{path}: {column} is not a whole number.") from None


def _parse_probability(path: Path, value: str, column: str) -> float:
    try:
        number = float(value)
    except ValueError:
        raise PredictionFileError(f"{path}: {column} is not a number.") from None
    if not 0.0 <= number <= 1.0:
        raise PredictionFileError(f"{path}: {column} is outside 0 to 1.")
    return number


# ---------------------------------------------------------------- baseline


def baseline_csv(predictions: list[BaselinePrediction], classes: list[str]) -> bytes:
    header = [*BASELINE_FIELDS, *(f"{PROBABILITY_PREFIX}{label}" for label in classes)]
    rows = [
        [
            p.condition,
            str(p.repeat),
            str(p.fold),
            p.pmcid,
            p.true_label,
            p.predicted_label,
            *(f"{probability:.6f}" for probability in p.probabilities),
        ]
        for p in predictions
    ]
    return _csv_bytes(header, rows)


def read_baseline_csv(path: Path) -> tuple[list[str], list[BaselinePrediction]]:
    """The classes (from the `p_<class>` columns) and the predictions."""
    header, rows = _read_rows(path, BASELINE_FIELDS)
    classes = [name.removeprefix(PROBABILITY_PREFIX) for name in header if name.startswith("p_")]
    if len(classes) < 2:
        raise PredictionFileError(f"{path} needs at least two p_<class> columns.")
    predictions: list[BaselinePrediction] = []
    for row in rows:
        if row["predicted_label"] not in classes or row["true_label"] not in classes:
            raise PredictionFileError(f"{path}: a label in row {row['pmcid']} is not a class.")
        predictions.append(
            BaselinePrediction(
                condition=row["condition"],
                repeat=_parse_int(path, row["repeat"], "repeat"),
                fold=_parse_int(path, row["fold"], "fold"),
                pmcid=row["pmcid"],
                true_label=row["true_label"],
                predicted_label=row["predicted_label"],
                probabilities=tuple(
                    _parse_probability(path, row[f"{PROBABILITY_PREFIX}{label}"], "probability")
                    for label in classes
                ),
            )
        )
    return classes, predictions


def baseline_outcomes(predictions: list[BaselinePrediction]) -> list[Outcome]:
    return [Outcome(p.pmcid, p.true_label, p.predicted_label, p.confidence) for p in predictions]


# ---------------------------------------------------------------- LLM


def llm_csv(predictions: list[LLMPrediction]) -> bytes:
    rows = [
        [
            p.condition,
            p.pmcid,
            p.true_label,
            p.status,
            p.predicted_label,
            "" if p.confidence is None else f"{p.confidence:.4f}",
            p.model,
            p.prompt_ref,
            p.prompt_sha256,
            "true" if p.cache_hit else "false",
            p.request_id,
            "" if p.cost_eur is None else f"{p.cost_eur:.6f}",
        ]
        for p in predictions
    ]
    return _csv_bytes(list(LLM_FIELDS), rows)


def read_llm_csv(path: Path) -> list[LLMPrediction]:
    _, rows = _read_rows(path, LLM_FIELDS)
    predictions: list[LLMPrediction] = []
    for row in rows:
        if row["status"] not in STATUSES:
            raise PredictionFileError(f"{path}: unknown status {row['status']!r}.")
        try:
            cost = Decimal(row["cost_eur"]) if row["cost_eur"] else None
        except InvalidOperation:
            raise PredictionFileError(f"{path}: cost_eur is not a number.") from None
        if row["cache_hit"] not in ("true", "false"):
            raise PredictionFileError(f"{path}: cache_hit must be true or false.")
        predictions.append(
            LLMPrediction(
                condition=row["condition"],
                pmcid=row["pmcid"],
                true_label=row["true_label"],
                status=row["status"],
                predicted_label=row["predicted_label"],
                confidence=(
                    _parse_probability(path, row["confidence"], "confidence")
                    if row["confidence"]
                    else None
                ),
                model=row["model"],
                prompt_ref=row["prompt_ref"],
                prompt_sha256=row["prompt_sha256"],
                cache_hit=row["cache_hit"] == "true",
                request_id=row["request_id"],
                cost_eur=cost,
            )
        )
    return predictions


def llm_outcomes(predictions: list[LLMPrediction]) -> list[Outcome]:
    """No usable answer becomes NO_ANSWER; `unclear` stays UNCLEAR (both count as wrong)."""
    outcomes: list[Outcome] = []
    for p in predictions:
        if p.status == STATUS_UNCLEAR:
            outcomes.append(Outcome(p.pmcid, p.true_label, UNCLEAR, None))
        elif p.status == STATUS_ANSWERED:
            outcomes.append(Outcome(p.pmcid, p.true_label, p.predicted_label, p.confidence))
        else:
            outcomes.append(Outcome(p.pmcid, p.true_label, NO_ANSWER, None))
    return outcomes
