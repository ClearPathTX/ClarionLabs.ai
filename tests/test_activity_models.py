"""
Test Suite 1: Database Models — UserActivity
Tests from activity.md Section 1.1
"""
from datetime import datetime, timezone
from sqlalchemy import text
from app.models.activity_models import (
    UserActivity, SecurityEvent, EventSeverity, SecurityEventType,
)
from app.models.sqlalchemy_models import Organization


class TestUserActivityModel:
    """Section 1.1: UserActivity Model (user_activities table)"""

    def test_1_1_1_create_basic_record(self, db_session, seed_orgs):
        """1.1.1 — Create a basic UserActivity record.

        Insert a record with required fields: endpoint="/test", method="GET",
        organization_id=<org_id>.

        Expected: Record created with auto-incremented BigInteger id,
        created_at auto-populated to current UTC time.
        """
        org_a = seed_orgs["org_a"]

        activity = UserActivity(
            endpoint="/test",
            method="GET",
            organization_id=org_a.id,
        )
        db_session.add(activity)
        db_session.commit()

        # Verify auto-incremented id
        assert activity.id is not None
        assert isinstance(activity.id, int)
        assert activity.id > 0

        # Verify created_at auto-populated
        assert activity.created_at is not None
        assert isinstance(activity.created_at, datetime)

        # Verify the fields we set
        assert activity.endpoint == "/test"
        assert activity.method == "GET"
        assert activity.organization_id == org_a.id

    def test_1_1_2_all_nullable_fields_accept_null(self, db_session, seed_orgs):
        """1.1.2 — All nullable fields accept NULL.

        Insert record with only endpoint and method; leave user_id, status_code,
        response_time_ms, ip_address, user_agent, resource_type, resource_id,
        extra_data as NULL.

        Expected: Record created successfully; all nullable columns store NULL.
        """
        activity = UserActivity(
            endpoint="/test",
            method="GET",
            organization_id=seed_orgs["org_a"].id,
        )
        db_session.add(activity)
        db_session.commit()

        assert activity.id is not None
        assert activity.user_id is None
        assert activity.status_code is None
        assert activity.response_time_ms is None
        assert activity.ip_address is None
        assert activity.user_agent is None
        assert activity.resource_type is None
        assert activity.resource_id is None
        assert activity.extra_data is None

    def test_1_1_3_user_id_foreign_key(self, db_session, seed_orgs, seed_users):
        """1.1.3 — user_id foreign key references users table.

        Insert record with user_id pointing to a valid user.

        Expected: Record created; user relationship accessible.
        """
        user_a = seed_users["user_a"]

        activity = UserActivity(
            endpoint="/test",
            method="GET",
            organization_id=seed_orgs["org_a"].id,
            user_id=user_a.id,
        )
        db_session.add(activity)
        db_session.commit()

        assert activity.user_id == user_a.id
        assert activity.user is not None
        assert activity.user.id == user_a.id
        assert activity.user.email == "admin-a@orgalpha.com"

    def test_1_1_4_user_id_cascade_delete(self, db_session, seed_orgs, seed_users):
        """1.1.4 — user_id cascade delete.

        Delete the user referenced by a UserActivity record.

        Expected: All UserActivity records for that user are cascade-deleted.
        """
        user_a = seed_users["user_a"]
        user_a_id = user_a.id  # capture before deletion

        # Ensure FK enforcement is on (conftest cleanup toggles it)
        db_session.execute(text("PRAGMA foreign_keys=ON"))

        # Create two activities for user_a
        for endpoint in ["/test1", "/test2"]:
            db_session.add(UserActivity(
                endpoint=endpoint,
                method="GET",
                organization_id=seed_orgs["org_a"].id,
                user_id=user_a_id,
            ))
        db_session.commit()

        # Verify both exist
        count_before = db_session.query(UserActivity).filter(
            UserActivity.user_id == user_a_id
        ).count()
        assert count_before == 2

        # Delete the user via raw SQL to avoid ORM loading
        # unregistered relationships (e.g. prospector_custom_columns).
        # The CASCADE is enforced at the DB/FK level, which is what we're testing.
        db_session.execute(text("DELETE FROM users WHERE id = :uid"), {"uid": user_a_id})
        db_session.commit()

        # Clear ORM cache so the next query hits the DB directly
        db_session.expire_all()

        # Verify cascade: activities for that user are gone
        count_after = db_session.execute(text(
            "SELECT COUNT(*) FROM user_activities WHERE user_id = :uid"
        ), {"uid": user_a_id}).scalar()
        assert count_after == 0

    def test_1_1_5_organization_id_foreign_key(self, db_session, seed_orgs):
        """1.1.5 — organization_id foreign key references organizations table.

        Insert record with valid organization_id.

        Expected: Record created with org association.
        """
        org_a = seed_orgs["org_a"]

        activity = UserActivity(
            endpoint="/test",
            method="GET",
            organization_id=org_a.id,
        )
        db_session.add(activity)
        db_session.commit()

        assert activity.organization_id == org_a.id

    def test_1_1_6_organization_id_defaults_to_placeholder(self, db_session):
        """1.1.6 — organization_id defaults to placeholder.

        Insert record without specifying organization_id.

        Expected: Defaults to '00000000-0000-4000-a000-000000000001'.
        """
        placeholder_org_id = "00000000-0000-4000-a000-000000000001"

        # Create the placeholder org via ORM so the FK is satisfied
        placeholder_org = Organization(
            id=placeholder_org_id,
            name="Default",
            slug="default",
            industry="other",
            status="active",
        )
        db_session.add(placeholder_org)
        db_session.commit()

        # Insert via raw SQL omitting organization_id to trigger server_default
        db_session.execute(text(
            "INSERT INTO user_activities (endpoint, method, created_at) "
            "VALUES (:endpoint, :method, :created_at)"
        ), {"endpoint": "/test", "method": "GET", "created_at": datetime.utcnow().isoformat()})
        db_session.commit()

        row = db_session.execute(text(
            "SELECT organization_id FROM user_activities ORDER BY id DESC LIMIT 1"
        )).fetchone()
        assert row[0] == placeholder_org_id

    def test_1_1_7_endpoint_max_length_255(self, db_session, seed_orgs):
        """1.1.7 — endpoint field max length 255.

        Insert record with endpoint of exactly 255 characters.

        Expected: Record created successfully.
        """
        long_endpoint = "/" + "a" * 254  # exactly 255 chars
        activity = UserActivity(
            endpoint=long_endpoint,
            method="GET",
            organization_id=seed_orgs["org_a"].id,
        )
        db_session.add(activity)
        db_session.commit()

        assert activity.id is not None
        assert activity.endpoint == long_endpoint
        assert len(activity.endpoint) == 255

    def test_1_1_9_method_accepts_valid_http_methods(self, db_session, seed_orgs):
        """1.1.9 — method field accepts valid HTTP methods.

        Insert records with method = each of GET, POST, PUT, DELETE, PATCH.

        Expected: All records created successfully.
        """
        methods = ["GET", "POST", "PUT", "DELETE", "PATCH"]
        for method in methods:
            activity = UserActivity(
                endpoint="/test",
                method=method,
                organization_id=seed_orgs["org_a"].id,
            )
            db_session.add(activity)
        db_session.commit()

        count = db_session.query(UserActivity).filter(
            UserActivity.organization_id == seed_orgs["org_a"].id
        ).count()
        assert count == len(methods)

    def test_1_1_10_method_max_length_10(self, db_session, seed_orgs):
        """1.1.10 — method field max length 10.

        Insert record with method = "GETTTTTTTT" (10 chars).

        Expected: Record created.
        """
        ten_char_method = "GETTTTTTTT"
        assert len(ten_char_method) == 10

        activity = UserActivity(
            endpoint="/test",
            method=ten_char_method,
            organization_id=seed_orgs["org_a"].id,
        )
        db_session.add(activity)
        db_session.commit()

        assert activity.id is not None
        assert activity.method == ten_char_method

    def test_1_1_11_ip_address_supports_ipv6(self, db_session, seed_orgs):
        """1.1.11 — ip_address supports IPv6 (max 45 chars).

        Insert record with full IPv6 address.

        Expected: Record created; full IPv6 stored.
        """
        ipv6 = "2001:0db8:85a3:0000:0000:8a2e:0370:7334"
        activity = UserActivity(
            endpoint="/test",
            method="GET",
            organization_id=seed_orgs["org_a"].id,
            ip_address=ipv6,
        )
        db_session.add(activity)
        db_session.commit()

        assert activity.ip_address == ipv6
        assert len(activity.ip_address) <= 45

    def test_1_1_13_extra_data_stores_valid_jsonb(self, db_session, seed_orgs):
        """1.1.13 — extra_data stores valid JSONB.

        Insert record with extra_data={"key": "value", "nested": {"a": 1}}.

        Expected: JSONB stored and retrievable as Python dict.
        """
        data = {"key": "value", "nested": {"a": 1}}
        activity = UserActivity(
            endpoint="/test",
            method="GET",
            organization_id=seed_orgs["org_a"].id,
            extra_data=data,
        )
        db_session.add(activity)
        db_session.commit()

        # Re-fetch to ensure it round-trips through the DB
        db_session.expire(activity)
        assert activity.extra_data == data
        assert activity.extra_data["nested"]["a"] == 1

    def test_1_1_14_resource_type_accepts_expected_values(self, db_session, seed_orgs):
        """1.1.14 — resource_type accepts expected values.

        Insert records with resource_type = each of 'conversation', 'campaign',
        'lead', 'task', 'website', 'recommendation'.

        Expected: All records created.
        """
        resource_types = ["conversation", "campaign", "lead", "task", "website", "recommendation"]
        for rt in resource_types:
            db_session.add(UserActivity(
                endpoint="/test",
                method="GET",
                organization_id=seed_orgs["org_a"].id,
                resource_type=rt,
            ))
        db_session.commit()

        for rt in resource_types:
            count = db_session.query(UserActivity).filter(
                UserActivity.resource_type == rt
            ).count()
            assert count >= 1, f"resource_type '{rt}' not found"

    def test_1_1_15_to_dict_returns_correct_format(self, db_session, seed_orgs, seed_users):
        """1.1.15 — to_dict() method returns correct format.

        Call to_dict() on a UserActivity instance.

        Expected: Returns dict with keys: id, user_id, endpoint, method,
        status_code, response_time_ms, ip_address, resource_type, resource_id,
        created_at (ISO format string).
        """
        activity = UserActivity(
            endpoint="/test",
            method="POST",
            organization_id=seed_orgs["org_a"].id,
            user_id=seed_users["user_a"].id,
            status_code=200,
            response_time_ms=42,
            ip_address="1.2.3.4",
            resource_type="conversation",
            resource_id="123",
        )
        db_session.add(activity)
        db_session.commit()

        result = activity.to_dict()

        expected_keys = {
            "id", "user_id", "endpoint", "method", "status_code",
            "response_time_ms", "ip_address", "resource_type",
            "resource_id", "created_at",
        }
        assert set(result.keys()) == expected_keys
        assert result["endpoint"] == "/test"
        assert result["method"] == "POST"
        assert result["status_code"] == 200
        assert result["response_time_ms"] == 42
        assert result["ip_address"] == "1.2.3.4"
        assert result["resource_type"] == "conversation"
        assert result["resource_id"] == "123"
        # created_at should be an ISO format string
        assert isinstance(result["created_at"], str)
        datetime.fromisoformat(result["created_at"])  # should not raise


