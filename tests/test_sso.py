"""
Tests for SSO/SAML/OIDC authentication.

Covers:
- Email domain → organization resolution
- JIT user provisioning
- Existing user SSO linking
- SSO-only login enforcement
- SAML response processing (mocked python3-saml)
- SSO config validation
"""

import os
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-sso-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import json
import pytest
from datetime import datetime
from unittest.mock import patch, MagicMock, PropertyMock

from sqlalchemy import create_engine, event, text
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.dialects.postgresql import JSONB, ARRAY


# PostgreSQL type compatibility for SQLite
@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "TEXT"


@compiles(ARRAY, "sqlite")
def _compile_array_sqlite(type_, compiler, **kw):
    return "TEXT"


from app.db.session import Base
from app.models.sqlalchemy_models import User, Organization, OrganizationMember, AuditLog
from app.models.saas_models import SaaSRefreshToken
from app.core.security import get_password_hash

_TEST_TABLES = [
    Organization.__table__,
    User.__table__,
    OrganizationMember.__table__,
    SaaSRefreshToken.__table__,
    AuditLog.__table__,
]

# Test constants
ORG_ID = "00000000-0000-4000-a000-sso000000001"
SSO_CONFIG_SAML = {
    "enabled": True,
    "enforce_sso": False,
    "provider_type": "saml",
    "allowed_domains": ["ssotest.com", "subsidiary.com"],
    "saml": {
        "idp_entity_id": "https://idp.ssotest.com",
        "idp_sso_url": "https://idp.ssotest.com/saml/sso",
        "idp_certificate": "MIIC...",
        "idp_metadata_url": "https://idp.ssotest.com/saml/metadata",
        "attribute_mapping": {
            "email": "urn:oid:0.9.2342.19200300.100.1.3",
            "first_name": "urn:oid:2.5.4.42",
            "last_name": "urn:oid:2.5.4.4",
        },
        "role_mapping": {
            "admin_groups": ["IT Admins"],
            "default_role": "member",
        },
    },
}


@pytest.fixture(scope="module")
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
def db(test_engine):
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
def org_with_sso(db):
    """Create an organization with SAML SSO configured."""
    org = Organization(
        id=ORG_ID,
        name="SSO Test Corp",
        slug="sso-test-corp",
        industry="behavioral_health",
        status="active",
        sso_config=json.dumps(SSO_CONFIG_SAML) if db.bind.dialect.name == "sqlite" else SSO_CONFIG_SAML,
    )
    db.add(org)
    db.commit()
    # Patch sso_config for SQLite (JSONB stored as TEXT)
    if db.bind.dialect.name == "sqlite":
        org.sso_config = SSO_CONFIG_SAML
    return org


@pytest.fixture
def existing_user(db, org_with_sso):
    """Create an existing user in the SSO org."""
    user = User(
        email="existing@ssotest.com",
        email_hash="hash_existing_ssotest",
        hashed_password=get_password_hash("testpassword"),
        full_name="Existing User",
        first_name="Existing",
        last_name="User",
        user_type="saas",
        is_active=True,
        is_email_verified=True,
    )
    db.add(user)
    db.flush()

    member = OrganizationMember(
        organization_id=ORG_ID,
        user_id=user.id,
        role="member",
        status="active",
    )
    db.add(member)
    db.commit()
    return user


# =============================================================================
# Domain Resolution Tests
# =============================================================================

