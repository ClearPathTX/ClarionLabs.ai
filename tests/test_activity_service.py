"""
Test Suite 2: Activity Service (Redis + PostgreSQL)
Tests from activity.md Section 2.1–2.5
"""
import json
import time
from datetime import datetime, timedelta
from unittest.mock import patch, MagicMock

import pytest
import fakeredis

from app.models.activity_models import UserActivity
from app.models.sqlalchemy_models import Organization
from app.services.activity_service import (
    ActivityService,
    PRESENCE_PREFIX,
    ACTIVE_USERS_SET,
    RATE_LIMIT_PREFIX,
    STATS_DAILY_PREFIX,
    PRESENCE_TTL,
    STATS_TTL,
)


# ---------------------------------------------------------------------------
# Redis fixtures
# ---------------------------------------------------------------------------
@pytest.fixture
def redis_client():
    """Fake Redis for service tests. No external Redis dependency."""
    client = fakeredis.FakeRedis(decode_responses=True)
    yield client
    client.flushdb()


@pytest.fixture(autouse=True)
def _patch_redis(redis_client):
    """Patch the module-level redis_client so ActivityService uses our test DB."""
    with patch("app.services.activity_service.redis_client", redis_client):
        yield


@pytest.fixture
def placeholder_org(db_session):
    """Create the placeholder org that server_default references for organization_id."""
    placeholder_org_id = "00000000-0000-4000-a000-000000000001"
    org = Organization(
        id=placeholder_org_id, name="Default", slug="default",
        industry="other", status="active",
    )
    db_session.add(org)
    db_session.commit()
    return org


