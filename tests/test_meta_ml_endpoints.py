"""
Test Suite: Meta Ads ML API Endpoints (meta_ml_api.py)
Tests from MetaAdsTest1.md - Sections 16-21

Covers:
  16.x  Lead Prediction
  17.x  Fatigue Detection
  18.x  Demographic Optimization
  19.x  Creative Prediction
  20.x  Anomaly Detection
  21.x  Model Training
"""
import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-meta-ml-tests-minimum-32-chars!!!")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import json
import uuid
from datetime import datetime, timedelta
from unittest.mock import patch, MagicMock

import pytest
from fastapi import FastAPI, Depends
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.pool import StaticPool
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB, ARRAY

@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "TEXT"

@compiles(ARRAY, "sqlite")
def _compile_array_sqlite(type_, compiler, **kw):
    return "TEXT"

from sqlalchemy import BigInteger

@compiles(BigInteger, "sqlite")
def _compile_bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"

from app.db.session import Base, get_db
from app.models.sqlalchemy_models import (
    User, Organization, OrganizationMember,
    OrganizationMetaAdsAccount, MetaAdsCampaign, MetaAdsAd, MetaAdsInsightsDaily,
)
from app.core.security import get_current_active_user
from app.core.tenant import TenantContext, get_tenant_context
from app.routes.meta_ml_api import router


# =============================================================================
# In-memory SQLite database
# =============================================================================
SQLALCHEMY_DATABASE_URL = "sqlite://"

engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)


@event.listens_for(engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

ORG_ID = "org-a-0000-0000-000000000001"
ACCOUNT_ID = "act_123456789"


# =============================================================================
# Fixtures
# =============================================================================
@pytest.fixture(autouse=True)
def db_tables():
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def db():
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def seed(db):
    org = Organization(id=ORG_ID, name="Test Org", slug="test-org")
    db.add(org)
    db.commit()

    user = User(email="admin@test.com", hashed_password="fakehash",
                full_name="Admin", role="admin", is_active=True)
    db.add(user)
    db.commit()
    db.refresh(user)

    mem = OrganizationMember(id=str(uuid.uuid4()), organization_id=ORG_ID,
                             user_id=user.id, role="admin", status="active")
    db.add(mem)
    db.commit()

    acct = OrganizationMetaAdsAccount(
        id=str(uuid.uuid4()), account_id=ACCOUNT_ID, organization_id=ORG_ID,
        account_name="Test Account", is_active=True,
    )
    db.add(acct)
    db.commit()

    return user


def _build_app(current_user):
    app = FastAPI()
    app.include_router(router)

    def override_db():
        session = TestingSessionLocal()
        try:
            yield session
        finally:
            session.close()

    def override_user():
        return current_user

    def override_tenant():
        return TenantContext(
            organization=MagicMock(id=ORG_ID), membership=MagicMock(),
            user=current_user, org_id=ORG_ID, is_platform_admin=False,
        )

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_active_user] = override_user
    app.dependency_overrides[get_tenant_context] = override_tenant
    return app


@pytest.fixture
def client(seed):
    app = _build_app(seed)
    with TestClient(app) as c:
        yield c


# ===========================================================================
# 16.x Lead Prediction
# ===========================================================================
class TestLeadPrediction:

    def test_16_1_endpoint_exists(self, client):
        """POST /meta-ml/predict/leads is reachable."""
        resp = client.post("/meta-ml/predict/leads", json={"lookback_days": 30})
        # 503 (model not trained) or 200 are both valid — just not 404
        assert resp.status_code != 404

    def test_16_2_returns_503_when_model_not_trained(self, client):
        """Returns 503 when no trained model is available."""
        with patch("app.ml.meta_lead_prediction.MetaLeadPredictionModel") as MockModel:
            instance = MockModel.return_value
            instance.load.side_effect = FileNotFoundError("No model file")
            resp = client.post("/meta-ml/predict/leads", json={"lookback_days": 30})
            assert resp.status_code == 503

    def test_16_4_lookback_days_validation(self, client):
        """lookback_days must be between 7 and 365."""
        resp = client.post("/meta-ml/predict/leads", json={"lookback_days": 3})
        assert resp.status_code == 422
        resp = client.post("/meta-ml/predict/leads", json={"lookback_days": 400})
        assert resp.status_code == 422


