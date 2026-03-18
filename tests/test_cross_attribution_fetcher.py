"""
Test Suite: CrossAttributionFetcherMixin

Uses mock DB pattern (MagicMock with fetchall/fetchone) since these methods
execute raw SQL joins across multiple tables. SQLite cannot easily replicate
the Postgres-specific casts and cross-table joins used by these queries.

Covers:
  - fetch_google_ads_to_salesforce_attribution: campaign matching, ROAS calc
  - fetch_gclid_attribution_chain: chain assembly, summary counts
  - fetch_full_funnel_attribution: end-to-end funnel, totals
  - fetch_crm_salesforce_reconciliation: match rate, crm_only, sf_only
  - Empty results / no matches
  - Organization-scoped filtering
"""

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-minimum-32-chars-long-for-testing")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import asyncio
import pytest
from datetime import date
from unittest.mock import MagicMock

from app.llm.fetchers.cross_attribution_fetcher import CrossAttributionFetcherMixin


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------

def _run(coro):
    """Run an async coroutine synchronously."""
    return asyncio.get_event_loop().run_until_complete(coro)


class CrossHelper(CrossAttributionFetcherMixin):
    def __init__(self, db, organization_id):
        self.db = db
        self.organization_id = organization_id


def _mock_db(fetchall_result=None, fetchone_result=None):
    """Return a MagicMock that mimics db.execute(...).fetchall()/.fetchone()."""
    db = MagicMock()
    execute_result = MagicMock()
    execute_result.fetchall.return_value = fetchall_result or []
    execute_result.fetchone.return_value = fetchone_result
    db.execute.return_value = execute_result
    return db


ORG_ID = "org-cross-test-0001"
START = date(2026, 1, 1)
END = date(2026, 1, 31)


# ===========================================================================
# Tests — fetch_google_ads_to_salesforce_attribution
# ===========================================================================

class TestGoogleAdsToSFAttribution:

    def test_returns_campaign_metrics(self):
        rows = [
            ("12345", "Alpha Campaign", 5000.0, 200, 10, 5, 2, 20000.0),
            ("67890", "Beta Campaign", 3000.0, 150, 8, 3, 1, 10000.0),
        ]
        db = _mock_db(fetchall_result=rows)
        helper = CrossHelper(db, ORG_ID)
        result = _run(helper.fetch_google_ads_to_salesforce_attribution(START, END))

        assert len(result) == 2
        alpha = result[0]
        assert alpha["google_ads_campaign_id"] == "12345"
        assert alpha["sf_campaign_name"] == "Alpha Campaign"
        assert alpha["google_ads_spend"] == 5000.0
        assert alpha["sf_won_count"] == 2
        assert alpha["sf_revenue"] == 20000.0
        assert alpha["win_rate"] == 40.0
        assert alpha["roas"] == 4.0
        assert alpha["cost_per_lead"] == 500.0

    def test_empty_results(self):
        db = _mock_db(fetchall_result=[])
        helper = CrossHelper(db, ORG_ID)
        result = _run(helper.fetch_google_ads_to_salesforce_attribution(START, END))
        assert result == []

    def test_zero_opps_no_division_error(self):
        rows = [("12345", "Alpha", 5000.0, 200, 10, 0, 0, 0.0)]
        db = _mock_db(fetchall_result=rows)
        helper = CrossHelper(db, ORG_ID)
        result = _run(helper.fetch_google_ads_to_salesforce_attribution(START, END))

        assert result[0]["win_rate"] == 0
        assert result[0]["roas"] == 0

    def test_zero_spend_no_division_error(self):
        rows = [("12345", "Alpha", 0.0, 0, 5, 2, 1, 10000.0)]
        db = _mock_db(fetchall_result=rows)
        helper = CrossHelper(db, ORG_ID)
        result = _run(helper.fetch_google_ads_to_salesforce_attribution(START, END))

        assert result[0]["roas"] == 0
        assert result[0]["cost_per_lead"] == 0


# ===========================================================================
# Tests — fetch_gclid_attribution_chain
# ===========================================================================

class TestGclidAttributionChain:

    def test_chain_assembly(self):
        rows = [
            ("gclid-1", 100, "rehab near me", "answered", True, True, True, "Qualified", 1),
            ("gclid-2", 100, "treatment center", "missed", True, True, False, None, 0),
            ("gclid-3", 200, "detox help", None, False, False, True, "Open", 0),
        ]
        db = _mock_db(fetchall_result=rows)
        helper = CrossHelper(db, ORG_ID)
        result = _run(helper.fetch_gclid_attribution_chain(START, END))

        assert result["summary"]["total_gclids"] == 3
        assert result["summary"]["with_all_three"] == 1
        assert result["summary"]["call_and_crm_only"] == 1
        assert result["summary"]["sf_only"] == 1

        chain_1 = result["chains"][0]
        assert chain_1["gclid"] == "gclid-1"
        assert chain_1["has_call"] is True
        assert chain_1["has_crm_lead"] is True
        assert chain_1["has_sf_lead"] is True
        assert chain_1["crm_admitted"] is True

    def test_empty_chain(self):
        db = _mock_db(fetchall_result=[])
        helper = CrossHelper(db, ORG_ID)
        result = _run(helper.fetch_gclid_attribution_chain(START, END))

        assert result["summary"]["total_gclids"] == 0
        assert result["chains"] == []

    def test_db_error_returns_empty_list(self):
        db = MagicMock()
        db.execute.side_effect = Exception("DB connection lost")
        db.rollback = MagicMock()
        helper = CrossHelper(db, ORG_ID)
        result = _run(helper.fetch_gclid_attribution_chain(START, END))
        assert result == []
        db.rollback.assert_called_once()


