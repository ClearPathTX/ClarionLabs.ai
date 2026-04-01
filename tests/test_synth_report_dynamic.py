"""
Tests for dynamic synth report — verifies that the report adapts
based on which data sources have data for an organization.

Uses mocking since synth report queries use PostgreSQL-specific
functions (date_trunc) that don't work in SQLite.
"""
import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-tenant-isolation-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest
from unittest.mock import patch, MagicMock
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routes import synth_report_api
from app.core.tenant import TenantContext


# ---------------------------------------------------------------------------
# Test app setup
# ---------------------------------------------------------------------------

ORG_ID = "00000000-0000-4000-a000-aaaaaaaa0001"

app = FastAPI()
app.include_router(synth_report_api.router)


def mock_tenant():
    tenant = MagicMock(spec=TenantContext)
    tenant.org_id = ORG_ID
    return tenant


def mock_db_factory():
    return MagicMock()


app.dependency_overrides[synth_report_api.get_tenant_context] = mock_tenant
app.dependency_overrides[synth_report_api.get_db] = mock_db_factory

client = TestClient(app)


# ---------------------------------------------------------------------------
# Helper to mock _detect_available_data
# ---------------------------------------------------------------------------

def _make_available_data(
    google_ads=False,
    meta_ads=False,
    salesforce=False,
    meta_leads=False,
    google_conversions=False,
):
    return {
        "google_ads": google_ads,
        "meta_ads": meta_ads,
        "salesforce": salesforce,
        "meta_leads": meta_leads,
        "google_conversions": google_conversions,
    }


# ---------------------------------------------------------------------------
# Tests for _detect_available_data behavior in /kpis
# ---------------------------------------------------------------------------

class TestKPIsAvailableData:
    """Verify that /kpis returns available_data and adapts queries."""

    @patch("app.routes.synth_report_api._detect_available_data")
    def test_no_data_returns_all_zeros(self, mock_detect):
        """Org with no data should return zeros and all available_data=False."""
        mock_detect.return_value = _make_available_data()

        resp = client.get("/synth-report/kpis")
        assert resp.status_code == 200
        data = resp.json()

        assert data["available_data"] == {
            "google_ads": False,
            "meta_ads": False,
            "salesforce": False,
            "meta_leads": False,
            "google_conversions": False,
        }
        assert data["summary"]["spend"] == 0
        assert data["summary"]["clicks"] == 0
        assert data["summary"]["leads"] == 0
        assert data["summary"]["vobs"] == 0
        assert data["summary"]["admissions"] == 0
        assert data["channels"]["google"]["spend"] == 0
        assert data["channels"]["meta"]["spend"] == 0
        assert data["daily_trend"] == []

    @patch("app.routes.synth_report_api._detect_available_data")
    def test_google_only_skips_meta_queries(self, mock_detect):
        """Org with only Google data should return Google metrics, Meta zeros."""
        mock_detect.return_value = _make_available_data(google_ads=True)

        # Mock the DB session that gets injected
        mock_db = MagicMock()
        # Google spend query
        mock_db.query.return_value.filter.return_value.scalar.return_value = 5_000_000  # $5 in micros
        # Google impressions/clicks
        mock_db.query.return_value.filter.return_value.one.return_value = (1000, 50)
        # Google daily spend
        mock_db.query.return_value.filter.return_value.group_by.return_value.all.return_value = []

        app.dependency_overrides[synth_report_api.get_db] = lambda: mock_db

        resp = client.get("/synth-report/kpis")
        assert resp.status_code == 200
        data = resp.json()

        assert data["available_data"]["google_ads"] is True
        assert data["available_data"]["meta_ads"] is False
        # Meta should be zero
        assert data["channels"]["meta"]["spend"] == 0
        assert data["channels"]["meta"]["clicks"] == 0

        # Restore default mock
        app.dependency_overrides[synth_report_api.get_db] = mock_db_factory

    @patch("app.routes.synth_report_api._detect_available_data")
    def test_available_data_includes_conversions_flag(self, mock_detect):
        """When google_conversions is True, conversions field should be populated."""
        mock_detect.return_value = _make_available_data(
            google_ads=True, google_conversions=True
        )

        mock_db = MagicMock()
        # Google spend
        mock_db.query.return_value.filter.return_value.scalar.return_value = 0
        # Google clicks/impressions
        mock_db.query.return_value.filter.return_value.one.return_value = (0, 0)
        # Google daily
        mock_db.query.return_value.filter.return_value.group_by.return_value.all.return_value = []

        app.dependency_overrides[synth_report_api.get_db] = lambda: mock_db

        resp = client.get("/synth-report/kpis")
        assert resp.status_code == 200
        data = resp.json()

        assert data["available_data"]["google_conversions"] is True
        # Conversions field should exist (may be 0 from mock)
        assert "conversions" in data["summary"]
        assert "conversion_value" in data["summary"]

        app.dependency_overrides[synth_report_api.get_db] = mock_db_factory


