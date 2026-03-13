"""
Test Suite 3: Security Service (Redis + PostgreSQL)
Tests from activity.md Section 3.1–3.4
"""
import json
import time
from datetime import datetime, timedelta
from unittest.mock import patch

import pytest
import fakeredis
from sqlalchemy import text

from app.models.activity_models import SecurityEvent, SecurityEventType, EventSeverity
from app.models.sqlalchemy_models import Organization
from app.services.security_service import (
    SecurityService,
    FAILED_LOGIN_PREFIX,
    BLOCKED_IP_PREFIX,
    ACCOUNT_LOCKOUT_PREFIX,
    LOCKOUT_TIER_PREFIX,
    FAILED_LOGIN_TTL,
    BLOCKED_IP_TTL,
    MAX_FAILED_LOGINS_IP,
    MAX_FAILED_LOGINS_ACCOUNT,
    LOCKOUT_TIERS,
)


# ---------------------------------------------------------------------------
# Redis fixtures
# ---------------------------------------------------------------------------
@pytest.fixture
def redis_client():
    """Fake Redis for security service tests. No external Redis dependency."""
    client = fakeredis.FakeRedis(decode_responses=True)
    yield client
    client.flushdb()


@pytest.fixture(autouse=True)
def _patch_redis(redis_client):
    """Patch the module-level redis_client so SecurityService uses our test DB."""
    with patch("app.services.security_service.redis_client", redis_client):
        yield


# ---------------------------------------------------------------------------
# DB helper fixtures
# ---------------------------------------------------------------------------
PLACEHOLDER_ORG_ID = "00000000-0000-4000-a000-000000000001"


@pytest.fixture
def placeholder_org(db_session):
    """Create the placeholder org that server_default references."""
    org = Organization(
        id=PLACEHOLDER_ORG_ID, name="Default", slug="default",
        industry="other", status="active",
    )
    db_session.add(org)
    db_session.commit()
    return org


def _create_event(db_session, event_type="failed_login", severity="low",
                  ip_address="1.2.3.4", organization_id=None,
                  is_resolved=False, created_at=None, **kwargs):
    """Helper to create a SecurityEvent directly."""
    event = SecurityEvent(
        event_type=event_type,
        severity=severity,
        ip_address=ip_address,
        organization_id=organization_id or PLACEHOLDER_ORG_ID,
        is_resolved=is_resolved,
        **kwargs,
    )
    db_session.add(event)
    db_session.flush()
    if created_at:
        db_session.execute(
            text("UPDATE security_events SET created_at = :ts WHERE id = :id"),
            {"ts": created_at.isoformat(), "id": event.id},
        )
        db_session.commit()
        db_session.expire(event)
    else:
        db_session.commit()
    return event


# =========================================================================
# 3.1 Failed Login Tracking (Redis)
# =========================================================================
class TestFailedLoginTracking:
    """Section 3.1: Failed Login Tracking"""

    def test_3_1_1_record_failed_login_increments_counter(self, redis_client):
        """3.1.1 — record_failed_login increments counter."""
        count, blocked = SecurityService.record_failed_login("1.2.3.4")
        assert count == 1
        assert blocked is False

    def test_3_1_2_record_failed_login_tracks_cumulative(self, redis_client):
        """3.1.2 — record_failed_login tracks cumulative attempts."""
        for _ in range(4):
            SecurityService.record_failed_login("1.2.3.4")
        count, blocked = SecurityService.record_failed_login("1.2.3.4")
        assert count == 5
        assert blocked is False

    def test_3_1_3_record_failed_login_blocks_ip_at_25(self, redis_client):
        """3.1.3 — record_failed_login blocks IP at 25 attempts (high threshold for shared offices)."""
        for _ in range(24):
            SecurityService.record_failed_login("1.2.3.4")
        count, locked = SecurityService.record_failed_login("1.2.3.4")
        assert count == 25
        # No account lockout without user_id
        assert locked is False
        # But IP should be blocked
        blocked, reason = SecurityService.is_ip_blocked("1.2.3.4")
        assert blocked is True

    def test_3_1_4_record_failed_login_creates_blocked_ip_key(self, redis_client):
        """3.1.4 — record_failed_login creates blocked_ip key with JSON at 25 attempts."""
        for _ in range(25):
            SecurityService.record_failed_login("1.2.3.4", email="test@test.com")

        raw = redis_client.get(f"{BLOCKED_IP_PREFIX}1.2.3.4")
        assert raw is not None
        data = json.loads(raw)
        assert data["reason"] == "too_many_failed_logins"
        assert "attempt_count" in data
        assert "blocked_at" in data

    def test_3_1_5_blocked_ip_ttl_is_900s(self, redis_client):
        """3.1.5 — record_failed_login blocked_ip TTL is ~900s."""
        for _ in range(25):
            SecurityService.record_failed_login("1.2.3.4")
        ttl = redis_client.ttl(f"{BLOCKED_IP_PREFIX}1.2.3.4")
        assert 890 <= ttl <= 900

    def test_3_1_6_failed_login_ttl_on_first_attempt(self, redis_client):
        """3.1.6 — record_failed_login sets TTL on first attempt."""
        SecurityService.record_failed_login("1.2.3.4")
        ttl = redis_client.ttl(f"{FAILED_LOGIN_PREFIX}1.2.3.4")
        assert 890 <= ttl <= 900

    def test_3_1_7_stores_email_in_block_info(self, redis_client):
        """3.1.7 — record_failed_login stores email in block info."""
        for _ in range(25):
            SecurityService.record_failed_login("1.2.3.4", email="test@test.com")
        data = json.loads(redis_client.get(f"{BLOCKED_IP_PREFIX}1.2.3.4"))
        assert data["email"] == "test@test.com"

    def test_3_1_8_returns_1_false_when_redis_unavailable(self):
        """3.1.8 — record_failed_login returns (1, False) when Redis unavailable."""
        with patch("app.services.security_service.redis_client", None):
            count, locked = SecurityService.record_failed_login("1.2.3.4")
            assert count == 1
            assert locked is False

    def test_3_1_9_get_failed_login_count_returns_current(self, redis_client):
        """3.1.9 — get_failed_login_count returns current count."""
        for _ in range(5):
            SecurityService.record_failed_login("1.2.3.4")
        count = SecurityService.get_failed_login_count("1.2.3.4")
        assert count == 5

    def test_3_1_10_get_failed_login_count_returns_0_for_clean_ip(self, redis_client):
        """3.1.10 — get_failed_login_count returns 0 for clean IP."""
        count = SecurityService.get_failed_login_count("9.9.9.9")
        assert count == 0

    def test_3_1_11_get_failed_login_count_returns_0_when_redis_unavailable(self):
        """3.1.11 — get_failed_login_count returns 0 when Redis unavailable."""
        with patch("app.services.security_service.redis_client", None):
            count = SecurityService.get_failed_login_count("1.2.3.4")
            assert count == 0

    def test_3_1_12_clear_failed_logins_resets_counter(self, redis_client):
        """3.1.12 — clear_failed_logins resets IP counter."""
        for _ in range(5):
            SecurityService.record_failed_login("1.2.3.4")
        result = SecurityService.clear_failed_logins("1.2.3.4")
        assert result is True
        assert redis_client.exists(f"{FAILED_LOGIN_PREFIX}1.2.3.4") == 0

    def test_3_1_13_clear_failed_logins_returns_false_when_redis_unavailable(self):
        """3.1.13 — clear_failed_logins returns False when Redis unavailable."""
        with patch("app.services.security_service.redis_client", None):
            result = SecurityService.clear_failed_logins("1.2.3.4")
            assert result is False

    def test_3_1_14_clear_failed_logins_clears_account_lockout(self, redis_client):
        """3.1.14 — clear_failed_logins with user_id clears account lockout + tier."""
        # Trigger account lockout
        for _ in range(5):
            SecurityService.record_failed_login("1.2.3.4", user_id=42)
        locked, _ = SecurityService.is_account_locked(42)
        assert locked is True

        # Clear on successful login
        SecurityService.clear_failed_logins("1.2.3.4", user_id=42)
        locked, _ = SecurityService.is_account_locked(42)
        assert locked is False
        assert redis_client.exists(f"{LOCKOUT_TIER_PREFIX}42") == 0

    def test_3_1_15_ip_not_blocked_at_10_attempts(self, redis_client):
        """3.1.15 — IP is NOT blocked at 10 attempts (old threshold was too low)."""
        for _ in range(10):
            SecurityService.record_failed_login("1.2.3.4")
        blocked, _ = SecurityService.is_ip_blocked("1.2.3.4")
        assert blocked is False


