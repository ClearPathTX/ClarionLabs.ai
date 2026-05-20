"""Unit tests for app.services.facility_resolver (Epic 12 Phase 2.5).

Uses MagicMock for the SQLAlchemy session so each test controls the
exact rows returned by each of the 3 cache-loading queries. The
resolver's caching logic is the surface under test — not SQLAlchemy.
"""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from app.services.facility_resolver import FacilityResolver


# ---------------------------------------------------------------------------
# Test doubles
# ---------------------------------------------------------------------------


def _make_db(google_rows=None, meta_rows=None, override_rows=None, lead_source_rows=None):
    """Build a MagicMock db.execute(...) that returns specific row sets
    based on the SQL pattern. Each load_*_cache() call fires either 1
    or 2 SELECTs — we route the response by matching against the query
    text.
    """
    db = MagicMock()

    def _execute(stmt, params=None):
        # Inspect the SQL string to figure out which cache is loading.
        sql = str(stmt)
        result = MagicMock()
        if "organization_google_ads_accounts" in sql:
            result.fetchall.return_value = google_rows or []
        elif "organization_meta_ads_accounts" in sql:
            result.fetchall.return_value = meta_rows or []
        elif "facility_campaign_overrides" in sql:
            result.fetchall.return_value = override_rows or []
        elif "facility_lead_source_overrides" in sql:
            result.fetchall.return_value = lead_source_rows or []
        else:
            result.fetchall.return_value = []
        return result

    db.execute.side_effect = _execute
    return db


# ---------------------------------------------------------------------------
# Tests — Phase 3 read-path methods
# ---------------------------------------------------------------------------


class TestGetFacilityCampaignScope:
    def test_default_account_only(self):
        """Account belongs to facility, no campaign overrides."""
        db = _make_db(
            google_rows=[("123456", "fac-laguna")],
            meta_rows=[],
            override_rows=[],
        )
        r = FacilityResolver(db, "org-1", prewarmed=False)
        accounts, campaigns = r.get_facility_campaign_scope("fac-laguna", "google")
        assert accounts == ["123456"]
        assert campaigns == []

    def test_override_campaign_in_other_account(self):
        """Shared-account split — facility owns no accounts directly but
        owns specific campaigns inside someone else's account."""
        db = _make_db(
            meta_rows=[("acc-A", "fac-laguna")],  # acc-A is Laguna's
            override_rows=[
                ("meta", "acc-A", "camp-seaside-1", "fac-seaside"),
                ("meta", "acc-A", "camp-seaside-2", "fac-seaside"),
            ],
        )
        r = FacilityResolver(db, "org-1", prewarmed=False)
        # Laguna scope: owns acc-A but NOT the 2 seaside campaigns inside it.
        accounts, campaigns = r.get_facility_campaign_scope("fac-laguna", "meta")
        assert accounts == ["acc-A"]
        assert campaigns == []
        # Seaside scope: owns nothing directly but has 2 override campaigns.
        accounts, campaigns = r.get_facility_campaign_scope("fac-seaside", "meta")
        assert accounts == []
        assert sorted(campaigns) == ["camp-seaside-1", "camp-seaside-2"]

    def test_platform_filter(self):
        """Google + Meta rows in the same cache; filter by platform."""
        db = _make_db(
            google_rows=[("g-1", "fac-A")],
            meta_rows=[("m-1", "fac-A")],
        )
        r = FacilityResolver(db, "org-1", prewarmed=False)
        google_accounts, _ = r.get_facility_campaign_scope("fac-A", "google")
        meta_accounts, _ = r.get_facility_campaign_scope("fac-A", "meta")
        assert google_accounts == ["g-1"]
        assert meta_accounts == ["m-1"]


class TestGetFacilityLeadSourceScope:
    def test_unconditional_mapping(self):
        db = _make_db(
            lead_source_rows=[
                ("Flagler - Meta Ads", None, None, "fac-flagler"),
            ]
        )
        r = FacilityResolver(db, "org-1", prewarmed=False)
        scope = r.get_facility_lead_source_scope("fac-flagler")
        assert scope == [("Flagler - Meta Ads", None, None)]

    def test_conditional_mapping(self):
        db = _make_db(
            lead_source_rows=[
                ("Google Ads", "utm_campaign", "laguna_promo", "fac-laguna"),
                ("Google Ads", "utm_campaign", "seaside_promo", "fac-seaside"),
            ]
        )
        r = FacilityResolver(db, "org-1", prewarmed=False)
        laguna = r.get_facility_lead_source_scope("fac-laguna")
        seaside = r.get_facility_lead_source_scope("fac-seaside")
        assert laguna == [("Google Ads", "utm_campaign", "laguna_promo")]
        assert seaside == [("Google Ads", "utm_campaign", "seaside_promo")]


# ---------------------------------------------------------------------------
# Tests — Phase 4 sync-path methods
# ---------------------------------------------------------------------------


