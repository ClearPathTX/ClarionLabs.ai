"""
Tests for SaaS Meta API endpoints after migration from live API to DB reads.

Verifies that /kpis, /campaigns, and /daily-breakdown return correct
response shapes from database tables instead of live Meta Graph API calls.
"""
import unittest
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

from app.routes.saas_meta_api import (
    _db_kpis,
    _db_campaigns,
    _db_daily_breakdown,
    _get_org_meta_context,
    SaaSMetaKPIs,
    SaaSMetaCampaign,
)


def _make_insight_row(date, spend, impressions, clicks, reach, actions=None):
    """Create a mock MetaAdsInsightsDaily row."""
    row = MagicMock()
    row.date = date
    row.spend = spend
    row.impressions = impressions
    row.clicks = clicks
    row.reach = reach
    row.actions = actions or []
    row.organization_id = "org-1"
    row.campaign_id = "camp-1"
    return row


def _make_campaign_row(campaign_id, name, status="ACTIVE", objective="LEAD_GENERATION"):
    row = MagicMock()
    row.campaign_id = campaign_id
    row.name = name
    row.status = status
    row.objective = objective
    row.organization_id = "org-1"
    return row


def _make_meta_account(account_id, is_active=True, last_sync_at=None):
    row = MagicMock()
    row.account_id = account_id
    row.is_active = is_active
    row.last_sync_at = last_sync_at
    return row


class TestGetOrgMetaContext(unittest.TestCase):
    """Test the lightweight org Meta context helper."""

    @patch("app.routes.saas_meta_api._get_user_org_id", return_value=None)
    def test_no_org_returns_none(self, mock_org):
        db = MagicMock()
        result = _get_org_meta_context(1, db)
        self.assertIsNone(result)

    @patch("app.routes.saas_meta_api._get_user_org_id", return_value="org-1")
    def test_no_active_accounts_returns_none(self, mock_org):
        db = MagicMock()
        db.query.return_value.filter.return_value.all.return_value = []
        result = _get_org_meta_context(1, db)
        self.assertIsNone(result)

    @patch("app.routes.saas_meta_api._get_user_org_id", return_value="org-1")
    def test_returns_context_with_accounts(self, mock_org):
        db = MagicMock()
        now = datetime.now()
        accounts = [
            _make_meta_account("act_123", last_sync_at=now - timedelta(hours=2)),
            _make_meta_account("act_456", last_sync_at=now),
        ]
        db.query.return_value.filter.return_value.all.return_value = accounts

        result = _get_org_meta_context(1, db)
        self.assertEqual(result["org_id"], "org-1")
        self.assertEqual(result["account_ids"], ["act_123", "act_456"])
        self.assertEqual(result["last_synced_at"], now)  # max of the two

    @patch("app.routes.saas_meta_api._get_user_org_id", return_value="org-1")
    def test_no_sync_timestamps_returns_none_last_synced(self, mock_org):
        db = MagicMock()
        accounts = [_make_meta_account("act_123", last_sync_at=None)]
        db.query.return_value.filter.return_value.all.return_value = accounts

        result = _get_org_meta_context(1, db)
        self.assertIsNone(result["last_synced_at"])


class TestDbKpis(unittest.TestCase):
    """Test _db_kpis helper returns correct KPI response."""

    @patch("app.routes.saas_meta_api.extract_leads_from_actions", return_value=0)
    def test_empty_data_returns_zeros(self, mock_extract):
        db = MagicMock()
        db.query.return_value.filter.return_value.all.return_value = []

        result = _db_kpis(db, "org-1", 30, None, None)
        self.assertIsInstance(result, SaaSMetaKPIs)
        self.assertEqual(result.spend, 0)
        self.assertEqual(result.leads, 0)
        self.assertEqual(result.impressions, 0)

    @patch("app.routes.saas_meta_api.extract_leads_from_actions")
    def test_aggregates_correctly(self, mock_extract):
        mock_extract.side_effect = [5, 3, 2, 1]  # current: 5+3=8, prev: 2+1=3
        db = MagicMock()

        today = datetime.now()
        rows = [
            _make_insight_row(today, 100.0, 1000, 50, 800),
            _make_insight_row(today - timedelta(days=1), 200.0, 2000, 100, 1200),
        ]
        prev_rows = [
            _make_insight_row(today - timedelta(days=31), 80.0, 900, 40, 700),
            _make_insight_row(today - timedelta(days=32), 120.0, 1100, 60, 900),
        ]
        db.query.return_value.filter.return_value.all.side_effect = [rows, prev_rows]

        result = _db_kpis(db, "org-1", 30, None, None)
        self.assertEqual(result.spend, 300.0)
        self.assertEqual(result.impressions, 3000)
        self.assertEqual(result.clicks, 150)
        self.assertEqual(result.leads, 8)
        self.assertEqual(result.cpl, 37.5)  # 300/8
        self.assertEqual(result.prev_leads, 3)

    def test_last_synced_at_included(self):
        db = MagicMock()
        db.query.return_value.filter.return_value.all.return_value = []

        now = datetime.now()
        with patch("app.routes.saas_meta_api.extract_leads_from_actions", return_value=0):
            result = _db_kpis(db, "org-1", 30, None, None, last_synced_at=now)
        self.assertEqual(result.last_synced_at, now)