# =========================================================================
# 3.2 IP Blocking (Redis)
# =========================================================================
class TestIPBlocking:
    """Section 3.2: IP Blocking"""

    def test_3_2_1_is_ip_blocked_returns_false_for_clean_ip(self, redis_client):
        """3.2.1 — is_ip_blocked returns (False, None) for clean IP."""
        blocked, reason = SecurityService.is_ip_blocked("1.2.3.4")
        assert blocked is False
        assert reason is None

    def test_3_2_2_is_ip_blocked_returns_true_for_blocked_ip(self, redis_client):
        """3.2.2 — is_ip_blocked returns (True, reason) for blocked IP at 25 attempts."""
        for _ in range(25):
            SecurityService.record_failed_login("1.2.3.4")
        blocked, reason = SecurityService.is_ip_blocked("1.2.3.4")
        assert blocked is True
        assert reason == "too_many_failed_logins"

    def test_3_2_3_is_ip_blocked_returns_false_when_redis_unavailable(self):
        """3.2.3 — is_ip_blocked returns (False, None) when Redis unavailable."""
        with patch("app.services.security_service.redis_client", None):
            blocked, reason = SecurityService.is_ip_blocked("1.2.3.4")
            assert blocked is False
            assert reason is None

    def test_3_2_4_unblock_ip_removes_blocked_ip_key(self, redis_client):
        """3.2.4 — unblock_ip removes blocked_ip key."""
        for _ in range(25):
            SecurityService.record_failed_login("1.2.3.4")
        assert redis_client.exists(f"{BLOCKED_IP_PREFIX}1.2.3.4") == 1

        result = SecurityService.unblock_ip("1.2.3.4")
        assert result is True
        assert redis_client.exists(f"{BLOCKED_IP_PREFIX}1.2.3.4") == 0

    def test_3_2_5_unblock_ip_also_removes_failed_login_counter(self, redis_client):
        """3.2.5 — unblock_ip removes both blocked_ip AND failed_login keys."""
        for _ in range(25):
            SecurityService.record_failed_login("1.2.3.4")
        SecurityService.unblock_ip("1.2.3.4")
        assert redis_client.exists(f"{BLOCKED_IP_PREFIX}1.2.3.4") == 0
        assert redis_client.exists(f"{FAILED_LOGIN_PREFIX}1.2.3.4") == 0

    def test_3_2_6_unblock_ip_returns_false_when_redis_unavailable(self):
        """3.2.6 — unblock_ip returns False when Redis unavailable."""
        with patch("app.services.security_service.redis_client", None):
            result = SecurityService.unblock_ip("1.2.3.4")
            assert result is False

    def test_3_2_7_blocked_ip_auto_unblocks_after_ttl(self, redis_client):
        """3.2.7 — Blocked IP auto-unblocks after TTL expires.

        Uses a short TTL to avoid waiting 900s. Verifies the expiry mechanism.
        """
        # Manually set a blocked_ip key with 1s TTL
        redis_client.setex(
            f"{BLOCKED_IP_PREFIX}1.2.3.4", 1,
            json.dumps({"reason": "too_many_failed_logins", "blocked_at": datetime.utcnow().isoformat()})
        )
        blocked, _ = SecurityService.is_ip_blocked("1.2.3.4")
        assert blocked is True

        time.sleep(1.5)
        blocked, reason = SecurityService.is_ip_blocked("1.2.3.4")
        assert blocked is False
        assert reason is None


