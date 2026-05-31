"""Tests for the facility-structure awareness added to the AI Analyst (Epic 12).

Covers three layers:
  1. FacilityResolver.get_org_facility_structure() — the reverse-cache view
     that buckets each org data source by facility.
  2. _build_facility_structure_section() — the always-on system-prompt
     addendum that silently omits itself for org-level-only orgs.
  3. The expanded fetch_salesforce_data org_config payload (new keys
     pipeline_stages + lead_source_campaign_mappings).

Layers 1 + 2 use a MagicMock session routed by SQL text (mirrors
tests/test_facility_resolver.py) so the cache/bucketing logic is the
surface under test, not SQLAlchemy.
"""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from app.routes.analyst_api import _build_facility_structure_section
from app.services.facility_resolver import FacilityResolver


# ---------------------------------------------------------------------------
# Test double — routes each of the resolver's SELECTs by SQL text.
# ---------------------------------------------------------------------------
def _make_db(
    *,
    facility_rows=None,
    google_rows=None,
    meta_rows=None,
    override_rows=None,
    lead_source_rows=None,
    tracking_rows=None,
    meta_page_rows=None,
):
    db = MagicMock()

    def _execute(stmt, params=None):
        sql = str(stmt)
        result = MagicMock()
        # Order matters: more-specific table names first.
        if "FROM facilities" in sql:
            result.fetchall.return_value = facility_rows or []
        elif "organization_meta_pages" in sql:
            result.fetchall.return_value = meta_page_rows or []
        elif "organization_google_ads_accounts" in sql:
            result.fetchall.return_value = google_rows or []
        elif "organization_meta_ads_accounts" in sql:
            result.fetchall.return_value = meta_rows or []
        elif "facility_campaign_overrides" in sql:
            result.fetchall.return_value = override_rows or []
        elif "facility_lead_source_overrides" in sql:
            result.fetchall.return_value = lead_source_rows or []
        elif "organization_ctm_tracking_numbers" in sql:
            result.fetchall.return_value = tracking_rows or []
        else:
            result.fetchall.return_value = []
        return result

    db.execute.side_effect = _execute
    return db


# ---------------------------------------------------------------------------
# get_org_facility_structure()
# ---------------------------------------------------------------------------
class TestGetOrgFacilityStructure:
    def test_empty_for_org_level_only(self):
        """0 facilities → []. Caller omits the section entirely."""
        db = _make_db(facility_rows=[])
        r = FacilityResolver(db, "org-1", prewarmed=False)
        assert r.get_org_facility_structure() == []

    def test_empty_for_single_facility(self):
        """1 facility → [] (the section needs a comparison set of 2+)."""
        db = _make_db(facility_rows=[("fac-A", "Sunrise")])
        r = FacilityResolver(db, "org-1", prewarmed=False)
        assert r.get_org_facility_structure() == []

    def test_buckets_data_sources_by_facility(self):
        db = _make_db(
            facility_rows=[("fac-A", "Sunrise"), ("fac-B", "Coastal")],
            google_rows=[("123456", "fac-A")],
            meta_rows=[("acc-meta-B", "fac-B")],
            override_rows=[("google", "999", "camp-1", "fac-A")],
            lead_source_rows=[
                ("Sunrise - Meta", None, None, "fac-A"),
                ("Coastal - Google", None, None, "fac-B"),
            ],
            tracking_rows=[("555-0100", "fac-A"), ("555-0200", "fac-B")],
            meta_page_rows=[("fac-B", "Coastal Detox Page")],
        )
        r = FacilityResolver(db, "org-1", prewarmed=False)
        structure = r.get_org_facility_structure()

        # The mock returns facility_rows verbatim (the SQL ORDER BY name is a
        # no-op against MagicMock), so assert on membership, not order.
        assert {f["name"] for f in structure} == {"Sunrise", "Coastal"}
        by_name = {f["name"]: f for f in structure}

        sunrise = by_name["Sunrise"]
        assert sunrise["google_accounts"] == ["123456"]
        assert sunrise["google_campaign_overrides"] == 1
        assert sunrise["ctm_numbers"] == ["555-0100"]
        assert sunrise["sf_lead_sources"] == ["Sunrise - Meta"]
        assert sunrise["meta_page_count"] == 0

        coastal = by_name["Coastal"]
        assert coastal["meta_accounts"] == ["acc-meta-B"]
        assert coastal["meta_pages"] == ["Coastal Detox Page"]
        assert coastal["ctm_numbers"] == ["555-0200"]
        assert coastal["sf_lead_sources"] == ["Coastal - Google"]
        assert coastal["google_account_count"] == 0

    def test_no_is_default_field(self):
        """is_default was dropped in migration 234 — never surface it."""
        db = _make_db(
            facility_rows=[("fac-A", "Sunrise"), ("fac-B", "Coastal")],
        )
        r = FacilityResolver(db, "org-1", prewarmed=False)
        for f in r.get_org_facility_structure():
            assert "is_default" not in f


