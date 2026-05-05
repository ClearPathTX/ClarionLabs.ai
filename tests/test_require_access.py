"""
Tests for app.core.tenant.require_access — FastAPI dependency factory.

These exercise the inner async `_check_access` directly with a stubbed
TenantContext, not via TestClient. The contract under test is small:

  - tier >= min_level → returns ctx unchanged
  - tier <  min_level → raises HTTPException(402) with the body shape the
    frontend uses to pick paywall copy
  - is_platform_admin always bypasses the gate

The full HTTP path is covered by existing route tests; here we just pin
the dependency's behavior.
"""
import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.core.tenant import require_access


def _ctx(access_level: str, is_platform_admin: bool = False) -> SimpleNamespace:
    return SimpleNamespace(
        access_level=access_level,
        is_platform_admin=is_platform_admin,
    )


def _run(dep, ctx):
    return asyncio.get_event_loop().run_until_complete(dep(ctx=ctx))


def test_full_passes_banner_only_gate():
    dep = require_access("banner_only")
    result = _run(dep, _ctx("full"))
    assert result.access_level == "full"


def test_banner_only_passes_banner_only_gate():
    dep = require_access("banner_only")
    result = _run(dep, _ctx("banner_only"))
    assert result.access_level == "banner_only"


def test_read_only_blocked_at_banner_only_gate():
    dep = require_access("banner_only")
    with pytest.raises(HTTPException) as exc_info:
        _run(dep, _ctx("read_only"))
    err = exc_info.value
    assert err.status_code == 402
    assert err.detail["error"] == "subscription_inactive"
    assert err.detail["tier"] == "read_only"
    assert err.detail["required"] == "banner_only"
    assert err.detail["upgrade_url"] == "/saas/settings?tab=billing"
    assert "trial has ended" in err.detail["message"].lower()


def test_locked_blocked_at_banner_only_gate():
    dep = require_access("banner_only")
    with pytest.raises(HTTPException) as exc_info:
        _run(dep, _ctx("locked"))
    err = exc_info.value
    assert err.status_code == 402
    assert err.detail["tier"] == "locked"
    assert "subscription is inactive" in err.detail["message"].lower()


def test_platform_admin_bypasses_gate():
    dep = require_access("banner_only")
    # Even a "locked" tier passes when is_platform_admin is True.
    result = _run(dep, _ctx("locked", is_platform_admin=True))
    assert result.is_platform_admin is True


def test_read_only_passes_read_only_gate():
    """A `require_access("read_only")` gate accepts read_only itself."""
    dep = require_access("read_only")
    result = _run(dep, _ctx("read_only"))
    assert result.access_level == "read_only"


def test_locked_blocked_at_read_only_gate():
    dep = require_access("read_only")
    with pytest.raises(HTTPException) as exc_info:
        _run(dep, _ctx("locked"))
    assert exc_info.value.status_code == 402
