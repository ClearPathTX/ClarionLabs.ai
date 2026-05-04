"""
Test Suite: SalesforceFetcherMixin

Validates all Salesforce fetcher methods against a real SQLite in-memory DB
with actual ORM records. Covers:
  - fetch_salesforce_leads: aggregation, status/source distributions
  - fetch_salesforce_opportunities: pipeline, win rate, forecast
  - fetch_salesforce_campaigns: cost, counts, google_ads_campaign_id
  - fetch_salesforce_accounts: type/industry aggregation
  - fetch_salesforce_pipeline_summary: snapshot pipeline view
  - fetch_lead_lifecycle: conversion rates, avg time to convert
  - Organization isolation (other org data excluded)
  - Empty results
  - PII sanitization (no raw emails/phones in output)
"""

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-minimum-32-chars-long-for-testing")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import asyncio
import pytest
from datetime import date, datetime, timedelta
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.dialects.postgresql import JSONB, ARRAY
from sqlalchemy import BigInteger
from sqlalchemy.ext.compiler import compiles


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "TEXT"


@compiles(ARRAY, "sqlite")
def _compile_array_sqlite(type_, compiler, **kw):
    return "TEXT"


@compiles(BigInteger, "sqlite")
def _compile_bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"


from app.models.sqlalchemy_models import (
    Base,
    Organization,
    OrganizationSalesforceLead,
    OrganizationSalesforceOpportunity,
    OrganizationSalesforceCampaign,
    OrganizationSalesforceAccount,
)
from app.llm.fetchers.salesforce_fetcher import SalesforceFetcherMixin


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------

def _run(coro):
    """Run an async coroutine synchronously."""
    return asyncio.get_event_loop().run_until_complete(coro)


class SFHelper(SalesforceFetcherMixin):
    def __init__(self, db, organization_id):
        self.db = db
        self.organization_id = organization_id


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

ORG_ID = "org-sf-test-0001"
OTHER_ORG_ID = "org-sf-test-0002"


