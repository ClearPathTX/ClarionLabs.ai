"""
Tests for GA4DataFetcher expansion — 15 new fetch methods + refactored originals.

Verifies:
  1. Each new fetch method returns correct structure with mocked db.execute
  2. fetch_comprehensive_ga4_data() with tables_needed parameter
  3. Backward compatibility: existing methods work with resolver
  4. _build_filters() applies org_id + property_mapping_id filters
  5. _default_dates() fills in missing dates
  6. Empty results handled gracefully (0-row tables)
"""

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-ga4-fetcher-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest
from datetime import date, datetime, timedelta
from unittest.mock import MagicMock, patch

from app.llm.ga4_fetcher import GA4DataFetcher
from app.llm.account_resolver import AccountResolver


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _mock_resolver(mapping_ids=None):
    """Create a mock AccountResolver with preset mapping IDs."""
    resolver = MagicMock(spec=AccountResolver)
    resolver.get_property_mapping_ids.return_value = mapping_ids or [1, 2]
    resolver.build_property_filter.return_value = (
        "AND t.property_mapping_id = ANY(:_resolver_mapping_ids)",
        {"_resolver_mapping_ids": mapping_ids or [1, 2]},
    )
    return resolver


def _mock_db(fetchall_result=None):
    """Create a mock db session."""
    db = MagicMock()
    result = MagicMock()
    result.fetchall.return_value = fetchall_result or []
    db.execute.return_value = result
    return db


START = datetime(2026, 3, 1)
END = datetime(2026, 3, 10)


# ---------------------------------------------------------------------------
# Tests: Constructor + backward compatibility
# ---------------------------------------------------------------------------

class TestGA4DataFetcherInit:

    def test_creates_own_resolver_if_none_provided(self):
        """Backward compat: constructor creates AccountResolver if not passed."""
        db = MagicMock()
        with patch("app.llm.ga4_fetcher.AccountResolver") as MockResolver:
            fetcher = GA4DataFetcher(db, organization_id="org-123")
            MockResolver.assert_called_once_with(db, "org-123")
            assert fetcher.resolver == MockResolver.return_value

    def test_uses_provided_resolver(self):
        """When resolver is passed, uses it directly."""
        db = MagicMock()
        resolver = _mock_resolver()
        fetcher = GA4DataFetcher(db, organization_id="org-456", resolver=resolver)
        assert fetcher.resolver is resolver


# ---------------------------------------------------------------------------
# Tests: _default_dates
# ---------------------------------------------------------------------------

class TestDefaultDates:

    def test_fills_both_when_none(self):
        fetcher = GA4DataFetcher(MagicMock(), resolver=_mock_resolver())
        start, end = fetcher._default_dates(None, None)
        assert isinstance(start, datetime)
        assert isinstance(end, datetime)
        assert (end - start).days == 30

    def test_preserves_provided_dates(self):
        fetcher = GA4DataFetcher(MagicMock(), resolver=_mock_resolver())
        start, end = fetcher._default_dates(START, END)
        assert start == START
        assert end == END

    def test_fills_start_when_only_end_provided(self):
        fetcher = GA4DataFetcher(MagicMock(), resolver=_mock_resolver())
        start, end = fetcher._default_dates(None, END, days=7)
        assert end == END
        assert (end - start).days == 7


# ---------------------------------------------------------------------------
# Tests: _build_filters
# ---------------------------------------------------------------------------

class TestBuildFilters:

    def test_adds_org_id_filter(self):
        db = MagicMock()
        resolver = _mock_resolver(mapping_ids=[])
        # build_property_filter returns empty when no mappings
        resolver.build_property_filter.return_value = ("", {})
        fetcher = GA4DataFetcher(db, organization_id="org-filter", resolver=resolver)

        params = {}
        fragment = fetcher._build_filters("t", params)

        assert "organization_id = :org_id" in fragment
        assert params["org_id"] == "org-filter"

    def test_adds_property_mapping_filter(self):
        db = MagicMock()
        resolver = _mock_resolver(mapping_ids=[10, 20])
        fetcher = GA4DataFetcher(db, organization_id="org-x", resolver=resolver)

        params = {}
        fragment = fetcher._build_filters("lp", params, customer_ids=[999])

        assert "organization_id" in fragment
        assert "property_mapping_id" in fragment
        resolver.build_property_filter.assert_called_once()

    def test_no_org_id_skips_org_filter(self):
        db = MagicMock()
        resolver = _mock_resolver()
        fetcher = GA4DataFetcher(db, organization_id=None, resolver=resolver)

        params = {}
        fragment = fetcher._build_filters("t", params)

        assert "organization_id" not in fragment


# ---------------------------------------------------------------------------
# Tests: New fetch methods (representative samples)
# ---------------------------------------------------------------------------

