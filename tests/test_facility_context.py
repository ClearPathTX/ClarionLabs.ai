"""Unit tests for app.core.facility_context (Epic 12 Phase 1.2).

These tests focus on the resolution logic in get_facility_context — header
precedence, default fallback, org-admin implicit access, all-facilities
sentinel, and role-validation paths. Heavier integration tests (live DB,
full request cycle) live alongside the route tests in
test_me_facilities_endpoint.py.
"""
from __future__ import annotations

import asyncio

import pytest
from unittest.mock import MagicMock

from fastapi import HTTPException

from app.core.facility_context import (
    FacilityContext,
    _ALL_FACILITIES_SENTINEL,
    get_facility_context,
    require_facility_role,
)
from app.core.facility_roles import FacilityAccessRole


# ---------------------------------------------------------------------------
# Test doubles
# ---------------------------------------------------------------------------


def _mock_tenant(role: str = "admin", org_id: str = "org-1", is_platform_admin: bool = False):
    tenant = MagicMock()
    tenant.user = MagicMock(id=42, email="u@e.com", default_facility_id=None)
    tenant.membership = MagicMock(role=role)
    tenant.org_id = org_id
    tenant.is_platform_admin = is_platform_admin
    return tenant


def _mock_facility(facility_id: str = "fac-1", organization_id: str = "org-1", name: str = "Laguna"):
    f = MagicMock()
    f.id = facility_id
    f.organization_id = organization_id
    f.name = name
    f.is_active = True
    f.is_default = False
    return f


def _mock_db_returning(facility=None, assignment=None, default_facility=None, assignments=None):
    """Build a MagicMock db.query(...).filter(...).first() chain.

    `facility` is returned for facility lookups by id.
    `assignment` is returned for user_facility_assignments .first() lookups.
    `assignments` (list) is returned for user_facility_assignments .all()
    lookups — the no-header non-admin resolution path. Defaults to [].
    `default_facility` is returned when the code queries for is_default=true.
    """
    db = MagicMock()

    # Track which model class is being queried so we route the chain correctly.
    def _query(model_cls):
        chain = MagicMock()

        # Each .filter(...) returns the chain itself; .first() returns the row.
        def _filter(*args, **kwargs):
            inner = MagicMock()
            from app.models.sqlalchemy_models import Facility, UserFacilityAssignment

            if model_cls is Facility:
                # Distinguish: org's default facility lookup vs explicit ID lookup.
                # Heuristic: if a filter chain has reached us here it could be
                # either. We'll just return the appropriate mock; the test
                # arranges which path it expects.
                inner.first.return_value = facility if facility is not None else default_facility
                inner.filter.return_value = inner  # chain
            elif model_cls is UserFacilityAssignment:
                inner.first.return_value = assignment
                inner.all.return_value = assignments or []
                inner.filter.return_value = inner
            else:
                inner.first.return_value = None
                inner.filter.return_value = inner
            return inner

        chain.filter = _filter
        chain.first.return_value = None
        return chain

    db.query.side_effect = _query
    return db


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestAllFacilitiesSentinel:
    """X-Facility-Id: 'all' returns FacilityContext(facility=None) for org admins."""

    def test_org_admin_can_use_all_facilities(self):
        tenant = _mock_tenant(role="admin")
        db = _mock_db_returning()
        ctx = asyncio.run(get_facility_context(
            request=MagicMock(),
            tenant=tenant,
            db=db,
            x_facility_id=_ALL_FACILITIES_SENTINEL,
        ))
        assert ctx.facility is None
        assert ctx.facility_id is None
        assert ctx.role == FacilityAccessRole.ADMIN

    def test_platform_admin_can_use_all_facilities(self):
        tenant = _mock_tenant(role="rep", is_platform_admin=True)
        db = _mock_db_returning()
        ctx = asyncio.run(get_facility_context(
            request=MagicMock(),
            tenant=tenant,
            db=db,
            x_facility_id=_ALL_FACILITIES_SENTINEL,
        ))
        assert ctx.facility is None
        assert ctx.role == FacilityAccessRole.ADMIN

    def test_non_admin_denied_all_facilities(self):
        tenant = _mock_tenant(role="rep")
        db = _mock_db_returning()
        with pytest.raises(HTTPException) as exc:
            asyncio.run(get_facility_context(
                request=MagicMock(),
                tenant=tenant,
                db=db,
                x_facility_id=_ALL_FACILITIES_SENTINEL,
            ))
        assert exc.value.status_code == 403
        assert "All-facilities" in str(exc.value.detail)


