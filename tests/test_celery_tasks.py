"""
Test Suite 6: Celery Workers / Background Tasks (activity_tasks.py)
Tests from activity.md Sections 6.1-6.5
"""
import json
from datetime import datetime, timedelta
from unittest.mock import patch, MagicMock

import pytest
import fakeredis
from sqlalchemy import create_engine, event, func, BigInteger
from sqlalchemy.orm import sessionmaker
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

from app.db.session import Base
from app.models.activity_models import UserActivity, SecurityEvent
from app.models.sqlalchemy_models import Organization, User

_TEST_TABLES = [
    Organization.__table__,
    User.__table__,
    UserActivity.__table__,
    SecurityEvent.__table__,
]

# =============================================================================
# In-memory SQLite database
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
    cursor.execute("PRAGMA foreign_keys=OFF")
    cursor.close()


TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

ORG_ID = "org-0000-0000-0000-000000000001"
ACTIVITY_QUEUE_KEY = "activity_queue"


# =============================================================================
# Redis fixture (DB 3 for isolation)
# =============================================================================
@pytest.fixture
def redis_client():
    client = fakeredis.FakeRedis(decode_responses=True)
    client.flushdb()
    yield client
    client.flushdb()


@pytest.fixture(autouse=True)
def _patch_redis(redis_client):
    with patch("app.workers.activity_tasks.redis_client", redis_client), \
         patch("app.services.activity_service.redis_client", redis_client), \
         patch("app.services.security_service.redis_client", redis_client):
        yield


# =============================================================================
# Database fixtures
# =============================================================================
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


@pytest.fixture(autouse=True)
def _patch_db_session(db):
    """Patch get_unscoped_session to return our test SQLite session.

    Shares the same session as the ``db`` fixture so that deletions performed
    by cleanup tasks are visible to test assertions.  We also prevent the
    task's ``finally: db.close()`` from closing the session prematurely —
    the ``db`` fixture handles teardown.
    """
    _real_close = db.close
    db.close = lambda: None  # no-op so cleanup tasks don't close test session
    with patch("app.workers.activity_tasks.get_unscoped_session") as mock_get:
        mock_get.return_value = db
        yield
    db.close = _real_close


# =============================================================================
# Helpers
# =============================================================================
def _queue_activity(rc, **overrides):
    data = dict(
        organization_id=ORG_ID, user_id=1, endpoint="/api/v1/test",
        method="GET", status_code=200, response_time_ms=100,
        ip_address="10.0.0.1", user_agent="TestBrowser/1.0",
    )
    data.update(overrides)
    rc.lpush(ACTIVITY_QUEUE_KEY, json.dumps(data))
    return data


def _make_old_activity(db, days_old, **kwargs):
    defaults = dict(
        organization_id=ORG_ID, user_id=1, endpoint="/test", method="GET",
        status_code=200, ip_address="10.0.0.1",
        created_at=datetime.utcnow() - timedelta(days=days_old),
    )
    defaults.update(kwargs)
    act = UserActivity(**defaults)
    db.add(act)
    db.commit()
    return act


def _make_old_security_event(db, days_old, is_resolved=True, severity="medium", **kwargs):
    defaults = dict(
        organization_id=ORG_ID, event_type="failed_login", severity=severity,
        ip_address="10.0.0.1", is_resolved=is_resolved,
        created_at=datetime.utcnow() - timedelta(days=days_old),
    )
    defaults.update(kwargs)
    evt = SecurityEvent(**defaults)
    db.add(evt)
    db.commit()
    return evt


# ===========================================================================
# 6.1 queue_activity_for_batch_insert
# ===========================================================================
class TestQueueActivity:

    def test_6_1_1_queues_activity_to_redis(self, redis_client):
        from app.workers.activity_tasks import queue_activity_for_batch_insert
        result = queue_activity_for_batch_insert({"endpoint": "/test", "method": "GET"})
        assert result is True
        assert redis_client.llen(ACTIVITY_QUEUE_KEY) == 1

    def test_6_1_2_data_stored_as_json(self, redis_client):
        from app.workers.activity_tasks import queue_activity_for_batch_insert
        queue_activity_for_batch_insert({"endpoint": "/test", "method": "GET"})
        raw = redis_client.lindex(ACTIVITY_QUEUE_KEY, 0)
        parsed = json.loads(raw)
        assert parsed["endpoint"] == "/test"
        assert parsed["method"] == "GET"

    def test_6_1_3_returns_false_when_redis_unavailable(self):
        from app.workers.activity_tasks import queue_activity_for_batch_insert
        with patch("app.workers.activity_tasks.redis_client", None):
            result = queue_activity_for_batch_insert({"endpoint": "/test"})
        assert result is False


