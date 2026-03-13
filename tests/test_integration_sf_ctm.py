"""
Integration tests for SF/CTM/Cross-Attribution wiring into data_fetcher,
account_resolver, and google_insights gate logic.
"""

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-minimum-32-chars-long-for-testing")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest
from unittest.mock import MagicMock, patch

from app.llm.data_fetcher import EnhancedDataFetcher
from app.llm.account_resolver import AccountResolver


# ============================================================================
# _determine_tables_needed routing
# ============================================================================

class TestDetermineTablesNeeded:

    def _make_fetcher(self):
        db = MagicMock()
        return EnhancedDataFetcher(db=db, organization_id="org-int-001")

    def test_salesforce_metrics_route_to_salesforce_data(self):
        fetcher = self._make_fetcher()
        for metric in ['salesforce', 'salesforce_leads', 'salesforce_pipeline',
                        'sf_leads', 'opportunities', 'win_rate', 'forecast', 'deals']:
            tables = fetcher._determine_tables_needed([metric])
            assert 'salesforce_data' in tables, f"metric '{metric}' should route to salesforce_data"

    def test_ctm_metrics_route_to_ctm_data(self):
        fetcher = self._make_fetcher()
        for metric in ['tracking_sources', 'tracking_numbers', 'call_sources']:
            tables = fetcher._determine_tables_needed([metric])
            assert 'ctm_data' in tables, f"metric '{metric}' should route to ctm_data"

    def test_cross_attribution_metrics_route_correctly(self):
        fetcher = self._make_fetcher()
        tables = fetcher._determine_tables_needed(['cross_attribution'])
        assert 'cross_attribution' in tables
        assert 'salesforce_data' in tables
        assert 'call_data' in tables
        assert 'crm_data' in tables

    def test_full_funnel_routes_to_all_sources(self):
        fetcher = self._make_fetcher()
        tables = fetcher._determine_tables_needed(['full_funnel'])
        assert 'cross_attribution' in tables
        assert 'salesforce_data' in tables
        assert 'campaign_performance' in tables

    def test_revenue_routes_to_sf_and_campaigns(self):
        fetcher = self._make_fetcher()
        tables = fetcher._determine_tables_needed(['revenue'])
        assert 'salesforce_data' in tables
        assert 'campaign_performance' in tables

    def test_standard_metrics_do_not_include_sf_ctm(self):
        fetcher = self._make_fetcher()
        tables = fetcher._determine_tables_needed(['performance', 'keywords'])
        assert 'salesforce_data' not in tables
        assert 'ctm_data' not in tables
        assert 'cross_attribution' not in tables


# ============================================================================
# AccountResolver new methods
# ============================================================================

class TestAccountResolverExtensions:

    def _mock_db(self, rows=None):
        db = MagicMock()
        mock_result = MagicMock()
        mock_result.fetchall.return_value = rows or []
        db.execute.return_value = mock_result
        return db

    def test_get_ctm_account_ids_returns_ids(self):
        db = self._mock_db([("CTM-001",), ("CTM-002",)])
        resolver = AccountResolver(db, "org-001")
        ids = resolver.get_ctm_account_ids()
        assert ids == ["CTM-001", "CTM-002"]

    def test_get_ctm_account_ids_empty_when_no_org(self):
        db = self._mock_db()
        resolver = AccountResolver(db, None)
        assert resolver.get_ctm_account_ids() == []

    def test_get_ctm_account_ids_handles_exception(self):
        db = MagicMock()
        db.execute.side_effect = Exception("DB error")
        resolver = AccountResolver(db, "org-001")
        assert resolver.get_ctm_account_ids() == []

    def test_get_salesforce_campaign_links(self):
        db = self._mock_db([
            ("SF-C1", "Brand Campaign", "123456", "Active", "Advertising"),
        ])
        resolver = AccountResolver(db, "org-001")
        links = resolver.get_salesforce_campaign_links()
        assert len(links) == 1
        assert links[0]["google_ads_campaign_id"] == "123456"
        assert links[0]["name"] == "Brand Campaign"

    def test_get_salesforce_campaign_links_empty_when_no_org(self):
        db = self._mock_db()
        resolver = AccountResolver(db, None)
        assert resolver.get_salesforce_campaign_links() == []

    def test_get_full_account_map_structure(self):
        db = self._mock_db()
        resolver = AccountResolver(db, "org-001")
        # Mock the sub-methods
        resolver.get_account_connections = MagicMock(return_value=[
            {"google_ads_customer_id": "111", "ga4_property_id": "222", "property_name": "Test"},
        ])
        resolver.get_ctm_account_ids = MagicMock(return_value=["CTM-001"])
        resolver.get_salesforce_campaign_links = MagicMock(return_value=[
            {"salesforce_campaign_id": "SF-1", "name": "Brand", "google_ads_campaign_id": "123",
             "status": "Active", "type": "Advertising"},
        ])

        result = resolver.get_full_account_map()
        assert result["has_google_ads"] is True
        assert result["has_ctm"] is True
        assert result["has_salesforce"] is True
        assert len(result["google_ads_ga4"]) == 1
        assert result["ctm_accounts"] == ["CTM-001"]
        assert len(result["salesforce_campaign_links"]) == 1

    def test_get_full_account_map_all_empty(self):
        db = self._mock_db()
        resolver = AccountResolver(db, "org-001")
        resolver.get_account_connections = MagicMock(return_value=[])
        resolver.get_ctm_account_ids = MagicMock(return_value=[])
        resolver.get_salesforce_campaign_links = MagicMock(return_value=[])

        result = resolver.get_full_account_map()
        assert result["has_google_ads"] is False
        assert result["has_ctm"] is False
        assert result["has_salesforce"] is False