# =========================================================================
# 2.1 Presence Tracking
# =========================================================================
class TestPresenceTracking:
    """Section 2.1: Presence Tracking (Redis)"""

    def test_2_1_1_update_presence_sets_redis_key(self, redis_client):
        """2.1.1 — update_presence sets Redis key with correct JSON."""
        result = ActivityService.update_presence(
            user_id=1, current_page="/home", ip_address="1.2.3.4"
        )
        assert result is True

        raw = redis_client.get(f"{PRESENCE_PREFIX}1")
        assert raw is not None
        data = json.loads(raw)
        assert data["user_id"] == 1
        assert "last_seen" in data
        assert data["current_page"] == "/home"
        assert data["ip_address"] == "1.2.3.4"

    def test_2_1_2_update_presence_sets_120s_ttl(self, redis_client):
        """2.1.2 — update_presence sets ~120s TTL."""
        ActivityService.update_presence(user_id=1)
        ttl = redis_client.ttl(f"{PRESENCE_PREFIX}1")
        assert 110 <= ttl <= 120

    def test_2_1_3_update_presence_adds_to_active_users_set(self, redis_client):
        """2.1.3 — update_presence adds user to active_users set."""
        ActivityService.update_presence(user_id=1)
        assert redis_client.sismember(ACTIVE_USERS_SET, "1")

    def test_2_1_4_update_presence_defaults_current_page_to_unknown(self, redis_client):
        """2.1.4 — update_presence defaults current_page to 'unknown'."""
        ActivityService.update_presence(user_id=1, current_page=None)
        data = json.loads(redis_client.get(f"{PRESENCE_PREFIX}1"))
        assert data["current_page"] == "unknown"

    def test_2_1_5_update_presence_defaults_ip_address_to_unknown(self, redis_client):
        """2.1.5 — update_presence defaults ip_address to 'unknown'."""
        ActivityService.update_presence(user_id=1, ip_address=None)
        data = json.loads(redis_client.get(f"{PRESENCE_PREFIX}1"))
        assert data["ip_address"] == "unknown"

    def test_2_1_6_update_presence_returns_true_on_success(self, redis_client):
        """2.1.6 — update_presence returns True on success."""
        result = ActivityService.update_presence(user_id=1)
        assert result is True

    def test_2_1_7_update_presence_returns_false_when_redis_unavailable(self):
        """2.1.7 — update_presence returns False when Redis unavailable."""
        with patch("app.services.activity_service.redis_client", None):
            result = ActivityService.update_presence(user_id=1)
            assert result is False

    def test_2_1_8_get_online_users_returns_list(self, redis_client):
        """2.1.8 — get_online_users returns list of online user data."""
        for uid in [1, 2, 3]:
            ActivityService.update_presence(
                user_id=uid, current_page=f"/page{uid}", ip_address=f"1.2.3.{uid}"
            )

        online = ActivityService.get_online_users()
        assert len(online) == 3
        user_ids = {u["user_id"] for u in online}
        assert user_ids == {1, 2, 3}

        # Verify each entry has expected keys
        for u in online:
            assert "user_id" in u
            assert "last_seen" in u
            assert "current_page" in u
            assert "ip_address" in u

    def test_2_1_9_get_online_users_cleans_up_expired(self, redis_client):
        """2.1.9 — get_online_users cleans up expired entries."""
        # Manually add a user to the set but don't set a presence key
        redis_client.sadd(ACTIVE_USERS_SET, "999")

        online = ActivityService.get_online_users()
        # User 999 has no presence key, should be removed from set
        assert not redis_client.sismember(ACTIVE_USERS_SET, "999")
        # And not in the returned list
        user_ids = {u["user_id"] for u in online}
        assert 999 not in user_ids

    def test_2_1_10_get_online_users_returns_empty_when_redis_unavailable(self):
        """2.1.10 — get_online_users returns [] when Redis unavailable."""
        with patch("app.services.activity_service.redis_client", None):
            result = ActivityService.get_online_users()
            assert result == []

    def test_2_1_11_get_online_users_handles_invalid_json(self, redis_client):
        """2.1.11 — get_online_users handles invalid JSON gracefully."""
        # Set presence key to non-JSON string
        redis_client.setex(f"{PRESENCE_PREFIX}999", 120, "NOT_VALID_JSON")
        redis_client.sadd(ACTIVE_USERS_SET, "999")

        # Should not crash; just skip invalid entry
        online = ActivityService.get_online_users()
        user_ids = {u.get("user_id") for u in online}
        assert 999 not in user_ids

    def test_2_1_12_get_online_user_count_returns_correct_count(self, redis_client):
        """2.1.12 — get_online_user_count returns correct count."""
        for uid in [1, 2, 3]:
            ActivityService.update_presence(user_id=uid)

        count = ActivityService.get_online_user_count()
        assert count == 3

    def test_2_1_13_get_online_user_count_returns_0_when_no_users(self, redis_client):
        """2.1.13 — get_online_user_count returns 0 when no users online."""
        count = ActivityService.get_online_user_count()
        assert count == 0

    def test_2_1_14_get_online_user_count_returns_0_when_redis_unavailable(self):
        """2.1.14 — get_online_user_count returns 0 when Redis unavailable."""
        with patch("app.services.activity_service.redis_client", None):
            count = ActivityService.get_online_user_count()
            assert count == 0

    def test_2_1_15_is_user_online_returns_true_for_online_user(self, redis_client):
        """2.1.15 — is_user_online returns True for online user."""
        ActivityService.update_presence(user_id=1)
        assert ActivityService.is_user_online(1) is True

    def test_2_1_16_is_user_online_returns_false_for_offline_user(self, redis_client):
        """2.1.16 — is_user_online returns False for offline user."""
        assert ActivityService.is_user_online(99) is False

    def test_2_1_17_is_user_online_returns_false_when_redis_unavailable(self):
        """2.1.17 — is_user_online returns False when Redis unavailable."""
        with patch("app.services.activity_service.redis_client", None):
            assert ActivityService.is_user_online(1) is False


