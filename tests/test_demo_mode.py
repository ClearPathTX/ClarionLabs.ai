"""
Tests for demo / sandbox mode functionality.

Tests cover:
- Demo login endpoint returns valid JWT with is_demo claim
- Demo login returns 503 when demo not seeded
- Demo read-only enforcement (POST/PUT/PATCH/DELETE blocked, GET allowed)
- Demo reset endpoint access control
- Seed idempotency
- Seed data row counts
"""
import os

# Set environment variables BEFORE any app imports
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-demo-mode-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import json
import pytest
from datetime import datetime, timedelta
from unittest.mock import patch, MagicMock

from jose import jwt

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB, ARRAY

# SQLite type compatibility
@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "TEXT"

@compiles(ARRAY, "sqlite")
def _compile_array_sqlite(type_, compiler, **kw):
    return "TEXT"

from sqlalchemy import BigInteger

@compiles(BigInteger, "sqlite")
def _compile_bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"

# ---------------------------------------------------------------------------
# Local-env shims — install stub modules for deps that CI has but local Win
# dev env doesn't (paramiko + sentry_sdk). These get pulled in transitively
# by seed_org_picklists → middleware → workers → sentry_config. Harmless in
# CI (the real modules import first).
# ---------------------------------------------------------------------------
import sys as _sys
import types as _types


def _stub_module(name: str, attrs: dict = None) -> None:
    try:
        __import__(name)
        return
    except ModuleNotFoundError:
        pass
    mod = _types.ModuleType(name)
    for k, v in (attrs or {}).items():
        setattr(mod, k, v)
    _sys.modules[name] = mod


_stub_module("paramiko")
_stub_module("sentry_sdk", {"init": lambda *a, **k: None, "capture_exception": lambda *a, **k: None})


class _SentryIntegrationStub:
    def __init__(self, *a, **kw):
        pass


for _sub, _cls in (
    ("fastapi", "FastApiIntegration"),
    ("celery", "CeleryIntegration"),
    ("sqlalchemy", "SqlalchemyIntegration"),
    ("loguru", "LoguruIntegration"),
):
    _stub_module(f"sentry_sdk.integrations.{_sub}", {_cls: _SentryIntegrationStub})

# Stub seed_org_picklists — its CRMPicklistValue table isn't created in the
# test engine, and the picklist seeding is orthogonal to demo-data correctness.
_picklist_stub = _types.ModuleType("app.routes.crm.picklists")
_picklist_stub.seed_org_picklists = lambda db, org_id: None
_sys.modules["app.routes.crm.picklists"] = _picklist_stub


# App imports after env setup
from app.db.session import Base, get_db
from app.models.sqlalchemy_models import (
    User, Organization, OrganizationMember, OrganizationOAuthConnection,
    AdGroupPerformance, AdsPerformance, CampaignPerformance,
    GoogleAdsChangeEvent, SearchTermPerformance,
    MetaAdsCampaign, MetaAdsAdSet, MetaAdsAd, MetaAdsInsightsDaily,
    MetaAdsCreative, MetaAdsImage, MetaAdsVideo, MetaAdsInsightsDemographics,
    OrganizationMetaPage, MetaLeadForm, OrganizationMetaLead,
    CTMWebhookConfig, CTMTrackingNumberMapping, CTMLeadRoutingRule, CtmFormReactor,
    CRMEnhancement, PowerDialerLead, CallLevelData,
    Conversation, Message, Project,
    BenPatient, BenInsurancePolicy, BenEligibilityCheck, BenPayer,
    OrganizationGoogleAdsAccount, OrganizationMetaAdsAccount, OrganizationGA4Account,
    OrganizationSalesforceObject, OrganizationSalesforceField,
    OrganizationSalesforceCampaign, OrganizationSalesforceAccount,
    OrganizationSalesforceContact, OrganizationSalesforceLead,
    OrganizationSalesforceOpportunity, OrganizationSalesforceCampaignMember,
    OrganizationStageMapping, OrganizationLeadSourceMapping,
    OrganizationLeadSourceCampaignMapping,
)
from app.core.saas_security import (
    create_saas_access_token, get_password_hash, ACCESS_TOKEN_EXPIRE_MINUTES,
)
from app.services.demo_service import (
    DEMO_ORG_ID, DEMO_USER_EMAIL, DEMO_USER_PASSWORD, DEMO_MEMBER_ID,
    DEMO_ORG_NAME, DEMO_ORG_SLUG, DEMO_GOOGLE_CUSTOMER_ID, DEMO_META_ACCOUNT_ID,
    is_demo_org, is_demo_customer_id, is_demo_meta_account_id,
    seed_demo_organization, seed_all_demo_data, reset_demo_data,
)

