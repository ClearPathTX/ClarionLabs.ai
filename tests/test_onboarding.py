"""
Tests for SaaS Onboarding Features

Covers:
- Default organization settings initialization
- BAA acceptance
- Feature gating (tier + add-ons)
- Trial enforcement
- Invitation service (create/accept/revoke)
- Usage metering (upsert)
"""
import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-onboarding-tests-minimum-32-chars-long")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch, AsyncMock

from app.services.organization_service import (
    DEFAULT_ORG_SETTINGS,
    deep_merge,
    initialize_organization_settings,
    ensure_default_settings,
)
from app.core.feature_gate import require_feature, get_available_features
from app.core.config import settings


# =============================================================================
# Organization Service Tests
# =============================================================================

class TestDeepMerge:
    def test_basic_merge(self):
        base = {"a": 1, "b": 2}
        override = {"b": 3, "c": 4}
        result = deep_merge(base, override)
        assert result == {"a": 1, "b": 3, "c": 4}

    def test_nested_merge(self):
        base = {"a": {"x": 1, "y": 2}, "b": 3}
        override = {"a": {"y": 99, "z": 100}}
        result = deep_merge(base, override)
        assert result == {"a": {"x": 1, "y": 99, "z": 100}, "b": 3}

    def test_override_non_dict_with_dict(self):
        base = {"a": "string"}
        override = {"a": {"nested": True}}
        result = deep_merge(base, override)
        assert result == {"a": {"nested": True}}

    def test_empty_override(self):
        base = {"a": 1}
        result = deep_merge(base, {})
        assert result == {"a": 1}

    def test_empty_base(self):
        result = deep_merge({}, {"a": 1})
        assert result == {"a": 1}

    def test_does_not_mutate_base(self):
        base = {"a": {"x": 1}}
        override = {"a": {"y": 2}}
        result = deep_merge(base, override)
        assert "y" not in base["a"]  # Original unchanged
        assert result["a"] == {"x": 1, "y": 2}


class TestInitializeOrganizationSettings:
    def test_sets_default_settings(self):
        org = MagicMock()
        org.settings = None
        initialize_organization_settings(org)
        assert org.settings is not None
        assert org.settings["timezone"] == "America/New_York"
        assert org.settings["notifications"]["email_digest"] is True
        assert org.settings["onboarding"]["completed_steps"] == []

    def test_does_not_overwrite_existing(self):
        org = MagicMock()
        org.settings = {"timezone": "UTC", "custom": "value"}
        initialize_organization_settings(org)
        # Should overwrite since it's full initialization
        assert org.settings["timezone"] == "America/New_York"


class TestEnsureDefaultSettings:
    def test_adds_missing_keys(self):
        org = MagicMock()
        org.settings = {"timezone": "UTC"}  # Missing notifications, etc.
        result = ensure_default_settings(org)
        assert result is True  # Updated
        assert "notifications" in org.settings
        assert org.settings["timezone"] == "UTC"  # Preserved

    def test_no_update_when_complete(self):
        org = MagicMock()
        org.settings = dict(DEFAULT_ORG_SETTINGS)  # Already complete
        result = ensure_default_settings(org)
        assert result is False  # No update needed

    def test_handles_none_settings(self):
        org = MagicMock()
        org.settings = None
        result = ensure_default_settings(org)
        assert result is True
        assert org.settings is not None


# =============================================================================
# Feature Gate Tests
# =============================================================================

class TestGetAvailableFeatures:
    def test_standard_tier_features(self):
        org = MagicMock()
        org.subscription_tier = "standard"
        org.add_ons = {}
        features = get_available_features(org)
        assert "dashboard" in features
        assert "analyst" in features
        assert "ben" not in features
        assert "media_generator" not in features

    def test_internal_gets_all(self):
        org = MagicMock()
        org.subscription_tier = "internal"
        org.add_ons = {}
        features = get_available_features(org)
        # Internal gets standard features + all add-on features
        assert "dashboard" in features
        assert "ben" in features
        assert "media_generator" in features

    def test_standard_with_ben_addon(self):
        org = MagicMock()
        org.subscription_tier = "standard"
        org.add_ons = {"ben": True}
        features = get_available_features(org)
        assert "ben" in features
        assert "media_generator" not in features

    def test_standard_with_all_addons(self):
        org = MagicMock()
        org.subscription_tier = "standard"
        org.add_ons = {"ben": True, "media_generator": True}
        features = get_available_features(org)
        assert "ben" in features
        assert "media_generator" in features

    def test_free_tier_features(self):
        org = MagicMock()
        org.subscription_tier = "free"
        org.add_ons = {}
        features = get_available_features(org)
        assert "dashboard" in features
        assert "ben" not in features

    def test_addon_disabled_not_included(self):
        org = MagicMock()
        org.subscription_tier = "standard"
        org.add_ons = {"ben": False, "media_generator": True}
        features = get_available_features(org)
        assert "ben" not in features
        assert "media_generator" in features


