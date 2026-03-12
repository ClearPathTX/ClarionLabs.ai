"""
ClickUp Integration Tests — task 86e0akkkw

Covers:
  1. Unit tests: ClickUpClient._parse_task, _headers, _raise_for_status
  2. Unit tests: PRIORITY_TO_INTERNAL mapping
  3. Unit tests: get_tasks pagination via asyncio.run()
  4. Route tests: GET /tasks/clickup/lists
  5. Route tests: GET /tasks/clickup/tasks
  6. Route tests: POST /tasks/clickup/import (create, dedup, org-scoped dedup)
  7. Route tests: GET /tasks/clickup/members
  8. Route tests: unauthenticated requests return 401

All external ClickUp API calls are mocked — no real HTTP requests made.
"""
import asyncio
import os
import uuid

# Must be set before any app imports
os.environ.setdefault("SECRET_KEY", "test-secret-key-clickup-integration-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest
import httpx
from unittest.mock import AsyncMock, MagicMock, patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, BigInteger, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB, ARRAY

# ---------------------------------------------------------------------------
# PostgreSQL type compatibility for SQLite
# ---------------------------------------------------------------------------
@compiles(JSONB, "sqlite")
def _jsonb_sqlite(type_, compiler, **kw):
    return "TEXT"

@compiles(ARRAY, "sqlite")
def _array_sqlite(type_, compiler, **kw):
    return "TEXT"

@compiles(BigInteger, "sqlite")
def _bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"

# ---------------------------------------------------------------------------
# App imports (after env vars are set)
# ---------------------------------------------------------------------------
from app.db.session import Base, get_db
from app.models.sqlalchemy_models import User, Organization, OrganizationMember, Task, TaskTag
from app.core.security import get_current_user
from app.core.tenant import TenantContext, get_tenant_context
from app.integrations.clickup_client import (
    ClickUpClient, ClickUpTask, ClickUpList, PRIORITY_TO_INTERNAL, PRIORITY_MAP,
)
from app.routes.tasks_api import router as tasks_router

# ---------------------------------------------------------------------------
# SQLite in-memory DB
# ---------------------------------------------------------------------------
_TEST_TABLES = [
    Organization.__table__,
    User.__table__,
    OrganizationMember.__table__,
    Task.__table__,
    TaskTag.__table__,
]

engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)

@event.listens_for(engine, "connect")
def _sqlite_fk(conn, _):
    conn.execute("PRAGMA foreign_keys=ON")

TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

ORG_A = "org-a-0000-0000-000000000001"
ORG_B = "org-b-0000-0000-000000000002"


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
@pytest.fixture(autouse=True)
def db_tables():
    Base.metadata.create_all(bind=engine, tables=_TEST_TABLES)
    yield
    Base.metadata.drop_all(bind=engine, tables=_TEST_TABLES)


@pytest.fixture
def db():
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def seed(db):
    """Two orgs, two users (one per org)."""
    org_a = Organization(id=ORG_A, name="Org Alpha", slug="org-alpha")
    org_b = Organization(id=ORG_B, name="Org Beta", slug="org-beta")
    db.add_all([org_a, org_b])
    db.flush()

    user_a = User(email="user-a@alpha.com", hashed_password="x", full_name="User A",
                  is_active=True, role="admin")
    user_b = User(email="user-b@beta.com", hashed_password="x", full_name="User B",
                  is_active=True, role="admin")
    db.add_all([user_a, user_b])
    db.commit()
    db.refresh(user_a)
    db.refresh(user_b)
    return {"user_a": user_a, "user_b": user_b, "org_a": org_a, "org_b": org_b}