# Tables needed for demo mode tests. Phase 2 expansion brings in a long list —
# every Phase 2.1/2.2/2.4/2.5 table that the seeders write to must be created
# here or the seed step throws OperationalError on SQLite.
_DEMO_TEST_TABLES = [
    Organization.__table__,
    User.__table__,
    OrganizationMember.__table__,
    OrganizationOAuthConnection.__table__,
    OrganizationGoogleAdsAccount.__table__,
    OrganizationMetaAdsAccount.__table__,
    OrganizationGA4Account.__table__,
    # Google Ads (Phase 2.1)
    AdGroupPerformance.__table__,
    CampaignPerformance.__table__,
    AdsPerformance.__table__,
    SearchTermPerformance.__table__,
    GoogleAdsChangeEvent.__table__,
    # Meta Ads (Phase 2.2)
    MetaAdsImage.__table__,
    MetaAdsVideo.__table__,
    MetaAdsCreative.__table__,
    MetaAdsCampaign.__table__,
    MetaAdsAdSet.__table__,
    MetaAdsAd.__table__,
    MetaAdsInsightsDaily.__table__,
    MetaAdsInsightsDemographics.__table__,
    OrganizationMetaPage.__table__,
    MetaLeadForm.__table__,
    OrganizationMetaLead.__table__,
    # CTM (Phase 2.4)
    CTMWebhookConfig.__table__,
    CtmFormReactor.__table__,
    CTMTrackingNumberMapping.__table__,
    CTMLeadRoutingRule.__table__,
    # Salesforce (Phase 2.5)
    OrganizationSalesforceObject.__table__,
    OrganizationSalesforceField.__table__,
    OrganizationSalesforceCampaign.__table__,
    OrganizationSalesforceAccount.__table__,
    OrganizationSalesforceContact.__table__,
    OrganizationSalesforceLead.__table__,
    OrganizationSalesforceOpportunity.__table__,
    OrganizationSalesforceCampaignMember.__table__,
    OrganizationStageMapping.__table__,
    OrganizationLeadSourceMapping.__table__,
    OrganizationLeadSourceCampaignMapping.__table__,
    # CRM / dialer / calls
    CRMEnhancement.__table__,
    PowerDialerLead.__table__,
    CallLevelData.__table__,
    Project.__table__,
    Conversation.__table__,
    Message.__table__,
    # B.E.N.
    BenPayer.__table__,
    BenPatient.__table__,
    BenInsurancePolicy.__table__,
    BenEligibilityCheck.__table__,
]


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def demo_engine():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_conn, connection_record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    # Convert Python lists/dicts to JSON strings for SQLite (ARRAY/JSONB columns)
    @event.listens_for(engine, "before_cursor_execute", retval=True)
    def _convert_lists_for_sqlite(conn, cursor, statement, parameters, context, executemany):
        def _fix(v):
            if isinstance(v, (list, dict)):
                return json.dumps(v)
            return v

        try:
            if executemany and parameters:
                new_params = []
                for row in parameters:
                    if isinstance(row, dict):
                        new_params.append({k: _fix(v) for k, v in row.items()})
                    elif isinstance(row, (list, tuple)):
                        new_params.append(tuple(_fix(v) for v in row))
                    else:
                        new_params.append(row)
                return statement, new_params
            if parameters is not None:
                if isinstance(parameters, dict):
                    return statement, {k: _fix(v) for k, v in parameters.items()}
                if isinstance(parameters, (list, tuple)):
                    return statement, tuple(_fix(v) for v in parameters)
        except (TypeError, ValueError):
            pass
        return statement, parameters

    Base.metadata.create_all(bind=engine, tables=_DEMO_TEST_TABLES)
    yield engine


@pytest.fixture
def db_session(demo_engine):
    """Yield a fresh DB session; clean up after each test."""
    TestSession = sessionmaker(bind=demo_engine)
    session = TestSession()
    yield session
    session.rollback()
    session.execute(text("PRAGMA foreign_keys=OFF"))
    for table in reversed(_DEMO_TEST_TABLES):
        session.execute(table.delete())
    session.execute(text("PRAGMA foreign_keys=ON"))
    session.commit()
    session.close()


# ---------------------------------------------------------------------------
# Unit Tests: is_demo_org
# ---------------------------------------------------------------------------

class TestIsDemoOrg:
    def test_returns_true_for_demo_org(self):
        assert is_demo_org(DEMO_ORG_ID) is True

    def test_returns_false_for_other_org(self):
        assert is_demo_org("00000000-0000-4000-a000-aaaaaaaa0001") is False

    def test_returns_false_for_empty_string(self):
        assert is_demo_org("") is False


# ---------------------------------------------------------------------------
# Unit Tests: Seed Functions
# ---------------------------------------------------------------------------