class TestResolveAccountToFacility:
    def test_known_account(self):
        db = _make_db(google_rows=[("g-99", "fac-X")])
        r = FacilityResolver(db, "org-1", prewarmed=False)
        assert r.resolve_account_to_facility("google", "g-99") == "fac-X"

    def test_unknown_account_returns_none(self):
        db = _make_db(google_rows=[])
        r = FacilityResolver(db, "org-1", prewarmed=False)
        assert r.resolve_account_to_facility("google", "g-missing") is None

    def test_wrong_platform_returns_none(self):
        db = _make_db(google_rows=[("g-99", "fac-X")])
        r = FacilityResolver(db, "org-1", prewarmed=False)
        # Same account_id but on a different platform — should miss.
        assert r.resolve_account_to_facility("meta", "g-99") is None


class TestResolveCampaignToFacility:
    def test_override_beats_account_default(self):
        """Campaign-level override should win over account-level default."""
        db = _make_db(
            meta_rows=[("acc-A", "fac-default")],
            override_rows=[("meta", "acc-A", "camp-1", "fac-override")],
        )
        r = FacilityResolver(db, "org-1", prewarmed=False)
        assert r.resolve_campaign_to_facility("meta", "acc-A", "camp-1") == "fac-override"

    def test_falls_back_to_account_default(self):
        """No campaign override → use the account's facility_id."""
        db = _make_db(
            meta_rows=[("acc-A", "fac-default")],
            override_rows=[],
        )
        r = FacilityResolver(db, "org-1", prewarmed=False)
        assert r.resolve_campaign_to_facility("meta", "acc-A", "any-campaign") == "fac-default"

    def test_unknown_account_returns_none(self):
        db = _make_db()
        r = FacilityResolver(db, "org-1", prewarmed=False)
        assert r.resolve_campaign_to_facility("meta", "unknown", "any-camp") is None


class TestResolveLeadSourceToFacility:
    def test_unconditional_match(self):
        db = _make_db(
            lead_source_rows=[
                ("Flagler - Meta Ads", None, None, "fac-flagler"),
            ]
        )
        r = FacilityResolver(db, "org-1", prewarmed=False)
        assert r.resolve_lead_source_to_facility("Flagler - Meta Ads") == "fac-flagler"

    def test_conditional_match(self):
        db = _make_db(
            lead_source_rows=[
                ("Google Ads", "utm_campaign", "laguna_promo", "fac-laguna"),
            ]
        )
        r = FacilityResolver(db, "org-1", prewarmed=False)
        result = r.resolve_lead_source_to_facility(
            "Google Ads", {"utm_campaign": "laguna_promo"}
        )
        assert result == "fac-laguna"

    def test_conditional_mismatch_returns_none(self):
        db = _make_db(
            lead_source_rows=[
                ("Google Ads", "utm_campaign", "laguna_promo", "fac-laguna"),
            ]
        )
        r = FacilityResolver(db, "org-1", prewarmed=False)
        # Context doesn't match the conditional row.
        result = r.resolve_lead_source_to_facility(
            "Google Ads", {"utm_campaign": "different_promo"}
        )
        assert result is None

    def test_specific_row_beats_unconditional(self):
        """When both a conditional row and an unconditional row exist for
        the same source_value, the conditional (more-specific) wins when
        the context matches it. ORDER BY in _load_lead_source_cache
        puts filter_field IS NULL last."""
        db = _make_db(
            lead_source_rows=[
                # _load_lead_source_cache sorts (filter IS NULL) DESC at
                # the SQL level — we replicate that here by listing
                # conditional rows first.
                ("Google Ads", "utm_campaign", "special", "fac-special"),
                ("Google Ads", None, None, "fac-default"),
            ]
        )
        r = FacilityResolver(db, "org-1", prewarmed=False)
        # Context matches the conditional row.
        assert r.resolve_lead_source_to_facility(
            "Google Ads", {"utm_campaign": "special"}
        ) == "fac-special"
        # Context doesn't match — falls through to unconditional row.
        assert r.resolve_lead_source_to_facility(
            "Google Ads", {"utm_campaign": "other"}
        ) == "fac-default"

    def test_unknown_source_returns_none(self):
        db = _make_db(lead_source_rows=[])
        r = FacilityResolver(db, "org-1", prewarmed=False)
        assert r.resolve_lead_source_to_facility("Unmapped Source") is None


# ---------------------------------------------------------------------------
# Tests — construction paths
# ---------------------------------------------------------------------------


class TestWarmForOrg:
    def test_prewarms_all_three_caches(self):
        """warm_for_org should perform exactly 3 SELECTs (one per cache)
        plus the 2 SELECTs for the split account cache (google + meta)."""
        db = _make_db(
            google_rows=[("g-1", "fac-A")],
            meta_rows=[("m-1", "fac-A")],
            override_rows=[],
            lead_source_rows=[],
        )
        r = FacilityResolver.warm_for_org(db, "org-1")
        # All caches should be populated, not None.
        assert r._account_to_facility is not None
        assert r._campaign_to_facility is not None
        assert r._lead_source_rows is not None

    def test_lazy_resolver_only_loads_on_first_access(self):
        """The default (non-prewarmed) construction path should leave
        caches at None until first method call."""
        db = _make_db()
        r = FacilityResolver(db, "org-1", prewarmed=False)
        assert r._account_to_facility is None
        assert r._campaign_to_facility is None
        assert r._lead_source_rows is None

        # Touching the account cache should populate only it.
        r.resolve_account_to_facility("google", "any")
        assert r._account_to_facility is not None
        assert r._campaign_to_facility is None
        assert r._lead_source_rows is None