def _make_test_app(current_user, org_id, db_session, seed):
    """Build a minimal FastAPI app with dependency overrides for one user/org."""
    app = FastAPI()
    app.include_router(tasks_router)

    # Build a proper TenantContext from real seed objects
    org_obj = seed["org_a"] if org_id == ORG_A else seed["org_b"]
    mock_membership = MagicMock()
    mock_membership.role = "admin"
    ctx = TenantContext(
        organization=org_obj,
        membership=mock_membership,
        user=current_user,
        org_id=org_id,
        is_platform_admin=False,
    )

    def _get_db():
        yield db_session

    def _get_user():
        return current_user

    def _get_ctx():
        return ctx

    app.dependency_overrides[get_db] = _get_db
    app.dependency_overrides[get_current_user] = _get_user
    app.dependency_overrides[get_tenant_context] = _get_ctx
    return app


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _cu_task(task_id="cu-001", name="Fix bug", status="open", priority="high",
              description="Some desc", url="https://app.clickup.com/t/cu-001"):
    return ClickUpTask(
        id=task_id, name=name, status=status, priority=priority,
        assignees=[], url=url, description=description, tags=[],
    )


def _raw_task(task_id="cu-001", name="Fix bug", priority_dict=None, description="desc"):
    return {
        "id": task_id,
        "name": name,
        "status": {"status": "open"},
        "priority": priority_dict,
        "assignees": [],
        "url": f"https://app.clickup.com/t/{task_id}",
        "description": description,
        "tags": [],
    }


# =============================================================================
# 1. Unit tests — ClickUpClient._parse_task
# =============================================================================
class TestParseTask:
    """_parse_task correctly maps the ClickUp API response shape."""

    def setup_method(self):
        self.client = ClickUpClient(token="test-token")

    def test_priority_dict_high(self):
        data = _raw_task(priority_dict={"id": "2", "priority": "high", "color": "#f50000"})
        task = self.client._parse_task(data)
        assert task.priority == "high"

    def test_priority_dict_urgent(self):
        data = _raw_task(priority_dict={"id": "1", "priority": "urgent"})
        task = self.client._parse_task(data)
        assert task.priority == "urgent"

    def test_priority_dict_null_value(self):
        # API returns priority object with null inner value
        data = _raw_task(priority_dict={"id": None, "priority": None})
        task = self.client._parse_task(data)
        assert task.priority is None

    def test_priority_none_top_level(self):
        # API returns "priority": null
        data = _raw_task(priority_dict=None)
        task = self.client._parse_task(data)
        assert task.priority is None

    def test_priority_as_int(self):
        # Legacy/edge case: API returns int directly
        data = _raw_task()
        data["priority"] = 1  # urgent
        task = self.client._parse_task(data)
        assert task.priority == "urgent"

    def test_priority_int_2_is_high(self):
        data = _raw_task()
        data["priority"] = 2
        task = self.client._parse_task(data)
        assert task.priority == "high"

    def test_description_null_returns_empty_string(self):
        # Key exists, value is None (API sends "description": null)
        data = _raw_task(description=None)
        data["description"] = None
        task = self.client._parse_task(data)
        assert task.description == ""

    def test_description_missing_returns_empty_string(self):
        # Key is absent entirely
        data = _raw_task()
        del data["description"]
        task = self.client._parse_task(data)
        assert task.description == ""

    def test_description_string_preserved(self):
        data = _raw_task(description="Detailed description here")
        task = self.client._parse_task(data)
        assert task.description == "Detailed description here"

    def test_status_extracted_from_nested_dict(self):
        data = _raw_task()
        data["status"] = {"status": "in progress", "color": "#blue"}
        task = self.client._parse_task(data)
        assert task.status == "in progress"

    def test_status_missing_defaults_to_unknown(self):
        data = _raw_task()
        del data["status"]
        task = self.client._parse_task(data)
        assert task.status == "unknown"

    def test_tags_extracted(self):
        data = _raw_task()
        data["tags"] = [{"name": "backend"}, {"name": "urgent"}]
        task = self.client._parse_task(data)
        assert task.tags == ["backend", "urgent"]

    def test_assignees_extracted_by_username(self):
        data = _raw_task()
        data["assignees"] = [{"username": "ben"}, {"username": "sarah"}]
        task = self.client._parse_task(data)
        assert task.assignees == ["ben", "sarah"]

    def test_assignees_fall_back_to_email(self):
        data = _raw_task()
        data["assignees"] = [{"email": "ben@clearpath.com"}]
        task = self.client._parse_task(data)
        assert task.assignees == ["ben@clearpath.com"]