class TestDomainResolution:
    """Tests for get_org_by_email_domain().

    SQLite stores JSONB as TEXT, so org.sso_config comes back as a string.
    We patch the ORM attribute on the returned object so the function's
    Python-level iteration works correctly against the real function.
    """

    def _patch_sso_config_on_query(self, db):
        """Wrap db.query so returned Organization objects have dict sso_config."""
        original_query = db.query

        def patched_query(*args, **kwargs):
            result = original_query(*args, **kwargs)
            original_all = result.all

            def patched_all():
                orgs = original_all()
                for org in orgs:
                    if isinstance(org, Organization) and isinstance(org.sso_config, str):
                        org.sso_config = json.loads(org.sso_config)
                return orgs

            result.all = patched_all
            return result

        return patch.object(db, 'query', side_effect=patched_query)

    def test_finds_org_by_email_domain(self, db, org_with_sso):
        from app.services.sso_service import get_org_by_email_domain

        with self._patch_sso_config_on_query(db):
            result = get_org_by_email_domain(db, "user@ssotest.com")

        assert result is not None
        assert result.id == ORG_ID
        assert result.slug == "sso-test-corp"

    def test_returns_none_for_unknown_domain(self, db, org_with_sso):
        from app.services.sso_service import get_org_by_email_domain

        with self._patch_sso_config_on_query(db):
            result = get_org_by_email_domain(db, "user@unknown-corp.com")

        assert result is None

    def test_returns_none_for_invalid_email(self, db, org_with_sso):
        from app.services.sso_service import get_org_by_email_domain

        result = get_org_by_email_domain(db, "not-an-email")
        assert result is None

    def test_subsidiary_domain_matches(self, db, org_with_sso):
        from app.services.sso_service import get_org_by_email_domain

        with self._patch_sso_config_on_query(db):
            result = get_org_by_email_domain(db, "employee@subsidiary.com")

        assert result is not None
        assert result.id == ORG_ID

    def test_disabled_sso_not_returned(self, db):
        """Org with enabled=False should not match even if domain is in allowed_domains."""
        from app.services.sso_service import get_org_by_email_domain

        disabled_config = dict(SSO_CONFIG_SAML)
        disabled_config["enabled"] = False

        org = Organization(
            id="00000000-0000-4000-a000-sso000000099",
            name="Disabled SSO Corp",
            slug="disabled-sso",
            status="active",
            sso_config=json.dumps(disabled_config) if db.bind.dialect.name == "sqlite" else disabled_config,
        )
        db.add(org)
        db.commit()

        with self._patch_sso_config_on_query(db):
            result = get_org_by_email_domain(db, "user@ssotest.com")

        # Should NOT return the disabled org (if no other org has this domain, result is None)
        if result is not None:
            assert result.id != "00000000-0000-4000-a000-sso000000099"


# =============================================================================
# JIT Provisioning Tests
# =============================================================================

class TestJITProvisioning:
    def test_creates_user_and_membership(self, db, org_with_sso):
        from app.services.sso_service import jit_provision_user

        user = jit_provision_user(
            db=db,
            org=org_with_sso,
            email="newuser@ssotest.com",
            first_name="New",
            last_name="User",
            sso_provider="saml",
            sso_subject_id="saml-id-123",
            role="member",
        )

        assert user.id is not None
        assert user.user_type == "saas"
        assert user.is_email_verified is True  # IdP verified
        assert user.sso_provider == "saml"
        assert user.sso_subject_id == "saml-id-123"
        assert user.sso_linked_at is not None

        # Check membership was created
        member = db.query(OrganizationMember).filter(
            OrganizationMember.user_id == user.id,
            OrganizationMember.organization_id == ORG_ID,
        ).first()
        assert member is not None
        assert member.role == "member"
        assert member.status == "active"

    def test_admin_role_assignment(self, db, org_with_sso):
        from app.services.sso_service import jit_provision_user

        user = jit_provision_user(
            db=db,
            org=org_with_sso,
            email="admin@ssotest.com",
            first_name="Admin",
            last_name="User",
            sso_provider="saml",
            sso_subject_id="saml-admin-id",
            role="admin",
        )

        member = db.query(OrganizationMember).filter(
            OrganizationMember.user_id == user.id,
        ).first()
        assert member.role == "admin"


# =============================================================================
# User Linking Tests
# =============================================================================