class TestSecurityEventModel:
    """Section 1.2: SecurityEvent Model (security_events table)"""

    def test_1_2_1_create_basic_record(self, db_session, seed_orgs):
        """1.2.1 — Create a basic SecurityEvent record."""
        event = SecurityEvent(
            event_type="failed_login",
            severity="low",
            ip_address="1.2.3.4",
            organization_id=seed_orgs["org_a"].id,
        )
        db_session.add(event)
        db_session.commit()

        assert event.id is not None
        assert isinstance(event.id, int)
        assert event.is_resolved is False
        assert event.created_at is not None

    def test_1_2_2_all_nullable_fields_accept_null(self, db_session, seed_orgs):
        """1.2.2 — All nullable fields accept NULL."""
        event = SecurityEvent(
            event_type="failed_login",
            severity="low",
            ip_address="1.2.3.4",
            organization_id=seed_orgs["org_a"].id,
        )
        db_session.add(event)
        db_session.commit()

        assert event.user_id is None
        assert event.user_agent is None
        assert event.endpoint is None
        assert event.description is None
        assert event.event_metadata is None
        assert event.resolved_at is None
        assert event.resolved_by is None
        assert event.resolution_notes is None

    def test_1_2_3_user_id_set_null_on_delete(self, db_session, seed_orgs, seed_users):
        """1.2.3 — user_id SET NULL on delete."""
        user_a = seed_users["user_a"]
        user_a_id = user_a.id

        event = SecurityEvent(
            event_type="failed_login",
            severity="low",
            ip_address="1.2.3.4",
            organization_id=seed_orgs["org_a"].id,
            user_id=user_a_id,
        )
        db_session.add(event)
        db_session.commit()
        event_id = event.id

        # Ensure FK enforcement is on
        db_session.execute(text("PRAGMA foreign_keys=ON"))

        # Delete user via raw SQL
        db_session.execute(text("DELETE FROM users WHERE id = :uid"), {"uid": user_a_id})
        db_session.commit()
        db_session.expire_all()

        # Event should still exist with user_id set to NULL
        row = db_session.execute(text(
            "SELECT user_id FROM security_events WHERE id = :eid"
        ), {"eid": event_id}).fetchone()
        assert row is not None
        assert row[0] is None

    def test_1_2_5_organization_id_defaults_to_placeholder(self, db_session):
        """1.2.5 — organization_id defaults to placeholder."""
        placeholder_org_id = "00000000-0000-4000-a000-000000000001"

        placeholder_org = Organization(
            id=placeholder_org_id, name="Default", slug="default",
            industry="other", status="active",
        )
        db_session.add(placeholder_org)
        db_session.commit()

        db_session.execute(text(
            "INSERT INTO security_events (event_type, severity, ip_address, is_resolved, created_at) "
            "VALUES (:et, :sev, :ip, 0, :ts)"
        ), {"et": "failed_login", "sev": "low", "ip": "1.2.3.4",
            "ts": datetime.utcnow().isoformat()})
        db_session.commit()

        row = db_session.execute(text(
            "SELECT organization_id FROM security_events ORDER BY id DESC LIMIT 1"
        )).fetchone()
        assert row[0] == placeholder_org_id

    def test_1_2_9_is_resolved_defaults_to_false(self, db_session, seed_orgs):
        """1.2.9 — is_resolved defaults to False."""
        event = SecurityEvent(
            event_type="failed_login",
            severity="low",
            ip_address="1.2.3.4",
            organization_id=seed_orgs["org_a"].id,
        )
        db_session.add(event)
        db_session.commit()

        assert event.is_resolved is False

    def test_1_2_10_resolution_fields_update_together(self, db_session, seed_orgs, seed_users):
        """1.2.10 — Resolution fields update together."""
        admin = seed_users["user_a"]
        event = SecurityEvent(
            event_type="failed_login",
            severity="low",
            ip_address="1.2.3.4",
            organization_id=seed_orgs["org_a"].id,
        )
        db_session.add(event)
        db_session.commit()

        now = datetime.utcnow()
        event.is_resolved = True
        event.resolved_at = now
        event.resolved_by = admin.id
        event.resolution_notes = "Fixed"
        db_session.commit()

        assert event.is_resolved is True
        assert event.resolved_at == now
        assert event.resolved_by == admin.id
        assert event.resolution_notes == "Fixed"

    def test_1_2_11_event_metadata_stores_valid_jsonb(self, db_session, seed_orgs):
        """1.2.11 — event_metadata stores valid JSONB."""
        metadata = {"email": "test@test.com", "attempt_count": 3}
        event = SecurityEvent(
            event_type="failed_login",
            severity="low",
            ip_address="1.2.3.4",
            organization_id=seed_orgs["org_a"].id,
            event_metadata=metadata,
        )
        db_session.add(event)
        db_session.commit()

        db_session.expire(event)
        assert event.event_metadata == metadata

    def test_1_2_12_to_dict_returns_correct_format(self, db_session, seed_orgs):
        """1.2.12 — to_dict() method returns correct format."""
        event = SecurityEvent(
            event_type="failed_login",
            severity="high",
            ip_address="1.2.3.4",
            organization_id=seed_orgs["org_a"].id,
            user_agent="Mozilla/5.0",
            endpoint="/auth/login",
            description="Failed login attempt",
            event_metadata={"email": "a@b.com"},
        )
        db_session.add(event)
        db_session.commit()

        result = event.to_dict()

        expected_keys = {
            "id", "user_id", "event_type", "severity", "ip_address",
            "user_agent", "endpoint", "description", "metadata",
            "is_resolved", "resolved_at", "resolved_by",
            "resolution_notes", "created_at",
        }
        assert set(result.keys()) == expected_keys
        assert result["event_type"] == "failed_login"
        assert result["severity"] == "high"
        assert result["ip_address"] == "1.2.3.4"
        assert result["metadata"] == {"email": "a@b.com"}
        assert result["is_resolved"] is False
        assert result["resolved_at"] is None
        assert isinstance(result["created_at"], str)

    def test_1_2_15_user_relationship_works(self, db_session, seed_orgs, seed_users):
        """1.2.15 — user relationship works."""
        user_a = seed_users["user_a"]
        event = SecurityEvent(
            event_type="failed_login",
            severity="low",
            ip_address="1.2.3.4",
            organization_id=seed_orgs["org_a"].id,
            user_id=user_a.id,
        )
        db_session.add(event)
        db_session.commit()

        assert event.user is not None
        assert event.user.id == user_a.id

    def test_1_2_16_resolver_relationship_works(self, db_session, seed_orgs, seed_users):
        """1.2.16 — resolver relationship works."""
        admin = seed_users["user_a"]
        event = SecurityEvent(
            event_type="failed_login",
            severity="low",
            ip_address="1.2.3.4",
            organization_id=seed_orgs["org_a"].id,
            is_resolved=True,
            resolved_by=admin.id,
            resolved_at=datetime.utcnow(),
        )
        db_session.add(event)
        db_session.commit()

        assert event.resolver is not None
        assert event.resolver.id == admin.id