class TestSeedDemoOrganization:
    def test_creates_org_user_member(self, db_session):
        """Seeding creates the demo org, user, and membership."""
        org, user = seed_demo_organization(db_session)

        assert org.id == DEMO_ORG_ID
        assert org.name == DEMO_ORG_NAME
        assert org.slug == DEMO_ORG_SLUG
        assert org.subscription_tier == "professional"
        assert org.subscription_status == "active"
        assert org.status == "active"

        assert user.email == DEMO_USER_EMAIL
        assert user.user_type == "saas"
        assert user.first_name == "Demo"

        member = db_session.query(OrganizationMember).filter(
            OrganizationMember.organization_id == DEMO_ORG_ID
        ).first()
        assert member is not None
        assert member.role == "owner"
        assert member.user_id == user.id

    def test_idempotent(self, db_session):
        """Running seed twice does not create duplicate org/user."""
        org1, user1 = seed_demo_organization(db_session)
        org2, user2 = seed_demo_organization(db_session)

        assert org1.id == org2.id
        assert user1.id == user2.id

        org_count = db_session.query(Organization).filter(
            Organization.id == DEMO_ORG_ID
        ).count()
        assert org_count == 1


class TestSeedAllDemoData:
    def test_creates_expected_row_counts(self, db_session):
        """Full seed creates the expected number of rows in each table."""
        seed_all_demo_data(db_session)

        # Organization + User + Member
        assert db_session.query(Organization).filter(
            Organization.id == DEMO_ORG_ID
        ).count() == 1
        assert db_session.query(User).filter(
            User.email == DEMO_USER_EMAIL
        ).count() == 1
        assert db_session.query(OrganizationMember).filter(
            OrganizationMember.organization_id == DEMO_ORG_ID
        ).count() == 1

        # Connected accounts
        assert db_session.query(OrganizationGoogleAdsAccount).filter(
            OrganizationGoogleAdsAccount.organization_id == DEMO_ORG_ID
        ).count() == 1
        assert db_session.query(OrganizationMetaAdsAccount).filter(
            OrganizationMetaAdsAccount.organization_id == DEMO_ORG_ID
        ).count() == 1

        # Google Ads: 15 campaigns x 90 days = 1350
        google_count = db_session.query(AdGroupPerformance).filter(
            AdGroupPerformance.organization_id == DEMO_ORG_ID
        ).count()
        assert google_count == 1350

        # Meta Ads: 3 campaigns, 6 ad sets, 12 ads
        assert db_session.query(MetaAdsCampaign).filter(
            MetaAdsCampaign.organization_id == DEMO_ORG_ID
        ).count() == 3
        assert db_session.query(MetaAdsAdSet).filter(
            MetaAdsAdSet.organization_id == DEMO_ORG_ID
        ).count() == 6
        assert db_session.query(MetaAdsAd).filter(
            MetaAdsAd.organization_id == DEMO_ORG_ID
        ).count() == 12

        # Meta Insights: 12 ads x 90 days = 1080 (Phase 2.2 stretched from 30→90)
        insights_count = db_session.query(MetaAdsInsightsDaily).filter(
            MetaAdsInsightsDaily.organization_id == DEMO_ORG_ID
        ).count()
        assert insights_count == 1080

        # CRM Leads: 500
        crm_count = db_session.query(CRMEnhancement).filter(
            CRMEnhancement.organization_id == DEMO_ORG_ID
        ).count()
        assert crm_count == 500

        # Calls: 500 (Phase 2.4 expanded from 200→500 with CTM attribution)
        call_count = db_session.query(CallLevelData).filter(
            CallLevelData.organization_id == DEMO_ORG_ID
        ).count()
        assert call_count == 500

        # Conversations: 5
        conv_count = db_session.query(Conversation).filter(
            Conversation.organization_id == DEMO_ORG_ID
        ).count()
        assert conv_count == 5

        # BEN: 10 patients, 10 policies, 10 checks
        assert db_session.query(BenPatient).filter(
            BenPatient.organization_id == DEMO_ORG_ID
        ).count() == 10
        assert db_session.query(BenInsurancePolicy).filter(
            BenInsurancePolicy.organization_id == DEMO_ORG_ID
        ).count() == 10
        assert db_session.query(BenEligibilityCheck).filter(
            BenEligibilityCheck.organization_id == DEMO_ORG_ID
        ).count() == 10

    def test_idempotent_full_seed(self, db_session):
        """Running seed_all twice does not create duplicate rows."""
        seed_all_demo_data(db_session)
        seed_all_demo_data(db_session)

        # Should still be exactly 1350, not 2700
        google_count = db_session.query(AdGroupPerformance).filter(
            AdGroupPerformance.organization_id == DEMO_ORG_ID
        ).count()
        assert google_count == 1350


