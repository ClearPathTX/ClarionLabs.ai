"""
Tests for the new tab-based synth report endpoints.

Tests:
  - /synth-report/available-tabs
  - /synth-report/google/summary
  - /synth-report/meta/summary
  - /synth-report/sf-leads/summary
  - /synth-report/sf-leads/leads
  - /synth-report/sf-leads/source-breakdown
  - /synth-report/sf-opps/summary
  - /synth-report/sf-opps/opportunities
  - /synth-report/sf-opps/source-breakdown
  - /synth-report/views CRUD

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
USER_ID = 1


def mock_tenant():
    tenant = MagicMock(spec=TenantContext)
    tenant.org_id = ORG_ID
    tenant.user = MagicMock()
    tenant.user.id = USER_ID
    return tenant


def mock_db_factory():
    return MagicMock()


app = FastAPI()
app.include_router(synth_report_api.router)

app.dependency_overrides[synth_report_api.get_tenant_context] = mock_tenant
app.dependency_overrides[synth_report_api.get_db] = mock_db_factory

client = TestClient(app)


# ---------------------------------------------------------------------------
# available-tabs
# ---------------------------------------------------------------------------

class TestAvailableTabs:

    @patch("app.routes.synth_report_api._detect_available_data")
    def test_all_data(self, mock_detect):
        mock_detect.return_value = {
            "google_ads": True, "meta_ads": True, "salesforce": True,
            "meta_leads": True, "google_conversions": True, "sf_opportunities": True,
        }
        resp = client.get("/synth-report/available-tabs")
        assert resp.status_code == 200
        data = resp.json()
        assert data["google_ads"] is True
        assert data["meta_ads"] is True
        assert data["sf_leads"] is True
        assert data["sf_opportunities"] is True

    @patch("app.routes.synth_report_api._detect_available_data")
    def test_no_data(self, mock_detect):
        mock_detect.return_value = {
            "google_ads": False, "meta_ads": False, "salesforce": False,
            "meta_leads": False, "google_conversions": False, "sf_opportunities": False,
        }
        resp = client.get("/synth-report/available-tabs")
        assert resp.status_code == 200
        data = resp.json()
        assert data["google_ads"] is False
        assert data["meta_ads"] is False
        assert data["sf_leads"] is False
        assert data["sf_opportunities"] is False

    @patch("app.routes.synth_report_api._detect_available_data")
    def test_conversions_only_shows_google_tab(self, mock_detect):
        """Google tab should show even if only conversion_actions data exists."""
        mock_detect.return_value = {
            "google_ads": False, "meta_ads": False, "salesforce": False,
            "meta_leads": False, "google_conversions": True, "sf_opportunities": False,
        }
        resp = client.get("/synth-report/available-tabs")
        assert resp.status_code == 200
        assert resp.json()["google_ads"] is True


# ---------------------------------------------------------------------------
# Google Ads Summary
# ---------------------------------------------------------------------------

class TestGoogleSummary:

    @patch("app.routes.synth_report_api._detect_available_data")
    def test_returns_structure(self, mock_detect):
        mock_detect.return_value = {
            "google_ads": True, "meta_ads": False, "salesforce": False,
            "meta_leads": False, "google_conversions": True, "sf_opportunities": False,
        }

        mock_db = MagicMock()

        # Summary totals: cost_micros, impressions, clicks, conversions, conversion_value
        mock_db.query.return_value.filter.return_value.one.return_value = (
            5_000_000, 10000, 500, 25.0, 1500.0
        )

        # Conversion goals
        mock_db.query.return_value.filter.return_value.group_by.return_value.all.return_value = []

        # Campaign summary
        mock_db.query.return_value.filter.return_value.group_by.return_value.all.return_value = []

        # Daily trend
        mock_db.query.return_value.filter.return_value.group_by.return_value.order_by.return_value.all.return_value = []

        app.dependency_overrides[synth_report_api.get_db] = lambda: mock_db

        resp = client.get("/synth-report/google/summary")
        assert resp.status_code == 200
        data = resp.json()

        assert "summary" in data
        assert "conversion_goals" in data
        assert "campaigns" in data
        assert "daily_trend" in data
        assert "period" in data

        app.dependency_overrides[synth_report_api.get_db] = mock_db_factory


# ---------------------------------------------------------------------------
# Meta Ads Summary
# ---------------------------------------------------------------------------

class TestMetaSummary:

    @patch("app.routes.synth_report_api._detect_available_data")
    def test_returns_structure(self, mock_detect):
        mock_detect.return_value = {
            "google_ads": False, "meta_ads": True, "salesforce": False,
            "meta_leads": True, "google_conversions": False, "sf_opportunities": False,
        }

        mock_db = MagicMock()

        # Summary totals: spend, impressions, clicks, reach
        mock_db.query.return_value.filter.return_value.one.return_value = (
            2500.50, 50000, 1200, 40000
        )

        # Total leads count
        mock_db.query.return_value.filter.return_value.scalar.return_value = 35

        # Campaign spend
        mock_db.query.return_value.filter.return_value.group_by.return_value.all.return_value = []

        # Daily trend
        mock_db.query.return_value.filter.return_value.group_by.return_value.order_by.return_value.all.return_value = []

        app.dependency_overrides[synth_report_api.get_db] = lambda: mock_db

        resp = client.get("/synth-report/meta/summary")
        assert resp.status_code == 200
        data = resp.json()

        assert "summary" in data
        assert "campaigns" in data
        assert "daily_trend" in data
        assert "period" in data

        app.dependency_overrides[synth_report_api.get_db] = mock_db_factory


# ---------------------------------------------------------------------------
# SF Leads Summary
# ---------------------------------------------------------------------------

class TestSFLeadsSummary:

    def test_returns_structure(self):
        mock_db = MagicMock()

        # Stage mappings query
        mock_db.query.return_value.filter.return_value.all.return_value = []

        # Stage counts query
        mock_db.query.return_value.filter.return_value.group_by.return_value.all.return_value = []

        app.dependency_overrides[synth_report_api.get_db] = lambda: mock_db

        resp = client.get("/synth-report/sf-leads/summary")
        assert resp.status_code == 200
        data = resp.json()

        assert "total_leads" in data
        assert "funnel" in data
        assert "period" in data
        assert isinstance(data["funnel"], list)

        app.dependency_overrides[synth_report_api.get_db] = mock_db_factory


class TestSFLeadsList:

    def test_returns_paginated_list(self):
        mock_db = MagicMock()

        # Count
        mock_db.query.return_value.filter.return_value.count.return_value = 0

        # Leads list
        mock_db.query.return_value.filter.return_value.order_by.return_value.offset.return_value.limit.return_value.all.return_value = []

        app.dependency_overrides[synth_report_api.get_db] = lambda: mock_db

        resp = client.get("/synth-report/sf-leads/leads")
        assert resp.status_code == 200
        data = resp.json()

        assert "total" in data
        assert "page" in data
        assert "leads" in data
        assert data["total"] == 0
        assert data["leads"] == []

        app.dependency_overrides[synth_report_api.get_db] = mock_db_factory


class TestSFLeadsSourceBreakdown:

    def test_returns_breakdown(self):
        mock_db = MagicMock()

        # Source mappings
        mock_db.query.return_value.filter.return_value.all.return_value = []

        # Lead rows
        mock_db.query.return_value.filter.return_value.group_by.return_value.all.return_value = []

        app.dependency_overrides[synth_report_api.get_db] = lambda: mock_db

        resp = client.get("/synth-report/sf-leads/source-breakdown")
        assert resp.status_code == 200
        data = resp.json()

        assert "breakdown" in data
        assert "period" in data

        app.dependency_overrides[synth_report_api.get_db] = mock_db_factory


# ---------------------------------------------------------------------------
# SF Opportunities
# ---------------------------------------------------------------------------

class TestSFOppsSummary:

    def test_returns_structure(self):
        mock_db = MagicMock()

        mock_db.query.return_value.filter.return_value.all.return_value = []
        mock_db.query.return_value.filter.return_value.group_by.return_value.all.return_value = []

        app.dependency_overrides[synth_report_api.get_db] = lambda: mock_db

        resp = client.get("/synth-report/sf-opps/summary")
        assert resp.status_code == 200
        data = resp.json()

        assert "total_opportunities" in data
        assert "total_amount" in data
        assert "funnel" in data

        app.dependency_overrides[synth_report_api.get_db] = mock_db_factory


class TestSFOppsList:

    def test_returns_paginated_list(self):
        mock_db = MagicMock()

        mock_db.query.return_value.filter.return_value.count.return_value = 0
        mock_db.query.return_value.filter.return_value.order_by.return_value.offset.return_value.limit.return_value.all.return_value = []

        app.dependency_overrides[synth_report_api.get_db] = lambda: mock_db

        resp = client.get("/synth-report/sf-opps/opportunities")
        assert resp.status_code == 200
        data = resp.json()

        assert "total" in data
        assert "opportunities" in data

        app.dependency_overrides[synth_report_api.get_db] = mock_db_factory


# ---------------------------------------------------------------------------
# Saved Views
# ---------------------------------------------------------------------------

class TestSavedViews:

    def test_list_views_empty(self):
        mock_db = MagicMock()
        mock_db.query.return_value.filter.return_value.order_by.return_value.all.return_value = []

        app.dependency_overrides[synth_report_api.get_db] = lambda: mock_db

        resp = client.get("/synth-report/views")
        assert resp.status_code == 200
        assert resp.json() == []

        app.dependency_overrides[synth_report_api.get_db] = mock_db_factory

    def test_create_view(self):
        mock_db = MagicMock()
        mock_view = MagicMock()
        mock_view.id = 1
        mock_view.report_type = "google_ads"
        mock_view.name = "My View"
        mock_view.filters = {"date_range": "30d"}
        mock_view.is_default = False

        mock_db.add = MagicMock()
        mock_db.commit = MagicMock()
        mock_db.refresh = MagicMock(side_effect=lambda v: None)

        # After refresh, the view object should have the expected values
        app.dependency_overrides[synth_report_api.get_db] = lambda: mock_db

        resp = client.post("/synth-report/views", json={
            "report_type": "google_ads",
            "name": "My View",
            "filters": {"date_range": "30d"},
        })
        assert resp.status_code == 200

        app.dependency_overrides[synth_report_api.get_db] = mock_db_factory

    def test_create_view_missing_name(self):
        mock_db = MagicMock()
        app.dependency_overrides[synth_report_api.get_db] = lambda: mock_db

        resp = client.post("/synth-report/views", json={
            "report_type": "google_ads",
        })
        assert resp.status_code == 400

        app.dependency_overrides[synth_report_api.get_db] = mock_db_factory

    def test_create_view_invalid_report_type(self):
        mock_db = MagicMock()
        app.dependency_overrides[synth_report_api.get_db] = lambda: mock_db

        resp = client.post("/synth-report/views", json={
            "report_type": "invalid",
            "name": "Bad View",
        })
        assert resp.status_code == 400

        app.dependency_overrides[synth_report_api.get_db] = mock_db_factory

    def test_delete_view_not_found(self):
        mock_db = MagicMock()
        mock_db.query.return_value.filter.return_value.first.return_value = None

        app.dependency_overrides[synth_report_api.get_db] = lambda: mock_db

        resp = client.delete("/synth-report/views/999")
        assert resp.status_code == 404

        app.dependency_overrides[synth_report_api.get_db] = mock_db_factory


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

class TestSynthFunnelConstants:
    """Verify the new funnel constants are set up correctly."""

    def test_synth_funnel_has_6_stages(self):
        from app.constants.salesforce_mapping import SYNTH_FUNNEL_STAGES
        assert len(SYNTH_FUNNEL_STAGES) == 6
        assert set(SYNTH_FUNNEL_STAGES.keys()) == {"new", "pending_vob", "viable_vob", "pitched", "admitted", "referred_out"}

    def test_stage_to_funnel_maps_all_included_stages(self):
        from app.constants.salesforce_mapping import STAGE_TO_FUNNEL, SYNTH_FUNNEL_STAGES
        for funnel_key, info in SYNTH_FUNNEL_STAGES.items():
            for std_stage in info["includes"]:
                assert STAGE_TO_FUNNEL[std_stage] == funnel_key

    def test_lead_source_groups_has_defaults(self):
        from app.constants.salesforce_mapping import STANDARD_LEAD_SOURCE_GROUPS
        assert "google_ads" in STANDARD_LEAD_SOURCE_GROUPS
        assert "meta_ads" in STANDARD_LEAD_SOURCE_GROUPS
        assert "other" in STANDARD_LEAD_SOURCE_GROUPS

    def test_non_funnel_stages_defined(self):
        from app.constants.salesforce_mapping import NON_FUNNEL_STAGES
        assert NON_FUNNEL_STAGES == {"unmapped"}
        assert "referred_out" not in NON_FUNNEL_STAGES

    def test_opp_stage_field_concept_exists(self):
        from app.constants.salesforce_mapping import STANDARD_FIELD_CONCEPTS
        assert "opp_stage" in STANDARD_FIELD_CONCEPTS
        assert STANDARD_FIELD_CONCEPTS["opp_stage"]["category"] == "opportunity"