class TestDbCampaigns(unittest.TestCase):
    """Test _db_campaigns helper returns correct campaign list."""

    def test_no_campaigns_returns_empty(self):
        db = MagicMock()
        q_mock = MagicMock()
        q_mock.all.return_value = []
        db.query.return_value.filter.return_value = q_mock

        result = _db_campaigns(db, "org-1", 30, None, None, None)
        self.assertEqual(result, [])

    @patch("app.routes.saas_meta_api.extract_leads_from_actions", return_value=10)
    def test_returns_campaign_with_metrics(self, mock_extract):
        db = MagicMock()

        campaigns = [_make_campaign_row("camp-1", "Test Campaign")]
        insight = _make_insight_row(datetime.now(), 500.0, 5000, 250, 4000)
        insight.campaign_id = "camp-1"

        # _db_campaigns does two queries:
        # 1. db.query(MetaAdsCampaign).filter(...) → campaigns
        # 2. db.query(MetaAdsInsightsDaily).filter(...) → insights
        # Both chain through .filter() calls. Use side_effect on db.query
        # to differentiate by the model being queried.
        campaign_query = MagicMock()
        campaign_query.filter.return_value = campaign_query
        campaign_query.all.return_value = campaigns

        insight_query = MagicMock()
        insight_query.filter.return_value = insight_query
        insight_query.all.return_value = [insight]

        from app.models.sqlalchemy_models import MetaAdsCampaign as MC, MetaAdsInsightsDaily as MI
        def query_dispatch(model):
            if model is MC:
                return campaign_query
            return insight_query

        db.query.side_effect = query_dispatch

        result = _db_campaigns(db, "org-1", 30, None, None, None)
        self.assertEqual(len(result), 1)
        self.assertIsInstance(result[0], SaaSMetaCampaign)
        self.assertEqual(result[0].campaign_name, "Test Campaign")
        self.assertEqual(result[0].spend, 500.0)


class TestDbDailyBreakdown(unittest.TestCase):
    """Test _db_daily_breakdown helper returns correct daily data."""

    @patch("app.routes.saas_meta_api.extract_leads_from_actions", return_value=0)
    def test_empty_returns_empty_data(self, mock_extract):
        db = MagicMock()
        db.query.return_value.filter.return_value.all.return_value = []

        result = _db_daily_breakdown(db, "org-1", 30, None, None)
        self.assertEqual(result["data"], [])

    @patch("app.routes.saas_meta_api.extract_leads_from_actions", return_value=5)
    def test_aggregates_by_date(self, mock_extract):
        db = MagicMock()
        today = datetime.now()
        rows = [
            _make_insight_row(today, 100.0, 1000, 50, 800),
            _make_insight_row(today, 200.0, 2000, 100, 1200),  # same date
        ]
        db.query.return_value.filter.return_value.all.return_value = rows

        result = _db_daily_breakdown(db, "org-1", 30, None, None)
        self.assertEqual(len(result["data"]), 1)  # aggregated into 1 day
        day = result["data"][0]
        self.assertEqual(day["spend"], 300.0)
        self.assertEqual(day["impressions"], 3000)

    def test_last_synced_at_included(self):
        db = MagicMock()
        db.query.return_value.filter.return_value.all.return_value = []
        now = datetime.now()

        with patch("app.routes.saas_meta_api.extract_leads_from_actions", return_value=0):
            result = _db_daily_breakdown(db, "org-1", 30, None, None, last_synced_at=now)
        self.assertEqual(result["last_synced_at"], now.isoformat())


if __name__ == "__main__":
    unittest.main()