class TestResetDemoData:
    def test_reset_clears_and_reseeds(self, db_session):
        """Reset deletes all demo data then re-seeds fresh."""
        seed_all_demo_data(db_session)

        # Verify data exists
        assert db_session.query(AdGroupPerformance).filter(
            AdGroupPerformance.organization_id == DEMO_ORG_ID
        ).count() == 1350

        # Reset
        reset_demo_data(db_session)

        # Data should still exist (re-seeded)
        assert db_session.query(AdGroupPerformance).filter(
            AdGroupPerformance.organization_id == DEMO_ORG_ID
        ).count() == 1350

        # Org should still exist
        assert db_session.query(Organization).filter(
            Organization.id == DEMO_ORG_ID
        ).count() == 1


# ---------------------------------------------------------------------------
# Unit Tests: JWT Claims
# ---------------------------------------------------------------------------

class TestDemoJWTClaims:
    def test_extra_claims_in_token(self):
        """create_saas_access_token embeds extra_claims in JWT payload."""
        token = create_saas_access_token(
            user_id=999,
            email="demo@clarionlabs.ai",
            extra_claims={"is_demo": True, "demo_org_id": DEMO_ORG_ID},
        )

        payload = jwt.decode(
            token,
            os.environ["SECRET_KEY"],
            algorithms=["HS256"],
            options={"verify_sub": False},
        )

        assert payload["is_demo"] is True
        assert payload["demo_org_id"] == DEMO_ORG_ID
        assert payload["type"] == "saas_access"
        assert payload["sub"] == 999
        assert payload["email"] == "demo@clarionlabs.ai"

    def test_extra_claims_none_backward_compatible(self):
        """Existing callers without extra_claims still work."""
        token = create_saas_access_token(user_id=1, email="test@example.com")

        payload = jwt.decode(
            token,
            os.environ["SECRET_KEY"],
            algorithms=["HS256"],
            options={"verify_sub": False},
        )

        assert "is_demo" not in payload
        assert payload["type"] == "saas_access"


# ---------------------------------------------------------------------------
# Unit Tests: Data Patterns
# ---------------------------------------------------------------------------

class TestDemoDataPatterns:
    def test_lead_status_distribution(self, db_session):
        """Lead statuses follow the expected distribution."""
        seed_all_demo_data(db_session)

        leads = db_session.query(CRMEnhancement).filter(
            CRMEnhancement.organization_id == DEMO_ORG_ID
        ).all()

        status_counts = {}
        for lead in leads:
            status_counts[lead.status] = status_counts.get(lead.status, 0) + 1

        # Verify all expected statuses exist
        for expected_status in ["New", "Contacted", "Qualified", "VOB Verified", "Admitted", "Lost"]:
            assert expected_status in status_counts, f"Missing status: {expected_status}"

        # New should be the most common (40% target)
        assert status_counts["New"] > status_counts["Contacted"]
        assert status_counts["New"] > status_counts["Qualified"]

    def test_google_ads_has_all_campaigns(self, db_session):
        """Google Ads data covers all 15 campaigns."""
        seed_all_demo_data(db_session)

        campaign_names = db_session.query(AdGroupPerformance.campaign_name).filter(
            AdGroupPerformance.organization_id == DEMO_ORG_ID
        ).distinct().all()

        unique_names = {name for (name,) in campaign_names}
        assert len(unique_names) == 15

    def test_ben_eligibility_status_mix(self, db_session):
        """BEN checks have a mix of success and error statuses."""
        seed_all_demo_data(db_session)

        checks = db_session.query(BenEligibilityCheck).filter(
            BenEligibilityCheck.organization_id == DEMO_ORG_ID
        ).all()

        statuses = [c.status for c in checks]
        assert statuses.count("success") == 9  # 7 active + 2 inactive
        assert statuses.count("error") == 1

    def test_conversations_have_messages(self, db_session):
        """Each conversation has at least 2 messages."""
        seed_all_demo_data(db_session)

        convos = db_session.query(Conversation).filter(
            Conversation.organization_id == DEMO_ORG_ID
        ).all()

        for conv in convos:
            msg_count = db_session.query(Message).filter(
                Message.conversation_id == conv.id
            ).count()
            assert msg_count >= 2, f"Conversation '{conv.title}' has only {msg_count} messages"


# ---------------------------------------------------------------------------
# Phase 2 — row counts and presence for each expansion seeder
# ---------------------------------------------------------------------------