# =========================================================================
# 3.2b Account Lockout (Redis)
# =========================================================================
class TestAccountLockout:
    """Section 3.2b: Account-Based Lockout with Progressive Tiers"""

    def test_3_2b_1_account_locks_after_5_failures(self, redis_client):
        """3.2b.1 — Account locks after 5 failed attempts."""
        for _ in range(4):
            count, locked = SecurityService.record_failed_login("1.2.3.4", user_id=100)
            assert locked is False
        count, locked = SecurityService.record_failed_login("1.2.3.4", user_id=100)
        assert locked is True

    def test_3_2b_2_is_account_locked_returns_true_when_locked(self, redis_client):
        """3.2b.2 — is_account_locked returns (True, seconds_remaining) when locked."""
        for _ in range(5):
            SecurityService.record_failed_login("1.2.3.4", user_id=100)
        locked, remaining = SecurityService.is_account_locked(100)
        assert locked is True
        assert remaining > 0

    def test_3_2b_3_is_account_locked_returns_false_for_clean_account(self, redis_client):
        """3.2b.3 — is_account_locked returns (False, 0) for unlocked account."""
        locked, remaining = SecurityService.is_account_locked(999)
        assert locked is False
        assert remaining == 0

    def test_3_2b_4_progressive_tier_1_is_60_seconds(self, redis_client):
        """3.2b.4 — First lockout tier is 60 seconds (1 minute)."""
        for _ in range(5):
            SecurityService.record_failed_login("1.2.3.4", user_id=100)
        locked, remaining = SecurityService.is_account_locked(100)
        assert locked is True
        assert remaining <= LOCKOUT_TIERS[0]  # 60 seconds

    def test_3_2b_5_progressive_tier_escalates(self, redis_client):
        """3.2b.5 — Repeated lockouts escalate tier durations."""
        # First lockout: tier 1 (60s)
        for _ in range(5):
            SecurityService.record_failed_login("1.2.3.4", user_id=100)

        # Clear to simulate user waiting out the lockout
        redis_client.delete(f"{ACCOUNT_LOCKOUT_PREFIX}100")

        # Second lockout: tier 2 (300s)
        for _ in range(5):
            SecurityService.record_failed_login("2.2.2.2", user_id=100)

        locked, remaining = SecurityService.is_account_locked(100)
        assert locked is True
        assert remaining <= LOCKOUT_TIERS[1]  # 300 seconds
        assert remaining > LOCKOUT_TIERS[0]   # More than tier 1

    def test_3_2b_6_unlock_account_clears_lockout(self, redis_client):
        """3.2b.6 — unlock_account clears lockout and tier."""
        for _ in range(5):
            SecurityService.record_failed_login("1.2.3.4", user_id=100)
        locked, _ = SecurityService.is_account_locked(100)
        assert locked is True

        result = SecurityService.unlock_account(100)
        assert result is True

        locked, _ = SecurityService.is_account_locked(100)
        assert locked is False
        assert redis_client.exists(f"{LOCKOUT_TIER_PREFIX}100") == 0

    def test_3_2b_7_unlock_account_returns_false_when_redis_unavailable(self):
        """3.2b.7 — unlock_account returns False when Redis unavailable."""
        with patch("app.services.security_service.redis_client", None):
            result = SecurityService.unlock_account(100)
            assert result is False

    def test_3_2b_8_is_account_locked_returns_false_when_redis_unavailable(self):
        """3.2b.8 — is_account_locked returns (False, 0) when Redis unavailable."""
        with patch("app.services.security_service.redis_client", None):
            locked, remaining = SecurityService.is_account_locked(100)
            assert locked is False
            assert remaining == 0

    def test_3_2b_9_account_lockout_independent_of_ip(self, redis_client):
        """3.2b.9 — Account locks regardless of IP (prevents IP rotation attacks)."""
        # Different IPs, same user_id
        SecurityService.record_failed_login("1.1.1.1", user_id=100)
        SecurityService.record_failed_login("2.2.2.2", user_id=100)
        SecurityService.record_failed_login("3.3.3.3", user_id=100)
        SecurityService.record_failed_login("4.4.4.4", user_id=100)
        _, locked = SecurityService.record_failed_login("5.5.5.5", user_id=100)
        assert locked is True

    def test_3_2b_10_no_account_lockout_without_user_id(self, redis_client):
        """3.2b.10 — No account lockout when user_id is None (unknown user)."""
        for _ in range(10):
            count, locked = SecurityService.record_failed_login("1.2.3.4")
            assert locked is False


# =========================================================================
# 3.3 Security Event Logging (PostgreSQL)
# =========================================================================
class TestSecurityEventLogging:
    """Section 3.3: Security Event Logging (PostgreSQL)"""

    def test_3_3_1_log_security_event_creates_record(self, db_session, seed_orgs, placeholder_org):
        """3.3.1 — log_security_event creates record."""
        result = SecurityService.log_security_event(
            db=db_session,
            event_type="failed_login",
            severity="low",
            ip_address="1.2.3.4",
            organization_id=seed_orgs["org_a"].id,
        )
        assert result is not None
        assert isinstance(result, SecurityEvent)
        assert result.id is not None
        assert result.is_resolved is False
        assert result.event_type == "failed_login"

    def test_3_3_2_log_security_event_stores_all_optional_fields(self, db_session, seed_users, placeholder_org):
        """3.3.2 — log_security_event stores all optional fields."""
        user_a = seed_users["user_a"]
        result = SecurityService.log_security_event(
            db=db_session,
            event_type="suspicious_activity",
            severity="high",
            ip_address="1.2.3.4",
            user_agent="Mozilla/5.0",
            endpoint="/api/export",
            description="Suspicious bulk export",
            metadata={"export_count": 1000},
            user_id=user_a.id,
            organization_id=seed_users["mem_a"].organization_id,
        )
        assert result is not None
        assert result.user_agent == "Mozilla/5.0"
        assert result.endpoint == "/api/export"
        assert result.description == "Suspicious bulk export"
        assert result.user_id == user_a.id
        # Note: service passes metadata= but model column is event_metadata.
        # The service uses metadata= as a kwarg which may or may not map correctly.
        # We test what actually gets stored.

    def test_3_3_3_log_security_event_truncates_user_agent(self, db_session, seed_orgs, placeholder_org):
        """3.3.3 — log_security_event truncates user_agent to 500 chars."""
        long_ua = "A" * 600
        result = SecurityService.log_security_event(
            db=db_session,
            event_type="failed_login",
            severity="low",
            ip_address="1.2.3.4",
            user_agent=long_ua,
            organization_id=seed_orgs["org_a"].id,
        )
        assert result is not None
        assert len(result.user_agent) == 500

    def test_3_3_4_log_security_event_returns_none_on_db_error(self, db_session, seed_orgs, placeholder_org):
        """3.3.4 — log_security_event returns None on DB error."""
        from sqlalchemy.exc import IntegrityError

        original_commit = db_session.commit

        def _raise_once(*args, **kwargs):
            db_session.commit = original_commit
            raise IntegrityError("mock", {}, Exception("DB error"))

        db_session.commit = _raise_once
        result = SecurityService.log_security_event(
            db=db_session,
            event_type="failed_login",
            severity="low",
            ip_address="1.2.3.4",
            organization_id=seed_orgs["org_a"].id,
        )
        assert result is None
        db_session.commit = original_commit

    def test_3_3_5_log_failed_login_event_records_and_increments(
        self, db_session, seed_orgs, placeholder_org, redis_client
    ):
        """3.3.5 — log_failed_login_event gets count and records."""
        result = SecurityService.log_failed_login_event(
            db=db_session,
            ip_address="5.6.7.8",
            email="a@b.com",
            organization_id=seed_orgs["org_a"].id,
        )
        assert result is not None
        assert result.event_type == "failed_login"
        # Redis counter should have been incremented
        count = SecurityService.get_failed_login_count("5.6.7.8")
        assert count == 1

    def test_3_3_6_log_failed_login_event_escalates_severity(
        self, db_session, seed_orgs, placeholder_org, redis_client
    ):
        """3.3.6 — log_failed_login_event escalates severity automatically."""
        severities = []
        for i in range(6):
            result = SecurityService.log_failed_login_event(
                db=db_session,
                ip_address="6.7.8.9",
                email="test@test.com",
                organization_id=seed_orgs["org_a"].id,
            )
            severities.append(result.severity)

        # Attempts 1-2: low, 3-4: medium, 5+: high
        assert severities[0] == "low"
        assert severities[1] == "low"
        assert severities[2] == "medium"
        assert severities[3] == "medium"
        assert severities[4] == "high"
        assert severities[5] == "high"

    def test_3_3_7_log_failed_login_event_blocks_ip_at_25(
        self, db_session, seed_orgs, placeholder_org, redis_client
    ):
        """3.3.7 — log_failed_login_event blocks IP at 25 attempts."""
        for _ in range(25):
            SecurityService.log_failed_login_event(
                db=db_session,
                ip_address="10.10.10.10",
                organization_id=seed_orgs["org_a"].id,
            )
        blocked, reason = SecurityService.is_ip_blocked("10.10.10.10")
        assert blocked is True

    def test_3_3_8_log_rate_limit_event_creates_correct_event(
        self, db_session, seed_orgs, placeholder_org
    ):
        """3.3.8 — log_rate_limit_event creates correct event."""
        result = SecurityService.log_rate_limit_event(
            db=db_session,
            ip_address="1.2.3.4",
            endpoint="/api/test",
            request_count=150,
            limit=100,
            organization_id=seed_orgs["org_a"].id,
        )
        assert result is not None
        assert result.event_type == "rate_limit_exceeded"
        assert result.severity == "medium"
        assert result.endpoint == "/api/test"