class TestEnums:
    """Section 1.3 & 1.4: EventSeverity and SecurityEventType Enums"""

    def test_1_3_1_all_severity_values_exist(self):
        """1.3.1 — All severity values exist."""
        assert EventSeverity.LOW.value == "low"
        assert EventSeverity.MEDIUM.value == "medium"
        assert EventSeverity.HIGH.value == "high"
        assert EventSeverity.CRITICAL.value == "critical"

    def test_1_3_2_enum_is_string_based(self):
        """1.3.2 — Enum is string-based."""
        assert isinstance(EventSeverity.LOW, str)

    def test_1_4_1_all_event_types_exist(self):
        """1.4.1 — All event types exist."""
        expected = [
            "FAILED_LOGIN", "RATE_LIMIT_EXCEEDED", "SUSPICIOUS_ACTIVITY",
            "NEW_IP_ADDRESS", "BULK_EXPORT", "ADMIN_ACTION",
            "UNUSUAL_HOURS", "ACCOUNT_LOCKED",
        ]
        for name in expected:
            assert hasattr(SecurityEventType, name), f"Missing {name}"

    def test_1_4_2_enum_values_are_lowercase_snake_case(self):
        """1.4.2 — Enum values are lowercase snake_case."""
        expected = {
            "FAILED_LOGIN": "failed_login",
            "RATE_LIMIT_EXCEEDED": "rate_limit_exceeded",
            "SUSPICIOUS_ACTIVITY": "suspicious_activity",
            "NEW_IP_ADDRESS": "new_ip_address",
            "BULK_EXPORT": "bulk_export",
            "ADMIN_ACTION": "admin_action",
            "UNUSUAL_HOURS": "unusual_hours",
            "ACCOUNT_LOCKED": "account_locked",
        }
        for name, value in expected.items():
            assert getattr(SecurityEventType, name).value == value


