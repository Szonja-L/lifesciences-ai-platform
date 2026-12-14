"""The processing-time run against the real API and database, on a few manifests of batch v1."""

from datetime import date
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session

from lifesciences_platform.analytics.kpis.batch import EvaluationBatch, load_evaluation_batch
from lifesciences_platform.analytics.kpis.measure import validate_batch
from lifesciences_platform.analytics.kpis.timing import TimingError, time_batch
from lifesciences_platform.analytics.synthetic_batch.models import Category
from lifesciences_platform.api.dependencies import get_validation_date
from lifesciences_platform.common.config import Settings, get_settings
from lifesciences_platform.workflows.models import Submission

pytestmark = pytest.mark.db

BATCH = Path(__file__).resolve().parents[2] / "evaluation" / "batches" / "v1"


def one_per_category() -> EvaluationBatch:
    batch = load_evaluation_batch(BATCH)
    chosen = tuple(
        next(r for r in batch.submissions if r.category is category) for category in Category
    )
    return batch.model_copy(update={"submissions": chosen})


@pytest.fixture
def batch_client(app: FastAPI, session: Session, upload_dir: Path) -> TestClient:
    """The API with the batch's limits and date, and a database with no submissions."""
    batch = load_evaluation_batch(BATCH)
    app.dependency_overrides[get_settings] = lambda: Settings(
        upload_dir=upload_dir,
        max_upload_bytes=5 * 1024 * 1024,
        max_manifest_rows=batch.info.max_data_rows,
    )
    app.dependency_overrides[get_validation_date] = lambda: batch.info.reference_date
    session.execute(delete(Submission))  # rolled back with the test: nothing is lost
    session.commit()
    return TestClient(app)


def test_uploads_are_stored_as_the_engine_reports_them(batch_client: TestClient) -> None:
    batch = one_per_category()
    expected = validate_batch(batch)
    record = time_batch(
        batch_client, batch, expected, recorded_on=date(2026, 12, 6), setup="test client"
    )
    assert record.summary.reached_final_state == len(Category)
    assert record.compared_with_engine == len(Category)
    assert record.disagreements == ()
    with pytest.raises(TimingError, match="already holds"):
        time_batch(
            batch_client, batch, expected, recorded_on=date(2026, 12, 6), setup="test client"
        )