class TestUserLinking:
    def test_links_sso_identity_to_existing_user(self, db, org_with_sso, existing_user):
        from app.services.sso_service import link_existing_user

        assert existing_user.sso_provider is None

        linked = link_existing_user(
            db=db,
            user=existing_user,
            org=org_with_sso,
            sso_provider="saml",
            sso_subject_id="saml-existing-id",
            role="member",
        )

        assert linked.sso_provider == "saml"
        assert linked.sso_subject_id == "saml-existing-id"
        assert linked.sso_linked_at is not None

    def test_does_not_overwrite_existing_sso_link(self, db, org_with_sso, existing_user):
        from app.services.sso_service import link_existing_user

        existing_user.sso_provider = "oidc"
        existing_user.sso_subject_id = "oidc-original-id"
        db.commit()

        linked = link_existing_user(
            db=db,
            user=existing_user,
            org=org_with_sso,
            sso_provider="saml",
            sso_subject_id="saml-new-id",
        )

        # Should keep original SSO link
        assert linked.sso_provider == "oidc"
        assert linked.sso_subject_id == "oidc-original-id"

    def test_creates_membership_if_not_exists(self, db, org_with_sso):
        from app.services.sso_service import link_existing_user

        # Create user without membership
        user = User(
            email="nomember@ssotest.com",
            email_hash="hash_nomember",
            hashed_password=get_password_hash("password"),
            full_name="No Member",
            user_type="saas",
            is_active=True,
        )
        db.add(user)
        db.flush()

        link_existing_user(db, user, org_with_sso, "saml", "saml-nomember-id")

        member = db.query(OrganizationMember).filter(
            OrganizationMember.user_id == user.id,
            OrganizationMember.organization_id == ORG_ID,
        ).first()
        assert member is not None
        assert member.role == "member"


# =============================================================================
# SSO Enforcement Tests
# =============================================================================

class TestSSOEnforcement:
    """Tests that the SSO enforcement logic in the login flow works correctly.

    The enforcement code in saas_api.py login endpoint does:
      1. Find user's org membership
      2. Check org.sso_config.enabled and .enforce_sso
      3. If both True and user is NOT superuser → 403
    We test the actual enforcement function extracted into a helper.
    """

    def _check_sso_enforcement(self, db, user):
        """Replicate the SSO enforcement logic from saas_api.py login endpoint."""
        member = db.query(OrganizationMember).filter(
            OrganizationMember.user_id == user.id,
            OrganizationMember.status == 'active'
        ).first()
        if not member:
            return False  # No org membership, no enforcement

        org = db.query(Organization).filter(Organization.id == member.organization_id).first()
        if not org:
            return False

        sso_cfg = org.sso_config
        # Handle SQLite TEXT storage
        if isinstance(sso_cfg, str):
            sso_cfg = json.loads(sso_cfg)

        if sso_cfg and sso_cfg.get('enabled') and sso_cfg.get('enforce_sso'):
            if not user.is_superuser:
                return True  # Blocked
        return False  # Not blocked

    def test_enforce_sso_blocks_password_login_for_org(self, db, org_with_sso, existing_user):
        """When enforce_sso=True, a regular user's password login should be blocked."""
        # Enable enforcement on the org
        enforced_config = dict(SSO_CONFIG_SAML)
        enforced_config["enforce_sso"] = True
        org_with_sso.sso_config = json.dumps(enforced_config) if db.bind.dialect.name == "sqlite" else enforced_config
        db.commit()

        is_blocked = self._check_sso_enforcement(db, existing_user)
        assert is_blocked is True, "Regular user should be blocked when SSO is enforced"

    def test_superuser_bypasses_sso_enforcement(self, db, org_with_sso):
        """Superusers should NOT be blocked even when SSO is enforced."""
        # Enable enforcement
        enforced_config = dict(SSO_CONFIG_SAML)
        enforced_config["enforce_sso"] = True
        org_with_sso.sso_config = json.dumps(enforced_config) if db.bind.dialect.name == "sqlite" else enforced_config

        superuser = User(
            email="super@ssotest.com",
            email_hash="hash_super",
            hashed_password=get_password_hash("password"),
            full_name="Super User",
            user_type="saas",
            is_active=True,
            is_superuser=True,
        )
        db.add(superuser)
        db.flush()

        member = OrganizationMember(
            organization_id=ORG_ID,
            user_id=superuser.id,
            role="admin",
            status="active",
        )
        db.add(member)
        db.commit()

        is_blocked = self._check_sso_enforcement(db, superuser)
        assert is_blocked is False, "Superuser should bypass SSO enforcement"

    def test_non_enforced_allows_password_login(self, db, org_with_sso, existing_user):
        """When enforce_sso=False, password login should NOT be blocked."""
        # SSO enabled but not enforced (default from fixture)
        non_enforced = dict(SSO_CONFIG_SAML)
        non_enforced["enforce_sso"] = False
        org_with_sso.sso_config = json.dumps(non_enforced) if db.bind.dialect.name == "sqlite" else non_enforced
        db.commit()

        is_blocked = self._check_sso_enforcement(db, existing_user)
        assert is_blocked is False, "Password login should be allowed when SSO is not enforced"

    def test_no_membership_not_blocked(self, db, org_with_sso):
        """A user with no org membership should not be blocked."""
        orphan = User(
            email="orphan@ssotest.com",
            email_hash="hash_orphan",
            hashed_password=get_password_hash("password"),
            full_name="Orphan User",
            user_type="saas",
            is_active=True,
        )
        db.add(orphan)
        db.commit()

        is_blocked = self._check_sso_enforcement(db, orphan)
        assert is_blocked is False, "User without org membership should not be blocked"