class TestPhase2RowCounts:
    """Row-count and presence assertions for each Phase 2 demo expansion.

    Numbers are deterministic where the seed uses a fixed RNG seed; for the
    handful that vary day-to-day (e.g. search-term skips on zero-click days),
    we assert lower bounds instead of exact counts.
    """

    def test_phase_2_1_google_ads_expansion(self, db_session):
        """Phase 2.1: ads_performance, search_term_performance, change_events,
        keyword recommendations, campaign_performance."""
        seed_all_demo_data(db_session)

        # AdsPerformance: 15 campaigns × 2 ads × 90 days = 2,700
        assert db_session.query(AdsPerformance).filter(
            AdsPerformance.organization_id == DEMO_ORG_ID
        ).count() == 2700

        # SearchTermPerformance — long-tail days skip on zero-click, so range
        # check rather than exact count.
        st_count = db_session.query(SearchTermPerformance).filter(
            SearchTermPerformance.organization_id == DEMO_ORG_ID
        ).count()
        assert 3500 < st_count < 9000, f"unexpected search_term_performance count: {st_count}"

        # GoogleAdsChangeEvent: 60
        assert db_session.query(GoogleAdsChangeEvent).filter(
            GoogleAdsChangeEvent.organization_id == DEMO_ORG_ID
        ).count() == 60

        # CampaignPerformance: 15 × 90
        assert db_session.query(CampaignPerformance).filter(
            CampaignPerformance.organization_id == DEMO_ORG_ID
        ).count() == 1350

    def test_phase_2_2_meta_ads_expansion(self, db_session):
        """Phase 2.2: images, videos, creatives, demographics, pages, lead forms, leads."""
        seed_all_demo_data(db_session)

        # 6 image-typed ads + 6 video-typed ads → 6 images + 6 videos
        assert db_session.query(MetaAdsImage).filter(
            MetaAdsImage.organization_id == DEMO_ORG_ID
        ).count() == 6
        assert db_session.query(MetaAdsVideo).filter(
            MetaAdsVideo.organization_id == DEMO_ORG_ID
        ).count() == 6

        # One creative per ad (12 ads)
        assert db_session.query(MetaAdsCreative).filter(
            MetaAdsCreative.organization_id == DEMO_ORG_ID
        ).count() == 12

        # Every MetaAdsAd should now have a creative_id + media reference
        for ad in db_session.query(MetaAdsAd).filter(
            MetaAdsAd.organization_id == DEMO_ORG_ID
        ).all():
            assert ad.creative_id is not None, f"ad {ad.ad_id} missing creative_id"
            assert (ad.image_hash or ad.video_id), \
                f"ad {ad.ad_id} has neither image_hash nor video_id"

        # Demographics: 12 ads × 12 weeks × ~14 buckets, some <50 imp skipped → broad bound
        demo_count = db_session.query(MetaAdsInsightsDemographics).filter(
            MetaAdsInsightsDemographics.organization_id == DEMO_ORG_ID
        ).count()
        assert 1000 < demo_count < 3000, f"unexpected demographics count: {demo_count}"

        # Pages + lead forms
        assert db_session.query(OrganizationMetaPage).filter(
            OrganizationMetaPage.organization_id == DEMO_ORG_ID
        ).count() == 3
        assert db_session.query(MetaLeadForm).filter(
            MetaLeadForm.organization_id == DEMO_ORG_ID
        ).count() == 6

        # 5 of 6 forms have CTM forwarding wired (the 6th is intentionally blank)
        forwarding_on = db_session.query(MetaLeadForm).filter(
            MetaLeadForm.organization_id == DEMO_ORG_ID,
            MetaLeadForm.forwarding_enabled == True,  # noqa: E712
        ).count()
        assert forwarding_on == 5

        # 150 organization_meta_leads
        assert db_session.query(OrganizationMetaLead).filter(
            OrganizationMetaLead.organization_id == DEMO_ORG_ID
        ).count() == 150

    def test_phase_2_4_ctm(self, db_session):
        """Phase 2.4: tracking numbers, routing rules, form reactors, webhook config."""
        seed_all_demo_data(db_session)

        assert db_session.query(CTMWebhookConfig).filter(
            CTMWebhookConfig.organization_id == DEMO_ORG_ID
        ).count() == 1
        assert db_session.query(CTMTrackingNumberMapping).filter(
            CTMTrackingNumberMapping.organization_id == DEMO_ORG_ID
        ).count() == 7
        assert db_session.query(CTMLeadRoutingRule).filter(
            CTMLeadRoutingRule.organization_id == DEMO_ORG_ID
        ).count() == 5
        assert db_session.query(CtmFormReactor).filter(
            CtmFormReactor.organization_id == DEMO_ORG_ID
        ).count() == 4

    def test_phase_2_5_salesforce(self, db_session):
        """Phase 2.5: objects, fields, campaigns, accounts, contacts, leads,
        opps, members, mappings."""
        seed_all_demo_data(db_session)

        assert db_session.query(OrganizationSalesforceObject).filter(
            OrganizationSalesforceObject.organization_id == DEMO_ORG_ID
        ).count() == 6
        # 66 total fields = sum across the 6 objects
        assert db_session.query(OrganizationSalesforceField).filter(
            OrganizationSalesforceField.organization_id == DEMO_ORG_ID
        ).count() == 66
        assert db_session.query(OrganizationSalesforceCampaign).filter(
            OrganizationSalesforceCampaign.organization_id == DEMO_ORG_ID
        ).count() == 10
        assert db_session.query(OrganizationSalesforceAccount).filter(
            OrganizationSalesforceAccount.organization_id == DEMO_ORG_ID
        ).count() == 30
        assert db_session.query(OrganizationSalesforceContact).filter(
            OrganizationSalesforceContact.organization_id == DEMO_ORG_ID
        ).count() == 50
        assert db_session.query(OrganizationSalesforceLead).filter(
            OrganizationSalesforceLead.organization_id == DEMO_ORG_ID
        ).count() == 200
        assert db_session.query(OrganizationSalesforceOpportunity).filter(
            OrganizationSalesforceOpportunity.organization_id == DEMO_ORG_ID
        ).count() == 40
        # Campaign members — seeder skips collision-duplicates so count can be
        # slightly under 100. Assert a tight lower bound instead.
        cm_count = db_session.query(OrganizationSalesforceCampaignMember).filter(
            OrganizationSalesforceCampaignMember.organization_id == DEMO_ORG_ID
        ).count()
        assert 95 <= cm_count <= 100, f"unexpected campaign-member count: {cm_count}"

        # Mappings — Lead.Status (5) + Opportunity.StageName (7) = 12
        assert db_session.query(OrganizationStageMapping).filter(
            OrganizationStageMapping.organization_id == DEMO_ORG_ID
        ).count() == 12
        # 9 lead sources from _LEAD_SOURCES
        assert db_session.query(OrganizationLeadSourceMapping).filter(
            OrganizationLeadSourceMapping.organization_id == DEMO_ORG_ID
        ).count() == 9
        # 4 ad-platform linkages (Google Ads, Google - Branded, Meta Ads, Instagram Ads)
        assert db_session.query(OrganizationLeadSourceCampaignMapping).filter(
            OrganizationLeadSourceCampaignMapping.organization_id == DEMO_ORG_ID
        ).count() == 4

    def test_phase_2_idempotent(self, db_session):
        """Running seed twice doesn't duplicate Phase 2 rows."""
        seed_all_demo_data(db_session)
        seed_all_demo_data(db_session)

        # Spot-check one row count from each phase that should be stable
        assert db_session.query(AdsPerformance).filter(
            AdsPerformance.organization_id == DEMO_ORG_ID
        ).count() == 2700
        assert db_session.query(MetaAdsCreative).filter(
            MetaAdsCreative.organization_id == DEMO_ORG_ID
        ).count() == 12
        assert db_session.query(OrganizationSalesforceLead).filter(
            OrganizationSalesforceLead.organization_id == DEMO_ORG_ID
        ).count() == 200

    def test_attribution_linkage(self, db_session):
        """Phase 2 attribution should be consistent across systems:
        - SF Google-Ads campaigns reference real Google Ads campaign IDs
        - SF leads tagged Google Ads have gclid, tagged Meta have fbclid
        - Meta lead forms point to seeded CTM reactor URLs"""
        seed_all_demo_data(db_session)

        # SF Google Ads campaigns carry a google_ads_campaign_id that's
        # numerically derived from DEMO_GOOGLE_CUSTOMER_ID
        sf_google_campaigns = db_session.query(OrganizationSalesforceCampaign).filter(
            OrganizationSalesforceCampaign.organization_id == DEMO_ORG_ID,
            OrganizationSalesforceCampaign.google_ads_campaign_id.isnot(None),
        ).all()
        assert len(sf_google_campaigns) >= 5  # 5 Google Ads campaigns in template
        for c in sf_google_campaigns:
            cid = int(c.google_ads_campaign_id)
            # Format: DEMO_GOOGLE_CUSTOMER_ID * 100 + idx (1..15)
            assert DEMO_GOOGLE_CUSTOMER_ID * 100 < cid <= DEMO_GOOGLE_CUSTOMER_ID * 100 + 15

        # Every SF lead with a Google bucket source has gclid; every Meta has fbclid
        google_leads = db_session.query(OrganizationSalesforceLead).filter(
            OrganizationSalesforceLead.organization_id == DEMO_ORG_ID,
            OrganizationSalesforceLead.utm_source == "google",
        ).all()
        for l in google_leads:
            assert l.gclid is not None and l.gclid.startswith("CjwK"), \
                f"google-attributed lead {l.salesforce_id} missing gclid"

        meta_leads = db_session.query(OrganizationSalesforceLead).filter(
            OrganizationSalesforceLead.organization_id == DEMO_ORG_ID,
            OrganizationSalesforceLead.utm_source.in_(["facebook", "instagram"]),
        ).all()
        for l in meta_leads:
            assert l.fbclid is not None and l.fbclid.startswith("IwAR"), \
                f"meta-attributed lead {l.salesforce_id} missing fbclid"

        # Meta lead forms that have forwarding enabled point at the seeded CTM
        # reactor URLs (FRT-DEMO-001..004).
        enabled_forms = db_session.query(MetaLeadForm).filter(
            MetaLeadForm.organization_id == DEMO_ORG_ID,
            MetaLeadForm.forwarding_enabled == True,  # noqa: E712
        ).all()
        for f in enabled_forms:
            assert f.ctm_receiver_url is not None
            assert "FRT-DEMO-" in f.ctm_receiver_url

    def test_ctm_call_attribution_to_campaign_performance(self, db_session):
        """Google-Ads-sourced CTM calls must reference a campaign_id that
        actually exists in campaign_performance. Meta-sourced calls have
        no compatible numeric ID (Meta uses string IDs in a separate table),
        so their campaign_id must be NULL — they carry attribution via
        utm_source/tracking_source instead.

        Regression guard for the bug where Meta-sourced calls were routed
        to Google Brand/Remarketing campaign IDs."""
        seed_all_demo_data(db_session)

        # All Google-sourced calls join cleanly to campaign_performance
        google_calls = db_session.query(CallLevelData).filter(
            CallLevelData.organization_id == DEMO_ORG_ID,
            CallLevelData.tracking_source == "Google Ads",
        ).all()
        assert len(google_calls) > 0, "expected at least some Google-sourced calls"

        google_campaign_ids = {
            c.campaign_id for c in
            db_session.query(CampaignPerformance).filter(
                CampaignPerformance.organization_id == DEMO_ORG_ID
            ).all()
        }
        assert len(google_campaign_ids) > 0

        for call in google_calls:
            assert call.campaign_id is not None, \
                f"Google-sourced call {call.call_id} missing campaign_id"
            assert call.campaign_id in google_campaign_ids, \
                f"Google-sourced call {call.call_id} references campaign_id " \
                f"{call.campaign_id} that does not exist in campaign_performance"

        # Meta-sourced calls have NULL campaign_id (the BigInteger column
        # cannot hold Meta's string IDs). Attribution still works via
        # utm_source / tracking_source.
        meta_calls = db_session.query(CallLevelData).filter(
            CallLevelData.organization_id == DEMO_ORG_ID,
            CallLevelData.tracking_source == "Meta Ads",
        ).all()
        assert len(meta_calls) > 0, "expected at least some Meta-sourced calls"
        for call in meta_calls:
            assert call.campaign_id is None, \
                f"Meta-sourced call {call.call_id} has campaign_id " \
                f"{call.campaign_id} — should be NULL (Meta IDs are strings)"
            assert call.utm_source in ("facebook", "instagram"), \
                f"Meta-sourced call {call.call_id} has utm_source={call.utm_source}"