@pytest.fixture(scope="module")
def engine():
    eng = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(eng, "connect")
    def _set_sqlite_pragma(dbapi_conn, connection_record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=OFF")
        cursor.close()

    Base.metadata.create_all(eng)
    return eng


@pytest.fixture(scope="module")
def session_factory(engine):
    return sessionmaker(bind=engine)


@pytest.fixture(autouse=True)
def db_session(session_factory):
    session = session_factory()
    yield session
    session.rollback()
    session.close()


@pytest.fixture(autouse=True)
def seed_data(db_session):
    """Create test orgs and SF records."""
    db_session.query(OrganizationSalesforceLead).delete()
    db_session.query(OrganizationSalesforceOpportunity).delete()
    db_session.query(OrganizationSalesforceCampaign).delete()
    db_session.query(OrganizationSalesforceAccount).delete()
    db_session.query(Organization).filter(
        Organization.id.in_([ORG_ID, OTHER_ORG_ID])
    ).delete(synchronize_session=False)
    db_session.flush()

    for oid in [ORG_ID, OTHER_ORG_ID]:
        db_session.add(Organization(id=oid, name=f"Test Org {oid}", slug=f"test-{oid}"))
    db_session.flush()

    # -- Leads (org 1) --
    base_date = datetime(2026, 1, 15)
    for i in range(5):
        db_session.add(OrganizationSalesforceLead(
            organization_id=ORG_ID,
            salesforce_id=f"00Q-lead-{i:03d}",
            first_name=f"First{i}",
            last_name=f"Last{i}",
            email=f"lead{i}@example.com",
            phone=f"555-000-{i:04d}",
            status="Open" if i < 3 else "Qualified",
            stage_status="New" if i < 2 else "Working",
            lead_source="Google Ads" if i < 3 else "Website",
            is_converted=i >= 3,
            converted_date=base_date + timedelta(days=10) if i >= 3 else None,
            converted_account_id=f"001-acc-{i}" if i >= 3 else None,
            converted_contact_id=f"003-con-{i}" if i >= 3 else None,
            converted_opportunity_id=f"006-opp-{i}" if i == 4 else None,
            created_date=base_date,
            gclid=f"gclid-{i}" if i < 4 else None,
        ))

    # Lead in OTHER org
    db_session.add(OrganizationSalesforceLead(
        organization_id=OTHER_ORG_ID,
        salesforce_id="00Q-other-001",
        first_name="Other",
        last_name="Org",
        email="other@other.com",
        phone="555-999-0000",
        status="Open",
        lead_source="Google Ads",
        created_date=base_date,
    ))

    # -- Opportunities (org 1) --
    for i in range(4):
        is_closed = i >= 2
        is_won = i == 3
        db_session.add(OrganizationSalesforceOpportunity(
            organization_id=ORG_ID,
            salesforce_id=f"006-opp-{i:03d}",
            name=f"Deal {i}",
            stage_name="Closed Won" if is_won else ("Closed Lost" if i == 2 else "Prospecting"),
            probability=90.0 if is_won else (0.0 if i == 2 else 30.0),
            is_closed=is_closed,
            is_won=is_won,
            amount=10000.0 * (i + 1),
            close_date=datetime(2026, 2, 1) if is_closed else datetime(2026, 3, 15),
            created_date=base_date,
        ))

    # -- Campaigns (org 1) --
    db_session.add(OrganizationSalesforceCampaign(
        organization_id=ORG_ID,
        salesforce_id="701-camp-001",
        name="Google Ads Campaign Alpha",
        campaign_type="Search",
        status="Active",
        is_active=True,
        budgeted_cost=5000.0,
        actual_cost=4200.0,
        number_of_leads=10,
        number_of_converted_leads=3,
        number_of_opportunities=5,
        number_of_won_opportunities=2,
        amount_all_opportunities=50000.0,
        amount_won_opportunities=20000.0,
        google_ads_campaign_id="12345",
        created_date=base_date,
    ))
    db_session.add(OrganizationSalesforceCampaign(
        organization_id=ORG_ID,
        salesforce_id="701-camp-002",
        name="Email Drip Q1",
        campaign_type="Email",
        status="Completed",
        is_active=False,
        budgeted_cost=1000.0,
        actual_cost=900.0,
        number_of_leads=5,
        number_of_opportunities=1,
        number_of_won_opportunities=0,
        amount_all_opportunities=5000.0,
        amount_won_opportunities=0.0,
        created_date=base_date,
    ))

    # -- Accounts (org 1) --
    for i in range(3):
        db_session.add(OrganizationSalesforceAccount(
            organization_id=ORG_ID,
            salesforce_id=f"001-acc-{i:03d}",
            name=f"Account {i}",
            account_type="Customer" if i < 2 else "Prospect",
            industry="Healthcare" if i == 0 else "Technology",
            annual_revenue=500000.0 * (i + 1),
        ))

    db_session.flush()
    yield


# ===========================================================================
# Tests — fetch_salesforce_leads
# ===========================================================================

class TestFetchSalesforceLeads:

    def test_returns_total_and_distributions(self, db_session):
        helper = SFHelper(db_session, ORG_ID)
        result = _run(helper.fetch_salesforce_leads(date(2026, 1, 1), date(2026, 1, 31)))

        assert result["total_leads"] == 5
        assert result["converted_count"] == 2
        assert result["conversion_rate"] == 40.0
        assert result["status_distribution"]["Open"] == 3
        assert result["status_distribution"]["Qualified"] == 2
        assert result["lead_source_distribution"]["Google Ads"] == 3
        assert result["lead_source_distribution"]["Website"] == 2

    def test_stage_status_distribution(self, db_session):
        helper = SFHelper(db_session, ORG_ID)
        result = _run(helper.fetch_salesforce_leads(date(2026, 1, 1), date(2026, 1, 31)))

        assert result["stage_status_distribution"]["New"] == 2
        assert result["stage_status_distribution"]["Working"] == 3

    def test_org_isolation(self, db_session):
        helper = SFHelper(db_session, ORG_ID)
        result = _run(helper.fetch_salesforce_leads(date(2026, 1, 1), date(2026, 1, 31)))
        assert result["total_leads"] == 5

    def test_empty_date_range(self, db_session):
        helper = SFHelper(db_session, ORG_ID)
        result = _run(helper.fetch_salesforce_leads(date(2020, 1, 1), date(2020, 1, 31)))
        assert result["total_leads"] == 0

    def test_no_pii_in_output(self, db_session):
        helper = SFHelper(db_session, ORG_ID)
        result = _run(helper.fetch_salesforce_leads(date(2026, 1, 1), date(2026, 1, 31)))
        result_str = str(result)
        assert "lead0@example.com" not in result_str
        assert "555-000-" not in result_str
        assert "First0" not in result_str


# ===========================================================================
# Tests — fetch_salesforce_opportunities
# ===========================================================================

class TestFetchSalesforceOpportunities:

    def test_pipeline_metrics(self, db_session):
        helper = SFHelper(db_session, ORG_ID)
        result = _run(helper.fetch_salesforce_opportunities(date(2026, 1, 1), date(2026, 1, 31)))

        assert result["total_opportunities"] == 4
        assert result["closed_count"] == 2
        assert result["won_count"] == 1
        assert result["win_rate"] == 50.0

    def test_pipeline_by_stage(self, db_session):
        helper = SFHelper(db_session, ORG_ID)
        result = _run(helper.fetch_salesforce_opportunities(date(2026, 1, 1), date(2026, 1, 31)))
        stages = result["pipeline_by_stage"]

        assert "Prospecting" in stages
        assert stages["Prospecting"]["count"] == 2
        assert "Closed Won" in stages
        assert stages["Closed Won"]["count"] == 1

    def test_weighted_forecast(self, db_session):
        helper = SFHelper(db_session, ORG_ID)
        result = _run(helper.fetch_salesforce_opportunities(date(2026, 1, 1), date(2026, 1, 31)))

        expected = 3000 + 6000 + 0 + 36000
        assert result["weighted_forecast"] == expected

    def test_close_date_distribution(self, db_session):
        helper = SFHelper(db_session, ORG_ID)
        result = _run(helper.fetch_salesforce_opportunities(date(2026, 1, 1), date(2026, 1, 31)))
        dist = result["close_date_distribution"]
        assert "2026-02" in dist
        assert "2026-03" in dist


# ===========================================================================
# Tests — fetch_salesforce_campaigns
# ===========================================================================

class TestFetchSalesforceCampaigns:

    def test_campaign_counts(self, db_session):
        helper = SFHelper(db_session, ORG_ID)
        result = _run(helper.fetch_salesforce_campaigns(date(2026, 1, 1), date(2026, 1, 31)))

        assert result["total_campaigns"] == 2
        assert result["active_campaigns"] == 1

    def test_campaign_costs(self, db_session):
        helper = SFHelper(db_session, ORG_ID)
        result = _run(helper.fetch_salesforce_campaigns(date(2026, 1, 1), date(2026, 1, 31)))

        assert result["total_budgeted_cost"] == 6000.0
        assert result["total_actual_cost"] == 5100.0

    def test_campaign_details_include_google_ads_id(self, db_session):
        helper = SFHelper(db_session, ORG_ID)
        result = _run(helper.fetch_salesforce_campaigns(date(2026, 1, 1), date(2026, 1, 31)))

        alpha = [c for c in result["campaigns"] if c["name"] == "Google Ads Campaign Alpha"][0]
        assert alpha["google_ads_campaign_id"] == "12345"
        assert alpha["number_of_leads"] == 10
        assert alpha["number_of_won_opportunities"] == 2


# ===========================================================================
# Tests — fetch_salesforce_accounts
# ===========================================================================

class TestFetchSalesforceAccounts:

    def test_account_aggregates(self, db_session):
        helper = SFHelper(db_session, ORG_ID)
        result = _run(helper.fetch_salesforce_accounts())

        assert result["total_accounts"] == 3
        assert result["by_account_type"]["Customer"] == 2
        assert result["by_account_type"]["Prospect"] == 1
        assert result["by_industry"]["Healthcare"] == 1
        assert result["by_industry"]["Technology"] == 2
        assert result["total_annual_revenue"] == 3000000.0

    def test_no_raw_company_names(self, db_session):
        helper = SFHelper(db_session, ORG_ID)
        result = _run(helper.fetch_salesforce_accounts())
        result_str = str(result)
        assert "Account 0" not in result_str
        assert "Account 1" not in result_str


# ===========================================================================
# Tests — fetch_salesforce_pipeline_summary
# ===========================================================================

class TestFetchPipelineSummary:

    def test_pipeline_summary(self, db_session):
        helper = SFHelper(db_session, ORG_ID)
        result = _run(helper.fetch_salesforce_pipeline_summary())

        assert result["total_opportunities"] == 4
        assert result["overall_win_rate"] == 50.0
        assert result["total_closed_won_value"] == 40000.0
        assert result["total_open_pipeline"] == 30000.0

    def test_stage_summary_keys(self, db_session):
        helper = SFHelper(db_session, ORG_ID)
        result = _run(helper.fetch_salesforce_pipeline_summary())

        for stage_data in result["stage_summary"].values():
            assert "count" in stage_data
            assert "total_value" in stage_data
            assert "avg_probability" in stage_data


# ===========================================================================
# Tests — fetch_lead_lifecycle
# ===========================================================================

class TestFetchLeadLifecycle:

    def test_lifecycle_metrics(self, db_session):
        helper = SFHelper(db_session, ORG_ID)
        result = _run(helper.fetch_lead_lifecycle(date(2026, 1, 1), date(2026, 1, 31)))

        assert result["total_leads"] == 5
        assert result["converted_count"] == 2
        assert result["conversion_rate"] == 40.0
        assert result["avg_days_to_convert"] == 10.0

    def test_converted_breakdowns(self, db_session):
        helper = SFHelper(db_session, ORG_ID)
        result = _run(helper.fetch_lead_lifecycle(date(2026, 1, 1), date(2026, 1, 31)))

        assert result["converted_to_accounts"] == 2
        assert result["converted_to_contacts"] == 2
        assert result["converted_to_opportunities"] == 1

    def test_lifecycle_empty_range(self, db_session):
        helper = SFHelper(db_session, ORG_ID)
        result = _run(helper.fetch_lead_lifecycle(date(2020, 1, 1), date(2020, 1, 31)))

        assert result["total_leads"] == 0
        assert result["converted_count"] == 0
        assert result["avg_days_to_convert"] is None


# ===========================================================================
# Tests — Bug 8 (PR #183 §2.1): status/stage_status funnel precedence
# ===========================================================================
#
# Regression: `status='Open' + stage_status='Closed'` (where the org maps
# "Open" → new and "Closed" → admitted) was silently dropped because
# `.get(status) or .get(stage_status)` short-circuits on the first truthy
# match. The fix picks the more-advanced stage between the two.


class _StubSFContext:
    """Minimal sf_context stub for fetcher funnel tests.

    Mirrors the lookup dicts produced by OrgSFContext without requiring a
    real DB round-trip for mapping tables.
    """

    def __init__(self, lead_value_to_funnel, source_value_to_group=None):
        self.lead_value_to_funnel = lead_value_to_funnel
        self.source_value_to_group = source_value_to_group or {}
        self.source_group_labels = {}
        self.source_groups = []

    def get_source_values_for_group(self, group_name):
        return [sv for sv, gn in self.source_value_to_group.items() if gn == group_name]


FUNNEL_ORG_ID = "org-sf-test-funnel-0001"


@pytest.fixture
def funnel_db(session_factory):
    """Separate session + seed for funnel precedence tests.

    Isolated from the autouse `seed_data` fixture so we have a clean 5-lead
    dataset with the exact status/stage_status combos needed to assert the
    off-by-one regression.
    """
    session = session_factory()

    session.query(OrganizationSalesforceLead).filter(
        OrganizationSalesforceLead.organization_id == FUNNEL_ORG_ID
    ).delete(synchronize_session=False)
    session.query(Organization).filter(
        Organization.id == FUNNEL_ORG_ID
    ).delete(synchronize_session=False)
    session.flush()

    session.add(Organization(id=FUNNEL_ORG_ID, name="Funnel Test", slug="funnel-test"))
    session.flush()

    base = datetime(2026, 4, 1)
    # 5 leads covering the mix in Matt's Flagler scenario:
    #   Lead A: status=Open, stage_status=Closed          -> should count as admitted (BUG)
    #   Lead B: status=Open, stage_status=Pending VOB     -> should count as pending_vob
    #   Lead C: status=Admitted, stage_status=Admitted    -> admitted
    #   Lead D: status=Open, stage_status=None            -> NOT counted (no mapped stage)
    #   Lead E: status=Qualified, stage_status=Viable VOB -> viable_vob (tie-break: Viable VOB > Qualified)
    rows = [
        ("A", "Open", "Closed"),
        ("B", "Open", "Pending VOB"),
        ("C", "Admitted", "Admitted"),
        ("D", "Open", None),
        ("E", "Qualified", "Viable VOB"),
    ]
    for code, status, stage_status in rows:
        session.add(OrganizationSalesforceLead(
            organization_id=FUNNEL_ORG_ID,
            salesforce_id=f"00Q-funnel-{code}",
            first_name=f"F{code}",
            last_name=f"L{code}",
            status=status,
            stage_status=stage_status,
            lead_source="Google Ads",
            created_date=base,
        ))
    session.flush()
    yield session
    session.rollback()
    session.close()


class TestFunnelStagePrecedence:
    """Covers bug 8 — status/stage_status short-circuit off-by-one."""

    def _context(self):
        # "Open" and "Qualified" are mapped to early stages to force the bug
        # (the legacy short-circuit would return the early stage).
        return _StubSFContext(
            lead_value_to_funnel={
                "Open": "new",
                "Qualified": "pending_vob",
                "Pending VOB": "pending_vob",
                "Viable VOB": "viable_vob",
                "Closed": "admitted",
                "Admitted": "admitted",
            },
            source_value_to_group={"Google Ads": "google_ads"},
        )

    def test_resolve_helper_prefers_advanced_stage(self):
        """Direct unit test for the helper utility."""
        from app.services.sf_mapping_context import resolve_lead_funnel_stage

        mapping = {
            "Open": "new",
            "Closed": "admitted",
            "Pending VOB": "pending_vob",
            "Viable VOB": "viable_vob",
        }
        # status=Open (new), stage_status=Closed (admitted) -> admitted wins
        assert resolve_lead_funnel_stage(mapping, "Open", "Closed") == "admitted"
        # status=Closed (admitted), stage_status=Open (new) -> admitted wins
        assert resolve_lead_funnel_stage(mapping, "Closed", "Open") == "admitted"
        # Only one mapped -> that one wins
        assert resolve_lead_funnel_stage(mapping, "Open", None) == "new"
        assert resolve_lead_funnel_stage(mapping, None, "Viable VOB") == "viable_vob"
        # Neither mapped
        assert resolve_lead_funnel_stage(mapping, "Unknown", "AlsoUnknown") is None
        assert resolve_lead_funnel_stage(mapping, None, None) is None
        # Ordering: pending_vob < viable_vob < pitched < admitted
        assert resolve_lead_funnel_stage(mapping, "Pending VOB", "Viable VOB") == "viable_vob"

    def test_fetcher_counts_admit_when_status_maps_new(self, funnel_db):
        """The critical regression: status='Open' + stage_status='Closed' must admit."""
        helper = SFHelper(funnel_db, FUNNEL_ORG_ID)
        ctx = self._context()
        result = _run(helper.fetch_salesforce_leads(
            date(2026, 4, 1), date(2026, 4, 30), sf_context=ctx,
        ))

        funnel = result["funnel_distribution"]
        # 2 admits: Lead A (Open/Closed) and Lead C (Admitted/Admitted)
        assert funnel["admitted"]["count"] == 2, (
            "Lead A with status='Open' (maps to new) + stage_status='Closed' "
            "(maps to admitted) must be counted as admitted, not silently dropped."
        )

    def test_fetcher_admit_matches_direct_sql_aggregate(self, funnel_db):
        """Admit count from fetcher == direct count of leads whose more-advanced mapped stage is 'admitted'."""
        from app.services.sf_mapping_context import resolve_lead_funnel_stage

        ctx = self._context()
        helper = SFHelper(funnel_db, FUNNEL_ORG_ID)
        result = _run(helper.fetch_salesforce_leads(
            date(2026, 4, 1), date(2026, 4, 30), sf_context=ctx,
        ))

        # Direct aggregate: walk the raw leads and apply the precedence helper.
        all_leads = funnel_db.query(OrganizationSalesforceLead).filter(
            OrganizationSalesforceLead.organization_id == FUNNEL_ORG_ID,
        ).all()
        expected_admits = sum(
            1 for l in all_leads
            if resolve_lead_funnel_stage(ctx.lead_value_to_funnel, l.status, l.stage_status) == "admitted"
        )

        assert result["funnel_distribution"]["admitted"]["count"] == expected_admits

    def test_fetcher_viable_vob_tie_break(self, funnel_db):
        """status=Qualified (pending_vob) vs stage_status=Viable VOB (viable_vob) -> viable_vob wins.

        viable_vob is cumulative (= raw viable_vob + pitched + admitted), so
        Lead E's raw stage (viable_vob) + admits (2) rolls up to 3.
        """
        helper = SFHelper(funnel_db, FUNNEL_ORG_ID)
        ctx = self._context()
        result = _run(helper.fetch_salesforce_leads(
            date(2026, 4, 1), date(2026, 4, 30), sf_context=ctx,
        ))
        funnel = result["funnel_distribution"]
        # Lead E raw viable_vob=1. Cumulative viable_vob = 1 + pitched(0) + admitted(2) = 3.
        assert funnel["viable_vob"]["count"] == 3

    def test_source_breakdown_also_counts_admit(self, funnel_db):
        """The source-breakdown path has its own resolve call — verify same fix applies."""
        helper = SFHelper(funnel_db, FUNNEL_ORG_ID)
        ctx = self._context()
        result = _run(helper.fetch_salesforce_source_breakdown(
            ctx, date(2026, 4, 1), date(2026, 4, 30),
        ))
        google_row = [g for g in result["source_groups"] if g["group_name"] == "google_ads"][0]
        # All 5 leads are lead_source='Google Ads' in this fixture.
        assert google_row["total"] == 5
        assert google_row["admitted"] == 2