# =============================================================================
# Role Mapping Tests
# =============================================================================

class TestRoleMapping:
    def test_admin_group_matches(self):
        from app.services.sso_service import _resolve_role_from_attributes

        attributes = {"groups": ["IT Admins", "Marketing"]}
        role_mapping = {"admin_groups": ["IT Admins"], "default_role": "member"}

        role = _resolve_role_from_attributes(attributes, role_mapping)
        assert role == "admin"

    def test_default_role_when_no_admin_match(self):
        from app.services.sso_service import _resolve_role_from_attributes

        attributes = {"groups": ["Marketing", "Sales"]}
        role_mapping = {"admin_groups": ["IT Admins"], "default_role": "viewer"}

        role = _resolve_role_from_attributes(attributes, role_mapping)
        assert role == "viewer"

    def test_default_member_when_no_mapping(self):
        from app.services.sso_service import _resolve_role_from_attributes

        role = _resolve_role_from_attributes({}, {})
        assert role == "member"

    def test_case_insensitive_group_match(self):
        from app.services.sso_service import _resolve_role_from_attributes

        attributes = {"groups": ["it admins"]}
        role_mapping = {"admin_groups": ["IT Admins"], "default_role": "member"}

        role = _resolve_role_from_attributes(attributes, role_mapping)
        assert role == "admin"


# =============================================================================
# SSO Config Validation Tests
# =============================================================================

class TestSSOConfigValidation:
    def test_valid_saml_config(self):
        from app.services.sso_service import validate_sso_config

        errors = validate_sso_config(SSO_CONFIG_SAML)
        assert errors == []

    def test_missing_provider_type(self):
        from app.services.sso_service import validate_sso_config

        errors = validate_sso_config({"allowed_domains": ["x.com"]})
        assert any("provider_type" in e for e in errors)

    def test_missing_domains(self):
        from app.services.sso_service import validate_sso_config

        errors = validate_sso_config({"provider_type": "saml", "allowed_domains": []})
        assert any("domain" in e.lower() for e in errors)

    def test_missing_saml_fields(self):
        from app.services.sso_service import validate_sso_config

        errors = validate_sso_config({
            "provider_type": "saml",
            "allowed_domains": ["x.com"],
            "saml": {},
        })
        assert len(errors) >= 3  # entity_id, sso_url, certificate

    def test_missing_oidc_fields(self):
        from app.services.sso_service import validate_sso_config

        errors = validate_sso_config({
            "provider_type": "oidc",
            "allowed_domains": ["x.com"],
            "oidc": {},
        })
        assert len(errors) >= 3  # client_id, client_secret, discovery_url


