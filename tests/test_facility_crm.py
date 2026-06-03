"""Unit tests for CRM facility-scoping helpers (Epic 12 Phase 3.7).

These tests focus on the substrate-driven helpers added to
``app/routes/crm/helpers.py``:

  - ``apply_facility_id_scope`` — wraps the core ``apply_facility_filter``
    helper so per-route code can call it with a ``FacilityContext``.
  - ``check_lead_facility_id_access`` — 403 gate used after
    ``get_lead_or_403`` to enforce facility scope on per-lead endpoints.
  - ``resolve_write_facility_id`` — picks facility_id on insert, requiring
    explicit selection in all-facilities mode.

We avoid spinning up the full conftest stack (which is broken on this
branch due to the CRMEnhancement→CRMEnhancement rename) and instead build small
MagicMock fixtures.
"""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException

from app.core.facility_context import FacilityContext
from app.core.facility_roles import FacilityAccessRole
from app.routes.crm.helpers import (
    apply_facility_id_scope,
    check_lead_facility_id_access,
    resolve_write_facility_id,
)


# ---------------------------------------------------------------------------
# Test doubles
# ---------------------------------------------------------------------------


def _ctx(
    facility_id: str | None = "fac-1",
    role: FacilityAccessRole = FacilityAccessRole.ADMIN,
) -> FacilityContext:
    """Build a minimal FacilityContext suitable for these unit tests."""
    facility = None
    if facility_id is not None:
        facility = MagicMock(id=facility_id, name="Test Facility")
    return FacilityContext(
        facility=facility,
        role=role,
        user=MagicMock(id=1),
        facility_id=facility_id,
        tenant=MagicMock(org_id="org-1"),
    )


# A stub query — we just need .filter to record arguments and return self
# so the helper's branching logic is observable.
class _StubQuery:
    def __init__(self):
        self.filter_calls = []

    def filter(self, *args, **kwargs):
        self.filter_calls.append((args, kwargs))
        return self


class _ModelStub:
    """Stand-in for a model class with a facility_id column."""
    facility_id = "facility_id_column_sentinel"


# ---------------------------------------------------------------------------
# apply_facility_id_scope
# ---------------------------------------------------------------------------


class TestApplyFacilityIdScope:
    def test_no_context_returns_query_unchanged(self):
        q = _StubQuery()
        result = apply_facility_id_scope(q, _ModelStub, None)
        assert result is q
        assert q.filter_calls == []

    def test_all_facilities_mode_returns_query_unchanged(self):
        # facility_id=None means "all facilities" mode (org admin).
        ctx = _ctx(facility_id=None)
        q = _StubQuery()
        result = apply_facility_id_scope(q, _ModelStub, ctx)
        assert result is q
        assert q.filter_calls == []

    def test_specific_facility_applies_filter(self):
        ctx = _ctx(facility_id="fac-123")
        q = _StubQuery()
        result = apply_facility_id_scope(q, _ModelStub, ctx)
        # The core helper uses query.filter(model.facility_id == facility_id)
        # which evaluates a SQLAlchemy BinaryExpression — under our stub,
        # that becomes the comparison sentinel == "fac-123" wrapped in
        # an args tuple. We just assert one filter call happened.
        assert result is q
        assert len(q.filter_calls) == 1


# ---------------------------------------------------------------------------
# check_lead_facility_id_access
# ---------------------------------------------------------------------------


class TestCheckLeadFacilityIdAccess:
    def test_no_context_is_noop(self):
        lead = MagicMock(facility_id="fac-x")
        # Should not raise.
        check_lead_facility_id_access(lead, None)

    def test_all_facilities_mode_is_noop(self):
        lead = MagicMock(facility_id="fac-x")
        ctx = _ctx(facility_id=None)
        # Should not raise — admin viewing all facilities can see any lead.
        check_lead_facility_id_access(lead, ctx)

    def test_lead_with_null_facility_passes(self):
        lead = MagicMock(facility_id=None)
        ctx = _ctx(facility_id="fac-1")
        # Unassigned leads pass through (org default facility is migration's job).
        check_lead_facility_id_access(lead, ctx)

    def test_lead_in_other_facility_denied(self):
        lead = MagicMock(facility_id="fac-OTHER")
        ctx = _ctx(facility_id="fac-1")
        with pytest.raises(HTTPException) as exc:
            check_lead_facility_id_access(lead, ctx)
        assert exc.value.status_code == 403
        assert "facility" in str(exc.value.detail).lower()

    def test_lead_in_same_facility_passes(self):
        lead = MagicMock(facility_id="fac-1")
        ctx = _ctx(facility_id="fac-1")
        check_lead_facility_id_access(lead, ctx)


# ---------------------------------------------------------------------------
# resolve_write_facility_id
# ---------------------------------------------------------------------------


class TestResolveWriteFacilityId:
    def test_no_context_uses_body_value(self):
        # API-key auth path — facility_ctx is None.
        assert resolve_write_facility_id(None, "fac-body") == "fac-body"

    def test_no_context_no_body_returns_none(self):
        # API-key auth with no explicit facility — defer to DB default.
        assert resolve_write_facility_id(None, None) is None

    def test_specific_facility_used(self):
        ctx = _ctx(facility_id="fac-active")
        assert resolve_write_facility_id(ctx, None) == "fac-active"

    def test_specific_facility_wins_over_body(self):
        # The header always wins over a body value the client might have
        # included by mistake — the user has a specific facility selected.
        ctx = _ctx(facility_id="fac-header")
        assert resolve_write_facility_id(ctx, "fac-body") == "fac-header"

    def test_all_facilities_mode_with_body_value(self):
        # Org admin in all-facilities mode provides facility_id explicitly.
        ctx = _ctx(facility_id=None)
        assert resolve_write_facility_id(ctx, "fac-chosen") == "fac-chosen"

    def test_all_facilities_mode_without_body_raises_400(self):
        # Org admin in all-facilities mode trying to create without picking
        # a facility — must 400 so the frontend can prompt selection.
        ctx = _ctx(facility_id=None)
        with pytest.raises(HTTPException) as exc:
            resolve_write_facility_id(ctx, None)
        assert exc.value.status_code == 400
        assert "facility_id" in str(exc.value.detail)
