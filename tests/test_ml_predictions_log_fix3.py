"""
Tests for ML Registry Fix #3 (Epic 11 — Production Readiness).

The bug: ml_predictions_log was permanently empty because every consumer
route gated logging on `ab_test_id_used AND version_id_used`. With no
A/B tests configured (the steady state), the AND failed and nothing
got logged — which left the A/B testing infrastructure structurally
dead.

The fix:
  1. ABTestManager.log_prediction now accepts ab_test_id=None (schema
     already permitted it — the Optional was just missing in Python).
  2. Consumer routes log when version_id_used is set, regardless of
     ab_test_id_used.

These tests pin the schema-level behavior. The route-level un-gating
is covered by inspection (single-line gate change in 5 Meta routes +
the recommendations route in call_analysis_api).
"""
from __future__ import annotations

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-tenant-isolation-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "TEXT"


from app.models.sqlalchemy_models import MLModelVersion, MLABTest, MLPredictionLog
from app.ml.model_registry import ABTestManager


@pytest.fixture
def db_session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    # FKs off: we exercise ml_predictions_log in isolation; users +
    # ml_ab_tests FK targets aren't part of this fixture.
    @event.listens_for(engine, "connect")
    def _fk_off(dbapi_conn, _):
        dbapi_conn.execute("PRAGMA foreign_keys=OFF")

    MLModelVersion.__table__.create(bind=engine)
    MLABTest.__table__.create(bind=engine)
    MLPredictionLog.__table__.create(bind=engine)

    Session = sessionmaker(bind=engine)
    sess = Session()
    try:
        yield sess
    finally:
        sess.close()


# ---------------------------------------------------------------------------
# Core: log_prediction with ab_test_id=None writes a row
# ---------------------------------------------------------------------------

def test_log_prediction_writes_row_without_ab_test(db_session):
    """Schema permits ab_test_id=None. The Python signature now matches.
    A row should be written with ab_test_id NULL and a real version_id."""
    log = ABTestManager(db_session).log_prediction(
        ab_test_id=None,
        model_version_id=42,
        model_type="creative",
        prediction_value=0.73,
        user_id=1,
        account_id="act_999",
        campaign_id="camp_123",
    )

    assert log.id is not None
    assert log.ab_test_id is None
    assert log.model_version_id == 42
    assert log.model_type == "creative"
    assert log.prediction_value == 0.73
    assert log.actual_value is None
    assert log.residual is None

    # And it actually got committed.
    refetch = db_session.query(MLPredictionLog).filter_by(id=log.id).one()
    assert refetch.ab_test_id is None
    assert refetch.prediction_value == 0.73


def test_log_prediction_with_actual_value_computes_residual(db_session):
    """Sanity: when caller provides actual_value, residual is computed."""
    log = ABTestManager(db_session).log_prediction(
        ab_test_id=None,
        model_version_id=42,
        model_type="lead",
        prediction_value=10.0,
        actual_value=12.5,
    )
    assert log.residual == 2.5


def test_log_prediction_with_ab_test_id_still_works(db_session):
    """Regression guard: callers that DO pass an ab_test_id should still
    land it. The un-gating doesn't break the A/B path."""
    log = ABTestManager(db_session).log_prediction(
        ab_test_id=7,
        model_version_id=42,
        model_type="lead",
        prediction_value=1.5,
    )
    assert log.ab_test_id == 7


# ---------------------------------------------------------------------------
# Un-gating verification: the production bug was the AND condition.
# Pin the behavior in code, not in test, by asserting the route-level
# gates have been replaced. This catches a regression where someone
# re-introduces the AND.
# ---------------------------------------------------------------------------

def test_meta_routes_no_longer_gate_on_ab_test_id():
    """The 5 Meta predict routes used `if ab_test_id_used and version_id_used`
    which guaranteed nothing logged when no A/B test was running. After
    Fix #3, the gate should be `if version_id_used` alone."""
    from pathlib import Path

    src = Path(__file__).resolve().parents[1] / "app" / "routes" / "meta_ml_api.py"
    text = src.read_text(encoding="utf-8")
    assert "if ab_test_id_used and version_id_used:" not in text, (
        "Found the old AND-gated log_prediction call site in meta_ml_api.py "
        "— Fix #3 was reverted. The gate must be `if version_id_used:` so "
        "predictions land in ml_predictions_log even without an A/B test."
    )
    # Sanity: the un-gated form is present at least once.
    assert "if version_id_used:" in text


def test_call_analysis_logs_on_recommendations():
    """The /recommendations endpoint in call_analysis_api should call
    ABTestManager.log_prediction after the model serves a result."""
    from pathlib import Path

    src = Path(__file__).resolve().parents[1] / "app" / "routes" / "call_analysis_api.py"
    text = src.read_text(encoding="utf-8")
    assert "ABTestManager(db).log_prediction(" in text, (
        "Fix #3 expects the /recommendations route to log predictions, "
        "but no ABTestManager.log_prediction call is present in "
        "call_analysis_api.py."
    )
    assert 'model_type="call_prediction"' in text