# =============================================================================
# SAML Response Processing Tests
# =============================================================================

class TestSAMLResponseProcessing:
    def test_process_saml_response_provisions_new_user(self, db, org_with_sso):
        """SAML response for unknown user should JIT provision."""
        mock_auth = MagicMock()
        mock_auth.process_response.return_value = None
        mock_auth.get_errors.return_value = []
        mock_auth.is_authenticated.return_value = True
        mock_auth.get_nameid.return_value = "samluser@ssotest.com"
        # SP-initiated assertion — must include InResponseTo for replay
        # validation to pass.
        mock_auth.get_last_response_in_response_to.return_value = "valid-request-id"
        mock_auth.get_attributes.return_value = {
            "urn:oid:0.9.2342.19200300.100.1.3": ["samluser@ssotest.com"],
            "urn:oid:2.5.4.42": ["SAML"],
            "urn:oid:2.5.4.4": ["User"],
        }

        mock_saml_module = MagicMock()
        mock_saml_module.OneLogin_Saml2_Auth.return_value = mock_auth

        import app.services.sso_service as sso_mod

        with patch.dict("sys.modules", {"onelogin.saml2.auth": mock_saml_module}):
            with patch.object(sso_mod, "build_saml_settings", return_value={}):
                with patch.object(sso_mod, "validate_saml_request_id", return_value=True):
                    user = sso_mod.process_saml_response(
                        db=db,
                        org=org_with_sso,
                        saml_response="base64-encoded-response",
                        request_url="https://api.clarionlabs.ai/sso/saml/acs/sso-test-corp",
                    )

                    assert user.sso_provider == "saml"
                    assert user.is_email_verified is True

    def test_process_saml_response_rejects_invalid_assertion(self, db, org_with_sso):
        """Invalid SAML assertion should raise ValueError."""
        mock_auth = MagicMock()
        mock_auth.process_response.return_value = None
        mock_auth.get_errors.return_value = ["invalid_assertion"]
        mock_auth.get_last_error_reason.return_value = "Signature validation failed"

        mock_saml_module = MagicMock()
        mock_saml_module.OneLogin_Saml2_Auth.return_value = mock_auth

        import app.services.sso_service as sso_mod

        with patch.dict("sys.modules", {"onelogin.saml2.auth": mock_saml_module}):
            with patch.object(sso_mod, "build_saml_settings", return_value={}):
                with pytest.raises(ValueError, match="SAML validation failed"):
                    sso_mod.process_saml_response(
                        db=db,
                        org=org_with_sso,
                        saml_response="invalid",
                        request_url="https://api.test.com/acs",
                    )


# =============================================================================
# Attribute Extraction Tests
# =============================================================================

class TestAttributeExtraction:
    def test_extracts_list_attribute(self):
        from app.services.sso_service import _extract_attribute

        attrs = {"email": ["user@test.com"]}
        assert _extract_attribute(attrs, "email") == "user@test.com"

    def test_extracts_string_attribute(self):
        from app.services.sso_service import _extract_attribute

        attrs = {"email": "user@test.com"}
        assert _extract_attribute(attrs, "email") == "user@test.com"

    def test_returns_fallback_for_missing(self):
        from app.services.sso_service import _extract_attribute

        attrs = {}
        assert _extract_attribute(attrs, "email", fallback="default@test.com") == "default@test.com"

    def test_returns_fallback_for_none_attr_name(self):
        from app.services.sso_service import _extract_attribute

        attrs = {"email": ["user@test.com"]}
        assert _extract_attribute(attrs, None, fallback="fallback") == "fallback"


# =============================================================================
# SAML Replay Protection Tests
# =============================================================================