# ===========================================================================
# 6.2 batch_insert_activities
# ===========================================================================
class TestBatchInsertActivities:

    def test_6_2_1_processes_queued_items(self, redis_client):
        from app.workers.activity_tasks import batch_insert_activities
        for _ in range(5):
            _queue_activity(redis_client)
        result = batch_insert_activities()
        assert result["status"] == "success"
        assert result["inserted"] == 5
        session = TestingSessionLocal()
        count = session.query(func.count(UserActivity.id)).scalar()
        session.close()
        assert count == 5

    def test_6_2_2_respects_batch_size(self, redis_client):
        from app.workers.activity_tasks import batch_insert_activities
        for _ in range(200):
            _queue_activity(redis_client)
        result = batch_insert_activities(batch_size=100)
        assert result["inserted"] == 100
        assert redis_client.llen(ACTIVITY_QUEUE_KEY) == 100

    def test_6_2_3_returns_zero_when_empty(self, redis_client):
        from app.workers.activity_tasks import batch_insert_activities
        result = batch_insert_activities()
        assert result["status"] == "success"
        assert result["inserted"] == 0

    def test_6_2_4_skips_invalid_json(self, redis_client):
        from app.workers.activity_tasks import batch_insert_activities
        _queue_activity(redis_client, endpoint="/valid1")
        redis_client.lpush(ACTIVITY_QUEUE_KEY, "invalid{json")
        _queue_activity(redis_client, endpoint="/valid2")
        result = batch_insert_activities()
        assert result["status"] == "success"
        assert result["inserted"] == 2

    def test_6_2_5_returns_skipped_when_redis_unavailable(self):
        from app.workers.activity_tasks import batch_insert_activities
        with patch("app.workers.activity_tasks.redis_client", None):
            result = batch_insert_activities()
        assert result["status"] == "skipped"
        assert result["reason"] == "redis_unavailable"

    def test_6_2_6_uses_rpop_fifo(self, redis_client):
        from app.workers.activity_tasks import batch_insert_activities
        _queue_activity(redis_client, endpoint="/A")
        _queue_activity(redis_client, endpoint="/B")
        _queue_activity(redis_client, endpoint="/C")
        batch_insert_activities()
        session = TestingSessionLocal()
        activities = session.query(UserActivity).order_by(UserActivity.id).all()
        session.close()
        assert activities[0].endpoint == "/A"
        assert activities[1].endpoint == "/B"
        assert activities[2].endpoint == "/C"

    def test_6_2_7_db_session_closed(self, redis_client):
        from app.workers.activity_tasks import batch_insert_activities
        mock_session = MagicMock()
        with patch("app.workers.activity_tasks.get_unscoped_session", return_value=mock_session):
            _queue_activity(redis_client)
            batch_insert_activities()
        mock_session.close.assert_called()

    def test_6_2_8_returns_error_on_db_failure(self, redis_client):
        from app.workers.activity_tasks import batch_insert_activities
        _queue_activity(redis_client)
        with patch("app.workers.activity_tasks.ActivityService.batch_log_activities", side_effect=Exception("DB connection lost")):
            result = batch_insert_activities()
        assert result["status"] == "error"
        assert "DB connection lost" in result["error"]