# ---------------------------------------------------------------------------
# _build_facility_structure_section()
# ---------------------------------------------------------------------------
class TestBuildFacilityStructureSection:
    def test_omitted_for_org_level_only(self):
        db = _make_db(facility_rows=[])  # 0 facilities
        r = FacilityResolver(db, "org-1", prewarmed=False)
        assert _build_facility_structure_section(r, None) == ""

    def test_omitted_for_single_facility(self):
        db = _make_db(facility_rows=[("fac-A", "Sunrise")])
        r = FacilityResolver(db, "org-1", prewarmed=False)
        assert _build_facility_structure_section(r, None) == ""

    def test_roster_lists_facilities_all_facilities_scope(self):
        db = _make_db(
            facility_rows=[("fac-A", "Sunrise"), ("fac-B", "Coastal")],
            google_rows=[("123456", "fac-A")],
        )
        r = FacilityResolver(db, "org-1", prewarmed=False)
        section = _build_facility_structure_section(r, None)
        assert "FACILITY STRUCTURE" in section
        assert "Sunrise" in section
        assert "Coastal" in section
        assert "all facilities" in section.lower()
        assert "get_facility_structure" in section
        assert "compare_facilities" in section

    def test_active_scope_named_when_facility_scoped(self):
        db = _make_db(
            facility_rows=[("fac-A", "Sunrise"), ("fac-B", "Coastal")],
        )
        r = FacilityResolver(db, "org-1", prewarmed=False)
        section = _build_facility_structure_section(r, "fac-B")
        assert "Active scope: **Coastal**" in section

    def test_section_swallows_resolver_errors(self):
        """A resolver blow-up must not break chat — return ''."""
        bad = MagicMock()
        bad.get_org_facility_structure.side_effect = RuntimeError("boom")
        assert _build_facility_structure_section(bad, None) == ""


# ---------------------------------------------------------------------------
# Expanded fetch_salesforce_data org_config payload
# ---------------------------------------------------------------------------
class TestSalesforceOrgConfigExpansion:
    @pytest.mark.asyncio
    async def test_org_config_includes_new_keys(self):
        """_handle_salesforce should add pipeline_stages +
        lead_source_campaign_mappings to org_config, alongside the
        existing stage/source mappings."""
        from app.llm.analyst_tools import AnalystToolExecutor
        from app.services.sf_mapping_context import PipelineStageDef

        executor = AnalystToolExecutor(
            db=MagicMock(),
            organization_id="org-1",
            user_id=1,
        )

        # Org HAS salesforce data so the handler proceeds.
        executor.db.query.return_value.scalar.return_value = True

        # Stub the SF context with the attributes org_config reads.
        ctx = MagicMock()
        ctx.source_groups = [{"name": "google_ads", "label": "Google Ads"}]
        ctx.lead_value_to_funnel = {"Pending VOB": "pending_vob"}
        ctx.opp_value_to_funnel = {"Closed Won": "admitted"}
        ctx.source_value_to_group = {"Google": "google_ads"}
        ctx.source_group_labels = {"google_ads": "Google Ads"}
        ctx.source_value_to_campaigns = {
            "Google": [{"platform": "google_ads", "campaign_id": "c1"}]
        }
        ctx.lead_pipeline_stages = [
            PipelineStageDef(
                key="pending_vob", label="Pending VOB", color="#fff",
                display_order=2, is_funnel_stage=True, parent_stage_key="new",
                is_enabled=True, is_predefined=True,
            )
        ]
        ctx.opp_pipeline_stages = []
        ctx.get_field_coverage.return_value = {
            "lead_status": True,
            "lead_source": True,
            "opp_stage": True,
            "opp_lead_source": False,  # unmapped → analyst should warn
        }
        executor._sf_context = ctx

        # No data sections requested → the handler still builds org_config.
        result = await executor._handle_salesforce(
            {"start_date": "2026-01-01", "end_date": "2026-01-31", "data_sections": []}
        )

        # _handle_salesforce returns a JSON-ish string; assert on the
        # captured raw output which holds the structured dict.
        captured = executor.raw_tool_outputs[-1]["data"]
        org_config = captured["org_config"]
        assert "pipeline_stages" in org_config
        assert "lead_source_campaign_mappings" in org_config
        lead_stages = org_config["pipeline_stages"]["lead"]
        assert lead_stages[0]["stage_key"] == "pending_vob"
        assert lead_stages[0]["parent_stage_key"] == "new"
        assert org_config["lead_source_campaign_mappings"]["Google"][0]["campaign_id"] == "c1"
        # field_coverage surfaces the unmapped opp_lead_source so the
        # analyst can warn instead of reporting an "all Other" breakdown.
        assert org_config["field_coverage"]["opp_lead_source"] is False
        assert org_config["field_coverage"]["lead_status"] is True
