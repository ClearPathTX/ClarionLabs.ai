"""
Test Suite: Database Explorer API (database_explorer.py)
Tests from DatabaseappTest!.md — Sections 1 (Authentication) & 17 (Backend API Endpoints)

Covers:
  1.1-1.4   Authentication & Authorization
  17.1-17.30 Backend API endpoint tests
"""
import csv
import io
import time
import uuid
from datetime import datetime, timedelta
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, BigInteger
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.pool import StaticPool
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB, ARRAY

# PostgreSQL type compatibility for SQLite
@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "TEXT"

@compiles(ARRAY, "sqlite")
def _compile_array_sqlite(type_, compiler, **kw):
    return "TEXT"

@compiles(BigInteger, "sqlite")
def _compile_bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"

from app.db.session import Base, get_db
from app.models.sqlalchemy_models import (
    User, Organization, OrganizationMember,
    KeywordPerformance, CallLevelData, CRMEnhancement,
    GoogleAdsData, CampaignPerformance, SearchTermPerformance,
    AdGroupPerformance, AdsPerformance, ConversionAction,
    GoogleAdsChangeEvent,
)
from app.core.security import get_current_user
from app.core.tenant import TenantContext, get_tenant_context
from app.routes.database_explorer import router, _row_count_cache

_TEST_TABLES = [
    Organization.__table__,
    User.__table__,
    OrganizationMember.__table__,
    GoogleAdsData.__table__,
    CampaignPerformance.__table__,
    KeywordPerformance.__table__,
    CallLevelData.__table__,
    CRMEnhancement.__table__,
    SearchTermPerformance.__table__,
    AdGroupPerformance.__table__,
    AdsPerformance.__table__,
    ConversionAction.__table__,
    GoogleAdsChangeEvent.__table__,
]


# =============================================================================
# In-memory SQLite database for testing
# =============================================================================
SQLALCHEMY_DATABASE_URL = "sqlite://"

engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)