# ===========================================================================
# 6.3 cleanup_old_activities
# ===========================================================================
class TestCleanupOldActivities:

    def test_6_3_1_deletes_records_older_than_retention(self, db):
        from app.workers.activity_tasks import cleanup_old_activities
        _make_old_activity(db, days_old=100)
        _make_old_activity(db, days_old=50)
        result = cleanup_old_activities(retention_days=90)
        assert result["status"] == "success"
        assert result["deleted"] == 1
        remaining = db.query(func.count(UserActivity.id)).scalar()
        assert remaining == 1

    def test_6_3_2_returns_deleted_count(self, db):
        from app.workers.activity_tasks import cleanup_old_activities
        for _ in range(10):
            _make_old_activity(db, days_old=100)
        result = cleanup_old_activities(retention_days=90)
        assert result["status"] == "success"
        assert result["deleted"] == 10

    def test_6_3_3_returns_zero_nothing_to_clean(self, db):
        from app.workers.activity_tasks import cleanup_old_activities
        _make_old_activity(db, days_old=10)
        result = cleanup_old_activities(retention_days=90)
        assert result["status"] == "success"
        assert result["deleted"] == 0

    def test_6_3_4_deletes_in_batches(self, db):
        from app.workers.activity_tasks import cleanup_old_activities
        for _ in range(50):
            _make_old_activity(db, days_old=100)
        result = cleanup_old_activities(retention_days=90)
        assert result["status"] == "success"
        assert result["deleted"] == 50

    def test_6_3_5_default_retention_90_days(self, db):
        from app.workers.activity_tasks import cleanup_old_activities
        _make_old_activity(db, days_old=100)
        _make_old_activity(db, days_old=80)
        result = cleanup_old_activities()
        assert result["deleted"] == 1

    def test_6_3_6_custom_retention_days(self, db):
        from app.workers.activity_tasks import cleanup_old_activities
        _make_old_activity(db, days_old=40)
        _make_old_activity(db, days_old=20)
        result = cleanup_old_activities(retention_days=30)
        assert result["deleted"] == 1

    def test_6_3_7_db_session_closed(self):
        from app.workers.activity_tasks import cleanup_old_activities
        mock_session = MagicMock()
        mock_query = MagicMock()
        mock_query.filter.return_value.count.return_value = 0
        mock_session.query.return_value = mock_query
        with patch("app.workers.activity_tasks.get_unscoped_session", return_value=mock_session):
            cleanup_old_activities()
        mock_session.close.assert_called()

    def test_6_3_8_error_handling_and_rollback(self):
        from app.workers.activity_tasks import cleanup_old_activities
        mock_session = MagicMock()
        mock_query = MagicMock()
        mock_query.filter.return_value.count.side_effect = Exception("DB error")
        mock_session.query.return_value = mock_query
        with patch("app.workers.activity_tasks.get_unscoped_session", return_value=mock_session):
            result = cleanup_old_activities()
        assert result["status"] == "error"
        assert "DB error" in result["error"]
        mock_session.rollback.assert_called()


# ===========================================================================
# 6.4 cleanup_old_security_events
# ===========================================================================
class TestCleanupOldSecurityEvents:

    def test_6_4_1_only_deletes_resolved_older_than_retention(self, db):
        from app.workers.activity_tasks import cleanup_old_security_events
        old_resolved = _make_old_security_event(db, days_old=400, is_resolved=True)
        old_unresolved = _make_old_security_event(db, days_old=400, is_resolved=False)
        recent_resolved = _make_old_security_event(db, days_old=100, is_resolved=True)
        # Capture IDs before cleanup deletes the row (avoids ObjectDeletedError)
        old_resolved_id = old_resolved.id
        old_unresolved_id = old_unresolved.id
        recent_resolved_id = recent_resolved.id
        result = cleanup_old_security_events(retention_days=365)
        assert result["status"] == "success"
        assert result["deleted"] == 1
        db.expire_all()
        remaining = db.query(SecurityEvent).all()
        remaining_ids = [e.id for e in remaining]
        assert old_resolved_id not in remaining_ids
        assert old_unresolved_id in remaining_ids
        assert recent_resolved_id in remaining_ids

    def test_6_4_2_default_retention_365_days(self, db):
        from app.workers.activity_tasks import cleanup_old_security_events
        _make_old_security_event(db, days_old=400, is_resolved=True)
        _make_old_security_event(db, days_old=300, is_resolved=True)
        result = cleanup_old_security_events()
        assert result["deleted"] == 1

    def test_6_4_3_unresolved_events_never_deleted(self, db):
        from app.workers.activity_tasks import cleanup_old_security_events
        _make_old_security_event(db, days_old=800, is_resolved=False)
        result = cleanup_old_security_events(retention_days=365)
        assert result["deleted"] == 0
        assert db.query(func.count(SecurityEvent.id)).scalar() == 1

    def test_6_4_4_returns_deleted_count(self, db):
        from app.workers.activity_tasks import cleanup_old_security_events
        for _ in range(10):
            _make_old_security_event(db, days_old=400, is_resolved=True)
        result = cleanup_old_security_events(retention_days=365)
        assert result["status"] == "success"
        assert result["deleted"] == 10

    def test_6_4_5_error_handling(self):
        from app.workers.activity_tasks import cleanup_old_security_events
        mock_session = MagicMock()
        mock_session.query.return_value.filter.return_value.delete.side_effect = Exception("DB error")
        with patch("app.workers.activity_tasks.get_unscoped_session", return_value=mock_session):
            result = cleanup_old_security_events()
        assert result["status"] == "error"
        assert "DB error" in result["error"]
        mock_session.rollback.assert_called()