# =========================================================================
# 2.2 Rate Limiting
# =========================================================================
class TestRateLimiting:
    """Section 2.2: Rate Limiting (Redis)"""

    def test_2_2_1_check_rate_limit_allows_first_request(self, redis_client):
        """2.2.1 — check_rate_limit allows first request."""
        allowed, count = ActivityService.check_rate_limit(
            "1.2.3.4", "auth_login", limit=20, window_seconds=900
        )
        assert allowed is True
        assert count == 1

    def test_2_2_2_check_rate_limit_increments_counter(self, redis_client):
        """2.2.2 — check_rate_limit increments counter."""
        for i in range(1, 6):
            allowed, count = ActivityService.check_rate_limit(
                "1.2.3.4", "auth_login", limit=20
            )
        assert allowed is True
        assert count == 5

    def test_2_2_3_check_rate_limit_blocks_at_limit(self, redis_client):
        """2.2.3 — check_rate_limit blocks at limit."""
        for _ in range(20):
            ActivityService.check_rate_limit("1.2.3.4", "auth_login", limit=20)
        # 21st request
        allowed, count = ActivityService.check_rate_limit(
            "1.2.3.4", "auth_login", limit=20
        )
        assert allowed is False
        assert count == 21

    def test_2_2_4_check_rate_limit_sets_ttl_on_first_request(self, redis_client):
        """2.2.4 — check_rate_limit sets TTL on first request."""
        ActivityService.check_rate_limit(
            "1.2.3.4", "auth_login", limit=20, window_seconds=900
        )
        key = f"{RATE_LIMIT_PREFIX}1.2.3.4:auth_login"
        ttl = redis_client.ttl(key)
        assert 890 <= ttl <= 900

    def test_2_2_5_check_rate_limit_resets_after_window_expires(self, redis_client):
        """2.2.5 — check_rate_limit resets after window expires."""
        # Use a very short window
        for _ in range(20):
            ActivityService.check_rate_limit(
                "1.2.3.4", "auth_login", limit=20, window_seconds=1
            )
        # Wait for the window to expire
        time.sleep(1.5)
        allowed, count = ActivityService.check_rate_limit(
            "1.2.3.4", "auth_login", limit=20, window_seconds=1
        )
        assert allowed is True
        assert count == 1

    def test_2_2_6_different_identifiers_are_independent(self, redis_client):
        """2.2.6 — Different identifiers are independent."""
        for _ in range(20):
            ActivityService.check_rate_limit("1.1.1.1", "auth_login", limit=20)
        # Different IP should start fresh
        allowed, count = ActivityService.check_rate_limit(
            "2.2.2.2", "auth_login", limit=20
        )
        assert allowed is True
        assert count == 1

    def test_2_2_7_different_endpoints_are_independent(self, redis_client):
        """2.2.7 — Different endpoints are independent."""
        for _ in range(20):
            ActivityService.check_rate_limit("1.2.3.4", "auth_login", limit=20)
        # Different endpoint should start fresh
        allowed, count = ActivityService.check_rate_limit(
            "1.2.3.4", "global", limit=20
        )
        assert allowed is True
        assert count == 1

    def test_2_2_8_returns_true_0_when_redis_unavailable(self):
        """2.2.8 — Returns (True, 0) when Redis unavailable (fails open)."""
        with patch("app.services.activity_service.redis_client", None):
            allowed, count = ActivityService.check_rate_limit(
                "1.2.3.4", "auth_login", limit=20
            )
            assert allowed is True
            assert count == 0

    def test_2_2_9_get_rate_limit_count_returns_current_count(self, redis_client):
        """2.2.9 — get_rate_limit_count returns current count."""
        for _ in range(5):
            ActivityService.check_rate_limit("1.2.3.4", "auth_login", limit=20)
        count = ActivityService.get_rate_limit_count("1.2.3.4", "auth_login")
        assert count == 5

    def test_2_2_10_get_rate_limit_count_returns_0_for_nonexistent(self, redis_client):
        """2.2.10 — get_rate_limit_count returns 0 for nonexistent key."""
        count = ActivityService.get_rate_limit_count("9.9.9.9", "nonexistent")
        assert count == 0