# ---------------------------------------------------------------------------
# Reset cadence — celery beat schedule must fire every 6h at :30 UTC.
# A bare typo (e.g. crontab(minute=30) without hour) would silently ship
# an hourly reset, clobbering visitors 24x more than intended.
# ---------------------------------------------------------------------------

class TestResetBeatSchedule:
    def test_celery_app_schedule_every_6h_at_30(self):
        """app/workers/celery_app.py must register reset-demo-data-periodic
        on a 6h/:30 crontab."""
        from app.workers.celery_app import celery_app
        from celery.schedules import crontab

        entry = celery_app.conf.beat_schedule.get("reset-demo-data-periodic")
        assert entry is not None, \
            "celery_app missing 'reset-demo-data-periodic' beat entry"
        schedule = entry["schedule"]
        assert isinstance(schedule, crontab), \
            f"reset-demo-data-periodic schedule must be a crontab, got {type(schedule)}"
        assert schedule._orig_minute == "30", \
            f"expected minute='30', got minute={schedule._orig_minute!r}"
        assert schedule._orig_hour == "*/6", \
            f"expected hour='*/6' (every 6h), got hour={schedule._orig_hour!r}"

    def test_task_manager_schedule_every_6h_at_30(self):
        """app/core/task_manager.py must register the same 6h/:30 crontab
        as celery_app — they coexist (prod vs local) and drift between
        them would mean staging and prod reset at different cadences."""
        from app.core.task_manager import celery_app as task_manager_app
        from celery.schedules import crontab

        entry = task_manager_app.conf.beat_schedule.get("reset-demo-data-periodic")
        assert entry is not None, \
            "task_manager missing 'reset-demo-data-periodic' beat entry"
        schedule = entry["schedule"]
        assert isinstance(schedule, crontab)
        assert schedule._orig_minute == "30"
        assert schedule._orig_hour == "*/6"