class TestFactoryMethods:
    """Section 1.5: Factory Methods"""

    def test_1_5_1_create_failed_login_severity_low(self):
        """1.5.1 — severity LOW for attempts 1-2."""
        event = SecurityEvent.create_failed_login(ip_address="1.2.3.4", attempt_count=1)
        assert event.severity == "low"
        assert event.event_type == "failed_login"
        assert event.endpoint == "/auth/login"

    def test_1_5_2_create_failed_login_severity_medium(self):
        """1.5.2 — severity MEDIUM for attempts 3-4."""
        event = SecurityEvent.create_failed_login(ip_address="1.2.3.4", attempt_count=3)
        assert event.severity == "medium"

    def test_1_5_3_create_failed_login_severity_high_5(self):
        """1.5.3 — severity HIGH for attempts 5+."""
        event = SecurityEvent.create_failed_login(ip_address="1.2.3.4", attempt_count=5)
        assert event.severity == "high"

    def test_1_5_4_create_failed_login_severity_high_10(self):
        """1.5.4 — severity HIGH for attempts 10+."""
        event = SecurityEvent.create_failed_login(ip_address="1.2.3.4", attempt_count=10)
        assert event.severity == "high"

    def test_1_5_5_description_includes_attempt_count(self):
        """1.5.5 — description includes attempt count."""
        event = SecurityEvent.create_failed_login(ip_address="1.2.3.4", attempt_count=3)
        assert "Failed login attempt #3" in event.description

    def test_1_5_6_description_includes_email(self):
        """1.5.6 — description includes email if provided."""
        event = SecurityEvent.create_failed_login(
            ip_address="1.2.3.4", email="user@test.com"
        )
        assert "for user@test.com" in event.description

    def test_1_5_7_description_without_email(self):
        """1.5.7 — description without email."""
        event = SecurityEvent.create_failed_login(ip_address="1.2.3.4", attempt_count=1)
        assert event.description == "Failed login attempt #1"
        assert "for" not in event.description

    def test_1_5_8_metadata_stores_email_and_attempt_count(self):
        """1.5.8 — metadata stores email and attempt_count."""
        event = SecurityEvent.create_failed_login(
            ip_address="1.2.3.4", email="a@b.com", attempt_count=4
        )
        assert event.event_metadata == {"email": "a@b.com", "attempt_count": 4}

    def test_1_5_9_accepts_organization_id(self):
        """1.5.9 — accepts organization_id."""
        event = SecurityEvent.create_failed_login(
            ip_address="1.2.3.4", organization_id="org-123"
        )
        assert event.organization_id == "org-123"

    def test_1_5_10_create_rate_limit_correct_fields(self):
        """1.5.10 — create_rate_limit correct fields."""
        event = SecurityEvent.create_rate_limit(
            ip_address="1.2.3.4", endpoint="/api/test",
            request_count=150, limit=100,
        )
        assert event.event_type == "rate_limit_exceeded"
        assert event.severity == "medium"
        assert event.endpoint == "/api/test"

    def test_1_5_11_create_rate_limit_description_format(self):
        """1.5.11 — create_rate_limit description format."""
        event = SecurityEvent.create_rate_limit(
            ip_address="1.2.3.4", endpoint="/api/test",
            request_count=150, limit=100,
        )
        assert event.description == "Rate limit exceeded: 150 requests (limit: 100)"

    def test_1_5_12_create_rate_limit_metadata(self):
        """1.5.12 — create_rate_limit metadata stores counts."""
        event = SecurityEvent.create_rate_limit(
            ip_address="1.2.3.4", endpoint="/api/test",
            request_count=150, limit=100,
        )
        assert event.event_metadata == {"request_count": 150, "limit": 100}