class TestFetchSummary:

    def test_returns_summary_data(self):
        # fetch_summary returns 9 columns: date, total_sessions, active_users, new_users,
        # total_page_views, avg_session_duration, engagement_rate, bounce_rate, total_conversions
        db = _mock_db(fetchall_result=[
            (date(2026, 3, 1), 150, 100, 50, 300, 120.5, 0.65, 0.35, 10),
        ])
        resolver = _mock_resolver()
        fetcher = GA4DataFetcher(db, organization_id="org-s", resolver=resolver)

        result = fetcher.fetch_summary(start_date=START, end_date=END)

        assert len(result) == 1
        assert result[0]["date"] == "2026-03-01"
        assert result[0]["total_sessions"] == 150
        assert result[0]["active_users"] == 100

    def test_returns_empty_list_on_no_data(self):
        db = _mock_db(fetchall_result=[])
        fetcher = GA4DataFetcher(db, organization_id="org-empty", resolver=_mock_resolver())

        result = fetcher.fetch_summary(start_date=START, end_date=END)

        assert result == []


class TestFetchPages:

    def test_returns_pages_data(self):
        # fetch_pages: page_path, page_title, page_views, sessions, active_users, bounce_rate, entrances, exits
        db = _mock_db(fetchall_result=[
            ("/about", "About Us", 200, 50, 40, 0.2, 30, 10),
        ])
        fetcher = GA4DataFetcher(db, organization_id="org-p", resolver=_mock_resolver())

        result = fetcher.fetch_pages(start_date=START, end_date=END)

        assert len(result) == 1
        assert result[0]["page_path"] == "/about"
        assert result[0]["page_views"] == 200


class TestFetchGeo:

    def test_returns_geo_data(self):
        # fetch_geo: country, region, city, sessions, active_users, engaged_sessions, conversions
        db = _mock_db(fetchall_result=[
            ("United States", "California", "Los Angeles", 500, 300, 250, 20),
        ])
        fetcher = GA4DataFetcher(db, organization_id="org-g", resolver=_mock_resolver())

        result = fetcher.fetch_geo(start_date=START, end_date=END)

        assert len(result) == 1
        assert result[0]["country"] == "United States"
        assert result[0]["sessions"] == 500


class TestFetchEvents:

    def test_returns_events_data(self):
        # fetch_events: event_name, is_key_event, event_count, total_users, conversions
        db = _mock_db(fetchall_result=[
            ("page_view", False, 1500, 800, 50),
        ])
        fetcher = GA4DataFetcher(db, organization_id="org-e", resolver=_mock_resolver())

        result = fetcher.fetch_events(start_date=START, end_date=END)

        assert len(result) == 1
        assert result[0]["event_name"] == "page_view"
        assert result[0]["event_count"] == 1500


class TestFetchReferrers:

    def test_returns_referrer_data(self):
        # fetch_referrers: referrer_domain, page_referrer, sessions, active_users, conversions
        db = _mock_db(fetchall_result=[
            ("google.com", "https://google.com/search", 200, 150, 10),
        ])
        fetcher = GA4DataFetcher(db, organization_id="org-r", resolver=_mock_resolver())

        result = fetcher.fetch_referrers(start_date=START, end_date=END)

        assert len(result) == 1
        assert result[0]["referrer_domain"] == "google.com"
        assert result[0]["page_referrer"] == "https://google.com/search"


# ---------------------------------------------------------------------------
# Tests: fetch methods for tables without organization_id
# ---------------------------------------------------------------------------

class TestFetchWithoutOrgIdColumn:
    """Tables like user_types, hourly_patterns, etc. lack organization_id column
    and use property_mapping_id filter only via resolver.build_property_filter()."""

    def test_fetch_user_types(self):
        # fetch_user_types: new_vs_returning, sessions, active_users, engaged_sessions,
        # engagement_rate, bounce_rate, conversions
        db = _mock_db(fetchall_result=[
            ("New", 300, 200, 150, 0.75, 0.25, 10),
        ])
        fetcher = GA4DataFetcher(db, organization_id="org-ut", resolver=_mock_resolver())

        result = fetcher.fetch_user_types(start_date=START, end_date=END)

        assert len(result) == 1
        assert result[0]["new_vs_returning"] == "New"
        assert result[0]["sessions"] == 300

    def test_fetch_hourly_patterns(self):
        # fetch_hourly_patterns: hour, day_of_week_name, sessions, active_users, conversions
        db = _mock_db(fetchall_result=[
            (14, "Thursday", 50, 30, 5),
        ])
        fetcher = GA4DataFetcher(db, organization_id="org-hp", resolver=_mock_resolver())

        result = fetcher.fetch_hourly_patterns(start_date=START, end_date=END)

        assert len(result) == 1
        assert result[0]["hour"] == 14
        assert result[0]["day_of_week"] == "Thursday"


# ---------------------------------------------------------------------------
# Tests: fetch_comprehensive_ga4_data
# ---------------------------------------------------------------------------

