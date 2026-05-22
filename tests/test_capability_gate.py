"""
Unit tests for app.core.capability_gate.effective_capability.

These tests exercise the capability resolution order in isolation: per-group
override (deny-overrides-allow) > per-org RoleCapability > role default. No
FastAPI/HTTP dependency — `require_capability()` is tested separately via
the existing integration tests once PR 2 lands.

Uses a fresh in-memory SQLite per test to avoid touching the broader conftest
machinery; only the three RBAC tables (RoleCapability, OrganizationUserGroup-
Member, UserGroupCapabilityOverride) are created.
"""
import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-rbac-tests-minimum-32-chars-long")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB, ARRAY, TSVECTOR
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool


# Postgres-type → SQLite shims (mirror conftest.py).
@compiles(JSONB, "sqlite")
def _jsonb_sqlite(type_, compiler, **kw):
    return "TEXT"


@compiles(ARRAY, "sqlite")
def _array_sqlite(type_, compiler, **kw):
    return "TEXT"


@compiles(TSVECTOR, "sqlite")
def _tsvector_sqlite(type_, compiler, **kw):
    return "TEXT"


try:
    from pgvector.sqlalchemy import Vector as _PgVector

    @compiles(_PgVector, "sqlite")
    def _pgvector_sqlite(type_, compiler, **kw):
        return "TEXT"
except ImportError:
    pass


from app.core.capability_catalog import (
    CAPABILITIES,
    CAPABILITY_KEYS,
    ROLE_DEFAULTS,
    role_has_capability_default,
)
from app.core.capability_gate import effective_capability
from app.models.sqlalchemy_models import (
    OrganizationUserGroupMember,
    RoleCapability,
    UserGroupCapabilityOverride,
)


ORG_ID = "00000000-0000-4000-a000-aaaaaaaa0001"
GROUP_ID = "00000000-0000-4000-a000-cccccccc0001"
USER_ID = 4242