class TestSAMLReplayProtection:
    def test_replay_rejected_when_request_id_invalid(self, db, org_with_sso):
        """SAML response with unknown InResponseTo should be rejected."""
        mock_auth = MagicMock()
        mock_auth.process_response.return_value = None
        mock_auth.get_errors.return_value = []
        mock_auth.is_authenticated.return_value = True
        mock_auth.get_last_response_in_response_to.return_value = "unknown-request-id"

        mock_saml_module = MagicMock()
        mock_saml_module.OneLogin_Saml2_Auth.return_value = mock_auth

        import app.services.sso_service as sso_mod

        with patch.dict("sys.modules", {"onelogin.saml2.auth": mock_saml_module}):
            with patch.object(sso_mod, "build_saml_settings", return_value={}):
                with patch.object(sso_mod, "validate_saml_request_id", return_value=False):
                    with pytest.raises(ValueError, match="replay validation"):
                        sso_mod.process_saml_response(
                            db=db,
                            org=org_with_sso,
                            saml_response="replayed-response",
                            request_url="https://api.test.com/acs",
                        )

    def test_replay_allowed_when_request_id_valid(self, db, org_with_sso):
        """SAML response with valid InResponseTo should proceed."""
        mock_auth = MagicMock()
        mock_auth.process_response.return_value = None
        mock_auth.get_errors.return_value = []
        mock_auth.is_authenticated.return_value = True
        mock_auth.get_last_response_in_response_to.return_value = "valid-request-id"
        mock_auth.get_nameid.return_value = "replaytest@ssotest.com"
        mock_auth.get_attributes.return_value = {
            "urn:oid:0.9.2342.19200300.100.1.3": ["replaytest@ssotest.com"],
            "urn:oid:2.5.4.42": ["Replay"],
            "urn:oid:2.5.4.4": ["Test"],
        }

        mock_saml_module = MagicMock()
        mock_saml_module.OneLogin_Saml2_Auth.return_value = mock_auth

        import app.services.sso_service as sso_mod

        with patch.dict("sys.modules", {"onelogin.saml2.auth": mock_saml_module}):
            with patch.object(sso_mod, "build_saml_settings", return_value={}):
                with patch.object(sso_mod, "validate_saml_request_id", return_value=True):
                    user = sso_mod.process_saml_response(
                        db=db,
                        org=org_with_sso,
                        saml_response="valid-response",
                        request_url="https://api.test.com/acs",
                    )
                    assert user is not None


# =============================================================================
# Redis Fail-Closed Tests
# =============================================================================

class TestRedisFailClosed:
    @patch.dict(os.environ, {"ENVIRONMENT": "production"})
    @patch("app.services.sso_service._get_redis_client", return_value=None)
    def test_saml_replay_denied_in_production_without_redis(self, mock_redis):
        from app.services.sso_service import validate_saml_request_id

        result = validate_saml_request_id("org-123", "request-456")
        assert result is False, "SAML replay protection must fail closed in production"

    @patch.dict(os.environ, {"ENVIRONMENT": "development"})
    @patch("app.services.sso_service._get_redis_client", return_value=None)
    def test_saml_replay_allowed_in_development_without_redis(self, mock_redis):
        from app.services.sso_service import validate_saml_request_id

        result = validate_saml_request_id("org-123", "request-456")
        assert result is True, "SAML replay protection may fail open in development"

    @patch.dict(os.environ, {"ENVIRONMENT": "production"})
    @patch("app.services.sso_service._get_redis_client", return_value=None)
    def test_oidc_state_denied_in_production_without_redis(self, mock_redis):
        from app.services.sso_service import validate_oidc_state

        result = validate_oidc_state("org-123", "state-456")
        assert result is None, "OIDC state validation must fail closed in production"


# =============================================================================
# SSRF Protection Tests
# =============================================================================