# =============================================================================
# 2. Unit tests — _headers and _raise_for_status
# =============================================================================
class TestHeaders:
    """_headers() returns correct dict or raises 503 when token is missing."""

    def test_with_token_returns_auth_header(self):
        client = ClickUpClient(token="pk_abc123")
        headers = client._headers()
        assert headers["Authorization"] == "pk_abc123"
        assert headers["Content-Type"] == "application/json"

    def test_no_token_raises_503(self):
        client = ClickUpClient(token=None)
        client.token = None  # ensure it's not picked up from env
        with pytest.raises(Exception) as exc_info:
            client._headers()
        assert exc_info.value.status_code == 503
        assert "CLICKUP_API_TOKEN" in exc_info.value.detail


class TestRaiseForStatus:
    """_raise_for_status maps ClickUp HTTP errors to appropriate HTTPExceptions."""

    def setup_method(self):
        self.client = ClickUpClient(token="test-token")

    def _mock_error_response(self, status_code: int):
        """Build a mock httpx.Response that raise_for_status will throw on."""
        mock_resp = MagicMock()
        mock_resp.status_code = status_code
        mock_resp.text = "Error body"
        mock_resp.raise_for_status.side_effect = httpx.HTTPStatusError(
            message=f"HTTP {status_code}",
            request=MagicMock(),
            response=MagicMock(status_code=status_code, text="Error body"),
        )
        return mock_resp

    def test_401_maps_to_502(self):
        with pytest.raises(Exception) as exc_info:
            self.client._raise_for_status(self._mock_error_response(401))
        assert exc_info.value.status_code == 502
        assert "authentication" in exc_info.value.detail.lower()

    def test_429_maps_to_429(self):
        with pytest.raises(Exception) as exc_info:
            self.client._raise_for_status(self._mock_error_response(429))
        assert exc_info.value.status_code == 429
        assert "rate limit" in exc_info.value.detail.lower()

    def test_500_maps_to_502(self):
        with pytest.raises(Exception) as exc_info:
            self.client._raise_for_status(self._mock_error_response(500))
        assert exc_info.value.status_code == 502
        assert "502" in exc_info.value.detail or "500" in exc_info.value.detail

    def test_200_does_not_raise(self):
        mock_resp = MagicMock()
        mock_resp.raise_for_status.return_value = None
        # Should not raise
        self.client._raise_for_status(mock_resp)


# =============================================================================
# 3. Unit tests — PRIORITY_TO_INTERNAL mapping
# =============================================================================
class TestPriorityMapping:
    """PRIORITY_TO_INTERNAL covers all ClickUp priority values cleanly."""

    def test_urgent_maps_to_high(self):
        assert PRIORITY_TO_INTERNAL["urgent"] == "high"

    def test_high_maps_to_high(self):
        assert PRIORITY_TO_INTERNAL["high"] == "high"

    def test_normal_maps_to_medium(self):
        assert PRIORITY_TO_INTERNAL["normal"] == "medium"

    def test_low_maps_to_low(self):
        assert PRIORITY_TO_INTERNAL["low"] == "low"

    def test_empty_string_fallback_is_medium(self):
        # Used by import route when priority is None: cu.priority or "" → ""
        result = PRIORITY_TO_INTERNAL.get("", "medium")
        assert result == "medium"

    def test_none_priority_fallback_is_medium(self):
        # Simulates cu.priority=None → or "" → PRIORITY_TO_INTERNAL.get("", "medium")
        cu_priority = None
        result = PRIORITY_TO_INTERNAL.get(cu_priority or "", "medium")
        assert result == "medium"

    def test_all_four_clickup_priorities_covered(self):
        for cu_priority in ("urgent", "high", "normal", "low"):
            assert cu_priority in PRIORITY_TO_INTERNAL