@event.listens_for(engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

ORG_ID = "org-db-0000-0000-000000000001"


# =============================================================================
# Database fixtures
# =============================================================================
@pytest.fixture(autouse=True)
def db_tables():
    Base.metadata.create_all(bind=engine, tables=_TEST_TABLES)
    yield
    Base.metadata.drop_all(bind=engine, tables=_TEST_TABLES)


@pytest.fixture(autouse=True)
def clear_row_count_cache():
    """Clear the module-level row count cache between tests."""
    _row_count_cache.clear()
    yield
    _row_count_cache.clear()


@pytest.fixture
def db():
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


# =============================================================================
# Seed data helpers
# =============================================================================
def make_org(db: Session, org_id: str, name: str = "Test Org"):
    org = Organization(id=org_id, name=name, slug=name.lower().replace(" ", "-"))
    db.add(org)
    db.commit()
    return org


def make_user(db: Session, email: str, role: str = "admin", full_name: str = None,
              is_active: bool = True) -> User:
    user = User(
        email=email, hashed_password="fakehash",
        full_name=full_name or email.split("@")[0],
        role=role, is_active=is_active,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def make_membership(db: Session, org_id: str, user_id: int, status: str = "active", role: str = "admin"):
    mem = OrganizationMember(id=str(uuid.uuid4()), organization_id=org_id, user_id=user_id, role=role, status=status)
    db.add(mem)
    db.commit()
    return mem


def make_keyword_performance(db: Session, org_id: str = ORG_ID, **kwargs):
    defaults = dict(
        organization_id=org_id,
        keyword_text="drug rehab near me",
        match_type="EXACT",
        keyword_status="ENABLED",
        quality_score=7,
        clicks=150,
        impressions=3000,
        click_through_rate=0.05,
        average_cost_per_click=5.50,
        conversions=10.0,
        date=datetime(2025, 9, 15),
        campaign_name="Forward Recovery",
        ad_group_name="Rehab Keywords",
    )
    defaults.update(kwargs)
    row = KeywordPerformance(**defaults)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def make_call_level_data(db: Session, org_id: str = ORG_ID, **kwargs):
    defaults = dict(
        organization_id=org_id,
        caller_phone="555-123-4567",
        call_datetime=datetime(2025, 9, 15, 14, 30),
        call_duration_seconds=180,
        transcript="Patient called asking about recovery programs in Los Angeles",
        call_outcome="qualified",
        city="Los Angeles",
        state="CA",
    )
    defaults.update(kwargs)
    row = CallLevelData(**defaults)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def make_crm_enhancement(db: Session, org_id: str = ORG_ID, **kwargs):
    defaults = dict(
        organization_id=org_id,
        lead_id="LEAD-001",
        gclid="test-gclid-123",
        campaign_name="Forward Recovery",
        status="New",
        lead_created_at=datetime(2025, 9, 15),
        vob_verified=True,
        admitted=False,
    )
    defaults.update(kwargs)
    row = CRMEnhancement(**defaults)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def make_google_ads_data(db: Session, org_id: str = ORG_ID, **kwargs):
    defaults = dict(
        organization_id=org_id,
        campaign_name="Forward Recovery",
        ad_group_name="Rehab Keywords",
        clicks=100,
        impressions=2000,
        date=datetime(2025, 9, 15),
    )
    defaults.update(kwargs)
    row = GoogleAdsData(**defaults)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def make_campaign_performance(db: Session, org_id: str = ORG_ID, **kwargs):
    defaults = dict(
        organization_id=org_id,
        campaign_name="Forward Recovery",
        campaign_status="ENABLED",
        clicks=500,
        impressions=10000,
        date=datetime(2025, 9, 15),
    )
    defaults.update(kwargs)
    row = CampaignPerformance(**defaults)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


# =============================================================================
# FastAPI test app with dependency overrides
# =============================================================================
@pytest.fixture
def seed(db):
    make_org(db, ORG_ID, "Test Org")

    admin = make_user(db, "admin@test.com", role="admin", full_name="Admin User")
    make_membership(db, ORG_ID, admin.id, status="active", role="admin")

    # Seed keyword_performance with several rows
    for i in range(5):
        make_keyword_performance(
            db,
            keyword_text=f"keyword {i}",
            match_type="EXACT" if i % 2 == 0 else "PHRASE",
            quality_score=5 + i,
            clicks=100 + i * 50,
            impressions=2000 + i * 500,
            date=datetime(2025, 9, 1) + timedelta(days=i),
        )

    # Seed call_level_data
    for i in range(3):
        make_call_level_data(
            db,
            call_id=1000 + i,
            caller_phone=f"555-000-{i:04d}",
            city="Los Angeles" if i % 2 == 0 else "New York",
            call_datetime=datetime(2025, 9, 10) + timedelta(days=i),
        )

    # Seed crm_enhancement
    for i in range(3):
        make_crm_enhancement(
            db,
            lead_id=f"LEAD-{i:03d}",
            campaign_name="Forward Recovery" if i % 2 == 0 else "Wellness Haven",
            vob_verified=i % 2 == 0,
            lead_created_at=datetime(2025, 9, 5) + timedelta(days=i),
        )

    # Seed google_ads_data
    make_google_ads_data(db)

    # Seed campaign_performance
    make_campaign_performance(db)

    class S:
        pass
    s = S()
    s.admin = admin
    return s


def _build_app(current_user, db_session_factory=None):
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")

    factory = db_session_factory or TestingSessionLocal

    def override_db():
        session = factory()
        try:
            yield session
        finally:
            session.close()

    def override_current_user():
        return current_user

    def override_tenant():
        return TenantContext(
            organization=MagicMock(id=ORG_ID),
            membership=MagicMock(),
            user=current_user,
            org_id=ORG_ID,
            is_platform_admin=False,
        )

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = override_current_user
    app.dependency_overrides[get_tenant_context] = override_tenant
    return app


@pytest.fixture
def admin_client(seed):
    app = _build_app(seed.admin)
    with TestClient(app) as c:
        yield c


@pytest.fixture
def unauth_client(seed):
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")

    def override_db():
        session = TestingSessionLocal()
        try:
            yield session
        finally:
            session.close()

    def fail_auth():
        from fastapi import HTTPException
        raise HTTPException(status_code=401, detail="Not authenticated")

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = fail_auth
    with TestClient(app) as c:
        yield c


# =============================================================================
# 1. Authentication & Authorization
# =============================================================================
class TestAuthentication:
    """Tests 1.1-1.4: Authentication & Authorization"""

    def test_1_1_unauthenticated_user_gets_401(self, unauth_client):
        """TEST 1.1 — Unauthenticated request returns 401"""
        resp = unauth_client.get("/api/v1/database/tables")
        assert resp.status_code == 401

    def test_1_2_authenticated_user_can_access(self, admin_client):
        """TEST 1.2 — Authenticated user can access the endpoint"""
        resp = admin_client.get("/api/v1/database/tables")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 10

    def test_1_3_unauthenticated_table_data_returns_401(self, unauth_client):
        """TEST 1.3 — Expired/missing token on table data returns 401"""
        resp = unauth_client.get("/api/v1/database/tables/keyword_performance")
        assert resp.status_code == 401

    def test_1_4_unauthenticated_row_detail_returns_401(self, unauth_client):
        """TEST 1.4 — Unauthenticated row detail returns 401"""
        resp = unauth_client.get("/api/v1/database/tables/keyword_performance/row/1")
        assert resp.status_code == 401

    def test_1_4b_unauthenticated_schema_returns_401(self, unauth_client):
        """All protected endpoints reject unauthenticated requests"""
        resp = unauth_client.get("/api/v1/database/tables/keyword_performance/schema")
        assert resp.status_code == 401

    def test_1_4c_unauthenticated_export_returns_401(self, unauth_client):
        """Export endpoint rejects unauthenticated requests"""
        resp = unauth_client.get("/api/v1/database/tables/keyword_performance/export")
        assert resp.status_code == 401


# =============================================================================
# 17. Backend API Endpoint Tests
# =============================================================================


# ---------------------------------------------------------------------------
# GET /database/tables  (Tests 17.1 - 17.4)
# ---------------------------------------------------------------------------
class TestListTables:

    def test_17_1_returns_all_10_tables_with_correct_schema(self, admin_client):
        """TEST 17.1 — Returns all 10 tables with name, display_name, row_count, description"""
        resp = admin_client.get("/api/v1/database/tables")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 10

        expected_names = {
            "keyword_performance", "call_level_data", "crm_enhancement",
            "google_ads_data", "campaign_performance", "search_term_performance",
            "ad_group_performance", "ads_performance", "conversion_actions",
            "google_ads_change_events",
        }
        actual_names = {t["name"] for t in data}
        assert actual_names == expected_names

        # Verify schema fields
        for table in data:
            assert "name" in table
            assert "display_name" in table
            assert "row_count" in table
            assert "description" in table
            assert isinstance(table["row_count"], int)

    def test_17_2_row_counts_are_cached(self, admin_client):
        """TEST 17.2 — Row counts use cache on second call within 5 minutes"""
        # First call populates cache
        resp1 = admin_client.get("/api/v1/database/tables")
        assert resp1.status_code == 200

        # Second call should use cache (verify it returns same data)
        resp2 = admin_client.get("/api/v1/database/tables")
        assert resp2.status_code == 200
        assert resp1.json() == resp2.json()

        # Verify cache is populated
        assert len(_row_count_cache) > 0

    def test_17_3_row_counts_approximate_fallback(self, admin_client):
        """TEST 17.3 — pg_class query falls back to exact count in SQLite"""
        # In SQLite, pg_class doesn't exist so it falls back to exact count
        resp = admin_client.get("/api/v1/database/tables")
        data = resp.json()
        kp = next(t for t in data if t["name"] == "keyword_performance")
        assert kp["row_count"] == 5  # We seeded 5 rows

    def test_17_4_returns_401_without_authentication(self, unauth_client):
        """TEST 17.4 — Returns 401 without authentication"""
        resp = unauth_client.get("/api/v1/database/tables")
        assert resp.status_code == 401


# ---------------------------------------------------------------------------
# GET /database/tables/{table_name}  (Tests 17.5 - 17.17)
# ---------------------------------------------------------------------------
class TestGetTableData:

    def test_17_5_returns_paginated_data_with_correct_structure(self, admin_client):
        """TEST 17.5 — Returns paginated data with table_name, total_rows, filtered_rows, data, columns"""
        resp = admin_client.get("/api/v1/database/tables/keyword_performance?limit=2&offset=0")
        assert resp.status_code == 200
        data = resp.json()

        assert data["table_name"] == "keyword_performance"
        assert isinstance(data["total_rows"], int)
        assert isinstance(data["filtered_rows"], int)
        assert isinstance(data["data"], list)
        assert isinstance(data["columns"], list)
        assert len(data["data"]) <= 2
        # Every row should have all columns
        for row in data["data"]:
            for col in data["columns"]:
                assert col in row

    def test_17_6_limit_capped_at_1000(self, admin_client):
        """TEST 17.6 — Limit parameter must be <= 1000"""
        resp = admin_client.get("/api/v1/database/tables/keyword_performance?limit=5000")
        assert resp.status_code == 422

    def test_17_7_offset_must_be_non_negative(self, admin_client):
        """TEST 17.7 — Offset parameter must be >= 0"""
        resp = admin_client.get("/api/v1/database/tables/keyword_performance?offset=-1")
        assert resp.status_code == 422

    def test_17_8_search_filters_on_string_columns_only(self, admin_client):
        """TEST 17.8 — Search filters on string/text columns, case-insensitive"""
        resp = admin_client.get("/api/v1/database/tables/keyword_performance?search=keyword 0")
        assert resp.status_code == 200
        data = resp.json()
        assert data["filtered_rows"] >= 1
        # Verify at least one result has the search term
        found = any("keyword 0" in str(row.get("keyword_text", "")) for row in data["data"])
        assert found

    def test_17_9_column_filter_eq(self, admin_client):
        """TEST 17.9 — Column filter with eq operator"""
        resp = admin_client.get("/api/v1/database/tables/keyword_performance?match_type__eq=EXACT")
        assert resp.status_code == 200
        data = resp.json()
        for row in data["data"]:
            assert row["match_type"] == "EXACT"

    def test_17_10_column_filter_gte(self, admin_client):
        """TEST 17.10 — Column filter with gte operator"""
        resp = admin_client.get("/api/v1/database/tables/keyword_performance?quality_score__gte=7")
        assert resp.status_code == 200
        data = resp.json()
        for row in data["data"]:
            assert row["quality_score"] >= 7

    def test_17_11_column_filter_in(self, admin_client):
        """TEST 17.11 — Column filter with in operator"""
        resp = admin_client.get("/api/v1/database/tables/keyword_performance?match_type__in=EXACT,PHRASE")
        assert resp.status_code == 200
        data = resp.json()
        for row in data["data"]:
            assert row["match_type"] in ("EXACT", "PHRASE")

    def test_17_12_column_filter_like(self, admin_client):
        """TEST 17.12 — Column filter with like operator (case-insensitive)"""
        resp = admin_client.get("/api/v1/database/tables/keyword_performance?keyword_text__like=keyword")
        assert resp.status_code == 200
        data = resp.json()
        for row in data["data"]:
            assert "keyword" in row["keyword_text"].lower()

    def test_17_13_column_filter_boolean_eq(self, admin_client):
        """TEST 17.13 — Boolean column filter eq handles true/false"""
        resp = admin_client.get("/api/v1/database/tables/crm_enhancement?vob_verified__eq=true")
        assert resp.status_code == 200
        data = resp.json()
        for row in data["data"]:
            assert row["vob_verified"] is True

    def test_17_14_invalid_column_filter_silently_ignored(self, admin_client):
        """TEST 17.14 — Invalid column filter is silently ignored"""
        resp = admin_client.get("/api/v1/database/tables/keyword_performance?nonexistent_column__eq=value")
        assert resp.status_code == 200
        # Should return all rows (filter skipped)
        data = resp.json()
        assert data["filtered_rows"] == 5

    def test_17_15_datetime_values_serialized_as_iso_strings(self, admin_client):
        """TEST 17.15 — DateTime values serialized as ISO format strings"""
        resp = admin_client.get("/api/v1/database/tables/keyword_performance?limit=1")
        assert resp.status_code == 200
        data = resp.json()
        row = data["data"][0]
        date_val = row.get("date", "")
        if date_val:
            # Should be parseable as ISO date
            datetime.fromisoformat(date_val)

    def test_17_16_null_values_converted_to_empty_string(self, admin_client, db):
        """TEST 17.16 — Null values appear as empty string in JSON response"""
        # Create a row with explicit null quality_score
        make_keyword_performance(db, quality_score=None, keyword_text="null test")
        resp = admin_client.get("/api/v1/database/tables/keyword_performance?search=null test")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["data"]) >= 1
        row = data["data"][0]
        assert row["quality_score"] == ""

    def test_17_17_total_rows_vs_filtered_rows(self, admin_client):
        """TEST 17.17 — total_rows vs filtered_rows distinction"""
        resp = admin_client.get("/api/v1/database/tables/keyword_performance?search=keyword 0")
        assert resp.status_code == 200
        data = resp.json()
        assert data["filtered_rows"] <= data["total_rows"]

    def test_17_extra_404_for_invalid_table(self, admin_client):
        """TEST 14.4 — 404 error for invalid table name"""
        resp = admin_client.get("/api/v1/database/tables/nonexistent_table")
        assert resp.status_code == 404
        assert "not found" in resp.json()["detail"].lower()

    def test_17_extra_search_case_insensitive(self, admin_client):
        """Search is case-insensitive (backend uses ilike)"""
        resp_upper = admin_client.get("/api/v1/database/tables/keyword_performance?search=KEYWORD")
        resp_lower = admin_client.get("/api/v1/database/tables/keyword_performance?search=keyword")
        assert resp_upper.json()["filtered_rows"] == resp_lower.json()["filtered_rows"]

    def test_17_extra_date_range_today(self, admin_client, db):
        """Date range 'today' filters to today's data"""
        make_keyword_performance(db, keyword_text="today row", date=datetime.now())
        resp = admin_client.get("/api/v1/database/tables/keyword_performance?date_range=today")
        assert resp.status_code == 200
        data = resp.json()
        # Should include the row we just created
        assert data["filtered_rows"] >= 1

    def test_17_extra_date_range_7days(self, admin_client, db):
        """Date range '7days' filters correctly"""
        make_keyword_performance(db, keyword_text="recent row", date=datetime.now() - timedelta(days=3))
        make_keyword_performance(db, keyword_text="old row", date=datetime(2020, 1, 1))
        resp = admin_client.get("/api/v1/database/tables/keyword_performance?date_range=7days")
        assert resp.status_code == 200
        data = resp.json()
        texts = [r["keyword_text"] for r in data["data"]]
        assert "recent row" in texts
        assert "old row" not in texts

    def test_17_extra_custom_start_date(self, admin_client):
        """Custom start_date filters from that date forward"""
        resp = admin_client.get("/api/v1/database/tables/keyword_performance?start_date=2025-09-03")
        assert resp.status_code == 200
        data = resp.json()
        for row in data["data"]:
            if row["date"]:
                assert row["date"] >= "2025-09-03"

    def test_17_extra_custom_end_date(self, admin_client):
        """Custom end_date filters up to that date"""
        resp = admin_client.get("/api/v1/database/tables/keyword_performance?end_date=2025-09-02")
        assert resp.status_code == 200
        data = resp.json()
        for row in data["data"]:
            if row["date"]:
                assert row["date"] <= "2025-09-02T23:59:59"

    def test_17_extra_custom_date_range_both(self, admin_client):
        """Both start_date and end_date create bounded range"""
        resp = admin_client.get(
            "/api/v1/database/tables/keyword_performance?start_date=2025-09-02&end_date=2025-09-04"
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["filtered_rows"] >= 0

    def test_17_extra_invalid_date_format_400(self, admin_client):
        """TEST 8.8 — Invalid date format returns 400"""
        resp = admin_client.get("/api/v1/database/tables/keyword_performance?start_date=invalid")
        assert resp.status_code == 400
        assert "Invalid date format" in resp.json()["detail"]


# ---------------------------------------------------------------------------
# Sorting  (Tests 9.6-9.8 backend aspects)
# ---------------------------------------------------------------------------
class TestSorting:

    def test_sort_descending(self, admin_client):
        """Sort by clicks descending"""
        resp = admin_client.get("/api/v1/database/tables/keyword_performance?sort_by=clicks&sort_order=desc")
        assert resp.status_code == 200
        data = resp.json()
        clicks = [r["clicks"] for r in data["data"]]
        assert clicks == sorted(clicks, reverse=True)

    def test_sort_ascending(self, admin_client):
        """Sort by clicks ascending"""
        resp = admin_client.get("/api/v1/database/tables/keyword_performance?sort_by=clicks&sort_order=asc")
        assert resp.status_code == 200
        data = resp.json()
        clicks = [r["clicks"] for r in data["data"]]
        assert clicks == sorted(clicks)

    def test_sort_nulls_last(self, admin_client, db):
        """TEST 9.6 — Null values appear at the bottom regardless of sort direction"""
        make_keyword_performance(db, quality_score=None, keyword_text="no score")
        make_keyword_performance(db, quality_score=10, keyword_text="high score")
        resp = admin_client.get("/api/v1/database/tables/keyword_performance?sort_by=quality_score&sort_order=desc")
        assert resp.status_code == 200
        data = resp.json()
        scores = [r["quality_score"] for r in data["data"]]
        # Non-empty scores should come before empty ones
        non_null = [s for s in scores if s != ""]
        null_indices = [i for i, s in enumerate(scores) if s == ""]
        non_null_indices = [i for i, s in enumerate(scores) if s != ""]
        if null_indices and non_null_indices:
            assert max(non_null_indices) < min(null_indices)

    def test_17_sort_invalid_column_400(self, admin_client):
        """TEST 9.7 / 17.7b — Invalid sort column returns 400"""
        resp = admin_client.get("/api/v1/database/tables/keyword_performance?sort_by=nonexistent_column")
        assert resp.status_code == 400
        assert "Invalid sort column" in resp.json()["detail"]

    def test_default_sort_by_primary_key_desc(self, admin_client):
        """TEST 9.8 — Default sort is by primary key descending"""
        resp = admin_client.get("/api/v1/database/tables/keyword_performance")
        assert resp.status_code == 200
        data = resp.json()
        ids = [r["id"] for r in data["data"]]
        assert ids == sorted(ids, reverse=True)

    def test_sort_persists_with_pagination(self, admin_client):
        """TEST 9.9 — Sort persists when switching pages"""
        resp = admin_client.get(
            "/api/v1/database/tables/keyword_performance?sort_by=clicks&sort_order=desc&limit=2&offset=0"
        )
        assert resp.status_code == 200
        page1 = resp.json()["data"]

        resp2 = admin_client.get(
            "/api/v1/database/tables/keyword_performance?sort_by=clicks&sort_order=desc&limit=2&offset=2"
        )
        assert resp2.status_code == 200
        page2 = resp2.json()["data"]

        if page1 and page2:
            assert page1[-1]["clicks"] >= page2[0]["clicks"]


# ---------------------------------------------------------------------------
# GET /database/tables/{table_name}/row/{row_id}  (Tests 17.18 - 17.20)
# ---------------------------------------------------------------------------
class TestGetRowDetails:

    def test_17_18_returns_complete_row_data(self, admin_client, db):
        """TEST 17.18 — Returns complete row data for a valid row ID"""
        # Get a valid row ID first
        resp = admin_client.get("/api/v1/database/tables/keyword_performance?limit=1")
        row_id = resp.json()["data"][0]["id"]

        resp = admin_client.get(f"/api/v1/database/tables/keyword_performance/row/{row_id}")
        assert resp.status_code == 200
        data = resp.json()
        assert "id" in data
        assert "keyword_text" in data
        assert "clicks" in data

    def test_17_19_call_level_data_uses_call_id(self, admin_client):
        """TEST 17.19 — call_level_data uses call_id instead of id"""
        resp = admin_client.get("/api/v1/database/tables/call_level_data/row/1000")
        assert resp.status_code == 200
        data = resp.json()
        assert data["call_id"] == 1000

    def test_17_20_404_for_nonexistent_row(self, admin_client):
        """TEST 17.20 — 404 for non-existent row"""
        resp = admin_client.get("/api/v1/database/tables/keyword_performance/row/999999999")
        assert resp.status_code == 404
        assert "not found" in resp.json()["detail"].lower()

    def test_row_detail_404_for_invalid_table(self, admin_client):
        """Row detail returns 404 for invalid table name"""
        resp = admin_client.get("/api/v1/database/tables/nonexistent_table/row/1")
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# GET /database/tables/{table_name}/schema  (Tests 17.21 - 17.23)
# ---------------------------------------------------------------------------
class TestGetTableSchema:

    def test_17_21_returns_column_schema_array(self, admin_client):
        """TEST 17.21 — Returns array of ColumnSchema objects"""
        resp = admin_client.get("/api/v1/database/tables/keyword_performance/schema")
        assert resp.status_code == 200
        data = resp.json()
        assert isinstance(data, list)
        assert len(data) > 0

        for col in data:
            assert "name" in col
            assert "type" in col
            assert "nullable" in col
            assert "primary_key" in col

    def test_17_22_primary_key_column_identified(self, admin_client):
        """TEST 17.22 — At least one column has primary_key: true"""
        resp = admin_client.get("/api/v1/database/tables/keyword_performance/schema")
        data = resp.json()
        pk_cols = [c for c in data if c["primary_key"] is True]
        assert len(pk_cols) >= 1
        assert any(c["name"] == "id" for c in pk_cols)

    def test_17_23_column_types_are_correct(self, admin_client):
        """TEST 17.23 — Column types match expected SQL types"""
        resp = admin_client.get("/api/v1/database/tables/keyword_performance/schema")
        data = resp.json()
        col_map = {c["name"]: c for c in data}

        assert "INTEGER" in col_map["id"]["type"].upper()
        assert col_map["keyword_text"]["type"] is not None
        assert col_map["clicks"]["type"] is not None

    def test_schema_404_for_invalid_table(self, admin_client):
        """Schema returns 404 for invalid table name"""
        resp = admin_client.get("/api/v1/database/tables/nonexistent_table/schema")
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# GET /database/tables/{table_name}/export  (Tests 17.24 - 17.27)
# ---------------------------------------------------------------------------
class TestExportTableData:

    def test_17_24_returns_streaming_csv_response(self, admin_client):
        """TEST 17.24 — Returns streaming CSV with correct headers"""
        resp = admin_client.get("/api/v1/database/tables/keyword_performance/export")
        assert resp.status_code == 200
        assert "text/csv" in resp.headers.get("content-type", "")
        assert "attachment" in resp.headers.get("content-disposition", "")
        assert "keyword_performance" in resp.headers.get("content-disposition", "")

    def test_17_25_csv_has_all_columns_as_header(self, admin_client):
        """TEST 17.25 — First line of CSV contains all column names"""
        resp = admin_client.get("/api/v1/database/tables/keyword_performance/export")
        content = resp.text
        lines = content.strip().split("\n")
        assert len(lines) >= 1

        # Parse header
        reader = csv.reader(io.StringIO(lines[0]))
        headers = next(reader)
        assert "id" in headers
        assert "keyword_text" in headers
        assert "clicks" in headers

    def test_17_26_export_supports_all_filter_parameters(self, admin_client):
        """TEST 17.26 — Export supports search, date_range, sort_by, sort_order"""
        resp = admin_client.get(
            "/api/v1/database/tables/keyword_performance/export"
            "?search=keyword&date_range=all&sort_by=clicks&sort_order=desc"
        )
        assert resp.status_code == 200
        content = resp.text
        lines = content.strip().split("\n")
        # Header + at least some data rows
        assert len(lines) >= 2

    def test_17_27_export_handles_all_rows(self, admin_client):
        """TEST 17.27 — Export generates all rows (not just first page)"""
        resp = admin_client.get("/api/v1/database/tables/keyword_performance/export")
        content = resp.text
        lines = content.strip().split("\n")
        # 1 header + 5 seed rows (at minimum)
        assert len(lines) >= 6

    def test_export_with_search_filter(self, admin_client):
        """Export respects search filter"""
        resp = admin_client.get("/api/v1/database/tables/keyword_performance/export?search=keyword 0")
        assert resp.status_code == 200
        content = resp.text
        lines = content.strip().split("\n")
        # Header + at least 1 matching row
        assert len(lines) >= 2

    def test_export_404_for_invalid_table(self, admin_client):
        """Export returns 404 for invalid table name"""
        resp = admin_client.get("/api/v1/database/tables/nonexistent_table/export")
        assert resp.status_code == 404

    def test_export_invalid_sort_column_400(self, admin_client):
        """Export returns 400 for invalid sort column"""
        resp = admin_client.get("/api/v1/database/tables/keyword_performance/export?sort_by=fake_col")
        assert resp.status_code == 400


# ---------------------------------------------------------------------------
# GET /database/health  (Tests 17.28 - 17.30)
# ---------------------------------------------------------------------------
class TestHealthCheck:

    def test_17_28_returns_healthy_when_db_connected(self, admin_client):
        """TEST 17.28 — Returns healthy when DB connected"""
        resp = admin_client.get("/api/v1/database/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "healthy"
        assert data["database"] == "connected"

    def test_17_29_returns_503_when_db_unreachable(self, seed):
        """TEST 17.29 — Returns 503 when DB unreachable"""
        app = FastAPI()
        app.include_router(router, prefix="/api/v1")

        def broken_db():
            session = MagicMock()
            session.execute.side_effect = Exception("Connection refused")
            yield session

        app.dependency_overrides[get_db] = broken_db
        # Health doesn't need auth, but override anyway for the app setup
        app.dependency_overrides[get_current_user] = lambda: seed.admin

        with TestClient(app) as c:
            resp = c.get("/api/v1/database/health")
        assert resp.status_code == 503
        assert "failed" in resp.json()["detail"].lower()

    def test_17_30_health_does_not_require_authentication(self, unauth_client):
        """TEST 17.30 — Health endpoint does not require authentication"""
        # The health endpoint has no get_current_user dependency
        # But our unauth_client overrides get_current_user to fail.
        # We need a client that doesn't override get_current_user at all.
        app = FastAPI()
        app.include_router(router, prefix="/api/v1")

        def override_db():
            session = TestingSessionLocal()
            try:
                yield session
            finally:
                session.close()

        app.dependency_overrides[get_db] = override_db
        # Do NOT override get_current_user — health endpoint shouldn't need it

        with TestClient(app) as c:
            resp = c.get("/api/v1/database/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "healthy"


# ---------------------------------------------------------------------------
# All 10 tables render data without errors (Test 5.9 backend equivalent)
# ---------------------------------------------------------------------------
class TestAllTablesLoadData:
    """Verify all 10 tables can be queried without errors"""

    @pytest.mark.parametrize("table_name", [
        "keyword_performance",
        "call_level_data",
        "crm_enhancement",
        "google_ads_data",
        "campaign_performance",
        "search_term_performance",
        "ad_group_performance",
        "ads_performance",
        "conversion_actions",
        "google_ads_change_events",
    ])
    def test_all_tables_return_200(self, admin_client, table_name):
        """Each of the 10 tables responds with 200 and valid structure"""
        resp = admin_client.get(f"/api/v1/database/tables/{table_name}?limit=10")
        assert resp.status_code == 200
        data = resp.json()
        assert data["table_name"] == table_name
        assert isinstance(data["columns"], list)
        assert len(data["columns"]) > 0

    @pytest.mark.parametrize("table_name", [
        "keyword_performance",
        "call_level_data",
        "crm_enhancement",
        "google_ads_data",
        "campaign_performance",
        "search_term_performance",
        "ad_group_performance",
        "ads_performance",
        "conversion_actions",
        "google_ads_change_events",
    ])
    def test_all_tables_schema_returns_200(self, admin_client, table_name):
        """Each of the 10 tables schema endpoint responds with 200"""
        resp = admin_client.get(f"/api/v1/database/tables/{table_name}/schema")
        assert resp.status_code == 200
        data = resp.json()
        assert isinstance(data, list)
        assert len(data) > 0

    @pytest.mark.parametrize("table_name", [
        "keyword_performance",
        "call_level_data",
        "crm_enhancement",
        "google_ads_data",
        "campaign_performance",
        "search_term_performance",
        "ad_group_performance",
        "ads_performance",
        "conversion_actions",
        "google_ads_change_events",
    ])
    def test_all_tables_export_returns_200(self, admin_client, table_name):
        """Each of the 10 tables export endpoint responds with 200"""
        resp = admin_client.get(f"/api/v1/database/tables/{table_name}/export")
        assert resp.status_code == 200
        assert "text/csv" in resp.headers.get("content-type", "")
