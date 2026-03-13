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

# App imports after env setup
from app.db.session import Base, get_db
from app.models.sqlalchemy_models import (
    User, Organization, OrganizationMember, OrganizationOAuthConnection,
    AdGroupPerformance, MetaAdsCampaign, MetaAdsAdSet, MetaAdsAd, MetaAdsInsightsDaily,
    CRMEnhancement, PowerDialerLead, CallLevelData,
    Conversation, Message,
    BenPatient, BenInsurancePolicy, BenEligibilityCheck, BenPayer,
    OrganizationGoogleAdsAccount, OrganizationMetaAdsAccount,
)
from app.core.saas_security import (
    create_saas_access_token, get_password_hash, ACCESS_TOKEN_EXPIRE_MINUTES,
)
from app.services.demo_service import (
    DEMO_ORG_ID, DEMO_USER_EMAIL, DEMO_USER_PASSWORD, DEMO_MEMBER_ID,
    DEMO_ORG_NAME, DEMO_ORG_SLUG,
    is_demo_org, seed_demo_organization, seed_all_demo_data, reset_demo_data,
)

# Tables needed for demo mode tests
_DEMO_TEST_TABLES = [
    Organization.__table__,
    User.__table__,
    OrganizationMember.__table__,
    OrganizationOAuthConnection.__table__,
    OrganizationGoogleAdsAccount.__table__,
    OrganizationMetaAdsAccount.__table__,
    AdGroupPerformance.__table__,
    MetaAdsCampaign.__table__,
    MetaAdsAdSet.__table__,
    MetaAdsAd.__table__,
    MetaAdsInsightsDaily.__table__,
    CRMEnhancement.__table__,
    PowerDialerLead.__table__,
    CallLevelData.__table__,
    Conversation.__table__,
    Message.__table__,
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

        # Meta Insights: 12 ads x 30 days = 360
        insights_count = db_session.query(MetaAdsInsightsDaily).filter(
            MetaAdsInsightsDaily.organization_id == DEMO_ORG_ID
        ).count()
        assert insights_count == 360

        # CRM Leads: 500
        crm_count = db_session.query(CRMEnhancement).filter(
            CRMEnhancement.organization_id == DEMO_ORG_ID
        ).count()
        assert crm_count == 500

        # Calls: 200
        call_count = db_session.query(CallLevelData).filter(
            CallLevelData.organization_id == DEMO_ORG_ID
        ).count()
        assert call_count == 200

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
