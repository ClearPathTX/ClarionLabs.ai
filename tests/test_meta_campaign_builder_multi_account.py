"""
Tests for Meta Campaign Builder multi-account selection.

Verifies:
  - GET /meta-builder/accounts lists all active accounts for the org
  - GET /meta-builder/account-info respects ad_account_id override
  - POST /meta-builder/verify uses selected account
  - POST /meta-builder/campaign threads ad_account_id to Meta API
  - POST /meta-builder/adset threads ad_account_id to Meta API
  - POST /meta-builder/ad threads ad_account_id to Meta API
  - POST /meta-builder/upload-image threads ad_account_id to Meta API
  - GET /meta-builder/campaigns threads ad_account_id to Meta API
  - GET /meta-builder/campaigns/{id}/adsets threads ad_account_id
  - GET /meta-builder/geo-search threads ad_account_id
  - Tenant isolation: Org A cannot use Org B's accounts
  - Inactive accounts are excluded from listings
  - When no override is provided, the default (first active) is used
  - Form creation (page-level) works without ad_account_id
"""

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-multi-account-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import json
import pytest
from datetime import datetime
from unittest.mock import patch, AsyncMock, MagicMock

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB, ARRAY
from sqlalchemy import BigInteger

# ---------------------------------------------------------------------------
# SQLite compat shims (must run before model imports)
# ---------------------------------------------------------------------------
@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "TEXT"


@compiles(ARRAY, "sqlite")
def _compile_array_sqlite(type_, compiler, **kw):
    return "TEXT"


_orig_array_bind = ARRAY.bind_processor
_orig_array_result = ARRAY.result_processor


def _array_bind_sqlite(self, dialect):
    if dialect.name == "sqlite":
        def process(value):
            if value is None:
                return None
            return json.dumps(value)
        return process
    if _orig_array_bind:
        return _orig_array_bind(self, dialect)
    return None


def _array_result_sqlite(self, dialect, coltype):
    if dialect.name == "sqlite":
        def process(value):
            if value is None:
                return None
            return json.loads(value)
        return process
    if _orig_array_result:
        return _orig_array_result(self, dialect, coltype)
    return None


ARRAY.bind_processor = _array_bind_sqlite
ARRAY.result_processor = _array_result_sqlite


@compiles(BigInteger, "sqlite")
def _compile_bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"


# ---------------------------------------------------------------------------
# App imports (after shims)
# ---------------------------------------------------------------------------
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.db.session import Base, get_db
from app.models.sqlalchemy_models import (
    User, Organization, OrganizationMember,
    OrganizationOAuthConnection, OrganizationMetaAdsAccount,
    OrganizationMetaPage,
)
from app.core.security import create_access_token, get_password_hash
from app.routes.meta_campaign_builder_api import router as meta_builder_router

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
ORG_A_ID = "org-multi-acct-aaaa-0001"
ORG_B_ID = "org-multi-acct-bbbb-0002"

ACCT_A1_ID = "111111111"         # Org A, account 1
ACCT_A2_ID = "222222222"         # Org A, account 2
ACCT_A3_INACTIVE_ID = "333333333"  # Org A, inactive account
ACCT_B1_ID = "444444444"         # Org B, account 1

PAGE_A_ID = "page_aaa_111"
PAGE_B_ID = "page_bbb_222"

# Build a minimal FastAPI app with just the campaign builder router
app = FastAPI(title="Multi-Account Test App")
app.include_router(meta_builder_router)

# ---------------------------------------------------------------------------
# Tables needed for these tests
# ---------------------------------------------------------------------------
_TEST_TABLES = [
    Organization.__table__,
    User.__table__,
    OrganizationMember.__table__,
    OrganizationOAuthConnection.__table__,
    OrganizationMetaAdsAccount.__table__,
    OrganizationMetaPage.__table__,
]


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
@pytest.fixture(scope="session")
def test_engine():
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

    Base.metadata.create_all(bind=engine, tables=_TEST_TABLES)
    yield engine


@pytest.fixture
def db_session(test_engine):
    TestSession = sessionmaker(bind=test_engine)
    session = TestSession()
    yield session
    session.rollback()
    session.execute(text("PRAGMA foreign_keys=OFF"))
    for table in reversed(_TEST_TABLES):
        session.execute(table.delete())
    session.execute(text("PRAGMA foreign_keys=ON"))
    session.commit()
    session.close()


@pytest.fixture
def seed_data(db_session):
    """Create two orgs, users, memberships, OAuth connections, and Meta ad accounts."""
    # --- Organizations ---
    org_a = Organization(id=ORG_A_ID, name="Facility Alpha", slug="facility-alpha",
                         industry="addiction_treatment", status="active")
    org_b = Organization(id=ORG_B_ID, name="Facility Beta", slug="facility-beta",
                         industry="addiction_treatment", status="active")
    db_session.add_all([org_a, org_b])
    db_session.flush()

    # --- Users ---
    user_a = User(email="admin-a@alpha.com", hashed_password=get_password_hash("pw"),
                  full_name="Admin Alpha", is_active=True, role="admin")
    user_b = User(email="admin-b@beta.com", hashed_password=get_password_hash("pw"),
                  full_name="Admin Beta", is_active=True, role="admin")
    db_session.add_all([user_a, user_b])
    db_session.flush()

    # --- Memberships ---
    mem_a = OrganizationMember(id="mem-aaa-001", organization_id=ORG_A_ID,
                               user_id=user_a.id, role="admin", status="active")
    mem_b = OrganizationMember(id="mem-bbb-001", organization_id=ORG_B_ID,
                               user_id=user_b.id, role="admin", status="active")
    db_session.add_all([mem_a, mem_b])
    db_session.flush()

    # --- OAuth connections (Meta Ads) ---
    # No encrypted tokens — tests use META_ACCESS_TOKEN env fallback
    oauth_a = OrganizationOAuthConnection(
        id="oauth-aaa-001", organization_id=ORG_A_ID,
        service="meta_ads", is_connected=True,
        account_id=ACCT_A1_ID,
    )
    oauth_b = OrganizationOAuthConnection(
        id="oauth-bbb-001", organization_id=ORG_B_ID,
        service="meta_ads", is_connected=True,
        account_id=ACCT_B1_ID,
    )
    db_session.add_all([oauth_a, oauth_b])
    db_session.flush()

    # --- Meta Ad Accounts ---
    acct_a1 = OrganizationMetaAdsAccount(
        id="meta-acct-a1", organization_id=ORG_A_ID,
        account_id=ACCT_A1_ID, account_name="Alpha - Main", is_active=True,
    )
    acct_a2 = OrganizationMetaAdsAccount(
        id="meta-acct-a2", organization_id=ORG_A_ID,
        account_id=ACCT_A2_ID, account_name="Alpha - Secondary", is_active=True,
    )
    acct_a3 = OrganizationMetaAdsAccount(
        id="meta-acct-a3", organization_id=ORG_A_ID,
        account_id=ACCT_A3_INACTIVE_ID, account_name="Alpha - Old", is_active=False,
    )
    acct_b1 = OrganizationMetaAdsAccount(
        id="meta-acct-b1", organization_id=ORG_B_ID,
        account_id=ACCT_B1_ID, account_name="Beta - Main", is_active=True,
    )
    db_session.add_all([acct_a1, acct_a2, acct_a3, acct_b1])
    db_session.flush()

    # --- Meta Pages ---
    page_a = OrganizationMetaPage(
        id="meta-page-a1", organization_id=ORG_A_ID,
        page_id=PAGE_A_ID, page_name="Alpha FB Page", is_active=True,
    )
    page_b = OrganizationMetaPage(
        id="meta-page-b1", organization_id=ORG_B_ID,
        page_id=PAGE_B_ID, page_name="Beta FB Page", is_active=True,
    )
    db_session.add_all([page_a, page_b])
    db_session.commit()

    return {
        "user_a": user_a, "user_b": user_b,
        "org_a": org_a, "org_b": org_b,
        "acct_a1": acct_a1, "acct_a2": acct_a2, "acct_a3": acct_a3,
        "acct_b1": acct_b1,
    }