# ===========================================================================
# 6.5 generate_daily_report
# ===========================================================================
class TestGenerateDailyReport:

    def _yesterday_at(self, hour=12):
        yesterday = datetime.utcnow() - timedelta(days=1)
        return yesterday.replace(hour=hour, minute=0, second=0, microsecond=0)

    def _today_at(self, hour=12):
        return datetime.utcnow().replace(hour=hour, minute=0, second=0, microsecond=0)

    def test_6_5_1_generates_report_for_previous_day(self, db):
        from app.workers.activity_tasks import generate_daily_report
        act = UserActivity(
            organization_id=ORG_ID, user_id=1, endpoint="/test", method="GET",
            status_code=200, ip_address="10.0.0.1", created_at=self._yesterday_at(),
        )
        evt = SecurityEvent(
            organization_id=ORG_ID, event_type="failed_login", severity="high",
            ip_address="10.0.0.1", is_resolved=False, created_at=self._yesterday_at(),
        )
        db.add_all([act, evt])
        db.commit()
        report = generate_daily_report()
        yesterday_str = self._yesterday_at().strftime("%Y-%m-%d")
        assert report["date"] == yesterday_str
        assert report["activity"]["total_requests"] == 1
        assert report["activity"]["unique_users"] == 1
        assert report["security"]["total_events"] == 1
        assert report["security"]["high_severity"] == 1
        assert "generated_at" in report

    def test_6_5_2_total_requests_counts_yesterday_only(self, db):
        from app.workers.activity_tasks import generate_daily_report
        db.add(UserActivity(
            organization_id=ORG_ID, user_id=1, endpoint="/test", method="GET",
            status_code=200, ip_address="10.0.0.1", created_at=self._yesterday_at(),
        ))
        db.add(UserActivity(
            organization_id=ORG_ID, user_id=1, endpoint="/test", method="GET",
            status_code=200, ip_address="10.0.0.1", created_at=self._today_at(),
        ))
        db.commit()
        report = generate_daily_report()
        assert report["activity"]["total_requests"] == 1

    def test_6_5_3_unique_users_counts_distinct(self, db):
        from app.workers.activity_tasks import generate_daily_report
        for uid in range(1, 6):
            db.add(UserActivity(
                organization_id=ORG_ID, user_id=uid, endpoint="/test", method="GET",
                status_code=200, ip_address="10.0.0.1", created_at=self._yesterday_at(),
            ))
        db.commit()
        report = generate_daily_report()
        assert report["activity"]["unique_users"] == 5

    def test_6_5_4_high_severity_counts_high_and_critical(self, db):
        from app.workers.activity_tasks import generate_daily_report
        for sev in ["high", "high", "critical"]:
            db.add(SecurityEvent(
                organization_id=ORG_ID, event_type="failed_login", severity=sev,
                ip_address="10.0.0.1", is_resolved=False, created_at=self._yesterday_at(),
            ))
        db.add(SecurityEvent(
            organization_id=ORG_ID, event_type="failed_login", severity="medium",
            ip_address="10.0.0.1", is_resolved=False, created_at=self._yesterday_at(),
        ))
        db.commit()
        report = generate_daily_report()
        assert report["security"]["high_severity"] == 3

    def test_6_5_5_returns_zeros_when_no_data(self):
        from app.workers.activity_tasks import generate_daily_report
        report = generate_daily_report()
        assert report["activity"]["total_requests"] == 0
        assert report["activity"]["unique_users"] == 0
        assert report["security"]["total_events"] == 0
        assert report["security"]["high_severity"] == 0

    def test_6_5_6_error_handling(self):
        from app.workers.activity_tasks import generate_daily_report
        mock_session = MagicMock()
        mock_session.query.return_value.filter.return_value.count.side_effect = Exception("DB error")
        with patch("app.workers.activity_tasks.get_unscoped_session", return_value=mock_session):
            report = generate_daily_report()
        assert report["status"] == "error"
        assert "DB error" in report["error"]
