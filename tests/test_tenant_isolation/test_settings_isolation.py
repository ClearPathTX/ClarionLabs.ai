"""
Organization Settings Tenant Isolation Tests

Verifies that organization settings (GET /saas/settings, PUT /saas/settings)
are scoped to the requesting user's organization.
Org A cannot read or modify Org B's settings.
"""
from tests.conftest import ORG_A_ID, ORG_B_ID


class TestSettingsIsolation:
    """Org A must never see or modify Org B settings."""

    def test_get_settings_returns_own_org_only(
        self, client_a, client_b, db_session, seed_users
    ):
        """GET /saas/settings returns the requesting org's settings, not the other's."""
        # First, set a distinguishing setting for each org
        resp_a_put = client_a.put("/saas/settings", json={
            "settings": {"org_marker": "alpha_setting"},
        })
        assert resp_a_put.status_code == 200

        resp_b_put = client_b.put("/saas/settings", json={
            "settings": {"org_marker": "beta_setting"},
        })
        assert resp_b_put.status_code == 200

        # Now read back — each should see only their own
        resp_a = client_a.get("/saas/settings")
        assert resp_a.status_code == 200
        settings_a = resp_a.json()["settings"]
        assert settings_a["org_marker"] == "alpha_setting"

        resp_b = client_b.get("/saas/settings")
        assert resp_b.status_code == 200
        settings_b = resp_b.json()["settings"]
        assert settings_b["org_marker"] == "beta_setting"

    def test_put_settings_cannot_modify_other_org(
        self, client_a, client_b, db_session, seed_users
    ):
        """PUT /saas/settings by Org A never modifies Org B's settings."""
        # Org B sets a canary value
        client_b.put("/saas/settings", json={
            "settings": {"canary": "untouched"},
        })

        # Org A updates settings — should only affect Org A
        client_a.put("/saas/settings", json={
            "settings": {"canary": "org_a_value", "extra": "only_a"},
        })

        # Verify Org B canary is untouched
        resp_b = client_b.get("/saas/settings")
        assert resp_b.status_code == 200
        settings_b = resp_b.json()["settings"]
        assert settings_b["canary"] == "untouched", \
            f"Org B setting was modified by Org A: canary={settings_b['canary']}"
        assert settings_b.get("extra") is None, \
            "Org A's 'extra' key leaked into Org B settings"