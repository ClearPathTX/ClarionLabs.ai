"""Unit tests for `POST /admin/orgs/{org_id}/facility-cap-override`
(Epic 12 Phase 6.4 — sales/admin override path).

The endpoint lives in `app.routes.admin_orgs_api`. We exercise the handler
directly with mocked dependencies because the admin route isn't wired
into the SQLite test app (and `get_unscoped_session` needs Postgres).

Tests use `asyncio.run` rather than pytest-asyncio, which isn't installed.
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException

from app.routes.admin_orgs_api import (
    FacilityCapOverrideRequest,
    require_platform_admin,
    set_facility_cap_override,
)


@pytest.fixture
def platform_admin_ctx():
    """A `TenantContext`-shaped namespace with platform-admin privileges."""
    return SimpleNamespace(
        org_id="clearpath-org",
        user=SimpleNamespace(id=42),
        is_platform_admin=True,
        membership=SimpleNamespace(role="owner"),
    )


@pytest.fixture
def non_admin_ctx():
    return SimpleNamespace(
        org_id="some-tenant",
        user=SimpleNamespace(id=7),
        is_platform_admin=False,
        membership=SimpleNamespace(role="admin"),
    )


# ---------------------------------------------------------------------------
# Auth gate
# ---------------------------------------------------------------------------


def test_non_platform_admin_gets_403(non_admin_ctx):
    with pytest.raises(HTTPException) as exc:
        asyncio.run(require_platform_admin(ctx=non_admin_ctx))
    assert exc.value.status_code == 403


def test_platform_admin_passes(platform_admin_ctx):
    result = asyncio.run(require_platform_admin(ctx=platform_admin_ctx))
    assert result is platform_admin_ctx


# ---------------------------------------------------------------------------
# Set override
# ---------------------------------------------------------------------------


def test_set_cap_updates_org_and_audits(platform_admin_ctx):
    target_org = SimpleNamespace(id="target-org", facility_cap_override=None)
    unscoped_db = MagicMock()
    unscoped_db.query.return_value.filter.return_value.first.return_value = target_org

    request_db = MagicMock()
    http_request = MagicMock()
    http_request.client.host = "10.0.0.5"
    http_request.headers = {}

    with patch(
        "app.routes.admin_orgs_api.get_unscoped_session",
        return_value=unscoped_db,
    ), patch("app.routes.admin_orgs_api.log_audit") as mock_log_audit:
        body = FacilityCapOverrideRequest(cap=25, reason="Quadrant enterprise contract")
        resp = asyncio.run(
            set_facility_cap_override(
                org_id="target-org",
                body=body,
                http_request=http_request,
                ctx=platform_admin_ctx,
                db=request_db,
            )
        )

    assert resp.org_id == "target-org"
    assert resp.facility_cap_override == 25
    assert target_org.facility_cap_override == 25
    unscoped_db.commit.assert_called_once()
    request_db.commit.assert_called_once()

    # Audit trail captures previous/new/reason — required for compliance.
    # `log_audit` takes (db, org_id, user_id, action, resource_type) positionally;
    # resource_id and changes go through kwargs.
    mock_log_audit.assert_called_once()
    args, kwargs = mock_log_audit.call_args.args, mock_log_audit.call_args.kwargs
    assert args[4] == "facility_cap_override"   # resource_type
    assert kwargs["resource_id"] == "target-org"
    assert kwargs["changes"] == {
        "previous": None,
        "new": 25,
        "reason": "Quadrant enterprise contract",
    }


def test_clear_cap_sets_override_to_none(platform_admin_ctx):
    """`cap=null` removes the override and reverts the org to its tier default."""
    target_org = SimpleNamespace(id="target-org", facility_cap_override=25)
    unscoped_db = MagicMock()
    unscoped_db.query.return_value.filter.return_value.first.return_value = target_org

    http_request = MagicMock()
    http_request.client.host = "10.0.0.5"
    http_request.headers = {}

    with patch(
        "app.routes.admin_orgs_api.get_unscoped_session",
        return_value=unscoped_db,
    ), patch("app.routes.admin_orgs_api.log_audit") as mock_log_audit:
        body = FacilityCapOverrideRequest(cap=None, reason="Contract expired")
        resp = asyncio.run(
            set_facility_cap_override(
                org_id="target-org",
                body=body,
                http_request=http_request,
                ctx=platform_admin_ctx,
                db=MagicMock(),
            )
        )

    assert resp.facility_cap_override is None
    assert target_org.facility_cap_override is None
    changes = mock_log_audit.call_args.kwargs["changes"]
    assert changes["previous"] == 25
    assert changes["new"] is None


def test_unknown_org_returns_404(platform_admin_ctx):
    unscoped_db = MagicMock()
    unscoped_db.query.return_value.filter.return_value.first.return_value = None

    http_request = MagicMock()
    http_request.client.host = "10.0.0.5"
    http_request.headers = {}

    with patch(
        "app.routes.admin_orgs_api.get_unscoped_session",
        return_value=unscoped_db,
    ):
        body = FacilityCapOverrideRequest(cap=10, reason="anything")
        with pytest.raises(HTTPException) as exc:
            asyncio.run(
                set_facility_cap_override(
                    org_id="missing-org",
                    body=body,
                    http_request=http_request,
                    ctx=platform_admin_ctx,
                    db=MagicMock(),
                )
            )

    assert exc.value.status_code == 404