class TestKPIsResponseSchema:
    """Verify the response schema includes new fields."""

    @patch("app.routes.synth_report_api._detect_available_data")
    def test_response_has_available_data_field(self, mock_detect):
        mock_detect.return_value = _make_available_data()

        resp = client.get("/synth-report/kpis")
        assert resp.status_code == 200
        data = resp.json()

        assert "available_data" in data
        assert isinstance(data["available_data"], dict)
        for key in ["google_ads", "meta_ads", "salesforce", "meta_leads", "google_conversions"]:
            assert key in data["available_data"]

    @patch("app.routes.synth_report_api._detect_available_data")
    def test_channel_kpis_has_conversion_fields(self, mock_detect):
        mock_detect.return_value = _make_available_data()

        resp = client.get("/synth-report/kpis")
        data = resp.json()

        google = data["channels"]["google"]
        # When no google_conversions data, these should be None
        assert "conversions" in google
        assert "conversion_value" in google


class TestCampaignsEndpoint:
    """Verify /campaigns adapts to available data."""

    @patch("app.routes.synth_report_api._detect_available_data")
    def test_no_data_returns_empty_list(self, mock_detect):
        mock_detect.return_value = _make_available_data()

        resp = client.get("/synth-report/campaigns")
        assert resp.status_code == 200
        assert resp.json() == []

    @patch("app.routes.synth_report_api._detect_available_data")
    def test_meta_only_skips_google(self, mock_detect):
        """When only Meta data exists, Google queries are skipped."""
        mock_detect.return_value = _make_available_data(meta_ads=True)

        mock_db = MagicMock()
        # Meta spend rows
        mock_db.query.return_value.filter.return_value.group_by.return_value.all.return_value = []

        app.dependency_overrides[synth_report_api.get_db] = lambda: mock_db

        resp = client.get("/synth-report/campaigns")
        assert resp.status_code == 200
        assert resp.json() == []

        app.dependency_overrides[synth_report_api.get_db] = mock_db_factory


class TestLeadsEndpoint:
    """Verify /leads adapts to available data."""

    @patch("app.routes.synth_report_api._detect_available_data")
    def test_no_data_returns_empty(self, mock_detect):
        mock_detect.return_value = _make_available_data()

        resp = client.get("/synth-report/leads")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 0
        assert data["leads"] == []

    @patch("app.routes.synth_report_api._detect_available_data")
    def test_meta_leads_fallback_when_no_sf(self, mock_detect):
        """When Meta leads exist but no Salesforce, should query organization_meta_leads."""
        mock_detect.return_value = _make_available_data(meta_leads=True)

        mock_db = MagicMock()
        mock_lead = MagicMock()
        mock_lead.id = 1
        mock_lead.full_name = "Test Lead"
        mock_lead.phone_number = "+15551234567"
        mock_lead.campaign_name = "Test Campaign"
        mock_lead.campaign_id = "123"
        mock_lead.created_at = None
        mock_lead.status = "new"

        mock_db.query.return_value.filter.return_value.order_by.return_value.all.return_value = [mock_lead]

        app.dependency_overrides[synth_report_api.get_db] = lambda: mock_db

        resp = client.get("/synth-report/leads?channel=meta")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 1
        assert data["leads"][0]["channel"] == "meta"
        assert data["leads"][0]["contact_name"] == "Test Lead"
        assert data["leads"][0]["vob_verified"] is False
        assert data["leads"][0]["admitted"] is False

        app.dependency_overrides[synth_report_api.get_db] = mock_db_factory


class TestWeeklyEndpoint:
    """Verify /weekly adapts to available data."""

    @patch("app.routes.synth_report_api._detect_available_data")
    def test_no_data_returns_empty(self, mock_detect):
        mock_detect.return_value = _make_available_data()

        resp = client.get("/synth-report/weekly")
        assert resp.status_code == 200
        assert resp.json() == []


class TestPowerDialerLeadRemoved:
    """Verify PowerDialerLead is no longer used in synth report."""

    def test_no_power_dialer_import(self):
        """synth_report_api should not import PowerDialerLead."""
        import inspect
        source = inspect.getsource(synth_report_api)
        assert "PowerDialerLead" not in source

    def test_imports_organization_meta_lead(self):
        """synth_report_api should import OrganizationMetaLead."""
        import inspect
        source = inspect.getsource(synth_report_api)
        assert "OrganizationMetaLead" in source

    def test_imports_conversion_action(self):
        """synth_report_api should import ConversionAction."""
        import inspect
        source = inspect.getsource(synth_report_api)
        assert "ConversionAction" in source