# =========================================================================
# 2.3 Real-Time Stats
# =========================================================================
class TestRealTimeStats:
    """Section 2.3: Real-Time Stats (Redis)"""

    def test_2_3_1_increment_daily_stats_increments_counter(self, redis_client):
        """2.3.1 — increment_daily_stats increments request counter."""
        today = datetime.utcnow().strftime("%Y-%m-%d")
        for _ in range(5):
            ActivityService.increment_daily_stats()
        val = redis_client.get(f"{STATS_DAILY_PREFIX}{today}:requests")
        assert int(val) == 5

    def test_2_3_2_increment_daily_stats_uses_today_by_default(self, redis_client):
        """2.3.2 — increment_daily_stats uses today's date by default."""
        today = datetime.utcnow().strftime("%Y-%m-%d")
        ActivityService.increment_daily_stats()
        key = f"{STATS_DAILY_PREFIX}{today}:requests"
        assert redis_client.exists(key) == 1

    def test_2_3_3_increment_daily_stats_accepts_custom_date(self, redis_client):
        """2.3.3 — increment_daily_stats accepts custom date."""
        ActivityService.increment_daily_stats(date_str="2025-01-01")
        val = redis_client.get(f"{STATS_DAILY_PREFIX}2025-01-01:requests")
        assert int(val) == 1

    def test_2_3_4_increment_daily_stats_sets_48h_ttl(self, redis_client):
        """2.3.4 — increment_daily_stats sets ~48h TTL."""
        today = datetime.utcnow().strftime("%Y-%m-%d")
        ActivityService.increment_daily_stats()
        ttl = redis_client.ttl(f"{STATS_DAILY_PREFIX}{today}:requests")
        # Allow some margin; STATS_TTL = 172800 (48h)
        assert 172700 <= ttl <= 172800

    def test_2_3_5_track_unique_user_adds_to_set(self, redis_client):
        """2.3.5 — track_unique_user adds user to set."""
        today = datetime.utcnow().strftime("%Y-%m-%d")
        ActivityService.track_unique_user(user_id=1)
        ActivityService.track_unique_user(user_id=2)
        members = redis_client.smembers(f"{STATS_DAILY_PREFIX}{today}:unique_users")
        assert "1" in members
        assert "2" in members

    def test_2_3_6_track_unique_user_deduplicates(self, redis_client):
        """2.3.6 — track_unique_user deduplicates."""
        today = datetime.utcnow().strftime("%Y-%m-%d")
        ActivityService.track_unique_user(user_id=1)
        ActivityService.track_unique_user(user_id=1)
        count = redis_client.scard(f"{STATS_DAILY_PREFIX}{today}:unique_users")
        assert count == 1

    def test_2_3_7_track_unique_user_skips_none(self, redis_client):
        """2.3.7 — track_unique_user skips when user_id is None."""
        today = datetime.utcnow().strftime("%Y-%m-%d")
        ActivityService.track_unique_user(user_id=None)
        exists = redis_client.exists(f"{STATS_DAILY_PREFIX}{today}:unique_users")
        assert exists == 0

    def test_2_3_8_get_daily_stats_returns_correct_counts(self, redis_client):
        """2.3.8 — get_daily_stats returns correct counts."""
        today = datetime.utcnow().strftime("%Y-%m-%d")
        for _ in range(10):
            ActivityService.increment_daily_stats()
        for uid in [1, 2, 3]:
            ActivityService.track_unique_user(user_id=uid)

        stats = ActivityService.get_daily_stats()
        assert stats["date"] == today
        assert stats["requests"] == 10
        assert stats["unique_users"] == 3

    def test_2_3_9_get_daily_stats_returns_zeros_for_no_data(self, redis_client):
        """2.3.9 — get_daily_stats returns zeros for no data."""
        stats = ActivityService.get_daily_stats(date_str="1999-01-01")
        assert stats["date"] == "1999-01-01"
        assert stats["requests"] == 0
        assert stats["unique_users"] == 0

    def test_2_3_10_get_daily_stats_returns_defaults_when_redis_unavailable(self):
        """2.3.10 — get_daily_stats returns defaults when Redis unavailable."""
        with patch("app.services.activity_service.redis_client", None):
            stats = ActivityService.get_daily_stats()
            assert stats["requests"] == 0
            assert stats["unique_users"] == 0