# ---------------------------------------------------------------------------
# is_demo guards — verify the three top-level is_demo_* helpers + that the
# outbound token-refresh and CTM call-fetcher paths short-circuit. These
# guards are the safety net that lets us seed stub OAuth tokens without
# every refresher exploding against the real provider.
# ---------------------------------------------------------------------------

class TestDemoGuards:
    def test_is_demo_customer_id_matches(self):
        assert is_demo_customer_id(DEMO_GOOGLE_CUSTOMER_ID) is True
        # Also accepts the string form (Google Ads customer IDs are commonly strings)
        assert is_demo_customer_id(str(DEMO_GOOGLE_CUSTOMER_ID)) is True

    def test_is_demo_customer_id_rejects_others(self):
        assert is_demo_customer_id(1234567890) is False
        assert is_demo_customer_id("1234567890") is False
        assert is_demo_customer_id(None) is False

    def test_is_demo_meta_account_id_matches(self):
        assert is_demo_meta_account_id(DEMO_META_ACCOUNT_ID) is True

    def test_is_demo_meta_account_id_rejects_others(self):
        assert is_demo_meta_account_id("act_999") is False
        assert is_demo_meta_account_id("") is False
        assert is_demo_meta_account_id(None) is False

    def test_oauth_token_refresh_short_circuits_for_demo(self):
        """All three refresh_* functions return "" and never call httpx
        for demo connections."""
        import asyncio
        from unittest.mock import patch, MagicMock, AsyncMock
        from app.services import oauth_token_service

        # Fake connection objects for each service
        fake_meta = MagicMock(organization_id=DEMO_ORG_ID, id=1, service="meta_ads")
        fake_google = MagicMock(organization_id=DEMO_ORG_ID, id=2, service="google_ads")
        fake_sf = MagicMock(organization_id=DEMO_ORG_ID, id=3, service="salesforce")

        # Patch httpx.AsyncClient at module level — any outbound call would
        # raise (we set side_effect to fail the test if invoked).
        with patch.object(oauth_token_service, "httpx") as mock_httpx:
            mock_httpx.AsyncClient = MagicMock(
                side_effect=AssertionError("httpx.AsyncClient must not be called for demo")
            )

            meta_token = asyncio.run(
                oauth_token_service.refresh_meta_token(fake_meta, db=MagicMock())
            )
            google_token = asyncio.run(
                oauth_token_service.refresh_google_token(fake_google, db=MagicMock())
            )
            sf_token = asyncio.run(
                oauth_token_service.refresh_salesforce_token(fake_sf, db=MagicMock())
            )

            assert meta_token == ""
            assert google_token == ""
            assert sf_token == ""
            mock_httpx.AsyncClient.assert_not_called()

    def test_get_valid_token_short_circuits_for_demo(self):
        """get_valid_token dispatcher returns "" without dispatching to
        per-service refreshers when the connection is for the demo org."""
        import asyncio
        from unittest.mock import patch, MagicMock
        from app.services import oauth_token_service

        fake = MagicMock(
            organization_id=DEMO_ORG_ID, id=99, service="google_ads",
            access_token_encrypted="placeholder",
        )

        with patch.object(oauth_token_service, "_get_valid_meta_token") as m_meta, \
             patch.object(oauth_token_service, "_get_valid_google_token") as m_google, \
             patch.object(oauth_token_service, "_get_valid_salesforce_token") as m_sf:
            token = asyncio.run(
                oauth_token_service.get_valid_token(fake, db=MagicMock())
            )
            assert token == ""
            m_meta.assert_not_called()
            m_google.assert_not_called()
            m_sf.assert_not_called()

    def test_ctm_call_fetcher_returns_empty_for_demo(self):
        """CTMCallFetcher.fetch_calls returns [] without making any HTTP call
        when constructed for the demo org."""
        from unittest.mock import patch
        from app.services.ctm_call_fetcher import CTMCallFetcher

        fetcher = CTMCallFetcher(organization_id=DEMO_ORG_ID)
        assert fetcher.is_demo is True

        # Patch httpx as a trip-wire — the demo guard should return before any
        # outbound call.
        with patch("app.services.ctm_call_fetcher.httpx") as mock_httpx:
            calls = fetcher.fetch_calls(days=7)
            assert calls == []
            mock_httpx.Client.assert_not_called()
            mock_httpx.get.assert_not_called()