@pytest.fixture
def db():
    """Fresh SQLite with only the RBAC override tables."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _fk(dbapi_conn, _):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=OFF")
        cur.close()

    # Create only the three tables we need. FK targets (orgs, users, groups,
    # capabilities) aren't created — FK enforcement is off — because we only
    # exercise the in-memory row lookups, not referential integrity.
    RoleCapability.__table__.create(bind=engine)
    OrganizationUserGroupMember.__table__.create(bind=engine)
    UserGroupCapabilityOverride.__table__.create(bind=engine)

    Session = sessionmaker(bind=engine)
    s = Session()
    yield s
    s.close()


# ---------------------------------------------------------------------------
# Catalog shape — fail fast if a new role is added without defaults
# ---------------------------------------------------------------------------

def test_catalog_has_expected_roles():
    """ROLE_DEFAULTS must cover all roles the UI exposes."""
    expected = {"admin", "manager", "rep", "biller"}
    assert expected.issubset(set(ROLE_DEFAULTS.keys()))


def test_catalog_has_required_new_keys():
    """The v2 expansion must include the new capabilities."""
    required = {
        "dialer.admin",
        "dialer.kpi.view",
        "dialer.rep.manage",
        "synth_report.view",
        "ben.vob.run",
        "ben.policy.rank",
        "integrations.connect",
        "integrations.disconnect",
        "settings.org.delete",
        "settings.team.role.assign",
        "audit.log.view",
        "crm.settings.edit",
    }
    assert required.issubset(CAPABILITY_KEYS)


def test_biller_is_vob_only():
    """Biller defaults must not include crm.lead.view (PHI scope)."""
    assert ROLE_DEFAULTS["biller"]["ben.vob.run"] is True
    assert ROLE_DEFAULTS["biller"]["crm.lead.view"] is False
    assert ROLE_DEFAULTS["biller"]["analytics.dashboard.view"] is False


def test_owner_short_circuits_unknown_capabilities():
    """Owner is always allowed; even unknown keys return True (no DB check)."""
    # Pass a fake session — owner branch returns before any query.
    assert (
        effective_capability(
            user_id=USER_ID,
            org_id=ORG_ID,
            role="owner",
            capability_key="nonexistent.thing",
            db=None,  # not consulted for owner
        )
        is True
    )


def test_unknown_capability_fails_closed(db):
    """Unknown keys never resolve to True for non-owners (defense in depth)."""
    assert (
        effective_capability(
            user_id=USER_ID,
            org_id=ORG_ID,
            role="admin",
            capability_key="nonexistent.thing",
            db=db,
        )
        is False
    )


# ---------------------------------------------------------------------------
# Resolution order
# ---------------------------------------------------------------------------

def test_role_default_when_no_overrides(db):
    """With no rows, falls back to ROLE_DEFAULTS."""
    # Manager has dialer.kpi.view by default
    assert (
        effective_capability(
            user_id=USER_ID, org_id=ORG_ID, role="manager",
            capability_key="dialer.kpi.view", db=db,
        )
        is True
    )
    # Rep does not
    assert (
        effective_capability(
            user_id=USER_ID, org_id=ORG_ID, role="rep",
            capability_key="dialer.kpi.view", db=db,
        )
        is False
    )


def test_per_org_role_override_beats_default(db):
    """RoleCapability row wins over the in-code default."""
    db.add(RoleCapability(
        id="rc-1",
        organization_id=ORG_ID,
        role="rep",
        capability_key="dialer.kpi.view",
        allowed=True,  # tenant promotes rep to see KPIs
    ))
    db.commit()

    assert (
        effective_capability(
            user_id=USER_ID, org_id=ORG_ID, role="rep",
            capability_key="dialer.kpi.view", db=db,
        )
        is True
    )


def test_per_group_allow_grants_capability(db):
    """A user in a group with an explicit allow gets the cap regardless of role."""
    db.add(OrganizationUserGroupMember(
        id="ugm-1",
        organization_id=ORG_ID,
        group_id=GROUP_ID,
        user_id=USER_ID,
    ))
    db.add(UserGroupCapabilityOverride(
        id="ovr-1",
        organization_id=ORG_ID,
        user_group_id=GROUP_ID,
        capability_key="synth_report.view",
        allowed=True,
    ))
    db.commit()

    # Rep doesn't have synth_report.view by default, but the group grants it.
    assert (
        effective_capability(
            user_id=USER_ID, org_id=ORG_ID, role="rep",
            capability_key="synth_report.view", db=db,
        )
        is True
    )


def test_per_group_deny_overrides_role_default(db):
    """An explicit group deny wins over a role-default allow."""
    db.add(OrganizationUserGroupMember(
        id="ugm-2",
        organization_id=ORG_ID,
        group_id=GROUP_ID,
        user_id=USER_ID,
    ))
    db.add(UserGroupCapabilityOverride(
        id="ovr-2",
        organization_id=ORG_ID,
        user_group_id=GROUP_ID,
        capability_key="dialer.kpi.view",
        allowed=False,
    ))
    db.commit()

    # Manager has dialer.kpi.view by default, but the group revokes it.
    assert (
        effective_capability(
            user_id=USER_ID, org_id=ORG_ID, role="manager",
            capability_key="dialer.kpi.view", db=db,
        )
        is False
    )


def test_deny_overrides_allow_across_groups(db):
    """When two groups disagree, deny wins."""
    other_group = "00000000-0000-4000-a000-cccccccc0002"
    db.add_all([
        OrganizationUserGroupMember(
            id="ugm-3", organization_id=ORG_ID,
            group_id=GROUP_ID, user_id=USER_ID,
        ),
        OrganizationUserGroupMember(
            id="ugm-4", organization_id=ORG_ID,
            group_id=other_group, user_id=USER_ID,
        ),
        UserGroupCapabilityOverride(
            id="ovr-3", organization_id=ORG_ID,
            user_group_id=GROUP_ID, capability_key="audit.log.view",
            allowed=True,
        ),
        UserGroupCapabilityOverride(
            id="ovr-4", organization_id=ORG_ID,
            user_group_id=other_group, capability_key="audit.log.view",
            allowed=False,
        ),
    ])
    db.commit()

    assert (
        effective_capability(
            user_id=USER_ID, org_id=ORG_ID, role="rep",
            capability_key="audit.log.view", db=db,
        )
        is False
    )


def test_group_isolation_other_user_unaffected(db):
    """Overrides on a group only apply to users in that group."""
    other_user = 9999
    db.add(OrganizationUserGroupMember(
        id="ugm-5", organization_id=ORG_ID,
        group_id=GROUP_ID, user_id=USER_ID,
    ))
    db.add(UserGroupCapabilityOverride(
        id="ovr-5", organization_id=ORG_ID,
        user_group_id=GROUP_ID, capability_key="synth_report.view",
        allowed=True,
    ))
    db.commit()

    # USER_ID is in the group → gets the grant
    assert effective_capability(
        user_id=USER_ID, org_id=ORG_ID, role="rep",
        capability_key="synth_report.view", db=db,
    ) is True

    # Some other user is NOT in the group → no grant, falls back to default
    assert effective_capability(
        user_id=other_user, org_id=ORG_ID, role="rep",
        capability_key="synth_report.view", db=db,
    ) is False


def test_org_isolation_other_org_unaffected(db):
    """RoleCapability rows are scoped per org."""
    other_org = "00000000-0000-4000-a000-bbbbbbbb0001"
    db.add(RoleCapability(
        id="rc-iso",
        organization_id=other_org,  # different org!
        role="rep",
        capability_key="dialer.kpi.view",
        allowed=True,
    ))
    db.commit()

    # Our org should NOT pick up other_org's override
    assert effective_capability(
        user_id=USER_ID, org_id=ORG_ID, role="rep",
        capability_key="dialer.kpi.view", db=db,
    ) is False


# ---------------------------------------------------------------------------
# Default safety check — the matrix the UI renders should be coherent
# ---------------------------------------------------------------------------

def test_role_has_capability_default_matches_role_defaults():
    """role_has_capability_default agrees with the ROLE_DEFAULTS dict."""
    # spot-check a few mappings
    assert role_has_capability_default("owner", "settings.org.delete") is True
    assert role_has_capability_default("admin", "settings.team.invite") is True
    assert role_has_capability_default("manager", "settings.team.invite") is False
    assert role_has_capability_default("rep", "dialer.session.start") is True
    assert role_has_capability_default("biller", "crm.lead.view") is False
    assert role_has_capability_default("biller", "ben.vob.run") is True