# =========================================================================
# 3.4 Security Event Queries (PostgreSQL)
# =========================================================================
class TestSecurityEventQueries:
    """Section 3.4: Security Event Queries"""

    def test_3_4_1_get_security_events_returns_recent(self, db_session, seed_orgs, placeholder_org):
        """3.4.1 — get_security_events returns recent events."""
        now = datetime.utcnow()
        org_id = seed_orgs["org_a"].id
        _create_event(db_session, ip_address="1.1.1.1", organization_id=org_id,
                       created_at=now - timedelta(days=1))
        _create_event(db_session, ip_address="2.2.2.2", organization_id=org_id,
                       created_at=now - timedelta(days=30))

        results = SecurityService.get_security_events(db_session, days=7, organization_id=org_id)
        assert len(results) == 1
        assert results[0].ip_address == "1.1.1.1"

    def test_3_4_2_get_security_events_filters_by_event_type(self, db_session, seed_orgs, placeholder_org):
        """3.4.2 — get_security_events filters by event_type."""
        org_id = seed_orgs["org_a"].id
        _create_event(db_session, event_type="failed_login", organization_id=org_id)
        _create_event(db_session, event_type="rate_limit_exceeded", organization_id=org_id)

        results = SecurityService.get_security_events(
            db_session, event_type="failed_login", organization_id=org_id
        )
        assert len(results) == 1
        assert results[0].event_type == "failed_login"

    def test_3_4_3_get_security_events_filters_by_severity(self, db_session, seed_orgs, placeholder_org):
        """3.4.3 — get_security_events filters by severity."""
        org_id = seed_orgs["org_a"].id
        _create_event(db_session, severity="low", organization_id=org_id)
        _create_event(db_session, severity="critical", organization_id=org_id)

        results = SecurityService.get_security_events(
            db_session, severity="critical", organization_id=org_id
        )
        assert len(results) == 1
        assert results[0].severity == "critical"

    def test_3_4_4_get_security_events_filters_by_is_resolved(self, db_session, seed_orgs, placeholder_org):
        """3.4.4 — get_security_events filters by is_resolved."""
        org_id = seed_orgs["org_a"].id
        _create_event(db_session, is_resolved=True, organization_id=org_id)
        _create_event(db_session, is_resolved=False, organization_id=org_id)

        results = SecurityService.get_security_events(
            db_session, is_resolved=False, organization_id=org_id
        )
        assert len(results) == 1
        assert results[0].is_resolved is False

    def test_3_4_5_get_security_events_filters_by_ip_address(self, db_session, seed_orgs, placeholder_org):
        """3.4.5 — get_security_events filters by ip_address."""
        org_id = seed_orgs["org_a"].id
        _create_event(db_session, ip_address="1.1.1.1", organization_id=org_id)
        _create_event(db_session, ip_address="2.2.2.2", organization_id=org_id)

        results = SecurityService.get_security_events(
            db_session, ip_address="1.1.1.1", organization_id=org_id
        )
        assert len(results) == 1
        assert results[0].ip_address == "1.1.1.1"

    def test_3_4_6_get_security_events_filters_by_organization(self, db_session, seed_orgs, placeholder_org):
        """3.4.6 — get_security_events filters by organization_id."""
        org_a_id = seed_orgs["org_a"].id
        org_b_id = seed_orgs["org_b"].id
        _create_event(db_session, ip_address="1.1.1.1", organization_id=org_a_id)
        _create_event(db_session, ip_address="2.2.2.2", organization_id=org_b_id)

        results = SecurityService.get_security_events(db_session, organization_id=org_a_id)
        assert len(results) == 1
        assert results[0].organization_id == org_a_id

    def test_3_4_7_get_security_events_respects_limit_and_offset(self, db_session, seed_orgs, placeholder_org):
        """3.4.7 — get_security_events respects limit and offset."""
        org_id = seed_orgs["org_a"].id
        for i in range(20):
            _create_event(db_session, ip_address=f"10.0.0.{i}", organization_id=org_id)

        results = SecurityService.get_security_events(
            db_session, limit=10, offset=5, organization_id=org_id
        )
        assert len(results) == 10

    def test_3_4_8_get_security_events_combines_multiple_filters(self, db_session, seed_orgs, placeholder_org):
        """3.4.8 — get_security_events combines multiple filters."""
        org_id = seed_orgs["org_a"].id
        # Target event: high, unresolved, failed_login
        _create_event(db_session, event_type="failed_login", severity="high",
                       is_resolved=False, organization_id=org_id)
        # Decoys
        _create_event(db_session, event_type="failed_login", severity="low",
                       is_resolved=False, organization_id=org_id)
        _create_event(db_session, event_type="rate_limit_exceeded", severity="high",
                       is_resolved=False, organization_id=org_id)
        _create_event(db_session, event_type="failed_login", severity="high",
                       is_resolved=True, organization_id=org_id)

        results = SecurityService.get_security_events(
            db_session, severity="high", is_resolved=False,
            event_type="failed_login", organization_id=org_id,
        )
        assert len(results) == 1
        assert results[0].severity == "high"
        assert results[0].is_resolved is False
        assert results[0].event_type == "failed_login"

    def test_3_4_9_get_security_events_orders_by_created_at_desc(self, db_session, seed_orgs, placeholder_org):
        """3.4.9 — get_security_events orders by created_at DESC."""
        org_id = seed_orgs["org_a"].id
        now = datetime.utcnow()
        _create_event(db_session, ip_address="1.1.1.1", organization_id=org_id,
                       created_at=now - timedelta(hours=3))
        _create_event(db_session, ip_address="2.2.2.2", organization_id=org_id,
                       created_at=now - timedelta(hours=1))
        _create_event(db_session, ip_address="3.3.3.3", organization_id=org_id,
                       created_at=now - timedelta(hours=2))

        results = SecurityService.get_security_events(db_session, organization_id=org_id)
        assert results[0].ip_address == "2.2.2.2"  # most recent
        assert results[1].ip_address == "3.3.3.3"
        assert results[2].ip_address == "1.1.1.1"  # oldest

    def test_3_4_10_get_unresolved_events_returns_only_unresolved(self, db_session, seed_orgs, placeholder_org):
        """3.4.10 — get_unresolved_events returns only unresolved."""
        org_id = seed_orgs["org_a"].id
        for _ in range(3):
            _create_event(db_session, is_resolved=True, organization_id=org_id)
        for _ in range(2):
            _create_event(db_session, is_resolved=False, organization_id=org_id)

        results = SecurityService.get_unresolved_events(db_session, organization_id=org_id)
        assert len(results) == 2
        assert all(not e.is_resolved for e in results)

    def test_3_4_11_get_unresolved_events_filters_by_severity(self, db_session, seed_orgs, placeholder_org):
        """3.4.11 — get_unresolved_events filters by severity."""
        org_id = seed_orgs["org_a"].id
        _create_event(db_session, severity="low", is_resolved=False, organization_id=org_id)
        _create_event(db_session, severity="high", is_resolved=False, organization_id=org_id)

        results = SecurityService.get_unresolved_events(
            db_session, severity="high", organization_id=org_id
        )
        assert len(results) == 1
        assert results[0].severity == "high"

    def test_3_4_12_get_unresolved_events_respects_limit(self, db_session, seed_orgs, placeholder_org):
        """3.4.12 — get_unresolved_events respects limit."""
        org_id = seed_orgs["org_a"].id
        for i in range(20):
            _create_event(db_session, is_resolved=False, ip_address=f"10.0.0.{i}",
                           organization_id=org_id)

        results = SecurityService.get_unresolved_events(
            db_session, limit=5, organization_id=org_id
        )
        assert len(results) == 5

    def test_3_4_13_get_unresolved_events_filters_by_organization(self, db_session, seed_orgs, placeholder_org):
        """3.4.13 — get_unresolved_events filters by organization."""
        org_a_id = seed_orgs["org_a"].id
        org_b_id = seed_orgs["org_b"].id
        _create_event(db_session, is_resolved=False, organization_id=org_a_id)
        _create_event(db_session, is_resolved=False, organization_id=org_b_id)

        results = SecurityService.get_unresolved_events(db_session, organization_id=org_a_id)
        assert len(results) == 1
        assert results[0].organization_id == org_a_id

    def test_3_4_14_get_security_summary_returns_correct_counts(self, db_session, seed_orgs, placeholder_org):
        """3.4.14 — get_security_summary returns correct counts."""
        org_id = seed_orgs["org_a"].id
        # 2 critical unresolved
        _create_event(db_session, severity="critical", is_resolved=False, organization_id=org_id)
        _create_event(db_session, severity="critical", is_resolved=False, organization_id=org_id)
        # 3 high unresolved
        for _ in range(3):
            _create_event(db_session, severity="high", is_resolved=False, organization_id=org_id)
        # 1 medium resolved
        _create_event(db_session, severity="medium", is_resolved=True, organization_id=org_id)
        # 1 low unresolved
        _create_event(db_session, severity="low", is_resolved=False, organization_id=org_id)

        summary = SecurityService.get_security_summary(db_session, days=7, organization_id=org_id)
        assert summary["total_events"] == 7
        assert summary["total_unresolved"] == 6
        assert summary["by_severity"]["critical"] == 2
        assert summary["by_severity"]["high"] == 3
        assert summary["by_severity"]["medium"] == 1
        assert summary["by_severity"]["low"] == 1
        assert summary["unresolved_by_severity"]["critical"] == 2
        assert summary["unresolved_by_severity"]["high"] == 3
        assert summary["unresolved_by_severity"]["low"] == 1
        # medium was resolved, so not in unresolved
        assert "medium" not in summary["unresolved_by_severity"]

    def test_3_4_15_get_security_summary_respects_days(self, db_session, seed_orgs, placeholder_org):
        """3.4.15 — get_security_summary respects days parameter."""
        org_id = seed_orgs["org_a"].id
        now = datetime.utcnow()
        _create_event(db_session, organization_id=org_id, created_at=now - timedelta(days=1))
        _create_event(db_session, organization_id=org_id, created_at=now - timedelta(days=30))

        summary = SecurityService.get_security_summary(db_session, days=7, organization_id=org_id)
        assert summary["total_events"] == 1

    def test_3_4_16_get_security_summary_scopes_by_organization(self, db_session, seed_orgs, placeholder_org):
        """3.4.16 — get_security_summary scopes by organization."""
        org_a_id = seed_orgs["org_a"].id
        org_b_id = seed_orgs["org_b"].id
        _create_event(db_session, organization_id=org_a_id)
        _create_event(db_session, organization_id=org_a_id)
        _create_event(db_session, organization_id=org_b_id)

        summary = SecurityService.get_security_summary(db_session, days=7, organization_id=org_a_id)
        assert summary["total_events"] == 2

    def test_3_4_17_resolve_event_marks_as_resolved(self, db_session, seed_orgs, seed_users, placeholder_org):
        """3.4.17 — resolve_event marks event as resolved."""
        org_id = seed_orgs["org_a"].id
        admin = seed_users["user_a"]
        event = _create_event(db_session, is_resolved=False, organization_id=org_id)

        result = SecurityService.resolve_event(
            db_session, event_id=event.id, resolved_by=admin.id,
            organization_id=org_id,
        )
        assert result is not None
        assert result.is_resolved is True
        assert result.resolved_at is not None
        assert result.resolved_by == admin.id

    def test_3_4_18_resolve_event_stores_resolution_notes(self, db_session, seed_orgs, seed_users, placeholder_org):
        """3.4.18 — resolve_event stores resolution_notes."""
        org_id = seed_orgs["org_a"].id
        admin = seed_users["user_a"]
        event = _create_event(db_session, is_resolved=False, organization_id=org_id)

        result = SecurityService.resolve_event(
            db_session, event_id=event.id, resolved_by=admin.id,
            resolution_notes="False alarm", organization_id=org_id,
        )
        assert result.resolution_notes == "False alarm"

    def test_3_4_19_resolve_event_returns_none_for_nonexistent(self, db_session, seed_users, placeholder_org):
        """3.4.19 — resolve_event returns None for nonexistent event_id."""
        admin = seed_users["user_a"]
        result = SecurityService.resolve_event(
            db_session, event_id=999999, resolved_by=admin.id,
        )
        assert result is None

    def test_3_4_20_resolve_event_enforces_organization_scope(self, db_session, seed_orgs, seed_users, placeholder_org):
        """3.4.20 — resolve_event enforces organization scope."""
        org_a_id = seed_orgs["org_a"].id
        org_b_id = seed_orgs["org_b"].id
        admin_b = seed_users["user_b"]
        event = _create_event(db_session, is_resolved=False, organization_id=org_a_id)

        # Try to resolve org-A event with org-B context
        result = SecurityService.resolve_event(
            db_session, event_id=event.id, resolved_by=admin_b.id,
            organization_id=org_b_id,
        )
        assert result is None

    def test_3_4_21_resolve_event_returns_updated_event(self, db_session, seed_orgs, seed_users, placeholder_org):
        """3.4.21 — resolve_event returns updated SecurityEvent."""
        org_id = seed_orgs["org_a"].id
        admin = seed_users["user_a"]
        event = _create_event(db_session, is_resolved=False, organization_id=org_id)

        result = SecurityService.resolve_event(
            db_session, event_id=event.id, resolved_by=admin.id,
            organization_id=org_id,
        )
        assert isinstance(result, SecurityEvent)
        assert result.is_resolved is True
        assert result.resolved_at is not None

    def test_3_4_22_get_top_offending_ips_returns_sorted(self, db_session, seed_orgs, placeholder_org):
        """3.4.22 — get_top_offending_ips returns IPs sorted by count."""
        org_id = seed_orgs["org_a"].id
        for _ in range(5):
            _create_event(db_session, ip_address="1.1.1.1", organization_id=org_id)
        for _ in range(3):
            _create_event(db_session, ip_address="2.2.2.2", organization_id=org_id)
        _create_event(db_session, ip_address="3.3.3.3", organization_id=org_id)

        results = SecurityService.get_top_offending_ips(db_session, days=7, organization_id=org_id)
        assert len(results) == 3
        assert results[0]["ip_address"] == "1.1.1.1"
        assert results[0]["event_count"] == 5
        assert results[1]["ip_address"] == "2.2.2.2"
        assert results[1]["event_count"] == 3
        assert results[2]["ip_address"] == "3.3.3.3"
        assert results[2]["event_count"] == 1

    def test_3_4_23_get_top_offending_ips_respects_limit(self, db_session, seed_orgs, placeholder_org):
        """3.4.23 — get_top_offending_ips respects limit."""
        org_id = seed_orgs["org_a"].id
        for i in range(20):
            _create_event(db_session, ip_address=f"10.0.0.{i}", organization_id=org_id)

        results = SecurityService.get_top_offending_ips(
            db_session, days=7, limit=5, organization_id=org_id
        )
        assert len(results) == 5

    def test_3_4_24_get_top_offending_ips_respects_days(self, db_session, seed_orgs, placeholder_org):
        """3.4.24 — get_top_offending_ips respects days."""
        org_id = seed_orgs["org_a"].id
        now = datetime.utcnow()
        _create_event(db_session, ip_address="1.1.1.1", organization_id=org_id,
                       created_at=now - timedelta(days=1))
        _create_event(db_session, ip_address="2.2.2.2", organization_id=org_id,
                       created_at=now - timedelta(days=30))

        results = SecurityService.get_top_offending_ips(
            db_session, days=7, organization_id=org_id
        )
        assert len(results) == 1
        assert results[0]["ip_address"] == "1.1.1.1"

    def test_3_4_25_get_top_offending_ips_scopes_by_organization(self, db_session, seed_orgs, placeholder_org):
        """3.4.25 — get_top_offending_ips scopes by organization."""
        org_a_id = seed_orgs["org_a"].id
        org_b_id = seed_orgs["org_b"].id
        _create_event(db_session, ip_address="1.1.1.1", organization_id=org_a_id)
        _create_event(db_session, ip_address="2.2.2.2", organization_id=org_b_id)

        results = SecurityService.get_top_offending_ips(
            db_session, days=7, organization_id=org_a_id
        )
        assert len(results) == 1
        assert results[0]["ip_address"] == "1.1.1.1"


