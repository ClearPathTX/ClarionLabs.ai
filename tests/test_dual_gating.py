"""
Unit tests for PR 2 dual-gating semantics on `app.routes.crm.helpers.require_role`.

The dual-gate accepts EITHER the legacy role hierarchy OR the new capability
axis. These tests confirm:

  1. Legacy admin/owner roles still pass (no `capability=` needed).
  2. A rep with a capability grant passes even when the role hierarchy
     would reject them.
  3. A rep without either signal is still rejected.
  4. A capability failure path doesn't accidentally raise — failures fall
     through to the original 403.
"""
import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-dual-gate-tests-minimum-32-chars-long")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, event
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB, ARRAY, TSVECTOR
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool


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


from app.models.sqlalchemy_models import (
    OrganizationMember,
    OrganizationUserGroupMember,
    RoleCapability,
    UserGroupCapabilityOverride,
)
from app.routes.crm.helpers import require_role


ORG_ID = "00000000-0000-4000-a000-aaaaaaaa0001"
GROUP_ID = "00000000-0000-4000-a000-cccccccc0001"


class _FakeUser:
    """Minimal stand-in for the User model. `require_role` only reads .id."""
    def __init__(self, user_id: int):
        self.id = user_id


@pytest.fixture
def db():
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

    OrganizationMember.__table__.create(bind=engine)
    RoleCapability.__table__.create(bind=engine)
    OrganizationUserGroupMember.__table__.create(bind=engine)
    UserGroupCapabilityOverride.__table__.create(bind=engine)

    Session = sessionmaker(bind=engine)
    s = Session()
    yield s
    s.close()


def _membership(db, user_id: int, role: str) -> None:
    db.add(OrganizationMember(
        id=f"om-{user_id}",
        organization_id=ORG_ID,
        user_id=user_id,
        role=role,
        status="active",
    ))
    db.commit()


def test_admin_passes_role_check_no_capability(db):
    """Admin role >= admin min — legacy path alone suffices."""
    user = _FakeUser(1)
    _membership(db, 1, "admin")
    # Should not raise
    require_role(user, ORG_ID, db, "admin")


def test_rep_blocked_when_role_below_min_and_no_capability(db):
    """Rep below admin and no capability grant → 403."""
    user = _FakeUser(2)
    _membership(db, 2, "rep")
    with pytest.raises(HTTPException) as exc:
        require_role(user, ORG_ID, db, "admin", capability="crm.settings.edit")
    assert exc.value.status_code == 403


def test_rep_passes_when_capability_grants(db):
    """Rep with explicit capability grant via group override → passes."""
    user = _FakeUser(3)
    _membership(db, 3, "rep")
    db.add_all([
        OrganizationUserGroupMember(
            id="ugm-pass", organization_id=ORG_ID,
            group_id=GROUP_ID, user_id=3,
        ),
        UserGroupCapabilityOverride(
            id="ovr-pass", organization_id=ORG_ID,
            user_group_id=GROUP_ID, capability_key="crm.settings.edit",
            allowed=True,
        ),
    ])
    db.commit()

    # Legacy role check would reject (rep < admin) but capability grants.
    require_role(user, ORG_ID, db, "admin", capability="crm.settings.edit")


def test_capability_arg_without_role_promotion_still_blocks(db):
    """A capability arg the user doesn't have doesn't override the rejection."""
    user = _FakeUser(4)
    _membership(db, 4, "rep")
    with pytest.raises(HTTPException):
        require_role(user, ORG_ID, db, "admin", capability="dialer.admin")


def test_legacy_callers_without_capability_still_work(db):
    """Callers that omit `capability=` get pure legacy behavior."""
    admin = _FakeUser(5)
    _membership(db, 5, "admin")
    require_role(admin, ORG_ID, db, "admin")  # passes

    rep = _FakeUser(6)
    _membership(db, 6, "rep")
    with pytest.raises(HTTPException):
        require_role(rep, ORG_ID, db, "admin")  # legacy still rejects