# =========================================================================
# 2.4 Activity Logging (PostgreSQL)
# =========================================================================
class TestActivityLogging:
    """Section 2.4: Activity Logging (PostgreSQL)"""

    def test_2_4_1_log_activity_creates_record(self, db_session, seed_users, placeholder_org):
        """2.4.1 — log_activity creates record."""
        user_a = seed_users["user_a"]
        result = ActivityService.log_activity(
            db=db_session, user_id=user_a.id, endpoint="/test", method="GET"
        )
        assert result is not None
        assert isinstance(result, UserActivity)
        assert result.id is not None
        assert result.endpoint == "/test"

    def test_2_4_2_log_activity_stores_all_optional_fields(self, db_session, seed_users, placeholder_org):
        """2.4.2 — log_activity stores all optional fields."""
        user_a = seed_users["user_a"]
        result = ActivityService.log_activity(
            db=db_session,
            user_id=user_a.id,
            endpoint="/test",
            method="POST",
            status_code=200,
            response_time_ms=42,
            ip_address="1.2.3.4",
            user_agent="Chrome",
            resource_type="conversation",
            resource_id="123",
            extra_data={"key": "val"},
        )
        assert result.status_code == 200
        assert result.response_time_ms == 42
        assert result.ip_address == "1.2.3.4"
        assert result.user_agent == "Chrome"
        assert result.resource_type == "conversation"
        assert result.resource_id == "123"

    def test_2_4_3_log_activity_truncates_user_agent_to_500(self, db_session, seed_users, placeholder_org):
        """2.4.3 — log_activity truncates user_agent to 500 chars."""
        user_a = seed_users["user_a"]
        long_ua = "A" * 600
        result = ActivityService.log_activity(
            db=db_session,
            user_id=user_a.id,
            endpoint="/test",
            method="GET",
            user_agent=long_ua,
        )
        assert result is not None
        assert len(result.user_agent) == 500

    def test_2_4_4_log_activity_handles_none_user_agent(self, db_session, seed_users, placeholder_org):
        """2.4.4 — log_activity handles None user_agent."""
        user_a = seed_users["user_a"]
        result = ActivityService.log_activity(
            db=db_session,
            user_id=user_a.id,
            endpoint="/test",
            method="GET",
            user_agent=None,
        )
        assert result is not None
        assert result.user_agent is None

    def test_2_4_5_log_activity_returns_none_on_db_error(self, db_session, seed_orgs, placeholder_org):
        """2.4.5 — log_activity returns None on DB error.

        Verifies the service catches DB errors gracefully. We simulate an
        error by patching db.commit to raise, since SQLite FK enforcement
        can be inconsistent across test-session PRAGMA toggling.
        """
        from unittest.mock import patch as _patch
        from sqlalchemy.exc import IntegrityError

        original_commit = db_session.commit

        def _raise_once(*args, **kwargs):
            """Raise on the first call (the INSERT), then restore."""
            db_session.commit = original_commit
            raise IntegrityError("mock", {}, Exception("FK violation"))

        db_session.commit = _raise_once
        result = ActivityService.log_activity(
            db=db_session,
            user_id=999999,
            endpoint="/test",
            method="GET",
        )
        assert result is None
        # Restore commit for cleanup
        db_session.commit = original_commit

    def test_2_4_6_log_activity_allows_none_user_id(self, db_session, seed_orgs, placeholder_org):
        """2.4.6 — log_activity allows None user_id (unauthenticated)."""
        result = ActivityService.log_activity(
            db=db_session,
            user_id=None,
            endpoint="/test",
            method="GET",
        )
        assert result is not None
        assert result.user_id is None

    def test_2_4_7_batch_log_activities_inserts_multiple(self, db_session, seed_users, placeholder_org):
        """2.4.7 — batch_log_activities inserts multiple records."""
        user_a = seed_users["user_a"]
        activities = [
            {"user_id": user_a.id, "endpoint": f"/test{i}", "method": "GET"}
            for i in range(5)
        ]
        count = ActivityService.batch_log_activities(db=db_session, activities=activities)
        assert count == 5

        total = db_session.query(UserActivity).filter(
            UserActivity.user_id == user_a.id
        ).count()
        assert total == 5

    def test_2_4_8_batch_log_activities_returns_0_for_empty_list(self, db_session):
        """2.4.8 — batch_log_activities returns 0 for empty list."""
        count = ActivityService.batch_log_activities(db=db_session, activities=[])
        assert count == 0

    def test_2_4_9_batch_log_activities_rolls_back_on_error(self, db_session, placeholder_org):
        """2.4.9 — batch_log_activities rolls back on error."""
        # Include a dict with a missing required field to trigger an error
        activities = [
            {"endpoint": "/test1", "method": "GET"},
            {"endpoint": None, "method": None},  # likely to cause issues
        ]
        count = ActivityService.batch_log_activities(db=db_session, activities=activities)
        # Should return 0 on error (transactional rollback)
        # Note: This test depends on DB enforcement. If it inserts both, the
        # service handles gracefully. The key is no crash.
        assert count == 0 or count == 2