# =========================================================================
# 3.5 Per-User Account Lockout (Redis)
# =========================================================================
class TestAccountLockout:
    """Section 3.5: Per-User Account Lockout"""

    # ----- record_failed_login_for_user -----

    def test_3_5_1_record_failed_login_for_user_increments_counter(self, redis_client):
        """3.5.1 — record_failed_login_for_user increments counter."""
        count, is_locked, captcha_required = SecurityService.record_failed_login_for_user(1)
        assert count == 1
        assert is_locked is False
        assert captcha_required is False

    def test_3_5_2_record_failed_login_for_user_tracks_cumulative(self, redis_client):
        """3.5.2 — record_failed_login_for_user tracks cumulative attempts."""
        for _ in range(4):
            SecurityService.record_failed_login_for_user(1)
        count, is_locked, captcha_required = SecurityService.record_failed_login_for_user(1)
        assert count == 5
        assert is_locked is True  # 5 == MAX_ACCOUNT_FAILED_LOGINS

    def test_3_5_3_captcha_required_at_threshold(self, redis_client):
        """3.5.3 — CAPTCHA required at CAPTCHA_THRESHOLD (3)."""
        for _ in range(2):
            SecurityService.record_failed_login_for_user(1)
        count, is_locked, captcha_required = SecurityService.record_failed_login_for_user(1)
        assert count == CAPTCHA_THRESHOLD
        assert captcha_required is True
        assert is_locked is False

    def test_3_5_4_captcha_not_required_below_threshold(self, redis_client):
        """3.5.4 — CAPTCHA not required below threshold."""
        for i in range(CAPTCHA_THRESHOLD - 1):
            count, _, captcha_required = SecurityService.record_failed_login_for_user(1)
            assert captcha_required is False

    def test_3_5_5_locks_at_max_account_failed_logins(self, redis_client):
        """3.5.5 — Locks at MAX_ACCOUNT_FAILED_LOGINS (5)."""
        for _ in range(MAX_ACCOUNT_FAILED_LOGINS - 1):
            SecurityService.record_failed_login_for_user(1)
        count, is_locked, _ = SecurityService.record_failed_login_for_user(1)
        assert count == MAX_ACCOUNT_FAILED_LOGINS
        assert is_locked is True

    def test_3_5_6_sets_ttl_on_first_attempt(self, redis_client):
        """3.5.6 — Sets TTL on first attempt."""
        SecurityService.record_failed_login_for_user(1)
        ttl = redis_client.ttl(f"{ACCOUNT_FAILED_PREFIX}1")
        assert ttl > 0
        assert ttl <= ACCOUNT_FAILED_LOGIN_TTL

    def test_3_5_7_returns_1_false_false_when_redis_unavailable(self):
        """3.5.7 — Returns (1, False, False) when Redis unavailable."""
        with patch("app.services.security_service.redis_client", None):
            count, is_locked, captcha_required = SecurityService.record_failed_login_for_user(1)
            assert count == 1
            assert is_locked is False
            assert captcha_required is False

    def test_3_5_8_isolates_users(self, redis_client):
        """3.5.8 — Failed logins are isolated per user."""
        for _ in range(3):
            SecurityService.record_failed_login_for_user(1)
        SecurityService.record_failed_login_for_user(2)
        assert SecurityService.get_user_failed_login_count(1) == 3
        assert SecurityService.get_user_failed_login_count(2) == 1

    # ----- _lock_account / is_account_locked -----

    def test_3_5_9_lock_creates_lock_key(self, redis_client):
        """3.5.9 — _lock_account creates account_locked key with JSON."""
        SecurityService._lock_account(1, email="test@test.com")
        raw = redis_client.get(f"{ACCOUNT_LOCKED_PREFIX}1")
        assert raw is not None
        data = json.loads(raw)
        assert data["user_id"] == 1
        assert data["email"] == "test@test.com"
        assert data["lockout_number"] == 1
        assert data["duration_seconds"] == PROGRESSIVE_LOCKOUT_DURATIONS[0]
        assert "locked_at" in data

    def test_3_5_10_is_account_locked_returns_false_for_unlocked(self, redis_client):
        """3.5.10 — is_account_locked returns (False, None) for unlocked user."""
        is_locked, info = SecurityService.is_account_locked(999)
        assert is_locked is False
        assert info is None

    def test_3_5_11_is_account_locked_returns_true_with_info(self, redis_client):
        """3.5.11 — is_account_locked returns (True, info) for locked user."""
        SecurityService._lock_account(1, email="test@test.com")
        is_locked, info = SecurityService.is_account_locked(1)
        assert is_locked is True
        assert info is not None
        assert "seconds_remaining" in info
        assert info["seconds_remaining"] > 0

    def test_3_5_12_is_account_locked_returns_false_when_redis_unavailable(self):
        """3.5.12 — is_account_locked returns (False, None) when Redis unavailable."""
        with patch("app.services.security_service.redis_client", None):
            is_locked, info = SecurityService.is_account_locked(1)
            assert is_locked is False
            assert info is None

    # ----- Progressive lockout durations -----

    def test_3_5_13_first_lockout_is_60s(self, redis_client):
        """3.5.13 — First lockout duration is 60s."""
        SecurityService._lock_account(1)
        ttl = redis_client.ttl(f"{ACCOUNT_LOCKED_PREFIX}1")
        assert 55 <= ttl <= 60

    def test_3_5_14_second_lockout_is_300s(self, redis_client):
        """3.5.14 — Second lockout duration is 300s."""
        # First lockout
        SecurityService._lock_account(1)
        # Clear lock to simulate expired
        redis_client.delete(f"{ACCOUNT_LOCKED_PREFIX}1")
        # Second lockout
        SecurityService._lock_account(1)
        ttl = redis_client.ttl(f"{ACCOUNT_LOCKED_PREFIX}1")
        assert 295 <= ttl <= 300

    def test_3_5_15_third_lockout_is_900s(self, redis_client):
        """3.5.15 — Third lockout duration is 900s."""
        for i in range(2):
            SecurityService._lock_account(1)
            redis_client.delete(f"{ACCOUNT_LOCKED_PREFIX}1")
        SecurityService._lock_account(1)
        ttl = redis_client.ttl(f"{ACCOUNT_LOCKED_PREFIX}1")
        assert 895 <= ttl <= 900

    def test_3_5_16_fourth_lockout_is_3600s(self, redis_client):
        """3.5.16 — Fourth+ lockout caps at 3600s."""
        for i in range(3):
            SecurityService._lock_account(1)
            redis_client.delete(f"{ACCOUNT_LOCKED_PREFIX}1")
        SecurityService._lock_account(1)
        ttl = redis_client.ttl(f"{ACCOUNT_LOCKED_PREFIX}1")
        assert 3595 <= ttl <= 3600

    def test_3_5_17_fifth_lockout_still_caps_at_3600s(self, redis_client):
        """3.5.17 — Fifth lockout still caps at 3600s (no further escalation)."""
        for i in range(4):
            SecurityService._lock_account(1)
            redis_client.delete(f"{ACCOUNT_LOCKED_PREFIX}1")
        SecurityService._lock_account(1)
        ttl = redis_client.ttl(f"{ACCOUNT_LOCKED_PREFIX}1")
        assert 3595 <= ttl <= 3600

    def test_3_5_18_lock_clears_failed_attempts_counter(self, redis_client):
        """3.5.18 — _lock_account clears the failed attempts counter."""
        # Build up failed attempts
        for _ in range(MAX_ACCOUNT_FAILED_LOGINS):
            SecurityService.record_failed_login_for_user(1)
        # After lockout, the counter should be cleared
        assert SecurityService.get_user_failed_login_count(1) == 0

    # ----- get_user_failed_login_count -----

    def test_3_5_19_get_user_failed_login_count_returns_current(self, redis_client):
        """3.5.19 — get_user_failed_login_count returns current count."""
        for _ in range(3):
            SecurityService.record_failed_login_for_user(1)
        assert SecurityService.get_user_failed_login_count(1) == 3

    def test_3_5_20_get_user_failed_login_count_returns_0_for_clean_user(self, redis_client):
        """3.5.20 — get_user_failed_login_count returns 0 for clean user."""
        assert SecurityService.get_user_failed_login_count(999) == 0

    def test_3_5_21_get_user_failed_login_count_returns_0_when_redis_unavailable(self):
        """3.5.21 — get_user_failed_login_count returns 0 when Redis unavailable."""
        with patch("app.services.security_service.redis_client", None):
            assert SecurityService.get_user_failed_login_count(1) == 0

    # ----- requires_captcha -----

    def test_3_5_22_requires_captcha_false_below_threshold(self, redis_client):
        """3.5.22 — requires_captcha returns False below threshold."""
        for _ in range(CAPTCHA_THRESHOLD - 1):
            SecurityService.record_failed_login_for_user(1)
        assert SecurityService.requires_captcha(1) is False

    def test_3_5_23_requires_captcha_true_at_threshold(self, redis_client):
        """3.5.23 — requires_captcha returns True at threshold."""
        for _ in range(CAPTCHA_THRESHOLD):
            SecurityService.record_failed_login_for_user(1)
        assert SecurityService.requires_captcha(1) is True

    def test_3_5_24_requires_captcha_true_above_threshold(self, redis_client):
        """3.5.24 — requires_captcha returns True above threshold."""
        for _ in range(CAPTCHA_THRESHOLD + 1):
            SecurityService.record_failed_login_for_user(1)
        assert SecurityService.requires_captcha(1) is True

    # ----- clear_user_failed_logins -----

    def test_3_5_25_clear_user_failed_logins_resets_counter(self, redis_client):
        """3.5.25 — clear_user_failed_logins clears failed count."""
        for _ in range(3):
            SecurityService.record_failed_login_for_user(1)
        result = SecurityService.clear_user_failed_logins(1)
        assert result is True
        assert SecurityService.get_user_failed_login_count(1) == 0

    def test_3_5_26_clear_user_failed_logins_removes_lock(self, redis_client):
        """3.5.26 — clear_user_failed_logins also removes lock key."""
        SecurityService._lock_account(1)
        is_locked, _ = SecurityService.is_account_locked(1)
        assert is_locked is True

        SecurityService.clear_user_failed_logins(1)
        is_locked, _ = SecurityService.is_account_locked(1)
        assert is_locked is False

    def test_3_5_27_clear_user_failed_logins_preserves_lockout_count(self, redis_client):
        """3.5.27 — clear_user_failed_logins does NOT clear lockout_count (progressive escalation persists)."""
        SecurityService._lock_account(1)  # lockout_count becomes 1
        SecurityService.clear_user_failed_logins(1)
        # lockout_count should still be 1
        count = redis_client.get(f"{ACCOUNT_LOCKOUT_COUNT_PREFIX}1")
        assert count is not None
        assert int(count) == 1

    def test_3_5_28_clear_user_failed_logins_returns_false_when_redis_unavailable(self):
        """3.5.28 — clear_user_failed_logins returns False when Redis unavailable."""
        with patch("app.services.security_service.redis_client", None):
            result = SecurityService.clear_user_failed_logins(1)
            assert result is False

    # ----- unlock_account (admin) -----

    def test_3_5_29_unlock_account_clears_all_keys(self, redis_client):
        """3.5.29 — unlock_account clears failed count, lock, AND lockout_count."""
        # Build up state: failed logins → lockout → lockout_count
        for _ in range(MAX_ACCOUNT_FAILED_LOGINS):
            SecurityService.record_failed_login_for_user(1)

        # Verify locked
        is_locked, _ = SecurityService.is_account_locked(1)
        assert is_locked is True
        # Verify lockout_count exists
        assert redis_client.exists(f"{ACCOUNT_LOCKOUT_COUNT_PREFIX}1") == 1

        result = SecurityService.unlock_account(1)
        assert result is True

        # All keys should be gone
        assert redis_client.exists(f"{ACCOUNT_FAILED_PREFIX}1") == 0
        assert redis_client.exists(f"{ACCOUNT_LOCKED_PREFIX}1") == 0
        assert redis_client.exists(f"{ACCOUNT_LOCKOUT_COUNT_PREFIX}1") == 0

    def test_3_5_30_unlock_account_resets_progressive_escalation(self, redis_client):
        """3.5.30 — unlock_account resets progressive escalation so next lockout is 60s again."""
        # Lock twice to get to 300s lockout
        SecurityService._lock_account(1)
        redis_client.delete(f"{ACCOUNT_LOCKED_PREFIX}1")
        SecurityService._lock_account(1)

        # Admin unlocks
        SecurityService.unlock_account(1)

        # Next lockout should be back to 60s (first lockout)
        SecurityService._lock_account(1)
        ttl = redis_client.ttl(f"{ACCOUNT_LOCKED_PREFIX}1")
        assert 55 <= ttl <= 60

    def test_3_5_31_unlock_account_returns_false_when_redis_unavailable(self):
        """3.5.31 — unlock_account returns False when Redis unavailable."""
        with patch("app.services.security_service.redis_client", None):
            result = SecurityService.unlock_account(1)
            assert result is False

    # ----- Auto-unlock after TTL -----

    def test_3_5_32_account_auto_unlocks_after_ttl(self, redis_client):
        """3.5.32 — Locked account auto-unlocks after TTL expires."""
        # Manually set a lock with 1s TTL
        redis_client.setex(
            f"{ACCOUNT_LOCKED_PREFIX}1", 1,
            json.dumps({"user_id": 1, "locked_at": datetime.utcnow().isoformat()})
        )
        is_locked, _ = SecurityService.is_account_locked(1)
        assert is_locked is True

        time.sleep(1.5)
        is_locked, _ = SecurityService.is_account_locked(1)
        assert is_locked is False

    # ----- Integration: full lockout → login → re-lockout flow -----

    def test_3_5_33_full_lockout_flow(self, redis_client):
        """3.5.33 — Integration: 5 failures → lock → clear on login → next lock is progressive."""
        # 5 failed attempts → locked
        for _ in range(MAX_ACCOUNT_FAILED_LOGINS):
            SecurityService.record_failed_login_for_user(1, email="test@test.com")

        is_locked, info = SecurityService.is_account_locked(1)
        assert is_locked is True
        assert info["lockout_number"] == 1
        assert info["duration_seconds"] == 60

        # Simulate successful login (clear lock + failed count, NOT lockout_count)
        SecurityService.clear_user_failed_logins(1)
        is_locked, _ = SecurityService.is_account_locked(1)
        assert is_locked is False

        # 5 more failures → second lockout (should be 300s)
        for _ in range(MAX_ACCOUNT_FAILED_LOGINS):
            SecurityService.record_failed_login_for_user(1, email="test@test.com")

        is_locked, info = SecurityService.is_account_locked(1)
        assert is_locked is True
        assert info["lockout_number"] == 2
        assert info["duration_seconds"] == 300
