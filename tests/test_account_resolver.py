"""
Tests for AccountResolver — unified org → GA4 property resolution.

Verifies:
  1. Resolution from org_id → property_mapping_ids via organization_ga4_accounts
  2. Fallback resolution via customer_ids → ga4_property_mapping.google_ads_customer_id
  3. Per-instance caching behavior
  4. build_property_filter() SQL fragment generation
  5. get_account_connections() returns correct structure
  6. Edge cases: no org_id, no results, DB errors
"""

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-account-resolver-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest
from unittest.mock import MagicMock, patch, call

from app.llm.account_resolver import AccountResolver


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _mock_db(fetchall_result=None, side_effect=None):
    """Create a mock db session that returns given rows on execute().fetchall()."""
    db = MagicMock()
    result = MagicMock()
    if side_effect:
        result.fetchall.side_effect = side_effect
    else:
        result.fetchall.return_value = fetchall_result or []
    db.execute.return_value = result
    return db


# ---------------------------------------------------------------------------
# Tests: get_property_mapping_ids — primary path (org_id)
# ---------------------------------------------------------------------------

class TestGetPropertyMappingIds:

    def test_resolves_via_org_ga4_accounts(self):
        """Primary path: org_id → organization_ga4_accounts → ga4_property_mapping → ids."""
        db = _mock_db(fetchall_result=[(10,), (20,), (30,)])
        resolver = AccountResolver(db, organization_id="org-123")

        ids = resolver.get_property_mapping_ids()

        assert ids == [10, 20, 30]
        # Should have executed the org-based query
        db.execute.assert_called_once()
        call_args = db.execute.call_args
        sql_text = str(call_args[0][0])
        assert "organization_ga4_accounts" in sql_text
        assert call_args[0][1] == {"org_id": "org-123"}

    def test_fallback_via_customer_ids(self):
        """When org resolution returns nothing, falls back to customer_ids."""
        db = MagicMock()
        result_empty = MagicMock()
        result_empty.fetchall.return_value = []
        result_fallback = MagicMock()
        result_fallback.fetchall.return_value = [(5,), (15,)]
        db.execute.side_effect = [result_empty, result_fallback]

        resolver = AccountResolver(db, organization_id="org-456")
        ids = resolver.get_property_mapping_ids(customer_ids=[111, 222])

        assert ids == [5, 15]
        assert db.execute.call_count == 2
        # Second call should use customer_ids
        second_call = db.execute.call_args_list[1]
        sql_text = str(second_call[0][0])
        assert "google_ads_customer_id" in sql_text

    def test_no_org_id_uses_customer_ids_directly(self):
        """Without org_id, skips org query and goes straight to customer_ids."""
        db = _mock_db(fetchall_result=[(42,)])
        resolver = AccountResolver(db, organization_id=None)

        ids = resolver.get_property_mapping_ids(customer_ids=[999])

        assert ids == [42]
        db.execute.assert_called_once()
        sql_text = str(db.execute.call_args[0][0])
        assert "google_ads_customer_id" in sql_text

    def test_no_org_no_customer_ids_returns_empty(self):
        """No org_id and no customer_ids → empty list."""
        db = _mock_db()
        resolver = AccountResolver(db, organization_id=None)

        ids = resolver.get_property_mapping_ids()

        assert ids == []
        db.execute.assert_not_called()

    def test_caching_prevents_repeat_queries(self):
        """Second call returns cached result without hitting DB again."""
        db = _mock_db(fetchall_result=[(1,), (2,)])
        resolver = AccountResolver(db, organization_id="org-cached")

        first = resolver.get_property_mapping_ids()
        second = resolver.get_property_mapping_ids()

        assert first == second == [1, 2]
        assert db.execute.call_count == 1  # Only one DB call

    def test_caching_stores_empty_list(self):
        """Empty results are cached too — no repeated queries for known-empty orgs."""
        db = MagicMock()
        result_empty = MagicMock()
        result_empty.fetchall.return_value = []
        db.execute.return_value = result_empty

        resolver = AccountResolver(db, organization_id="org-empty")
        first = resolver.get_property_mapping_ids()
        second = resolver.get_property_mapping_ids()

        assert first == second == []
        # org query + no fallback (no customer_ids) = 1 call
        assert db.execute.call_count == 1

    def test_db_error_returns_empty_and_tries_fallback(self):
        """DB error on primary path tries fallback if customer_ids provided."""
        db = MagicMock()
        result_error = MagicMock()
        result_error.fetchall.side_effect = Exception("connection lost")
        result_fallback = MagicMock()
        result_fallback.fetchall.return_value = [(7,)]
        db.execute.side_effect = [result_error, result_fallback]

        resolver = AccountResolver(db, organization_id="org-broken")
        ids = resolver.get_property_mapping_ids(customer_ids=[100])

        # Primary failed but fallback succeeded
        assert ids == [7]