class TestFetchComprehensiveGA4Data:

    def test_default_tables_when_none_specified(self):
        """When tables_needed is None, fetches _DEFAULT_TABLES."""
        db = _mock_db()
        resolver = _mock_resolver()
        fetcher = GA4DataFetcher(db, organization_id="org-comp", resolver=resolver)

        with patch.object(fetcher, "fetch_landing_page_performance", return_value=[{"data": 1}]) as mock_lp, \
             patch.object(fetcher, "fetch_traffic_sources", return_value=[]) as mock_ts, \
             patch.object(fetcher, "fetch_device_performance", return_value=[{"data": 2}]) as mock_dev, \
             patch.object(fetcher, "fetch_site_search", return_value=[]) as mock_ss, \
             patch.object(fetcher, "fetch_summary", return_value=[{"data": 3}]) as mock_sum:

            result = fetcher.fetch_comprehensive_ga4_data(
                start_date=START, end_date=END,
            )

        # Only non-empty results included
        assert "ga4_landing_pages" in result
        assert "ga4_devices" in result
        assert "ga4_summary" in result
        assert "ga4_traffic_sources" not in result  # Was empty
        assert "ga4_site_search" not in result  # Was empty

    def test_specific_tables_requested(self):
        """When tables_needed is provided, only those tables are fetched."""
        db = _mock_db()
        resolver = _mock_resolver()
        fetcher = GA4DataFetcher(db, organization_id="org-spec", resolver=resolver)

        with patch.object(fetcher, "fetch_summary", return_value=[{"total_sessions": 100}]) as mock_sum, \
             patch.object(fetcher, "fetch_geo", return_value=[{"country": "US"}]) as mock_geo:

            result = fetcher.fetch_comprehensive_ga4_data(
                start_date=START, end_date=END,
                tables_needed=["summary", "geo"],
            )

        assert "ga4_summary" in result
        assert "ga4_geo" in result
        mock_sum.assert_called_once()
        mock_geo.assert_called_once()

    def test_unknown_table_key_skipped(self):
        """Unknown table keys are skipped with a warning."""
        db = _mock_db()
        resolver = _mock_resolver()
        fetcher = GA4DataFetcher(db, organization_id="org-unk", resolver=resolver)

        result = fetcher.fetch_comprehensive_ga4_data(
            start_date=START, end_date=END,
            tables_needed=["nonexistent_table"],
        )

        assert result == {}

    def test_all_tables_empty_returns_empty_dict(self):
        """When all fetched tables return empty lists, result is empty dict."""
        db = _mock_db()
        resolver = _mock_resolver()
        fetcher = GA4DataFetcher(db, organization_id="org-allempty", resolver=resolver)

        with patch.object(fetcher, "fetch_summary", return_value=[]), \
             patch.object(fetcher, "fetch_pages", return_value=[]):

            result = fetcher.fetch_comprehensive_ga4_data(
                start_date=START, end_date=END,
                tables_needed=["summary", "pages"],
            )

        assert result == {}


# ---------------------------------------------------------------------------
# Tests: Error handling / graceful degradation
# ---------------------------------------------------------------------------

class TestErrorHandling:

    def test_fetch_method_returns_empty_on_db_error(self):
        """Individual fetch methods return [] on DB errors."""
        db = MagicMock()
        db.execute.side_effect = Exception("connection refused")
        resolver = _mock_resolver()
        fetcher = GA4DataFetcher(db, organization_id="org-err", resolver=resolver)

        # All methods should gracefully return []
        assert fetcher.fetch_summary(start_date=START, end_date=END) == []
        assert fetcher.fetch_pages(start_date=START, end_date=END) == []
        assert fetcher.fetch_geo(start_date=START, end_date=END) == []
        assert fetcher.fetch_events(start_date=START, end_date=END) == []
        assert fetcher.fetch_referrers(start_date=START, end_date=END) == []
        assert fetcher.fetch_languages(start_date=START, end_date=END) == []


# ---------------------------------------------------------------------------
# Tests: _TABLE_METHODS registry completeness
# ---------------------------------------------------------------------------

class TestTableMethodsRegistry:

    def test_all_20_table_keys_registered(self):
        """Verify all 20 GA4 table keys are in _TABLE_METHODS."""
        expected_keys = {
            "landing_pages", "traffic_sources", "devices", "site_search",
            "landing_page_attribution", "summary", "pages", "geo", "events",
            "acquisition", "user_types", "hourly_patterns", "scroll_depth",
            "file_downloads", "outbound_clicks", "video_engagement",
            "content_groups", "languages", "referrers", "google_ads_bridge",
        }
        assert set(GA4DataFetcher._TABLE_METHODS.keys()) == expected_keys

    def test_all_methods_exist_on_class(self):
        """Every method referenced in _TABLE_METHODS actually exists."""
        for table_key, (method_name, _) in GA4DataFetcher._TABLE_METHODS.items():
            assert hasattr(GA4DataFetcher, method_name), (
                f"_TABLE_METHODS['{table_key}'] references '{method_name}' "
                f"which does not exist on GA4DataFetcher"
            )

    def test_default_tables_are_valid_keys(self):
        """All _DEFAULT_TABLES entries are valid _TABLE_METHODS keys."""
        for key in GA4DataFetcher._DEFAULT_TABLES:
            assert key in GA4DataFetcher._TABLE_METHODS, (
                f"_DEFAULT_TABLES contains '{key}' which is not in _TABLE_METHODS"
            )
