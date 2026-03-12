"""
Auth Scoping Tenant Isolation Tests

Verifies that authentication-based org resolution correctly scopes data.

The CRM legacy endpoints use `get_user_or_api_key` + `get_org_id_for_user`
to resolve the requesting user's org. These tests prove that:
- The same endpoint returns different data for users in different orgs.
- An unauthenticated request is rejected (no accidental data leak).
- A token for a non-existent user is rejected.
"""
from starlette.testclient import TestClient
from tests.conftest import ORG_A_ID, ORG_B_ID, app
from .conftest import make_lead


class TestAuthScopingIsolation:
    """Auth-based org resolution must scope responses correctly."""

    def test_same_endpoint_different_data_per_user(
        self, client_a, client_b, db_session, seed_users
    ):
        """GET /crm/leads returns different leads for different authenticated users."""
        make_lead(db_session, organization_id=ORG_A_ID, contact_name="Auth-A-Lead")
        make_lead(db_session, organization_id=ORG_B_ID, contact_name="Auth-B-Lead")
        db_session.commit()

        resp_a = client_a.get("/crm/leads")
        resp_b = client_b.get("/crm/leads")
        assert resp_a.status_code == 200
        assert resp_b.status_code == 200

        names_a = {l["contact_name"] for l in resp_a.json()["leads"]}
        names_b = {l["contact_name"] for l in resp_b.json()["leads"]}

        # Each org sees only its own lead
        assert "Auth-A-Lead" in names_a and "Auth-B-Lead" not in names_a
        assert "Auth-B-Lead" in names_b and "Auth-A-Lead" not in names_b

        # No overlap in lead sets
        assert names_a.isdisjoint(names_b), \
            f"Lead overlap between orgs: {names_a & names_b}"

    def test_unauthenticated_request_rejected(self, db_session, seed_users):
        """Endpoints reject unauthenticated requests — no accidental data leak."""
        from app.db.session import get_db

        def _override_get_db():
            try:
                yield db_session
            finally:
                pass

        app.dependency_overrides[get_db] = _override_get_db

        with TestClient(app) as anon_client:
            # No Authorization header
            resp = anon_client.get("/crm/leads")
            assert resp.status_code in (401, 403), \
                f"Unauthenticated request returned {resp.status_code}, expected 401/403"

    def test_invalid_token_rejected(self, db_session, seed_users):
        """A fabricated token is rejected — cannot impersonate another org."""
        from app.db.session import get_db

        def _override_get_db():
            try:
                yield db_session
            finally:
                pass

        app.dependency_overrides[get_db] = _override_get_db

        with TestClient(app) as bad_client:
            bad_client.headers.update({"Authorization": "Bearer totally-bogus-token"})
            resp = bad_client.get("/crm/leads")
            assert resp.status_code in (401, 403), \
                f"Invalid token returned {resp.status_code}, expected 401/403"