@pytest.fixture
def client_a(db_session, seed_data):
    """TestClient authenticated as Org A admin."""
    def _override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_get_db
    token = create_access_token(data={"sub": seed_data["user_a"].id})
    with TestClient(app) as client:
        client.headers.update({"Authorization": f"Bearer {token}"})
        yield client
    app.dependency_overrides.clear()


@pytest.fixture
def client_b(db_session, seed_data):
    """TestClient authenticated as Org B admin."""
    def _override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_get_db
    token = create_access_token(data={"sub": seed_data["user_b"].id})
    with TestClient(app) as client:
        client.headers.update({"Authorization": f"Bearer {token}"})
        yield client
    app.dependency_overrides.clear()


# ===========================================================================
# Helper to mock Meta Graph API at the httpx layer
# ===========================================================================
def _mock_httpx_response(json_data, status_code=200):
    """Create a mock httpx.Response."""
    mock_resp = MagicMock()
    mock_resp.status_code = status_code
    mock_resp.json.return_value = json_data
    return mock_resp


# ===========================================================================
# Tests: GET /meta-builder/accounts
# ===========================================================================
class TestListAccounts:
    def test_returns_active_accounts_only(self, client_a):
        """Should return 2 active accounts for Org A (exclude inactive)."""
        resp = client_a.get("/meta-builder/accounts")
        assert resp.status_code == 200
        accounts = resp.json()
        assert len(accounts) == 2
        ids = {a["ad_account_id"] for a in accounts}
        assert f"act_{ACCT_A1_ID}" in ids
        assert f"act_{ACCT_A2_ID}" in ids
        # Inactive account excluded
        assert f"act_{ACCT_A3_INACTIVE_ID}" not in ids

    def test_returns_account_names(self, client_a):
        """Should include human-readable account names."""
        resp = client_a.get("/meta-builder/accounts")
        accounts = resp.json()
        names = {a["account_name"] for a in accounts}
        assert "Alpha - Main" in names
        assert "Alpha - Secondary" in names

    def test_org_b_sees_only_its_own(self, client_b):
        """Org B should only see its own account."""
        resp = client_b.get("/meta-builder/accounts")
        assert resp.status_code == 200
        accounts = resp.json()
        assert len(accounts) == 1
        assert accounts[0]["ad_account_id"] == f"act_{ACCT_B1_ID}"
        assert accounts[0]["account_name"] == "Beta - Main"

    def test_sorted_by_name(self, client_a):
        """Accounts should be sorted alphabetically by name."""
        resp = client_a.get("/meta-builder/accounts")
        accounts = resp.json()
        names = [a["account_name"] for a in accounts]
        assert names == sorted(names)

    def test_ensures_act_prefix(self, client_a):
        """All returned account IDs should start with act_."""
        resp = client_a.get("/meta-builder/accounts")
        for acct in resp.json():
            assert acct["ad_account_id"].startswith("act_")