# =============================================================================
# 4. Unit tests — get_tasks pagination
# =============================================================================
class TestPagination:
    """get_tasks loops pages until ClickUp returns a batch < 100."""

    def _make_batch(self, size, prefix="cu"):
        return [
            {"id": f"{prefix}-{i}", "name": f"Task {i}", "status": {"status": "open"},
             "priority": None, "assignees": [], "url": "", "description": "", "tags": []}
            for i in range(size)
        ]

    def _mock_http(self):
        """Return an AsyncMock HTTP client with is_closed=False so _get_client reuses it."""
        mock_http = AsyncMock()
        mock_http.is_closed = False  # must be False or _get_client creates a real client
        return mock_http

    def test_single_page_stops(self):
        """A batch of 50 tasks means we stop after page 0."""
        client = ClickUpClient(token="test-token")
        batch = self._make_batch(50)

        async def _run():
            mock_http = self._mock_http()
            mock_resp = MagicMock()
            mock_resp.raise_for_status.return_value = None
            mock_resp.json.return_value = {"tasks": batch}
            mock_http.get.return_value = mock_resp
            client._client = mock_http
            return await client.get_tasks("list-001")

        tasks = asyncio.run(_run())
        assert len(tasks) == 50

    def test_two_full_pages_plus_partial(self):
        """100 + 100 + 30 = 230 tasks across 3 pages."""
        client = ClickUpClient(token="test-token")
        page_0 = self._make_batch(100, prefix="p0")
        page_1 = self._make_batch(100, prefix="p1")
        page_2 = self._make_batch(30, prefix="p2")

        call_count = 0

        async def _run():
            nonlocal call_count
            mock_http = self._mock_http()

            async def mock_get(url, **kwargs):
                nonlocal call_count
                page = kwargs.get("params", {}).get("page", 0)
                batches = {0: page_0, 1: page_1, 2: page_2}
                resp = MagicMock()
                resp.raise_for_status.return_value = None
                resp.json.return_value = {"tasks": batches.get(page, [])}
                call_count += 1
                return resp

            mock_http.get = mock_get
            client._client = mock_http
            return await client.get_tasks("list-001")

        tasks = asyncio.run(_run())
        assert len(tasks) == 230
        assert call_count == 3

    def test_empty_list_returns_empty(self):
        """An empty response stops immediately."""
        client = ClickUpClient(token="test-token")

        async def _run():
            mock_http = self._mock_http()
            resp = MagicMock()
            resp.raise_for_status.return_value = None
            resp.json.return_value = {"tasks": []}
            mock_http.get.return_value = resp
            client._client = mock_http
            return await client.get_tasks("list-001")

        tasks = asyncio.run(_run())
        assert tasks == []


