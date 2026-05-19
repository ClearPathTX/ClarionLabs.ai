"""Unit tests for app.core.facility_roles (Epic 12 Phase 0.6)."""
import pytest

from app.core.facility_roles import (
    FacilityAccessRole,
    FacilityAccessLevel,
    role_at_least,
    normalize_role,
)


class TestFacilityAccessRole:
    def test_role_values_match_db_constraint(self):
        """The CHECK constraint in migration 207 accepts only these three."""
        assert FacilityAccessRole.VIEWER.value == "viewer"
        assert FacilityAccessRole.EDITOR.value == "editor"
        assert FacilityAccessRole.ADMIN.value == "admin"


class TestFacilityAccessLevel:
    def test_level_values(self):
        assert FacilityAccessLevel.SPECIFIC.value == "specific"
        assert FacilityAccessLevel.ALL.value == "all"


class TestRoleAtLeast:
    def test_admin_satisfies_all(self):
        assert role_at_least(FacilityAccessRole.ADMIN, FacilityAccessRole.VIEWER)
        assert role_at_least(FacilityAccessRole.ADMIN, FacilityAccessRole.EDITOR)
        assert role_at_least(FacilityAccessRole.ADMIN, FacilityAccessRole.ADMIN)

    def test_editor_satisfies_viewer_and_editor(self):
        assert role_at_least(FacilityAccessRole.EDITOR, FacilityAccessRole.VIEWER)
        assert role_at_least(FacilityAccessRole.EDITOR, FacilityAccessRole.EDITOR)
        assert not role_at_least(FacilityAccessRole.EDITOR, FacilityAccessRole.ADMIN)

    def test_viewer_satisfies_only_viewer(self):
        assert role_at_least(FacilityAccessRole.VIEWER, FacilityAccessRole.VIEWER)
        assert not role_at_least(FacilityAccessRole.VIEWER, FacilityAccessRole.EDITOR)
        assert not role_at_least(FacilityAccessRole.VIEWER, FacilityAccessRole.ADMIN)

    def test_none_actual_returns_false(self):
        """No assignment means no access — even for the VIEWER floor."""
        assert not role_at_least(None, FacilityAccessRole.VIEWER)
        assert not role_at_least(None, FacilityAccessRole.ADMIN)

    def test_accepts_string_inputs(self):
        """Callers can pass raw role strings from JWT claims directly."""
        assert role_at_least("admin", "editor")
        assert role_at_least("editor", FacilityAccessRole.VIEWER)
        assert not role_at_least("viewer", "admin")

    def test_unknown_string_raises(self):
        with pytest.raises(ValueError):
            role_at_least("superadmin", FacilityAccessRole.ADMIN)
        with pytest.raises(ValueError):
            role_at_least(FacilityAccessRole.ADMIN, "owner")


class TestNormalizeRole:
    def test_normalizes_valid_strings(self):
        assert normalize_role("viewer") == FacilityAccessRole.VIEWER
        assert normalize_role("editor") == FacilityAccessRole.EDITOR
        assert normalize_role("admin") == FacilityAccessRole.ADMIN

    def test_returns_none_for_empty(self):
        assert normalize_role(None) is None
        assert normalize_role("") is None

    def test_raises_on_unknown(self):
        with pytest.raises(ValueError):
            normalize_role("owner")