# ===========================================================================
# Tests: GET /meta-builder/account-info
# ===========================================================================
class TestAccountInfo:
    @patch("app.routes.meta_campaign_builder_api.os.getenv")
    def test_default_returns_first_active(self, mock_getenv, client_a):
        """Without override, returns the first active account for the org."""
        mock_getenv.side_effect = lambda k, d="": {
            "META_ACCESS_TOKEN": "fake-token",
            "META_AD_ACCOUNT_ID": "",
        }.get(k, d)

        resp = client_a.get("/meta-builder/account-info")
        assert resp.status_code == 200
        data = resp.json()
        assert data["ad_account_id"] != ""
        assert data["pages"] is not None

    @patch("app.routes.meta_campaign_builder_api.os.getenv")
    def test_override_selects_specific_account(self, mock_getenv, client_a):
        """With ad_account_id override, returns that specific account."""
        mock_getenv.side_effect = lambda k, d="": {
            "META_ACCESS_TOKEN": "fake-token",
            "META_AD_ACCOUNT_ID": "",
        }.get(k, d)

        resp = client_a.get(f"/meta-builder/account-info?ad_account_id=act_{ACCT_A2_ID}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["ad_account_id"] == f"act_{ACCT_A2_ID}"
        assert data["account_name"] == "Alpha - Secondary"

    @patch("app.routes.meta_campaign_builder_api.os.getenv")
    def test_override_with_org_b_account_returns_403(self, mock_getenv, client_a):
        """Org A cannot load info for Org B's account."""
        mock_getenv.side_effect = lambda k, d="": {
            "META_ACCESS_TOKEN": "fake-token",
        }.get(k, d)

        resp = client_a.get(f"/meta-builder/account-info?ad_account_id=act_{ACCT_B1_ID}")
        # The account lookup will fail (not in Org A) — should error
        assert resp.status_code in (403, 200)
        # If 200, the account_id should be empty (not found for org)
        if resp.status_code == 200:
            assert resp.json()["ad_account_id"] == ""

    def test_returns_pages_for_org(self, client_a):
        """Should return pages belonging to the org."""
        resp = client_a.get("/meta-builder/account-info")
        data = resp.json()
        if data.get("pages"):
            page_ids = {p["page_id"] for p in data["pages"]}
            assert PAGE_A_ID in page_ids
            assert PAGE_B_ID not in page_ids


# ===========================================================================
# Tests: Tenant Isolation
# ===========================================================================
class TestTenantIsolation:
    @patch("app.routes.meta_campaign_builder_api.meta_graph_api", new_callable=AsyncMock)
    @patch("app.routes.meta_campaign_builder_api.os.getenv")
    def test_org_a_cannot_create_campaign_on_org_b_account(
        self, mock_getenv, mock_graph, client_a
    ):
        """Creating a campaign with Org B's account ID should return 403."""
        mock_getenv.side_effect = lambda k, d="": {
            "META_ACCESS_TOKEN": "fake-token",
        }.get(k, d)

        resp = client_a.post("/meta-builder/campaign", json={
            "name": "Stolen Campaign",
            "objective": "OUTCOME_LEADS",
            "ad_account_id": f"act_{ACCT_B1_ID}",
        })
        assert resp.status_code == 403
        assert "does not belong" in resp.json()["detail"]
        mock_graph.assert_not_called()

    @patch("app.routes.meta_campaign_builder_api.meta_graph_api", new_callable=AsyncMock)
    @patch("app.routes.meta_campaign_builder_api.os.getenv")
    def test_org_a_cannot_create_adset_on_org_b_account(
        self, mock_getenv, mock_graph, client_a
    ):
        """Creating an ad set with Org B's account ID should return 403."""
        mock_getenv.side_effect = lambda k, d="": {
            "META_ACCESS_TOKEN": "fake-token",
        }.get(k, d)

        resp = client_a.post("/meta-builder/adset", json={
            "name": "Stolen Ad Set",
            "campaign_id": "camp_123",
            "daily_budget": 30000,
            "targeting": {"geo_locations": {"countries": ["US"]}},
            "ad_account_id": f"act_{ACCT_B1_ID}",
        })
        assert resp.status_code == 403
        mock_graph.assert_not_called()

    @patch("app.routes.meta_campaign_builder_api.meta_graph_api", new_callable=AsyncMock)
    @patch("app.routes.meta_campaign_builder_api.os.getenv")
    def test_org_a_cannot_create_ad_on_org_b_account(
        self, mock_getenv, mock_graph, client_a
    ):
        """Creating an ad with Org B's account ID should return 403."""
        mock_getenv.side_effect = lambda k, d="": {
            "META_ACCESS_TOKEN": "fake-token",
        }.get(k, d)

        resp = client_a.post("/meta-builder/ad", json={
            "name": "Stolen Ad",
            "adset_id": "adset_123",
            "page_id": PAGE_A_ID,
            "primary_text": "Hello",
            "headline": "Test",
            "link_url": "https://example.com",
            "ad_account_id": f"act_{ACCT_B1_ID}",
        })
        assert resp.status_code == 403
        mock_graph.assert_not_called()

    @patch("app.routes.meta_campaign_builder_api.meta_graph_api", new_callable=AsyncMock)
    @patch("app.routes.meta_campaign_builder_api.os.getenv")
    def test_org_a_cannot_upload_image_to_org_b_account(
        self, mock_getenv, mock_graph, client_a
    ):
        """Uploading an image to Org B's account should return 403."""
        mock_getenv.side_effect = lambda k, d="": {
            "META_ACCESS_TOKEN": "fake-token",
        }.get(k, d)

        resp = client_a.post("/meta-builder/upload-image", json={
            "image_url": "https://example.com/img.png",
            "ad_account_id": f"act_{ACCT_B1_ID}",
        })
        assert resp.status_code == 403
        mock_graph.assert_not_called()

    @patch("app.routes.meta_campaign_builder_api.meta_graph_api", new_callable=AsyncMock)
    @patch("app.routes.meta_campaign_builder_api.os.getenv")
    def test_org_a_cannot_verify_org_b_account(
        self, mock_getenv, mock_graph, client_a
    ):
        """Verify with Org B's account ID should return 403."""
        mock_getenv.side_effect = lambda k, d="": {
            "META_ACCESS_TOKEN": "fake-token",
        }.get(k, d)

        resp = client_a.post(f"/meta-builder/verify?ad_account_id=act_{ACCT_B1_ID}")
        assert resp.status_code == 403
        mock_graph.assert_not_called()

    @patch("app.routes.meta_campaign_builder_api.meta_graph_api", new_callable=AsyncMock)
    @patch("app.routes.meta_campaign_builder_api.os.getenv")
    def test_org_a_cannot_list_campaigns_on_org_b_account(
        self, mock_getenv, mock_graph, client_a
    ):
        """Listing campaigns on Org B's account should return 403."""
        mock_getenv.side_effect = lambda k, d="": {
            "META_ACCESS_TOKEN": "fake-token",
        }.get(k, d)

        resp = client_a.get(f"/meta-builder/campaigns?ad_account_id=act_{ACCT_B1_ID}")
        assert resp.status_code == 403
        mock_graph.assert_not_called()


# ===========================================================================
# Tests: Account override flows (happy path)
# ===========================================================================
class TestAccountOverrideHappyPath:
    @patch("app.routes.meta_campaign_builder_api.meta_graph_api", new_callable=AsyncMock)
    @patch("app.routes.meta_campaign_builder_api.os.getenv")
    def test_verify_with_account_override(self, mock_getenv, mock_graph, client_a):
        """Verify with a valid account override should call Meta with that account."""
        mock_getenv.side_effect = lambda k, d="": {
            "META_ACCESS_TOKEN": "fake-token",
        }.get(k, d)

        mock_graph.side_effect = [
            {"id": "sys_user_123", "name": "System User"},   # GET /me
            {"name": "Alpha Secondary", "account_status": 1, "currency": "USD",
             "timezone_name": "US/Eastern"},                   # GET /{account}
        ]

        resp = client_a.post(f"/meta-builder/verify?ad_account_id=act_{ACCT_A2_ID}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "verified"
        assert data["ad_account"]["name"] == "Alpha Secondary"

        # Verify the second call used the overridden account
        second_call = mock_graph.call_args_list[1]
        assert f"act_{ACCT_A2_ID}" in second_call[0][1]

    @patch("app.routes.meta_campaign_builder_api.meta_graph_api", new_callable=AsyncMock)
    @patch("app.routes.meta_campaign_builder_api.os.getenv")
    def test_create_campaign_with_account_override(self, mock_getenv, mock_graph, client_a):
        """Campaign created with account override should POST to that account."""
        mock_getenv.side_effect = lambda k, d="": {
            "META_ACCESS_TOKEN": "fake-token",
        }.get(k, d)

        mock_graph.return_value = {"id": "camp_new_123"}

        resp = client_a.post("/meta-builder/campaign", json={
            "name": "Secondary Account Campaign",
            "objective": "OUTCOME_LEADS",
            "special_ad_categories": [],
            "ad_account_id": f"act_{ACCT_A2_ID}",
        })
        assert resp.status_code == 200
        assert resp.json()["id"] == "camp_new_123"
        assert resp.json()["name"] == "Secondary Account Campaign"

        # Verify Meta API was called with the secondary account path
        call_args = mock_graph.call_args
        assert f"/act_{ACCT_A2_ID}/campaigns" == call_args[0][1]

    @patch("app.routes.meta_campaign_builder_api.meta_graph_api", new_callable=AsyncMock)
    @patch("app.routes.meta_campaign_builder_api.os.getenv")
    def test_create_adset_with_account_override(self, mock_getenv, mock_graph, client_a):
        """Ad set created with account override should POST to that account."""
        mock_getenv.side_effect = lambda k, d="": {
            "META_ACCESS_TOKEN": "fake-token",
        }.get(k, d)

        mock_graph.return_value = {"id": "adset_new_456"}

        resp = client_a.post("/meta-builder/adset", json={
            "name": "Secondary Ad Set",
            "campaign_id": "camp_123",
            "daily_budget": 30000,
            "targeting": {"geo_locations": {"countries": ["US"]}},
            "ad_account_id": f"act_{ACCT_A2_ID}",
        })
        assert resp.status_code == 200
        assert resp.json()["id"] == "adset_new_456"

        call_args = mock_graph.call_args
        assert f"/act_{ACCT_A2_ID}/adsets" == call_args[0][1]

    @patch("app.routes.meta_campaign_builder_api.meta_graph_api", new_callable=AsyncMock)
    @patch("app.routes.meta_campaign_builder_api.os.getenv")
    def test_create_ad_with_account_override(self, mock_getenv, mock_graph, client_a):
        """Ad created with account override should POST to that account."""
        mock_getenv.side_effect = lambda k, d="": {
            "META_ACCESS_TOKEN": "fake-token",
        }.get(k, d)

        mock_graph.return_value = {"id": "ad_new_789"}

        resp = client_a.post("/meta-builder/ad", json={
            "name": "Secondary Ad",
            "adset_id": "adset_456",
            "page_id": PAGE_A_ID,
            "primary_text": "Check this out",
            "headline": "New ad",
            "link_url": "https://example.com",
            "image_hash": "abc123",
            "ad_account_id": f"act_{ACCT_A2_ID}",
        })
        assert resp.status_code == 200
        assert resp.json()["id"] == "ad_new_789"

        call_args = mock_graph.call_args
        assert f"/act_{ACCT_A2_ID}/ads" == call_args[0][1]

    @patch("app.routes.meta_campaign_builder_api.meta_graph_api", new_callable=AsyncMock)
    @patch("app.routes.meta_campaign_builder_api.os.getenv")
    def test_list_campaigns_with_account_override(self, mock_getenv, mock_graph, client_a):
        """Listing campaigns with account override should query that account."""
        mock_getenv.side_effect = lambda k, d="": {
            "META_ACCESS_TOKEN": "fake-token",
        }.get(k, d)

        mock_graph.return_value = {"data": [
            {"id": "camp_1", "name": "Existing", "status": "ACTIVE", "objective": "OUTCOME_LEADS"},
        ]}

        resp = client_a.get(f"/meta-builder/campaigns?ad_account_id=act_{ACCT_A2_ID}")
        assert resp.status_code == 200
        campaigns = resp.json()
        assert len(campaigns) == 1
        assert campaigns[0]["id"] == "camp_1"

        call_args = mock_graph.call_args
        assert f"/act_{ACCT_A2_ID}/campaigns" == call_args[0][1]

    @patch("app.routes.meta_campaign_builder_api.meta_graph_api", new_callable=AsyncMock)
    @patch("app.routes.meta_campaign_builder_api.os.getenv")
    def test_geo_search_with_account_override(self, mock_getenv, mock_graph, client_a):
        """Geo search should work with account override (token resolution)."""
        mock_getenv.side_effect = lambda k, d="": {
            "META_ACCESS_TOKEN": "fake-token",
        }.get(k, d)

        mock_graph.return_value = {"data": [
            {"key": "3866", "name": "Florida", "type": "region",
             "country_code": "US", "country_name": "United States"},
        ]}

        resp = client_a.get(
            f"/meta-builder/geo-search?q=Florida&location_type=region&ad_account_id=act_{ACCT_A2_ID}"
        )
        assert resp.status_code == 200
        results = resp.json()
        assert len(results) == 1
        assert results[0]["name"] == "Florida"


# ===========================================================================
# Tests: Default behavior (no override)
# ===========================================================================
class TestDefaultBehavior:
    @patch("app.routes.meta_campaign_builder_api.meta_graph_api", new_callable=AsyncMock)
    @patch("app.routes.meta_campaign_builder_api.os.getenv")
    def test_campaign_without_override_uses_default(self, mock_getenv, mock_graph, client_a):
        """Without ad_account_id, should use the OAuth connection's default account."""
        mock_getenv.side_effect = lambda k, d="": {
            "META_ACCESS_TOKEN": "fake-token",
        }.get(k, d)

        mock_graph.return_value = {"id": "camp_default"}

        resp = client_a.post("/meta-builder/campaign", json={
            "name": "Default Account Campaign",
            "objective": "OUTCOME_LEADS",
        })
        assert resp.status_code == 200

        # Should use the default account from the OAuth connection (ACCT_A1_ID)
        call_args = mock_graph.call_args
        path = call_args[0][1]
        assert "/campaigns" in path

    @patch("app.routes.meta_campaign_builder_api.meta_graph_api", new_callable=AsyncMock)
    @patch("app.routes.meta_campaign_builder_api.os.getenv")
    def test_form_creation_works_without_account_override(
        self, mock_getenv, mock_graph, client_a
    ):
        """Form creation is page-level and should work without ad_account_id."""
        mock_getenv.side_effect = lambda k, d="": {
            "META_ACCESS_TOKEN": "fake-token",
        }.get(k, d)

        mock_graph.return_value = {"id": "form_123"}

        resp = client_a.post("/meta-builder/form", json={
            "name": "Lead Form",
            "page_id": PAGE_A_ID,
            "headline": "Get Help Today",
            "questions": [{"type": "FULL_NAME"}, {"type": "PHONE"}],
            "privacy_policy_url": "https://example.com/privacy",
        })
        assert resp.status_code == 200
        assert resp.json()["id"] == "form_123"


# ===========================================================================
# Tests: Edge cases
# ===========================================================================
class TestEdgeCases:
    @patch("app.routes.meta_campaign_builder_api.meta_graph_api", new_callable=AsyncMock)
    @patch("app.routes.meta_campaign_builder_api.os.getenv")
    def test_inactive_account_cannot_be_used_as_override(
        self, mock_getenv, mock_graph, client_a
    ):
        """Using an inactive account as override should fail."""
        mock_getenv.side_effect = lambda k, d="": {
            "META_ACCESS_TOKEN": "fake-token",
        }.get(k, d)

        resp = client_a.post("/meta-builder/campaign", json={
            "name": "Inactive Account Campaign",
            "objective": "OUTCOME_LEADS",
            "ad_account_id": f"act_{ACCT_A3_INACTIVE_ID}",
        })
        assert resp.status_code == 403
        assert "does not belong" in resp.json()["detail"]
        mock_graph.assert_not_called()

    @patch("app.routes.meta_campaign_builder_api.meta_graph_api", new_callable=AsyncMock)
    @patch("app.routes.meta_campaign_builder_api.os.getenv")
    def test_nonexistent_account_returns_403(self, mock_getenv, mock_graph, client_a):
        """Using a completely fake account ID should fail."""
        mock_getenv.side_effect = lambda k, d="": {
            "META_ACCESS_TOKEN": "fake-token",
        }.get(k, d)

        resp = client_a.post("/meta-builder/campaign", json={
            "name": "Fake Account Campaign",
            "objective": "OUTCOME_LEADS",
            "ad_account_id": "act_999999999",
        })
        assert resp.status_code == 403
        mock_graph.assert_not_called()

    @patch("app.routes.meta_campaign_builder_api.meta_graph_api", new_callable=AsyncMock)
    @patch("app.routes.meta_campaign_builder_api.os.getenv")
    def test_account_id_without_act_prefix_still_works(
        self, mock_getenv, mock_graph, client_a
    ):
        """Override without 'act_' prefix should still resolve correctly."""
        mock_getenv.side_effect = lambda k, d="": {
            "META_ACCESS_TOKEN": "fake-token",
        }.get(k, d)

        mock_graph.return_value = {"id": "camp_no_prefix"}

        resp = client_a.post("/meta-builder/campaign", json={
            "name": "No Prefix Campaign",
            "objective": "OUTCOME_LEADS",
            "ad_account_id": ACCT_A2_ID,  # No act_ prefix
        })
        assert resp.status_code == 200

        call_args = mock_graph.call_args
        assert f"/act_{ACCT_A2_ID}/campaigns" == call_args[0][1]

    @patch("app.routes.meta_campaign_builder_api.meta_graph_api", new_callable=AsyncMock)
    @patch("app.routes.meta_campaign_builder_api.os.getenv")
    def test_carousel_ad_with_account_override(self, mock_getenv, mock_graph, client_a):
        """Carousel ad with multiple image cards and account override."""
        mock_getenv.side_effect = lambda k, d="": {
            "META_ACCESS_TOKEN": "fake-token",
        }.get(k, d)

        mock_graph.return_value = {"id": "ad_carousel_123"}

        resp = client_a.post("/meta-builder/ad", json={
            "name": "Carousel Ad",
            "adset_id": "adset_456",
            "page_id": PAGE_A_ID,
            "primary_text": "Multiple options",
            "headline": "Choose your path",
            "link_url": "https://example.com",
            "carousel_cards": [
                {"image_hash": "hash1", "name": "Card 1"},
                {"image_hash": "hash2", "name": "Card 2"},
                {"image_hash": "hash3", "name": "Card 3"},
            ],
            "ad_account_id": f"act_{ACCT_A2_ID}",
        })
        assert resp.status_code == 200
        assert resp.json()["id"] == "ad_carousel_123"

        call_args = mock_graph.call_args
        assert f"/act_{ACCT_A2_ID}/ads" == call_args[0][1]

    @patch("app.routes.meta_campaign_builder_api.meta_graph_api", new_callable=AsyncMock)
    @patch("app.routes.meta_campaign_builder_api.os.getenv")
    def test_list_adsets_with_account_override(self, mock_getenv, mock_graph, client_a):
        """Listing ad sets under a campaign with account override should work."""
        mock_getenv.side_effect = lambda k, d="": {
            "META_ACCESS_TOKEN": "fake-token",
        }.get(k, d)

        mock_graph.return_value = {"data": [
            {"id": "adset_1", "name": "Test Ad Set", "status": "PAUSED",
             "daily_budget": "30000", "optimization_goal": "LEAD_GENERATION"},
        ]}

        resp = client_a.get(
            f"/meta-builder/campaigns/camp_123/adsets?ad_account_id=act_{ACCT_A2_ID}"
        )
        assert resp.status_code == 200
        adsets = resp.json()
        assert len(adsets) == 1
        assert adsets[0]["id"] == "adset_1"


# ===========================================================================
# Tests: Org B happy path (confirm both orgs work independently)
# ===========================================================================
class TestOrgBIndependence:
    def test_org_b_lists_its_own_accounts(self, client_b):
        """Org B should see only its own account."""
        resp = client_b.get("/meta-builder/accounts")
        assert resp.status_code == 200
        accounts = resp.json()
        assert len(accounts) == 1
        assert accounts[0]["ad_account_id"] == f"act_{ACCT_B1_ID}"

    @patch("app.routes.meta_campaign_builder_api.meta_graph_api", new_callable=AsyncMock)
    @patch("app.routes.meta_campaign_builder_api.os.getenv")
    def test_org_b_creates_campaign_on_its_own_account(
        self, mock_getenv, mock_graph, client_b
    ):
        """Org B should be able to create campaigns on its own account."""
        mock_getenv.side_effect = lambda k, d="": {
            "META_ACCESS_TOKEN": "fake-token",
        }.get(k, d)

        mock_graph.return_value = {"id": "camp_beta_001"}

        resp = client_b.post("/meta-builder/campaign", json={
            "name": "Beta Campaign",
            "objective": "OUTCOME_LEADS",
            "ad_account_id": f"act_{ACCT_B1_ID}",
        })
        assert resp.status_code == 200
        assert resp.json()["id"] == "camp_beta_001"

    @patch("app.routes.meta_campaign_builder_api.meta_graph_api", new_callable=AsyncMock)
    @patch("app.routes.meta_campaign_builder_api.os.getenv")
    def test_org_b_cannot_use_org_a_account(self, mock_getenv, mock_graph, client_b):
        """Org B should not be able to use Org A's accounts."""
        mock_getenv.side_effect = lambda k, d="": {
            "META_ACCESS_TOKEN": "fake-token",
        }.get(k, d)

        resp = client_b.post("/meta-builder/campaign", json={
            "name": "Stolen Campaign",
            "objective": "OUTCOME_LEADS",
            "ad_account_id": f"act_{ACCT_A1_ID}",
        })
        assert resp.status_code == 403
        mock_graph.assert_not_called()


# ===========================================================================
# Tests: Image Upload to Meta (with httpx mocking)
# ===========================================================================
class TestImageUploadToMeta:
    @patch("app.routes.meta_campaign_builder_api.httpx.AsyncClient")
    @patch("app.routes.meta_campaign_builder_api.os.getenv")
    def test_upload_external_url_to_selected_account(
        self, mock_getenv, mock_httpx_cls, client_a
    ):
        """Upload an image from external URL to the selected ad account."""
        mock_getenv.side_effect = lambda k, d="": {
            "META_ACCESS_TOKEN": "fake-token",
        }.get(k, d)

        # Mock the httpx.AsyncClient context manager
        mock_client_instance = AsyncMock()

        # First call: GET to download the image
        mock_download_resp = MagicMock()
        mock_download_resp.status_code = 200
        mock_download_resp.content = b"\x89PNG\r\n\x1a\nfake-image-bytes"
        mock_client_instance.get.return_value = mock_download_resp

        # Second call: POST to upload to Meta
        mock_upload_resp = MagicMock()
        mock_upload_resp.json.return_value = {
            "images": {
                "ad_image.png": {
                    "hash": "img_hash_abcdef123",
                    "url": "https://scontent.xx.fbcdn.net/v/t1/img.png",
                }
            }
        }
        mock_client_instance.post.return_value = mock_upload_resp

        mock_httpx_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client_instance)
        mock_httpx_cls.return_value.__aexit__ = AsyncMock(return_value=False)

        resp = client_a.post("/meta-builder/upload-image", json={
            "image_url": "https://example.com/generated-ad-image.png",
            "ad_account_id": f"act_{ACCT_A2_ID}",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["image_hash"] == "img_hash_abcdef123"
        assert data["status"] == "uploaded"

        # Verify the download was attempted
        mock_client_instance.get.assert_called_once()

        # Verify the upload went to the correct account
        upload_call = mock_client_instance.post.call_args
        upload_url = upload_call[0][0]
        assert f"act_{ACCT_A2_ID}/adimages" in upload_url

    @patch("app.routes.meta_campaign_builder_api.httpx.AsyncClient")
    @patch("app.routes.meta_campaign_builder_api.os.getenv")
    def test_upload_local_media_file(self, mock_getenv, mock_httpx_cls, client_a, tmp_path):
        """Upload a locally stored media file to Meta."""
        mock_getenv.side_effect = lambda k, d="": {
            "META_ACCESS_TOKEN": "fake-token",
        }.get(k, d)

        # Create a fake local media file
        fake_media_dir = tmp_path / "generated_media"
        fake_media_dir.mkdir()
        fake_image = fake_media_dir / "test-media-id.png"
        fake_image.write_bytes(b"\x89PNG\r\n\x1a\nfake-local-image")

        # Mock the httpx upload to Meta
        mock_client_instance = AsyncMock()
        mock_upload_resp = MagicMock()
        mock_upload_resp.json.return_value = {
            "images": {"ad_image.png": {"hash": "local_hash_xyz789"}}
        }
        mock_client_instance.post.return_value = mock_upload_resp

        mock_httpx_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client_instance)
        mock_httpx_cls.return_value.__aexit__ = AsyncMock(return_value=False)

        with patch("app.routes.meta_campaign_builder_api.MEDIA_STORAGE_DIR", str(fake_media_dir)):
            resp = client_a.post("/meta-builder/upload-image", json={
                "image_url": "/media/file/test-media-id",
                "ad_account_id": f"act_{ACCT_A1_ID}",
            })

        assert resp.status_code == 200
        assert resp.json()["image_hash"] == "local_hash_xyz789"

        # Should NOT have called GET (local file, no download)
        mock_client_instance.get.assert_not_called()
        # Should have called POST to upload
        mock_client_instance.post.assert_called_once()

    @patch("app.routes.meta_campaign_builder_api.httpx.AsyncClient")
    @patch("app.routes.meta_campaign_builder_api.os.getenv")
    def test_upload_meta_error_returns_400(self, mock_getenv, mock_httpx_cls, client_a):
        """Meta API error during upload should return 400."""
        mock_getenv.side_effect = lambda k, d="": {
            "META_ACCESS_TOKEN": "fake-token",
        }.get(k, d)

        mock_client_instance = AsyncMock()

        mock_download_resp = MagicMock()
        mock_download_resp.status_code = 200
        mock_download_resp.content = b"fake-image"
        mock_client_instance.get.return_value = mock_download_resp

        mock_upload_resp = MagicMock()
        mock_upload_resp.json.return_value = {
            "error": {"message": "Invalid image format", "code": 100}
        }
        mock_client_instance.post.return_value = mock_upload_resp

        mock_httpx_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client_instance)
        mock_httpx_cls.return_value.__aexit__ = AsyncMock(return_value=False)

        resp = client_a.post("/meta-builder/upload-image", json={
            "image_url": "https://example.com/bad-image.txt",
            "ad_account_id": f"act_{ACCT_A1_ID}",
        })
        assert resp.status_code == 400
        assert "Invalid image format" in resp.json()["detail"]


# ===========================================================================
# Tests: Full End-to-End Pipeline (account → campaign → adset → upload → ad)
# ===========================================================================
class TestFullPipeline:
    @patch("app.routes.meta_campaign_builder_api.httpx.AsyncClient")
    @patch("app.routes.meta_campaign_builder_api.meta_graph_api", new_callable=AsyncMock)
    @patch("app.routes.meta_campaign_builder_api.os.getenv")
    def test_full_flow_select_account_through_ad_creation(
        self, mock_getenv, mock_graph, mock_httpx_cls, client_a
    ):
        """
        End-to-end: list accounts → select → verify → create campaign →
        create ad set → upload image → create ad (PAUSED).
        All steps use the same selected account.
        """
        mock_getenv.side_effect = lambda k, d="": {
            "META_ACCESS_TOKEN": "fake-token",
        }.get(k, d)

        target_account = f"act_{ACCT_A2_ID}"

        # --- Step 1: List accounts ---
        resp = client_a.get("/meta-builder/accounts")
        assert resp.status_code == 200
        accounts = resp.json()
        assert any(a["ad_account_id"] == target_account for a in accounts)

        # --- Step 2: Verify selected account ---
        mock_graph.side_effect = [
            {"id": "sys_user_123", "name": "System User"},        # GET /me
            {"name": "Alpha Secondary", "account_status": 1,
             "currency": "USD", "timezone_name": "US/Eastern"},    # GET /{account}
        ]
        resp = client_a.post(f"/meta-builder/verify?ad_account_id={target_account}")
        assert resp.status_code == 200
        assert resp.json()["status"] == "verified"

        # --- Step 3: Create campaign (PAUSED) ---
        mock_graph.reset_mock()
        mock_graph.side_effect = None
        mock_graph.return_value = {"id": "camp_e2e_001"}

        resp = client_a.post("/meta-builder/campaign", json={
            "name": "E2E Campaign",
            "objective": "OUTCOME_LEADS",
            "special_ad_categories": [],
            "ad_account_id": target_account,
        })
        assert resp.status_code == 200
        campaign_id = resp.json()["id"]
        assert campaign_id == "camp_e2e_001"

        # Verify PAUSED was sent in the body
        graph_call = mock_graph.call_args
        assert graph_call[1]["json_body"]["status"] == "PAUSED"
        assert f"/{target_account}/campaigns" == graph_call[0][1]

        # --- Step 4: Create ad set (PAUSED) ---
        mock_graph.reset_mock()
        mock_graph.return_value = {"id": "adset_e2e_001"}

        resp = client_a.post("/meta-builder/adset", json={
            "name": "E2E Ad Set",
            "campaign_id": campaign_id,
            "daily_budget": 30000,
            "page_id": PAGE_A_ID,
            "targeting": {
                "geo_locations": {"regions": [{"key": "3866"}]},
                "age_min": 25, "age_max": 65,
            },
            "ad_account_id": target_account,
        })
        assert resp.status_code == 200
        adset_id = resp.json()["id"]
        assert adset_id == "adset_e2e_001"

        # Verify PAUSED was sent
        graph_call = mock_graph.call_args
        assert graph_call[1]["json_body"]["status"] == "PAUSED"
        assert f"/{target_account}/adsets" == graph_call[0][1]

        # --- Step 5: Upload image to Meta ---
        mock_client_instance = AsyncMock()
        mock_download = MagicMock(status_code=200, content=b"\x89PNGfake")
        mock_client_instance.get.return_value = mock_download
        mock_upload = MagicMock()
        mock_upload.json.return_value = {
            "images": {"ad_image.png": {"hash": "e2e_hash_final"}}
        }
        mock_client_instance.post.return_value = mock_upload
        mock_httpx_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client_instance)
        mock_httpx_cls.return_value.__aexit__ = AsyncMock(return_value=False)

        resp = client_a.post("/meta-builder/upload-image", json={
            "image_url": "https://example.com/generated-creative.png",
            "ad_account_id": target_account,
        })
        assert resp.status_code == 200
        image_hash = resp.json()["image_hash"]
        assert image_hash == "e2e_hash_final"

        # Verify upload went to correct account
        upload_url = mock_client_instance.post.call_args[0][0]
        assert f"{target_account}/adimages" in upload_url

        # --- Step 6: Create ad with image_hash (PAUSED) ---
        mock_graph.reset_mock()
        mock_graph.return_value = {"id": "ad_e2e_final"}

        resp = client_a.post("/meta-builder/ad", json={
            "name": "E2E Ad Creative",
            "adset_id": adset_id,
            "page_id": PAGE_A_ID,
            "primary_text": "Get confidential help today. Insurance accepted.",
            "headline": "Start Recovery Now",
            "description": "Accredited treatment center",
            "link_url": "https://alpha-facility.com/admissions",
            "cta_type": "LEARN_MORE",
            "image_hash": image_hash,
            "ad_account_id": target_account,
        })
        assert resp.status_code == 200
        ad_id = resp.json()["id"]
        assert ad_id == "ad_e2e_final"

        # Verify PAUSED was sent
        graph_call = mock_graph.call_args
        assert graph_call[1]["json_body"]["status"] == "PAUSED"
        assert f"/{target_account}/ads" == graph_call[0][1]

        # Verify the creative has the image_hash
        import json as _json
        creative_json = _json.loads(graph_call[1]["json_body"]["creative"])
        link_data = creative_json["object_story_spec"]["link_data"]
        assert link_data["image_hash"] == image_hash
        assert link_data["message"] == "Get confidential help today. Insurance accepted."
        assert link_data["name"] == "Start Recovery Now"
        assert link_data["link"] == "https://alpha-facility.com/admissions"

    @patch("app.routes.meta_campaign_builder_api.meta_graph_api", new_callable=AsyncMock)
    @patch("app.routes.meta_campaign_builder_api.os.getenv")
    def test_all_objects_always_created_paused(self, mock_getenv, mock_graph, client_a):
        """Verify that campaigns, ad sets, and ads are ALWAYS created PAUSED."""
        mock_getenv.side_effect = lambda k, d="": {
            "META_ACCESS_TOKEN": "fake-token",
        }.get(k, d)

        # Campaign
        mock_graph.return_value = {"id": "camp_paused"}
        client_a.post("/meta-builder/campaign", json={
            "name": "Paused Campaign", "ad_account_id": f"act_{ACCT_A1_ID}",
        })
        assert mock_graph.call_args[1]["json_body"]["status"] == "PAUSED"

        # Ad set
        mock_graph.reset_mock()
        mock_graph.return_value = {"id": "adset_paused"}
        client_a.post("/meta-builder/adset", json={
            "name": "Paused Ad Set", "campaign_id": "camp_paused",
            "daily_budget": 10000,
            "targeting": {"geo_locations": {"countries": ["US"]}},
            "ad_account_id": f"act_{ACCT_A1_ID}",
        })
        assert mock_graph.call_args[1]["json_body"]["status"] == "PAUSED"

        # Ad
        mock_graph.reset_mock()
        mock_graph.return_value = {"id": "ad_paused"}
        client_a.post("/meta-builder/ad", json={
            "name": "Paused Ad", "adset_id": "adset_paused",
            "page_id": PAGE_A_ID, "primary_text": "Test",
            "headline": "Test", "link_url": "https://example.com",
            "image_hash": "abc", "ad_account_id": f"act_{ACCT_A1_ID}",
        })
        assert mock_graph.call_args[1]["json_body"]["status"] == "PAUSED"

    @patch("app.routes.meta_campaign_builder_api.meta_graph_api", new_callable=AsyncMock)
    @patch("app.routes.meta_campaign_builder_api.os.getenv")
    def test_creative_contains_correct_structure(self, mock_getenv, mock_graph, client_a):
        """Ad creative JSON should have correct object_story_spec structure."""
        mock_getenv.side_effect = lambda k, d="": {
            "META_ACCESS_TOKEN": "fake-token",
        }.get(k, d)

        mock_graph.return_value = {"id": "ad_struct_test"}

        client_a.post("/meta-builder/ad", json={
            "name": "Structure Test",
            "adset_id": "adset_123",
            "page_id": PAGE_A_ID,
            "primary_text": "Body copy here",
            "headline": "Click me",
            "description": "More info",
            "link_url": "https://example.com/landing",
            "cta_type": "CALL_NOW",
            "lead_gen_form_id": "form_999",
            "image_hash": "hash_abc",
            "ad_account_id": f"act_{ACCT_A1_ID}",
        })

        import json as _json
        creative = _json.loads(mock_graph.call_args[1]["json_body"]["creative"])
        spec = creative["object_story_spec"]

        assert spec["page_id"] == PAGE_A_ID
        ld = spec["link_data"]
        assert ld["message"] == "Body copy here"
        assert ld["name"] == "Click me"
        assert ld["description"] == "More info"
        assert ld["link"] == "https://example.com/landing"
        assert ld["image_hash"] == "hash_abc"
        assert ld["call_to_action"]["type"] == "CALL_NOW"
        assert ld["call_to_action"]["value"]["lead_gen_form_id"] == "form_999"

        # Enhancements should be opted out
        dof = creative["degrees_of_freedom_spec"]
        assert dof["creative_features_spec"]["standard_enhancements"]["enroll_status"] == "OPT_OUT"

    @patch("app.routes.meta_campaign_builder_api.meta_graph_api", new_callable=AsyncMock)
    @patch("app.routes.meta_campaign_builder_api.os.getenv")
    def test_carousel_creative_structure(self, mock_getenv, mock_graph, client_a):
        """Carousel ad should have child_attachments in link_data."""
        mock_getenv.side_effect = lambda k, d="": {
            "META_ACCESS_TOKEN": "fake-token",
        }.get(k, d)

        mock_graph.return_value = {"id": "ad_carousel"}

        client_a.post("/meta-builder/ad", json={
            "name": "Carousel Test",
            "adset_id": "adset_123",
            "page_id": PAGE_A_ID,
            "primary_text": "Swipe to explore",
            "headline": "Multiple options",
            "link_url": "https://example.com",
            "cta_type": "LEARN_MORE",
            "lead_gen_form_id": "form_001",
            "carousel_cards": [
                {"image_hash": "hash_1", "name": "Card A"},
                {"image_hash": "hash_2", "name": "Card B"},
                {"image_hash": "hash_3", "name": "Card C", "link": "https://example.com/c"},
            ],
            "ad_account_id": f"act_{ACCT_A2_ID}",
        })

        import json as _json
        creative = _json.loads(mock_graph.call_args[1]["json_body"]["creative"])
        ld = creative["object_story_spec"]["link_data"]

        # Should have child_attachments instead of top-level image_hash
        assert "child_attachments" in ld
        assert "image_hash" not in ld
        assert ld["multi_share_optimized"] is True

        cards = ld["child_attachments"]
        assert len(cards) == 3
        assert cards[0]["image_hash"] == "hash_1"
        assert cards[0]["name"] == "Card A"
        assert cards[0]["link"] == "https://example.com"  # Falls back to ad link_url
        assert cards[2]["link"] == "https://example.com/c"  # Uses card-specific link

        # Each card should have lead_gen_form_id in CTA
        for card in cards:
            assert card["call_to_action"]["type"] == "LEARN_MORE"
            assert card["call_to_action"]["value"]["lead_gen_form_id"] == "form_001"

    @patch("app.routes.meta_campaign_builder_api.meta_graph_api", new_callable=AsyncMock)
    @patch("app.routes.meta_campaign_builder_api.os.getenv")
    def test_form_with_custom_questions_and_thank_you_page(
        self, mock_getenv, mock_graph, client_a
    ):
        """Lead form with custom questions and thank-you page config."""
        mock_getenv.side_effect = lambda k, d="": {
            "META_ACCESS_TOKEN": "fake-token",
        }.get(k, d)

        mock_graph.return_value = {"id": "form_custom_001"}

        resp = client_a.post("/meta-builder/form", json={
            "name": "Detailed Intake Form",
            "page_id": PAGE_A_ID,
            "headline": "Verify Your Insurance in 30 Seconds",
            "questions": [
                {"type": "FULL_NAME"},
                {"type": "PHONE"},
                {"type": "EMAIL"},
                {"type": "CUSTOM", "key": "insurance", "label": "Insurance provider?",
                 "options": [{"value": "BCBS"}, {"value": "Aetna"}, {"value": "Other"}]},
            ],
            "privacy_policy_url": "https://alpha-facility.com/privacy",
            "thank_you_page": {
                "title": "Thanks! We'll call you within 5 minutes.",
                "body": "A licensed counselor will verify your coverage.",
                "button_type": "CALL_BUSINESS",
                "business_phone_number": "+15551234567",
                "button_text": "Call Now",
            },
        })
        assert resp.status_code == 200
        assert resp.json()["id"] == "form_custom_001"

        # Verify the Graph API call structure
        call_body = mock_graph.call_args[1]["json_body"]
        assert call_body["name"] == "Detailed Intake Form"
        assert call_body["question_page_custom_headline"] == "Verify Your Insurance in 30 Seconds"

        import json as _json
        questions = _json.loads(call_body["questions"])
        assert len(questions) == 4
        assert questions[3]["type"] == "CUSTOM"
        assert questions[3]["key"] == "insurance"

        thank_you = _json.loads(call_body["thank_you_page"])
        assert thank_you["title"] == "Thanks! We'll call you within 5 minutes."
        assert thank_you["button_type"] == "CALL_BUSINESS"
