"""The simulated baseline (task 5.2) as the KPI code needs it: the model's inputs and its
three compared scenarios.

The human minutes of the automated flow follow some of the baseline's own values (an email
or a copied row costs what the simulated baseline charges in the scenario it is compared
with), so the KPI code needs the baseline's parameters and its per-file inputs, not only its
results.
"""

from collections.abc import Sequence
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from lifesciences_platform.analytics.baseline.assumptions import scenarios
from lifesciences_platform.analytics.baseline.model import (
    BaselineInputError,
    ScenarioResult,
    Submission,
    load_batch,
    simulate,
)
from lifesciences_platform.analytics.kpis.batch import KpiInputError

BASELINE_SCENARIOS = ("central", "all_low", "all_high")


class BaselineModel(BaseModel):
    """What the simulated baseline says about one batch, at the three compared scenarios."""

    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    submissions: tuple[Submission, ...]
    scenarios: dict[str, ScenarioResult]


def baseline_model(submissions: Sequence[Submission]) -> BaselineModel:
    chosen = {s.name: simulate(submissions, s) for s in scenarios() if s.name in BASELINE_SCENARIOS}
    return BaselineModel(submissions=tuple(submissions), scenarios=chosen)


def simulated_baseline(batch_dir: Path) -> BaselineModel:
    """The task 5.2 model for the same batch."""
    try:
        return baseline_model(load_batch(batch_dir))
    except BaselineInputError as error:
        raise KpiInputError(f"simulated baseline: {error}") from None