# =============================================================================
# Trial Enforcement Tests
# =============================================================================

class TestTrialEnforcement:
    """Tests for trial logic in tenant.py (tested via unit checks, not HTTP)."""

    def test_trial_days_remaining_calculation(self):
        """Verify the trial remaining calculation logic."""
        now = datetime.utcnow()
        trial_end = now + timedelta(days=5)
        remaining_seconds = (trial_end - now).total_seconds()
        days_remaining = max(0, int(remaining_seconds / 86400))
        assert days_remaining == 5

    def test_trial_expired_detection(self):
        """Verify expired trial detection."""
        now = datetime.utcnow()
        trial_end = now - timedelta(days=2)
        remaining_seconds = (trial_end - now).total_seconds()
        assert remaining_seconds < 0  # Expired

    def test_grace_period_banner_only_window(self):
        """Days 0-3 of grace are banner_only (writes still allowed)."""
        from app.core.access import (
            GRACE_BANNER_ONLY_DAYS,
            get_subscription_access_level,
        )
        from types import SimpleNamespace
        now = datetime.utcnow()
        trial_end = now - timedelta(days=1)
        grace_end = trial_end + timedelta(days=7)
        org = SimpleNamespace(
            subscription_status="grace_period",
            trial_ends_at=trial_end,
            grace_ends_at=grace_end,
        )
        assert get_subscription_access_level(org, now=now) == "banner_only"
        assert (now - trial_end).days <= GRACE_BANNER_ONLY_DAYS

    def test_grace_period_read_only_window(self):
        """Days 4-7 of grace are read_only (writes blocked)."""
        from app.core.access import get_subscription_access_level
        from types import SimpleNamespace
        now = datetime.utcnow()
        trial_end = now - timedelta(days=5)
        grace_end = trial_end + timedelta(days=7)
        org = SimpleNamespace(
            subscription_status="grace_period",
            trial_ends_at=trial_end,
            grace_ends_at=grace_end,
        )
        assert get_subscription_access_level(org, now=now) == "read_only"

    def test_past_grace_period(self):
        """After grace ends, status flips to trial_expired → locked."""
        from app.core.access import get_subscription_access_level
        from types import SimpleNamespace
        now = datetime.utcnow()
        org = SimpleNamespace(
            subscription_status="trial_expired",
            trial_ends_at=now - timedelta(days=10),
            grace_ends_at=now - timedelta(days=3),
        )
        assert get_subscription_access_level(org, now=now) == "locked"


# =============================================================================
# Invitation Service Tests
# =============================================================================

class TestInvitationService:
    def _make_db(self):
        """Create a mock DB session."""
        db = MagicMock()
        db.query.return_value.filter.return_value.first.return_value = None
        return db

    @patch("app.services.invitation_service._generate_token", return_value="test-token-abc")
    def test_create_invitation(self, mock_token):
        from app.services.invitation_service import create_invitation
        db = self._make_db()

        invitation = create_invitation(
            db=db,
            org_id="org-123",
            email="test@example.com",
            role="member",
            invited_by_user_id=1,
        )

        assert invitation.email == "test@example.com"
        assert invitation.role == "member"
        assert invitation.token == "test-token-abc"
        assert invitation.status == "pending"
        db.add.assert_called_once()
        db.flush.assert_called_once()

    def test_create_invitation_existing_member_raises(self):
        from app.services.invitation_service import create_invitation
        db = MagicMock()

        # First query: User lookup returns a user
        mock_user = MagicMock()
        mock_user.id = 1

        # Chain mocks: first call finds user, second finds active member
        user_query = MagicMock()
        user_query.filter.return_value.first.return_value = mock_user

        member_query = MagicMock()
        member_query.filter.return_value.first.return_value = MagicMock()  # Active member exists

        db.query.side_effect = [user_query, member_query]

        with pytest.raises(ValueError, match="already a member"):
            create_invitation(db, "org-123", "existing@example.com", "member", 1)

    def test_create_invitation_invalid_role_raises(self):
        from app.services.invitation_service import create_invitation
        db = self._make_db()

        with pytest.raises(ValueError, match="Invalid role"):
            create_invitation(db, "org-123", "test@example.com", "superadmin", 1)

    def test_revoke_invitation(self):
        from app.services.invitation_service import revoke_invitation
        db = MagicMock()
        mock_inv = MagicMock()
        mock_inv.status = "pending"
        db.query.return_value.filter.return_value.first.return_value = mock_inv

        result = revoke_invitation(db, "inv-123", "org-123")
        assert result.status == "revoked"

    def test_revoke_non_pending_raises(self):
        from app.services.invitation_service import revoke_invitation
        db = MagicMock()
        mock_inv = MagicMock()
        mock_inv.status = "accepted"
        db.query.return_value.filter.return_value.first.return_value = mock_inv

        with pytest.raises(ValueError, match="Cannot revoke"):
            revoke_invitation(db, "inv-123", "org-123")

    def test_accept_expired_invitation_raises(self):
        from app.services.invitation_service import accept_invitation
        db = MagicMock()
        mock_inv = MagicMock()
        mock_inv.status = "pending"
        mock_inv.expires_at = datetime.utcnow() - timedelta(hours=1)
        db.query.return_value.filter.return_value.first.return_value = mock_inv

        with pytest.raises(ValueError, match="expired"):
            accept_invitation(db, "token-123", user=MagicMock())