# =============================================================================
# 5. Route tests — /tasks/clickup/*
# =============================================================================
class TestClickUpRoutes:
    """Integration tests for the 4 ClickUp FastAPI routes."""

    def _client(self, seed, db, org_id=None):
        user = seed["user_a"]
        org = org_id or ORG_A
        app = _make_test_app(user, org, db, seed)
        return TestClient(app), user

    # -------------------------------------------------------------------------
    # GET /tasks/clickup/lists
    # -------------------------------------------------------------------------
    def test_get_lists_returns_lists(self, seed, db):
        mock_lists = [
            ClickUpList(id="901711324537", name="AI Analyst", task_count=5),
            ClickUpList(id="901711324543", name="Google Ads", task_count=2),
        ]
        with patch("app.integrations.clickup_client.clickup_client") as mock_cu:
            mock_cu.get_lists = AsyncMock(return_value=mock_lists)
            tc, _ = self._client(seed, db)
            resp = tc.get("/tasks/clickup/lists")

        assert resp.status_code == 200
        data = resp.json()
        assert data["count"] == 2
        assert data["lists"][0]["name"] == "AI Analyst"
        assert data["lists"][0]["task_count"] == 5

    def test_get_lists_requires_auth(self, seed, db):
        """Without overriding get_current_user, a plain app returns 401/403."""
        bare_app = FastAPI()
        bare_app.include_router(tasks_router)
        tc = TestClient(bare_app, raise_server_exceptions=False)
        resp = tc.get("/tasks/clickup/lists")
        assert resp.status_code in (401, 403, 422)

    # -------------------------------------------------------------------------
    # GET /tasks/clickup/tasks
    # -------------------------------------------------------------------------
    def test_get_tasks_returns_tasks(self, seed, db):
        mock_tasks = [
            _cu_task("cu-001", "Fix login bug", priority="high"),
            _cu_task("cu-002", "Write tests", priority="normal"),
        ]
        with patch("app.integrations.clickup_client.clickup_client") as mock_cu:
            mock_cu.get_tasks = AsyncMock(return_value=mock_tasks)
            tc, _ = self._client(seed, db)
            resp = tc.get("/tasks/clickup/tasks?list_id=901711324537")

        assert resp.status_code == 200
        data = resp.json()
        assert data["count"] == 2
        assert data["list_id"] == "901711324537"
        assert data["tasks"][0]["id"] == "cu-001"
        assert data["tasks"][0]["priority"] == "high"

    def test_get_tasks_missing_list_id_returns_422(self, seed, db):
        with patch("app.integrations.clickup_client.clickup_client"):
            tc, _ = self._client(seed, db)
            resp = tc.get("/tasks/clickup/tasks")  # no list_id param
        assert resp.status_code == 422

    # -------------------------------------------------------------------------
    # POST /tasks/clickup/import
    # -------------------------------------------------------------------------
    def test_import_creates_tasks_in_db(self, seed, db):
        mock_tasks = [
            _cu_task("cu-101", "Implement feature A", priority="high", description="Feature A desc"),
            _cu_task("cu-102", "Write docs", priority="low", description="Doc desc"),
        ]
        with patch("app.integrations.clickup_client.clickup_client") as mock_cu:
            mock_cu.get_tasks = AsyncMock(return_value=mock_tasks)
            tc, user = self._client(seed, db)
            resp = tc.post("/tasks/clickup/import", json={"list_id": "901711324537"})

        assert resp.status_code == 200
        data = resp.json()
        assert data["imported"] == 2
        assert data["skipped_duplicates"] == 0
        assert len(data["task_ids"]) == 2

        # Verify tasks were actually written to DB
        tasks_in_db = db.query(Task).filter(
            Task.source == "clickup",
            Task.user_id == user.id,
        ).all()
        assert len(tasks_in_db) == 2
        names = {t.task_text for t in tasks_in_db}
        assert "Implement feature A" in names
        assert "Write docs" in names

    def test_import_sets_correct_fields(self, seed, db):
        mock_tasks = [_cu_task("cu-200", "Deploy fix", priority="urgent",
                                description="Production fix",
                                url="https://app.clickup.com/t/cu-200")]
        with patch("app.integrations.clickup_client.clickup_client") as mock_cu:
            mock_cu.get_tasks = AsyncMock(return_value=mock_tasks)
            tc, user = self._client(seed, db)
            tc.post("/tasks/clickup/import", json={"list_id": "901711294281"})

        task = db.query(Task).filter(Task.source_id == "cu-200").first()
        assert task is not None
        assert task.source == "clickup"
        assert task.source_id == "cu-200"
        assert task.source_context == "https://app.clickup.com/t/cu-200"
        assert task.status == "inbox"
        assert task.bucket == "today"
        assert task.priority == "high"          # urgent → high via PRIORITY_TO_INTERNAL
        assert task.description == "Production fix"
        assert task.organization_id == ORG_A

    def test_import_skips_duplicates_same_user_same_org(self, seed, db):
        """Importing the same list twice skips already-imported tasks."""
        mock_tasks = [_cu_task("cu-dupe-1", "Already imported")]
        with patch("app.integrations.clickup_client.clickup_client") as mock_cu:
            mock_cu.get_tasks = AsyncMock(return_value=mock_tasks)
            tc, _ = self._client(seed, db)

            # First import
            resp1 = tc.post("/tasks/clickup/import", json={"list_id": "901711324537"})
            assert resp1.json()["imported"] == 1

            # Second import — same tasks
            resp2 = tc.post("/tasks/clickup/import", json={"list_id": "901711324537"})
            assert resp2.json()["imported"] == 0
            assert resp2.json()["skipped_duplicates"] == 1

        # Only one row in DB
        count = db.query(Task).filter(Task.source_id == "cu-dupe-1").count()
        assert count == 1

    def test_import_org_scoped_dedup(self, seed, db):
        """Same user importing to a different org should NOT be skipped."""
        mock_tasks = [_cu_task("cu-scope-1", "Scoped task")]

        with patch("app.integrations.clickup_client.clickup_client") as mock_cu:
            mock_cu.get_tasks = AsyncMock(return_value=mock_tasks)

            # Import into Org A
            app_a = _make_test_app(seed["user_a"], ORG_A, db, seed)
            tc_a = TestClient(app_a)
            resp_a = tc_a.post("/tasks/clickup/import", json={"list_id": "901711324537"})
            assert resp_a.json()["imported"] == 1

            # Same user, different org — should import again (different org scope)
            app_b = _make_test_app(seed["user_a"], ORG_B, db, seed)
            tc_b = TestClient(app_b)
            resp_b = tc_b.post("/tasks/clickup/import", json={"list_id": "901711324537"})
            assert resp_b.json()["imported"] == 1
            assert resp_b.json()["skipped_duplicates"] == 0

        # Two rows: same source_id but different org
        rows = db.query(Task).filter(Task.source_id == "cu-scope-1").all()
        assert len(rows) == 2
        org_ids = {r.organization_id for r in rows}
        assert ORG_A in org_ids
        assert ORG_B in org_ids

    def test_import_empty_clickup_list(self, seed, db):
        with patch("app.integrations.clickup_client.clickup_client") as mock_cu:
            mock_cu.get_tasks = AsyncMock(return_value=[])
            tc, _ = self._client(seed, db)
            resp = tc.post("/tasks/clickup/import", json={"list_id": "901711324537"})

        assert resp.status_code == 200
        assert resp.json()["imported"] == 0
        assert resp.json()["skipped_duplicates"] == 0

    def test_import_normal_priority_maps_to_medium(self, seed, db):
        mock_tasks = [_cu_task("cu-norm-1", "Normal task", priority="normal")]
        with patch("app.integrations.clickup_client.clickup_client") as mock_cu:
            mock_cu.get_tasks = AsyncMock(return_value=mock_tasks)
            tc, _ = self._client(seed, db)
            tc.post("/tasks/clickup/import", json={"list_id": "901711324537"})

        task = db.query(Task).filter(Task.source_id == "cu-norm-1").first()
        assert task.priority == "medium"

    def test_import_null_priority_defaults_to_medium(self, seed, db):
        mock_tasks = [_cu_task("cu-null-pri", "No priority task", priority=None)]
        with patch("app.integrations.clickup_client.clickup_client") as mock_cu:
            mock_cu.get_tasks = AsyncMock(return_value=mock_tasks)
            tc, _ = self._client(seed, db)
            tc.post("/tasks/clickup/import", json={"list_id": "901711324537"})

        task = db.query(Task).filter(Task.source_id == "cu-null-pri").first()
        assert task.priority == "medium"

    # -------------------------------------------------------------------------
    # GET /tasks/clickup/members
    # -------------------------------------------------------------------------
    def test_get_members_returns_members(self, seed, db):
        mock_members = [
            {"user": {"id": 1001, "username": "ben", "email": "ben@clearpath.com"}},
            {"user": {"id": 1002, "username": "sarah", "email": "sarah@clearpath.com"}},
        ]
        with patch("app.integrations.clickup_client.clickup_client") as mock_cu:
            mock_cu.get_members = AsyncMock(return_value=mock_members)
            tc, _ = self._client(seed, db)
            resp = tc.get("/tasks/clickup/members")

        assert resp.status_code == 200
        data = resp.json()
        assert data["count"] == 2
        assert data["members"][0]["username"] == "ben"
        assert data["members"][1]["email"] == "sarah@clearpath.com"