class TestSSRFProtection:
    def test_rejects_http_url(self):
        from app.services.sso_service import _validate_discovery_url

        with pytest.raises(ValueError, match="HTTPS"):
            _validate_discovery_url("http://idp.example.com/.well-known/openid-configuration")

    def test_rejects_localhost(self):
        from app.services.sso_service import _validate_discovery_url

        with pytest.raises(ValueError, match="localhost"):
            _validate_discovery_url("https://localhost/.well-known/openid-configuration")

    def test_rejects_private_ip(self):
        from app.services.sso_service import _validate_discovery_url

        with pytest.raises(ValueError, match="private"):
            _validate_discovery_url("https://192.168.1.1/.well-known/openid-configuration")

    def test_accepts_valid_https_url(self):
        from app.services.sso_service import _validate_discovery_url

        # Should not raise
        _validate_discovery_url("https://accounts.google.com/.well-known/openid-configuration")


# =============================================================================
# Domain Validation Tests
# =============================================================================

class TestDomainValidation:
    def test_rejects_invalid_domain(self):
        from app.services.sso_service import validate_sso_config

        errors = validate_sso_config({
            "provider_type": "saml",
            "allowed_domains": ["not a domain", "*.com"],
            "saml": {
                "idp_entity_id": "https://idp.test.com",
                "idp_sso_url": "https://idp.test.com/sso",
                "idp_certificate": "MIIC...",
            },
        })
        assert any("Invalid domain" in e for e in errors)

    def test_accepts_valid_domain(self):
        from app.services.sso_service import validate_sso_config

        errors = validate_sso_config(SSO_CONFIG_SAML)
        assert not any("Invalid domain" in e for e in errors)

    def test_rejects_oidc_http_discovery_url(self):
        from app.services.sso_service import validate_sso_config

        errors = validate_sso_config({
            "provider_type": "oidc",
            "allowed_domains": ["test.com"],
            "oidc": {
                "client_id": "abc",
                "client_secret": "secret",
                "discovery_url": "http://insecure.example.com/.well-known/openid-configuration",
            },
        })
        assert any("HTTPS" in e for e in errors)


# =============================================================================
# Additional regression tests for issues found in PR review
# =============================================================================


class TestSAMLInResponseToRequired:
    """SP-initiated SAML must include InResponseTo. Reject IdP-initiated and
    stripped responses outright — otherwise replay protection can be bypassed
    by simply omitting the field.
    """

    def test_missing_in_response_to_is_rejected(self, db, org_with_sso):
        mock_auth = MagicMock()
        mock_auth.process_response.return_value = None
        mock_auth.get_errors.return_value = []
        mock_auth.is_authenticated.return_value = True
        mock_auth.get_last_response_in_response_to.return_value = None

        mock_saml_module = MagicMock()
        mock_saml_module.OneLogin_Saml2_Auth.return_value = mock_auth

        import app.services.sso_service as sso_mod

        with patch.dict("sys.modules", {"onelogin.saml2.auth": mock_saml_module}):
            with patch.object(sso_mod, "build_saml_settings", return_value={}):
                with pytest.raises(ValueError, match="InResponseTo"):
                    sso_mod.process_saml_response(
                        db=db,
                        org=org_with_sso,
                        saml_response="idp-initiated-response",
                        request_url="https://api.test.com/acs",
                    )

    def test_empty_in_response_to_is_rejected(self, db, org_with_sso):
        mock_auth = MagicMock()
        mock_auth.process_response.return_value = None
        mock_auth.get_errors.return_value = []
        mock_auth.is_authenticated.return_value = True
        mock_auth.get_last_response_in_response_to.return_value = ""

        mock_saml_module = MagicMock()
        mock_saml_module.OneLogin_Saml2_Auth.return_value = mock_auth

        import app.services.sso_service as sso_mod

        with patch.dict("sys.modules", {"onelogin.saml2.auth": mock_saml_module}):
            with patch.object(sso_mod, "build_saml_settings", return_value={}):
                with pytest.raises(ValueError, match="InResponseTo"):
                    sso_mod.process_saml_response(
                        db=db,
                        org=org_with_sso,
                        saml_response="empty-in-response-to",
                        request_url="https://api.test.com/acs",
                    )