# ---------------------------------------------------------------------------
# Tests: build_property_filter
# ---------------------------------------------------------------------------

class TestBuildPropertyFilter:

    def test_returns_sql_fragment_with_mapping_ids(self):
        """When mappings exist, returns AND clause with parameter."""
        db = _mock_db(fetchall_result=[(10,), (20,)])
        resolver = AccountResolver(db, organization_id="org-filter")

        fragment, params = resolver.build_property_filter("lp", params={"start_date": "2026-01-01"})

        assert "property_mapping_id" in fragment
        assert "ANY(:_resolver_mapping_ids)" in fragment
        assert "lp" in fragment
        assert params["_resolver_mapping_ids"] == [10, 20]
        assert params["start_date"] == "2026-01-01"  # Original param preserved

    def test_returns_empty_when_no_mappings(self):
        """When no mappings found, returns empty fragment, params unchanged."""
        db = _mock_db(fetchall_result=[])
        resolver = AccountResolver(db, organization_id=None)

        original_params = {"foo": "bar"}
        fragment, params = resolver.build_property_filter("t", params=original_params)

        assert fragment == ""
        assert "_resolver_mapping_ids" not in params
        assert params["foo"] == "bar"

    def test_creates_params_dict_when_none(self):
        """When params is None, creates a new dict."""
        db = _mock_db(fetchall_result=[(1,)])
        resolver = AccountResolver(db, organization_id="org-x")

        fragment, params = resolver.build_property_filter("d", params=None)

        assert params is not None
        assert params["_resolver_mapping_ids"] == [1]

    def test_uses_correct_alias(self):
        """Fragment uses the provided table alias."""
        db = _mock_db(fetchall_result=[(1,)])
        resolver = AccountResolver(db, organization_id="org-alias")

        fragment, _ = resolver.build_property_filter("my_alias")

        assert "my_alias.property_mapping_id" in fragment


# ---------------------------------------------------------------------------
# Tests: get_account_connections
# ---------------------------------------------------------------------------

class TestGetAccountConnections:

    def test_returns_connection_dicts(self):
        """Returns list of dicts with GA4 ↔ Google Ads mapping."""
        db = _mock_db(fetchall_result=[
            (1, "123-456-7890", "GA4-PROP-1", "Main Property", "https://example.com", "Org Prop Name"),
        ])
        resolver = AccountResolver(db, organization_id="org-conn")

        # Need to prime the resolver with empty mappings first, or handle separate calls
        # get_account_connections makes its own query
        connections = resolver.get_account_connections()

        assert len(connections) == 1
        assert connections[0]["property_mapping_id"] == 1
        assert connections[0]["google_ads_customer_id"] == "123-456-7890"
        assert connections[0]["ga4_property_id"] == "GA4-PROP-1"
        assert connections[0]["property_name"] == "Main Property"
        assert connections[0]["website_url"] == "https://example.com"

    def test_uses_org_property_name_as_fallback(self):
        """When property_name is None, uses org_property_name."""
        db = _mock_db(fetchall_result=[
            (2, "111", "GA4-2", None, None, "Org Name"),
        ])
        resolver = AccountResolver(db, organization_id="org-name")

        connections = resolver.get_account_connections()

        assert connections[0]["property_name"] == "Org Name"

    def test_no_org_id_returns_empty(self):
        """Without org_id, returns empty list without querying."""
        db = _mock_db()
        resolver = AccountResolver(db, organization_id=None)

        connections = resolver.get_account_connections()

        assert connections == []
        db.execute.assert_not_called()

    def test_caching_for_connections(self):
        """Connections are cached per instance."""
        db = _mock_db(fetchall_result=[
            (1, "123", "GA4-1", "Prop", "http://x.com", "OrgProp"),
        ])
        resolver = AccountResolver(db, organization_id="org-cache-conn")

        first = resolver.get_account_connections()
        second = resolver.get_account_connections()

        assert first == second
        assert db.execute.call_count == 1

    def test_db_error_returns_empty(self):
        """DB error returns empty list gracefully."""
        db = _mock_db(side_effect=Exception("timeout"))
        resolver = AccountResolver(db, organization_id="org-err")

        connections = resolver.get_account_connections()

        assert connections == []