class TestNoHeaderResolution:
    """No X-Facility-Id header — privilege-divergent resolution.

    Regression coverage for the cross-facility leak: a no-header request
    must NOT return facility_id=None (= whole org) for non-admin users.
    """

    def test_org_admin_no_header_gets_org_level(self):
        tenant = _mock_tenant(role="admin")
        db = _mock_db_returning()
        ctx = asyncio.run(get_facility_context(
            request=MagicMock(), tenant=tenant, db=db, x_facility_id=None,
        ))
        assert ctx.facility is None
        assert ctx.facility_id is None
        assert ctx.role == FacilityAccessRole.ADMIN

    def test_platform_admin_no_header_gets_org_level(self):
        tenant = _mock_tenant(role="rep", is_platform_admin=True)
        db = _mock_db_returning()
        ctx = asyncio.run(get_facility_context(
            request=MagicMock(), tenant=tenant, db=db, x_facility_id=None,
        ))
        assert ctx.facility_id is None
        assert ctx.role == FacilityAccessRole.ADMIN

    def test_non_admin_no_header_no_assignments_denied(self):
        tenant = _mock_tenant(role="rep")
        db = _mock_db_returning(assignments=[])
        with pytest.raises(HTTPException) as exc:
            asyncio.run(get_facility_context(
                request=MagicMock(), tenant=tenant, db=db, x_facility_id=None,
            ))
        assert exc.value.status_code == 403
        assert "No facility access" in str(exc.value.detail)

    def test_non_admin_no_header_multi_assignment_requires_selection(self):
        tenant = _mock_tenant(role="rep")
        db = _mock_db_returning(
            assignments=[MagicMock(facility_id="fac-1"), MagicMock(facility_id="fac-2")],
        )
        with pytest.raises(HTTPException) as exc:
            asyncio.run(get_facility_context(
                request=MagicMock(), tenant=tenant, db=db, x_facility_id=None,
            ))
        assert exc.value.status_code == 400
        assert "Select a facility" in str(exc.value.detail)

    def test_non_admin_no_header_single_assignment_auto_selects(self):
        tenant = _mock_tenant(role="rep")
        facility = _mock_facility(facility_id="fac-1")
        # The single assignment falls through to the by-id facility lookup +
        # role resolution. `assignment` is the .first() row for the role check.
        db = _mock_db_returning(
            facility=facility,
            assignment=MagicMock(role="rep", id="a1"),
            assignments=[MagicMock(facility_id="fac-1")],
        )
        ctx = asyncio.run(get_facility_context(
            request=MagicMock(), tenant=tenant, db=db, x_facility_id=None,
        ))
        assert ctx.facility_id == "fac-1"
        assert ctx.facility is facility


class TestRequireFacilityRole:
    """The role-floor enforcement factory."""

    def _call_guard(self, guard, ctx):
        # guard returned by require_facility_role is an async closure; the
        # actual sync invocation just calls it with ctx as the dep value.
        return asyncio.run(guard(ctx=ctx))

    def test_admin_satisfies_manager_requirement(self):
        ctx = FacilityContext(
            facility=_mock_facility(),
            role=FacilityAccessRole.ADMIN,
            user=MagicMock(),
            facility_id="fac-1",
            tenant=_mock_tenant(),
        )
        guard = require_facility_role(FacilityAccessRole.MANAGER)
        result = self._call_guard(guard, ctx)
        assert result is ctx

    def test_rep_denied_manager_requirement(self):
        ctx = FacilityContext(
            facility=_mock_facility(),
            role=FacilityAccessRole.REP,
            user=MagicMock(),
            facility_id="fac-1",
            tenant=_mock_tenant(),
        )
        guard = require_facility_role(FacilityAccessRole.MANAGER)
        with pytest.raises(HTTPException) as exc:
            self._call_guard(guard, ctx)
        assert exc.value.status_code == 403
        assert "manager" in str(exc.value.detail).lower()

    def test_manager_satisfies_rep_requirement(self):
        ctx = FacilityContext(
            facility=_mock_facility(),
            role=FacilityAccessRole.MANAGER,
            user=MagicMock(),
            facility_id="fac-1",
            tenant=_mock_tenant(),
        )
        guard = require_facility_role(FacilityAccessRole.REP)
        result = self._call_guard(guard, ctx)
        assert result is ctx