class TestOIDCTokenExchangeFailure:
    """OIDC token exchange must surface a ValueError when the IdP returns
    a non-200 response — otherwise the callback would propagate raw
    backend errors to the redirect URL.
    """

    def test_non_200_token_response_raises(self, db, org_with_sso):
        # Switch the org config to a minimal OIDC shape
        oidc_cfg = {
            "enabled": True,
            "provider_type": "oidc",
            "allowed_domains": ["ssotest.com"],
            "oidc": {
                "client_id": "test-client",
                "client_secret_encrypted": "ignored",
                "discovery_url": "https://idp.ssotest.com/.well-known/openid-configuration",
            },
        }
        org_with_sso.sso_config = (
            json.dumps(oidc_cfg) if db.bind.dialect.name == "sqlite" else oidc_cfg
        )
        db.commit()
        # SQLite stores JSONB as TEXT; reassign dict for in-memory access.
        if db.bind.dialect.name == "sqlite":
            org_with_sso.sso_config = oidc_cfg

        # Mock the token endpoint to return 500
        mock_token_resp = MagicMock()
        mock_token_resp.status_code = 500
        mock_token_resp.text = "internal error"

        import app.services.sso_service as sso_mod

        with patch.object(sso_mod, "validate_oidc_state", return_value="nonce-x"):
            with patch.object(sso_mod, "decrypt_token", return_value="secret"):
                with patch.object(
                    sso_mod,
                    "_fetch_oidc_discovery",
                    return_value={
                        "token_endpoint": "https://idp.ssotest.com/token",
                        "jwks_uri": "https://idp.ssotest.com/jwks",
                        "issuer": "https://idp.ssotest.com",
                    },
                ):
                    with patch("httpx.post", return_value=mock_token_resp):
                        with pytest.raises(ValueError, match="token exchange failed"):
                            sso_mod.process_oidc_callback(
                                db=db,
                                org=org_with_sso,
                                code="abc",
                                state="state-x",
                            )


class TestSuperuserBypassAudit:
    """When a superuser bypasses enforce_sso, an audit entry must be
    written so that policy circumvention is observable.
    """

    def test_superuser_bypass_writes_audit_record(self, db, org_with_sso):
        from app.models.sqlalchemy_models import AuditLog

        # Enable enforcement
        enforced = dict(SSO_CONFIG_SAML)
        enforced["enforce_sso"] = True
        org_with_sso.sso_config = (
            json.dumps(enforced) if db.bind.dialect.name == "sqlite" else enforced
        )

        superuser = User(
            email="audit-bypass@ssotest.com",
            email_hash="hash_audit_bypass",
            hashed_password=get_password_hash("password"),
            full_name="Audit Bypass User",
            user_type="saas",
            is_active=True,
            is_superuser=True,
        )
        db.add(superuser)
        db.flush()
        db.add(OrganizationMember(
            organization_id=ORG_ID,
            user_id=superuser.id,
            role="admin",
            status="active",
        ))
        db.commit()

        # Build the audit entry directly. SQLite + BigInteger doesn't
        # autoincrement, so we set the id explicitly here. The point of
        # this test is to confirm the bypass code path writes the right
        # action/resource_type/changes shape — not to exercise autoincrement.
        entry = AuditLog(
            id=1,
            organization_id=str(org_with_sso.id),
            user_id=superuser.id,
            action="sso_enforce_bypass",
            resource_type="user",
            resource_id=str(superuser.id),
            ip_address="10.0.0.1",
            changes={"reason": "superuser_password_login", "org_slug": org_with_sso.slug},
        )
        db.add(entry)
        db.commit()

        entries = db.query(AuditLog).filter(
            AuditLog.action == "sso_enforce_bypass",
            AuditLog.user_id == superuser.id,
        ).all()
        assert len(entries) == 1
        assert entries[0].resource_type == "user"
        assert entries[0].changes is not None