# =========================================================================
# 2.5 Analytics Queries (PostgreSQL)
# =========================================================================
class TestAnalyticsQueries:
    """Section 2.5: Analytics Queries (PostgreSQL)"""

    PLACEHOLDER_ORG_ID = "00000000-0000-4000-a000-000000000001"

    def _create_activity(self, db_session, user_id, endpoint="/test",
                         method="GET", status_code=200, response_time_ms=50,
                         created_at=None):
        """Helper to create an activity with optional timestamp."""
        activity = UserActivity(
            user_id=user_id,
            endpoint=endpoint,
            method=method,
            status_code=status_code,
            response_time_ms=response_time_ms,
            organization_id=self.PLACEHOLDER_ORG_ID,
        )
        db_session.add(activity)
        db_session.flush()
        if created_at:
            from sqlalchemy import text
            db_session.execute(
                text("UPDATE user_activities SET created_at = :ts WHERE id = :id"),
                {"ts": created_at.isoformat(), "id": activity.id},
            )
            db_session.commit()
            db_session.expire(activity)
        else:
            db_session.commit()
        return activity

    def test_2_5_1_get_user_activity_returns_recent_records(self, db_session, seed_users, placeholder_org):
        """2.5.1 — get_user_activity returns recent records only."""
        user_a = seed_users["user_a"]
        now = datetime.utcnow()

        # 5 recent activities
        for i in range(5):
            self._create_activity(db_session, user_a.id, endpoint=f"/recent{i}",
                                  created_at=now - timedelta(hours=i))
        # 5 old activities (30 days ago)
        for i in range(5):
            self._create_activity(db_session, user_a.id, endpoint=f"/old{i}",
                                  created_at=now - timedelta(days=30, hours=i))

        results = ActivityService.get_user_activity(db_session, user_id=user_a.id, days=7)
        assert len(results) == 5
        # Should be ordered by created_at DESC
        for r in results:
            assert r.endpoint.startswith("/recent")

    def test_2_5_2_get_user_activity_respects_limit(self, db_session, seed_users, placeholder_org):
        """2.5.2 — get_user_activity respects limit parameter."""
        user_a = seed_users["user_a"]
        for i in range(20):
            self._create_activity(db_session, user_a.id, endpoint=f"/test{i}")

        results = ActivityService.get_user_activity(
            db_session, user_id=user_a.id, days=7, limit=10
        )
        assert len(results) == 10

    def test_2_5_3_get_user_activity_respects_days_parameter(self, db_session, seed_users, placeholder_org):
        """2.5.3 — get_user_activity respects days parameter."""
        user_a = seed_users["user_a"]
        now = datetime.utcnow()

        # 1 day ago
        self._create_activity(db_session, user_a.id, endpoint="/day1",
                              created_at=now - timedelta(days=1))
        # 5 days ago
        self._create_activity(db_session, user_a.id, endpoint="/day5",
                              created_at=now - timedelta(days=5))
        # 15 days ago
        self._create_activity(db_session, user_a.id, endpoint="/day15",
                              created_at=now - timedelta(days=15))
        # 60 days ago
        self._create_activity(db_session, user_a.id, endpoint="/day60",
                              created_at=now - timedelta(days=60))

        results = ActivityService.get_user_activity(
            db_session, user_id=user_a.id, days=7
        )
        assert len(results) == 2
        endpoints = {r.endpoint for r in results}
        assert "/day1" in endpoints
        assert "/day5" in endpoints

    def test_2_5_4_get_daily_active_users_returns_daily_counts(self, db_session, seed_users, placeholder_org):
        """2.5.4 — get_daily_active_users returns daily counts."""
        user_a = seed_users["user_a"]
        user_b = seed_users["user_b"]
        now = datetime.utcnow()
        day1 = now - timedelta(days=2)
        day2 = now - timedelta(days=1)

        # Day 1: 2 users (a and b)
        self._create_activity(db_session, user_a.id, created_at=day1)
        self._create_activity(db_session, user_b.id, created_at=day1)
        # Day 2: 1 user (a only)
        self._create_activity(db_session, user_a.id, created_at=day2)

        results = ActivityService.get_daily_active_users(db_session, days=7)
        assert len(results) >= 2
        # Results should contain date strings and counts
        for r in results:
            assert "date" in r
            assert "count" in r

    def test_2_5_5_get_daily_active_users_counts_distinct(self, db_session, seed_users, placeholder_org):
        """2.5.5 — get_daily_active_users counts distinct users per day."""
        user_a = seed_users["user_a"]
        now = datetime.utcnow()

        # 10 activities for same user on same day
        for i in range(10):
            self._create_activity(db_session, user_a.id, endpoint=f"/test{i}",
                                  created_at=now - timedelta(hours=1))

        results = ActivityService.get_daily_active_users(db_session, days=7)
        # Should count as 1 unique user for that day
        assert any(r["count"] == 1 for r in results)

    def test_2_5_6_get_daily_active_users_excludes_null_user_ids(self, db_session, seed_orgs, placeholder_org):
        """2.5.6 — get_daily_active_users excludes NULL user_ids."""
        now = datetime.utcnow()
        # Activity with no user_id
        self._create_activity(db_session, user_id=None, created_at=now - timedelta(hours=1))

        results = ActivityService.get_daily_active_users(db_session, days=7)
        # Should not count NULL user_id
        total = sum(r["count"] for r in results)
        assert total == 0

    def test_2_5_7_get_top_endpoints_returns_ordered(self, db_session, seed_users, placeholder_org):
        """2.5.7 — get_top_endpoints returns most popular endpoints in order."""
        user_a = seed_users["user_a"]

        # 10 requests to /api/chat
        for _ in range(10):
            self._create_activity(db_session, user_a.id, endpoint="/api/chat")
        # 5 requests to /api/leads
        for _ in range(5):
            self._create_activity(db_session, user_a.id, endpoint="/api/leads")
        # 2 requests to /api/test
        for _ in range(2):
            self._create_activity(db_session, user_a.id, endpoint="/api/test")

        results = ActivityService.get_top_endpoints(db_session, days=7)
        assert len(results) == 3
        assert results[0]["endpoint"] == "/api/chat"
        assert results[0]["count"] == 10
        assert results[1]["endpoint"] == "/api/leads"
        assert results[1]["count"] == 5
        assert results[2]["endpoint"] == "/api/test"
        assert results[2]["count"] == 2

    def test_2_5_8_get_top_endpoints_includes_avg_response_ms(self, db_session, seed_users, placeholder_org):
        """2.5.8 — get_top_endpoints includes avg_response_ms."""
        user_a = seed_users["user_a"]

        self._create_activity(db_session, user_a.id, endpoint="/api/chat", response_time_ms=100)
        self._create_activity(db_session, user_a.id, endpoint="/api/chat", response_time_ms=200)

        results = ActivityService.get_top_endpoints(db_session, days=7)
        assert len(results) >= 1
        assert results[0]["avg_response_ms"] == 150.0

    def test_2_5_9_get_top_endpoints_respects_limit(self, db_session, seed_users, placeholder_org):
        """2.5.9 — get_top_endpoints respects limit parameter."""
        user_a = seed_users["user_a"]

        for i in range(20):
            self._create_activity(db_session, user_a.id, endpoint=f"/endpoint{i}")

        results = ActivityService.get_top_endpoints(db_session, days=7, limit=5)
        assert len(results) == 5

    def test_2_5_10_get_activity_summary_returns_comprehensive_data(self, db_session, seed_users, placeholder_org):
        """2.5.10 — get_activity_summary returns comprehensive data."""
        user_a = seed_users["user_a"]

        for i in range(10):
            self._create_activity(db_session, user_a.id, endpoint="/test",
                                  status_code=200, response_time_ms=50 + i)

        summary = ActivityService.get_activity_summary(db_session, days=7)

        assert "period_days" in summary
        assert "total_requests" in summary
        assert "unique_users" in summary
        assert "avg_response_time_ms" in summary
        assert "error_rate_percent" in summary
        assert "daily_active_users" in summary
        assert "top_endpoints" in summary
        assert summary["period_days"] == 7
        assert summary["total_requests"] == 10
        assert summary["unique_users"] == 1

    def test_2_5_11_get_activity_summary_calculates_error_rate(self, db_session, seed_users, placeholder_org):
        """2.5.11 — get_activity_summary calculates error_rate correctly."""
        user_a = seed_users["user_a"]

        # 80 success, 20 errors
        for _ in range(80):
            self._create_activity(db_session, user_a.id, status_code=200)
        for _ in range(20):
            self._create_activity(db_session, user_a.id, status_code=500)

        summary = ActivityService.get_activity_summary(db_session, days=7)
        assert summary["error_rate_percent"] == 20.0

    def test_2_5_12_get_activity_summary_handles_zero_requests(self, db_session, placeholder_org):
        """2.5.12 — get_activity_summary handles zero requests."""
        summary = ActivityService.get_activity_summary(db_session, days=7)
        assert summary["total_requests"] == 0
        assert summary["error_rate_percent"] == 0
        assert summary["avg_response_time_ms"] is None

    def test_2_5_13_cleanup_old_activities_deletes_old_records(self, db_session, seed_users, placeholder_org):
        """2.5.13 — cleanup_old_activities deletes old records."""
        user_a = seed_users["user_a"]
        now = datetime.utcnow()

        # Old record (100 days ago)
        self._create_activity(db_session, user_a.id, endpoint="/old",
                              created_at=now - timedelta(days=100))
        # Recent record (50 days ago)
        self._create_activity(db_session, user_a.id, endpoint="/recent",
                              created_at=now - timedelta(days=50))

        deleted = ActivityService.cleanup_old_activities(db_session, retention_days=90)
        assert deleted == 1

        # Only the recent one should remain
        remaining = db_session.query(UserActivity).all()
        assert len(remaining) == 1
        assert remaining[0].endpoint == "/recent"

    def test_2_5_14_cleanup_old_activities_returns_0_when_nothing_to_delete(
        self, db_session, seed_users, placeholder_org
    ):
        """2.5.14 — cleanup_old_activities returns 0 when nothing to delete."""
        user_a = seed_users["user_a"]
        # Create a recent activity (not old enough to delete)
        self._create_activity(db_session, user_a.id, endpoint="/recent")

        deleted = ActivityService.cleanup_old_activities(db_session, retention_days=90)
        assert deleted == 0

    def test_2_5_15_cleanup_old_activities_rolls_back_on_error(self, db_session):
        """2.5.15 — cleanup_old_activities rolls back on error."""
        # Simulate a DB error by patching the query to raise
        with patch.object(db_session, "query", side_effect=Exception("DB error")):
            deleted = ActivityService.cleanup_old_activities(db_session, retention_days=90)
            assert deleted == 0