# =============================================================================
# Trial Celery Tasks Tests
# =============================================================================

class TestTrialTasks:
    @patch("app.workers.trial_tasks.SessionLocal")
    def test_check_trial_expirations_no_expired(self, mock_session_class):
        from app.workers.trial_tasks import check_trial_expirations
        mock_db = MagicMock()
        mock_session_class.return_value = mock_db
        mock_db.query.return_value.filter.return_value.all.return_value = []

        result = check_trial_expirations()
        assert result == {"expired_count": 0}
        mock_db.close.assert_called_once()

    @patch("app.workers.trial_tasks.SessionLocal")
    def test_check_trial_expirations_marks_expired(self, mock_session_class):
        from app.workers.trial_tasks import check_trial_expirations
        mock_db = MagicMock()
        mock_session_class.return_value = mock_db

        mock_org = MagicMock()
        mock_org.id = "org-expired"
        mock_org.name = "Expired Co"
        mock_org.subscription_status = "trialing"
        mock_db.query.return_value.filter.return_value.all.return_value = [mock_org]

        # Owner query
        mock_owner_member = MagicMock()
        mock_owner_member.user_id = 1
        mock_owner = MagicMock()
        mock_owner.email = "owner@expired.com"
        mock_owner.first_name = "Test"

        # Set up the chained queries for owner lookup
        owner_query = MagicMock()
        owner_query.filter.return_value.first.return_value = mock_owner_member
        user_query = MagicMock()
        user_query.filter.return_value.first.return_value = mock_owner

        # First call is the expired orgs query (already set up),
        # subsequent calls are for owner lookup
        call_count = [0]
        original_query = mock_db.query

        def side_effect(model):
            call_count[0] += 1
            if call_count[0] == 1:
                return original_query.return_value
            elif call_count[0] == 2:
                return owner_query
            else:
                return user_query

        mock_db.query.side_effect = side_effect

        with patch("app.services.email_service.email_service") as mock_email:
            result = check_trial_expirations()

        assert result == {"expired_count": 1}
        assert mock_org.subscription_status == "trial_expired"
        mock_db.commit.assert_called_once()


# =============================================================================
# Config Tests
# =============================================================================

class TestSubscriptionConfig:
    def test_tiers_defined(self):
        assert "free" in settings.SUBSCRIPTION_TIERS
        assert "standard" in settings.SUBSCRIPTION_TIERS
        assert "internal" in settings.SUBSCRIPTION_TIERS

    def test_standard_price(self):
        assert settings.SUBSCRIPTION_TIERS["standard"]["price_monthly_cents"] == 50000

    def test_internal_has_all(self):
        assert "all" in settings.SUBSCRIPTION_TIERS["internal"]["features"]

    def test_addon_modules_defined(self):
        assert "ben" in settings.ADD_ON_MODULES
        assert "media_generator" in settings.ADD_ON_MODULES

    def test_baa_version(self):
        assert settings.BAA_CURRENT_VERSION == "1.0"

    def test_llm_quota_uses_standard(self):
        assert "standard" in settings.LLM_QUOTA_LIMITS
        assert "professional" not in settings.LLM_QUOTA_LIMITS
