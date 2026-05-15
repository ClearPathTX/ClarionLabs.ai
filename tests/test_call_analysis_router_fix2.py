"""
Tests for ML Registry Fix #2 (Epic 11 — Production Readiness).

Verifies that call_analysis_api routes through PredictionRouter +
UnifiedModelVersionManager instead of the module-level singleton, with
the same fallback-to-disk behavior the Meta endpoints use.

Behaviors covered:
  1. Router returns a version_id + load_version returns a classifier
     → helper returns a *fresh* model with that classifier (not the
     legacy singleton).
  2. Router returns (None, None) (cold registry)
     → helper falls back to disk and emits logger.warning.
  3. PredictionRouter raises (e.g. DB error)
     → helper falls back to disk and emits logger.warning.
  4. Router returns a version but load_version yields no classifier
     → helper falls back to disk and emits logger.warning.
"""
from __future__ import annotations

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-tenant-isolation-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

from unittest.mock import MagicMock, patch

import pytest


# Import the module under test. The helpers we exercise are private but
# stable — they are the test surface for this fix.
from app.routes import call_analysis_api
from app.routes.call_analysis_api import _load_call_model


# A sentinel classifier object — we don't need a real XGBoost model; the
# helper just assigns it to model.classifier and returns the wrapper.
class _FakeClassifier:
    pass


@pytest.fixture
def fake_db():
    """A MagicMock standing in for a SQLAlchemy Session. The helper only
    uses db to (a) instantiate PredictionRouter, (b) query MLModelVersion
    by id. We mock both at the module level so the real DB never matters."""
    return MagicMock(name="db")


@pytest.fixture(autouse=True)
def reset_legacy_singleton(monkeypatch):
    """Reset the legacy disk-singleton between tests so a previous test's
    fallback doesn't leak a cached model into the next."""
    monkeypatch.setattr(call_analysis_api, "_model", None)
    yield


@pytest.fixture
def stub_legacy_loader(monkeypatch):
    """Stub _legacy_load_from_disk so we don't touch the filesystem.
    Returns the sentinel model the fallback path produces, so tests can
    assert identity (`is`) to detect fallback vs router-hit."""
    legacy_model = MagicMock(name="legacy_model")
    legacy_model._is_legacy = True
    monkeypatch.setattr(
        call_analysis_api,
        "_legacy_load_from_disk",
        lambda: legacy_model,
    )
    return legacy_model


# ---------------------------------------------------------------------------
# 1. Router hit + classifier present → returns a fresh router-loaded model
# ---------------------------------------------------------------------------

def test_router_hit_returns_loaded_model(fake_db, stub_legacy_loader, monkeypatch):
    classifier = _FakeClassifier()
    fake_vrow = MagicMock(id=42, version_string="2.3.0")
    fake_db.query.return_value.filter_by.return_value.first.return_value = fake_vrow

    fake_router_cls = MagicMock()
    fake_router_cls.return_value.get_version_for_request.return_value = (42, None)

    fake_mgr_cls = MagicMock()
    fake_mgr_cls.return_value.load_version.return_value = (
        {"classifier": classifier, "feature_columns": ["a", "b"]},
        fake_vrow,
    )

    monkeypatch.setattr("app.ml.model_registry.PredictionRouter", fake_router_cls)
    monkeypatch.setattr("app.ml.model_registry.UnifiedModelVersionManager", fake_mgr_cls)

    model, version_id, ab_test_id = _load_call_model(fake_db, routing_key="campaign-7")

    # Critically: it must NOT be the legacy singleton.
    assert not getattr(model, "_is_legacy", False)
    assert model.classifier is classifier
    assert model.feature_columns == ["a", "b"]
    # Fix #3: surface version + ab_test ids so the route can log_prediction.
    assert version_id == 42
    assert ab_test_id is None

    fake_router_cls.return_value.get_version_for_request.assert_called_once_with(
        "call_prediction", "campaign-7"
    )
    fake_mgr_cls.return_value.load_version.assert_called_once_with(
        version_string="2.3.0"
    )


# ---------------------------------------------------------------------------
# 2. Router miss (cold registry) → fallback to disk + warning
# ---------------------------------------------------------------------------

def test_router_miss_falls_back_to_disk(fake_db, stub_legacy_loader, monkeypatch, caplog):
    fake_router_cls = MagicMock()
    fake_router_cls.return_value.get_version_for_request.return_value = (None, None)

    fake_mgr_cls = MagicMock()  # should NOT be called when version_id is None

    monkeypatch.setattr("app.ml.model_registry.PredictionRouter", fake_router_cls)
    monkeypatch.setattr("app.ml.model_registry.UnifiedModelVersionManager", fake_mgr_cls)

    model, version_id, ab_test_id = _load_call_model(fake_db, routing_key="campaign-7")

    assert model is stub_legacy_loader
    # Fix #3: fallback path has nothing valid to log against.
    assert version_id is None
    assert ab_test_id is None
    fake_mgr_cls.return_value.load_version.assert_not_called()


# ---------------------------------------------------------------------------
# 3. Router raises → fallback to disk + WARNING level log (not debug)
# ---------------------------------------------------------------------------

def test_router_raises_falls_back_to_disk_with_warning(
    fake_db, stub_legacy_loader, monkeypatch
):
    fake_router_cls = MagicMock()
    fake_router_cls.return_value.get_version_for_request.side_effect = RuntimeError(
        "DB connection refused"
    )

    monkeypatch.setattr("app.ml.model_registry.PredictionRouter", fake_router_cls)

    warnings: list[str] = []

    def _warn(msg, *a, **kw):
        warnings.append(str(msg))

    monkeypatch.setattr(call_analysis_api.logger, "warning", _warn)

    model, version_id, ab_test_id = _load_call_model(fake_db, routing_key="campaign-7")

    assert model is stub_legacy_loader
    assert version_id is None and ab_test_id is None
    # Per ticket: fallback emits WARNING (not debug). Surface the failing
    # router error in the message so on-call sees why we fell back.
    assert any("DB connection refused" in m for m in warnings), warnings


# ---------------------------------------------------------------------------
# 4. Router returns version but load_version yields no classifier
# ---------------------------------------------------------------------------

def test_router_hit_without_classifier_falls_back(
    fake_db, stub_legacy_loader, monkeypatch
):
    fake_vrow = MagicMock(id=42, version_string="2.3.0")
    fake_db.query.return_value.filter_by.return_value.first.return_value = fake_vrow

    fake_router_cls = MagicMock()
    fake_router_cls.return_value.get_version_for_request.return_value = (42, None)

    fake_mgr_cls = MagicMock()
    # Registry hit but the loaded pkls have no classifier — same
    # silent-failure shape that Fix #1 was designed to prevent on the
    # producer side. Here we make sure the consumer also tolerates it.
    fake_mgr_cls.return_value.load_version.return_value = (
        {"feature_columns": ["a", "b"]},
        fake_vrow,
    )

    monkeypatch.setattr("app.ml.model_registry.PredictionRouter", fake_router_cls)
    monkeypatch.setattr("app.ml.model_registry.UnifiedModelVersionManager", fake_mgr_cls)

    warnings: list[str] = []
    monkeypatch.setattr(
        call_analysis_api.logger, "warning",
        lambda msg, *a, **kw: warnings.append(str(msg)),
    )

    model, version_id, ab_test_id = _load_call_model(fake_db, routing_key="campaign-7")

    assert model is stub_legacy_loader
    assert version_id is None and ab_test_id is None
    assert any("without a classifier" in m for m in warnings), warnings