# ===========================================================================
# 17.x Fatigue Detection
# ===========================================================================
class TestFatigueDetection:

    def test_17_1_endpoint_exists(self, client):
        resp = client.post("/meta-ml/detect/fatigue", json={"lookback_days": 30})
        assert resp.status_code != 404

    def test_17_2_lookback_days_validation(self, client):
        resp = client.post("/meta-ml/detect/fatigue", json={"lookback_days": 3})
        assert resp.status_code == 422
        resp = client.post("/meta-ml/detect/fatigue", json={"lookback_days": 100})
        assert resp.status_code == 422


# ===========================================================================
# 18.x Demographic Optimization
# ===========================================================================
class TestDemographicOptimization:

    def test_18_1_endpoint_exists(self, client):
        resp = client.post("/meta-ml/optimize/demographics", json={"lookback_days": 30})
        assert resp.status_code != 404

    def test_18_2_lookback_days_validation(self, client):
        resp = client.post("/meta-ml/optimize/demographics", json={"lookback_days": 3})
        assert resp.status_code == 422


# ===========================================================================
# 19.x Creative Prediction
# ===========================================================================
class TestCreativePrediction:

    def test_19_1_endpoint_exists(self, client):
        resp = client.post("/meta-ml/predict/creative", json={"lookback_days": 30})
        assert resp.status_code != 404

    def test_19_2_lookback_days_validation(self, client):
        resp = client.post("/meta-ml/predict/creative", json={"lookback_days": 3})
        assert resp.status_code == 422


# ===========================================================================
# 20.x Anomaly Detection
# ===========================================================================
class TestAnomalyDetection:

    def test_20_1_endpoint_exists(self, client):
        resp = client.post("/meta-ml/detect/anomalies", json={"lookback_days": 30})
        assert resp.status_code != 404

    def test_20_2_today_endpoint_exists(self, client):
        resp = client.get(f"/meta-ml/detect/anomalies/today/{ACCOUNT_ID}")
        assert resp.status_code != 404

    def test_20_3_lookback_days_validation(self, client):
        resp = client.post("/meta-ml/detect/anomalies", json={"lookback_days": 3})
        assert resp.status_code == 422


# ===========================================================================
# 21.x Model Training
# ===========================================================================
class TestModelTraining:

    def test_21_1_train_endpoint_exists(self, client):
        """POST /meta-ml/train/{model_type} is reachable."""
        with patch("app.workers.meta_ml_tasks.train_meta_model") as mock_task:
            mock_task.delay.return_value = MagicMock(id="task-123")
            resp = client.post("/meta-ml/train/lead", json={
                "model_type": "lead", "lookback_days": 120
            })
            assert resp.status_code != 404

    def test_21_2_invalid_model_type_rejected(self, client):
        """Invalid model_type returns 400."""
        resp = client.post("/meta-ml/train/invalid_model", json={
            "model_type": "invalid_model", "lookback_days": 120
        })
        assert resp.status_code in (400, 422)

    def test_21_3_training_status_endpoint_exists(self, client):
        """GET /meta-ml/train/status/{task_id} is reachable."""
        resp = client.get("/meta-ml/train/status/nonexistent-task")
        assert resp.status_code != 404

    def test_21_4_models_status_endpoint(self, client):
        """GET /meta-ml/models/status returns model statuses."""
        resp = client.get("/meta-ml/models/status")
        assert resp.status_code == 200
        data = resp.json()
        assert isinstance(data, dict)

    def test_21_5_predict_leads_accounts_endpoint(self, client):
        """GET /meta-ml/predict/leads/accounts is reachable."""
        resp = client.get("/meta-ml/predict/leads/accounts")
        assert resp.status_code != 404


# ===========================================================================
# Router Config
# ===========================================================================
class TestMLRouterConfig:

    def test_prefix_is_meta_ml(self):
        """Router prefix is /meta-ml, not /meta."""
        assert router.prefix == "/meta-ml"

    def test_all_expected_endpoints_exist(self):
        """All 10 ML endpoints are registered."""
        paths = [route.path for route in router.routes if hasattr(route, 'path')]
        expected = [
            "/predict/leads",
            "/predict/leads/accounts",
            "/detect/fatigue",
            "/optimize/demographics",
            "/predict/creative",
            "/detect/anomalies",
            "/train/{model_type}",
            "/train/status/{task_id}",
            "/models/status",
        ]
        for ep in expected:
            assert any(ep in p for p in paths), f"Missing endpoint: {ep}"