# ===========================================================================
# Tests — fetch_full_funnel_attribution
# ===========================================================================

class TestFullFunnelAttribution:

    def test_funnel_metrics(self):
        rows = [
            (100, "Campaign A", 5000.0, 200, 50, 20, 5, 15, 8, 3, 30000.0),
            (200, "Campaign B", 3000.0, 150, 30, 10, 2, 5, 3, 1, 10000.0),
        ]
        db = _mock_db(fetchall_result=rows)
        helper = CrossHelper(db, ORG_ID)
        result = _run(helper.fetch_full_funnel_attribution(START, END))

        assert len(result["campaigns"]) == 2
        assert result["totals"]["total_spend"] == 8000.0
        assert result["totals"]["total_clicks"] == 350
        assert result["totals"]["total_sf_revenue"] == 40000.0
        assert result["totals"]["overall_roas"] == 5.0

        camp_a = result["campaigns"][0]
        assert camp_a["cost_per_call"] == 100.0
        assert camp_a["cost_per_crm_lead"] == 250.0

    def test_empty_funnel(self):
        db = _mock_db(fetchall_result=[])
        helper = CrossHelper(db, ORG_ID)
        result = _run(helper.fetch_full_funnel_attribution(START, END))

        assert result["campaigns"] == []
        assert result["totals"]["total_spend"] == 0
        assert result["totals"]["overall_roas"] == 0

    def test_zero_calls_no_division_error(self):
        rows = [(100, "Campaign A", 5000.0, 200, 0, 0, 0, 0, 0, 0, 0.0)]
        db = _mock_db(fetchall_result=rows)
        helper = CrossHelper(db, ORG_ID)
        result = _run(helper.fetch_full_funnel_attribution(START, END))

        camp = result["campaigns"][0]
        assert camp["cost_per_call"] == 0
        assert camp["cost_per_crm_lead"] == 0
        assert camp["roas"] == 0


# ===========================================================================
# Tests — fetch_crm_salesforce_reconciliation
# ===========================================================================

class TestCRMSFReconciliation:

    def test_reconciliation_metrics(self):
        db = _mock_db(fetchone_result=(100, 80, 60))
        helper = CrossHelper(db, ORG_ID)
        result = _run(helper.fetch_crm_salesforce_reconciliation(START, END))

        assert result["crm_total"] == 100
        assert result["sf_total"] == 80
        assert result["matched_count"] == 60
        assert result["crm_only_count"] == 40
        assert result["sf_only_count"] == 20
        assert result["match_rate"] == 60.0

    def test_zero_crm_no_division_error(self):
        db = _mock_db(fetchone_result=(0, 5, 0))
        helper = CrossHelper(db, ORG_ID)
        result = _run(helper.fetch_crm_salesforce_reconciliation(START, END))

        assert result["crm_total"] == 0
        assert result["match_rate"] == 0

    def test_no_results_row(self):
        db = _mock_db(fetchone_result=None)
        helper = CrossHelper(db, ORG_ID)
        result = _run(helper.fetch_crm_salesforce_reconciliation(START, END))

        assert result["crm_total"] == 0
        assert result["sf_total"] == 0
        assert result["matched_count"] == 0

    def test_db_error_returns_empty_dict(self):
        db = MagicMock()
        db.execute.side_effect = Exception("timeout")
        db.rollback = MagicMock()
        helper = CrossHelper(db, ORG_ID)
        result = _run(helper.fetch_crm_salesforce_reconciliation(START, END))
        assert result == {}
        db.rollback.assert_called_once()


# ===========================================================================
# Tests — org_id filtering is applied
# ===========================================================================

class TestOrgIdFiltering:

    def test_ga_sf_attribution_includes_org_filter(self):
        db = _mock_db(fetchall_result=[])
        helper = CrossHelper(db, ORG_ID)
        _run(helper.fetch_google_ads_to_salesforce_attribution(START, END))

        call_args = db.execute.call_args
        params = call_args[0][1] if len(call_args[0]) > 1 else call_args[1]
        assert params.get("org_id") == ORG_ID

    def test_no_org_id_skips_filter(self):
        db = _mock_db(fetchall_result=[])
        helper = CrossHelper(db, None)
        _run(helper.fetch_google_ads_to_salesforce_attribution(START, END))

        call_args = db.execute.call_args
        params = call_args[0][1] if len(call_args[0]) > 1 else call_args[1]
        assert "org_id" not in params
