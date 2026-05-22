"""
Tests for the 3-way conference endpoints in app/routes/auto_dialer/my.py.

The endpoints under test reuse the existing warm-transfer Conference primitive
with a `kind="three_way"` flag on the Redis record. These tests mock the
Redis store and Twilio REST client to verify the call topology, state
transitions, and cross-flow guards without making real API calls.
"""

from unittest.mock import patch, MagicMock

import pytest

from fastapi.testclient import TestClient

from app.main import app
from app.core.security import get_current_active_user


class _FakeRep:
    """Stub user for the rep — only the .id attribute is read by the endpoints."""
    id = "user_a"
    full_name = "Rep A"
    email = "a@example.com"
    is_active = True
    organization_id = "org_a"


@pytest.fixture
def dialer_client():
    """
    TestClient that bypasses auth (these tests verify endpoint logic, not auth)
    and pre-sets the CSRF header that the middleware requires for POST routes.
    """
    async def _override_user():
        return _FakeRep()

    app.dependency_overrides[get_current_active_user] = _override_user
    with TestClient(app) as client:
        client.headers.update({"X-Requested-With": "XMLHttpRequest"})
        yield client
    app.dependency_overrides.clear()


def _make_active_call(call_sid: str = "CA_active", from_number: str = "+15551234567"):
    """Build a stub active-call record matching the shape the endpoint reads."""
    rec = MagicMock()
    rec.call_sid = call_sid
    rec.from_number = from_number
    rec.organization_id = "org_a"
    return rec


class TestConferenceAdd:
    """POST /auto-dialer/my/conference-add"""

    def _patch_chain(self, store_mock, twilio_mock):
        """Helper: wires the two module-level imports both endpoints make."""
        return [
            patch("app.services.dialer_redis_store.get_dialer_store", return_value=store_mock),
            patch("twilio.rest.Client", return_value=twilio_mock),
        ]

    def test_starts_conference_with_three_way_kind(self, dialer_client):
        store = MagicMock()
        store.get_all_active_calls.return_value = [_make_active_call()]
        store.get_warm_transfer.return_value = None  # No prior transfer/conference
        twilio = MagicMock()
        twilio.calls.create.side_effect = [
            MagicMock(sid="CA_rep"),    # rep leg
            MagicMock(sid="CA_dest"),   # destination leg
        ]

        with patch("app.services.dialer_redis_store.get_dialer_store", return_value=store), \
             patch("twilio.rest.Client", return_value=twilio):
            res = dialer_client.post(
                "/auto-dialer/my/conference-add",
                json={"transfer_to": "+15559998888"},
            )

        assert res.status_code == 200, res.text
        body = res.json()
        assert body["status"] == "ok"
        assert body["call_sid"] == "CA_active"
        assert body["rep_call_sid"] == "CA_rep"
        assert body["dest_call_sid"] == "CA_dest"
        # Conference name uses the cf_ prefix to distinguish from warm transfers.
        assert body["conference_name"].startswith("cf_")

        # Verify Twilio interactions: 1 update (lead redirect) + 2 creates (rep + dest)
        twilio.calls.assert_called_with("CA_active")  # last call() lookup was for lead
        assert twilio.calls.create.call_count == 2

        # Verify the Redis record was stored with kind="three_way"
        store.set_warm_transfer.assert_called_once()
        stored_sid, stored_data = store.set_warm_transfer.call_args.args[:2]
        assert stored_sid == "CA_active"
        assert stored_data["kind"] == "three_way"
        assert stored_data["dest_call_sid"] == "CA_dest"
        assert stored_data["rep_call_sid"] == "CA_rep"
        assert stored_data["transfer_to"] == "+15559998888"

    def test_rejects_when_warm_transfer_in_progress(self, dialer_client):
        store = MagicMock()
        store.get_all_active_calls.return_value = [_make_active_call()]
        store.get_warm_transfer.return_value = {"kind": "warm_transfer", "conference_name": "wt_x"}

        with patch("app.services.dialer_redis_store.get_dialer_store", return_value=store), \
             patch("twilio.rest.Client", return_value=MagicMock()):
            res = dialer_client.post(
                "/auto-dialer/my/conference-add",
                json={"transfer_to": "+15559998888"},
            )

        assert res.status_code == 409
        assert "warm_transfer" in res.json()["detail"]
        store.set_warm_transfer.assert_not_called()

    def test_rejects_when_conference_already_in_progress(self, dialer_client):
        store = MagicMock()
        store.get_all_active_calls.return_value = [_make_active_call()]
        store.get_warm_transfer.return_value = {"kind": "three_way", "conference_name": "cf_x"}

        with patch("app.services.dialer_redis_store.get_dialer_store", return_value=store), \
             patch("twilio.rest.Client", return_value=MagicMock()):
            res = dialer_client.post(
                "/auto-dialer/my/conference-add",
                json={"transfer_to": "+15559998888"},
            )

        assert res.status_code == 409
        assert "three_way" in res.json()["detail"]

    def test_rejects_when_no_active_call(self, dialer_client):
        store = MagicMock()
        store.get_all_active_calls.return_value = []

        with patch("app.services.dialer_redis_store.get_dialer_store", return_value=store), \
             patch("twilio.rest.Client", return_value=MagicMock()):
            res = dialer_client.post(
                "/auto-dialer/my/conference-add",
                json={"transfer_to": "+15559998888"},
            )

        assert res.status_code == 404

    def test_rejects_missing_phone(self, dialer_client):
        res = dialer_client.post("/auto-dialer/my/conference-add", json={})
        assert res.status_code == 400

    def test_rejects_invalid_phone(self, dialer_client):
        res = dialer_client.post("/auto-dialer/my/conference-add", json={"transfer_to": "12345"})
        assert res.status_code == 400


class TestConferenceHangupThirdParty:
    """POST /auto-dialer/my/conference-hangup-third-party"""

    def test_ends_only_destination_leg(self, dialer_client):
        store = MagicMock()
        store.get_warm_transfer.return_value = {
            "kind": "three_way",
            "conference_name": "cf_abc",
            "rep_call_sid": "CA_rep",
            "dest_call_sid": "CA_dest",
            "rep_id": "user_a",
        }
        twilio = MagicMock()

        with patch("app.services.dialer_redis_store.get_dialer_store", return_value=store), \
             patch("twilio.rest.Client", return_value=twilio):
            res = dialer_client.post(
                "/auto-dialer/my/conference-hangup-third-party",
                json={"call_sid": "CA_active"},
            )

        assert res.status_code == 200
        assert res.json()["third_party_dropped"] is True

        # Only the destination SID should have been ended.
        twilio.calls.assert_called_once_with("CA_dest")
        twilio.calls("CA_dest").update.assert_called_once_with(status="completed")

        # Redis state for the conference should be cleared.
        store.delete_warm_transfer.assert_called_once_with("CA_active")
        # Active call must NOT be removed — rep is still on with the lead.
        store.remove_active_call.assert_not_called()

    def test_rejects_warm_transfer_record(self, dialer_client):
        store = MagicMock()
        store.get_warm_transfer.return_value = {
            "kind": "warm_transfer",
            "dest_call_sid": "CA_dest",
        }

        with patch("app.services.dialer_redis_store.get_dialer_store", return_value=store), \
             patch("twilio.rest.Client", return_value=MagicMock()):
            res = dialer_client.post(
                "/auto-dialer/my/conference-hangup-third-party",
                json={"call_sid": "CA_active"},
            )

        assert res.status_code == 409
        assert "warm transfer" in res.json()["detail"].lower()
        store.delete_warm_transfer.assert_not_called()

    def test_404_when_no_conference(self, dialer_client):
        store = MagicMock()
        store.get_warm_transfer.return_value = None

        with patch("app.services.dialer_redis_store.get_dialer_store", return_value=store), \
             patch("twilio.rest.Client", return_value=MagicMock()):
            res = dialer_client.post(
                "/auto-dialer/my/conference-hangup-third-party",
                json={"call_sid": "CA_active"},
            )

        assert res.status_code == 404


class TestConferenceEnd:
    """POST /auto-dialer/my/conference-end"""

    def test_ends_all_three_legs_and_cleans_up(self, dialer_client):
        store = MagicMock()
        store.get_warm_transfer.return_value = {
            "kind": "three_way",
            "conference_name": "cf_abc",
            "rep_call_sid": "CA_rep",
            "dest_call_sid": "CA_dest",
            "rep_id": "user_a",
        }
        twilio = MagicMock()

        with patch("app.services.dialer_redis_store.get_dialer_store", return_value=store), \
             patch("twilio.rest.Client", return_value=twilio):
            res = dialer_client.post(
                "/auto-dialer/my/conference-end",
                json={"call_sid": "CA_active"},
            )

        assert res.status_code == 200
        assert res.json()["conference_ended"] is True

        # All three SIDs must have been targeted for end via Twilio REST.
        ended_sids = [c.args[0] for c in twilio.calls.call_args_list]
        assert "CA_active" in ended_sids  # lead leg
        assert "CA_rep" in ended_sids
        assert "CA_dest" in ended_sids

        # Redis + rep state cleanup
        store.delete_warm_transfer.assert_called_once_with("CA_active")
        store.remove_active_call.assert_called_once()
        store.update_state_fields.assert_called_once()
        # rep_available should be set to True
        _, kwargs = store.update_state_fields.call_args
        assert kwargs.get("rep_available") is True

    def test_rejects_warm_transfer_record(self, dialer_client):
        store = MagicMock()
        store.get_warm_transfer.return_value = {
            "kind": "warm_transfer",
            "rep_call_sid": "CA_rep",
            "dest_call_sid": "CA_dest",
        }

        with patch("app.services.dialer_redis_store.get_dialer_store", return_value=store), \
             patch("twilio.rest.Client", return_value=MagicMock()):
            res = dialer_client.post(
                "/auto-dialer/my/conference-end",
                json={"call_sid": "CA_active"},
            )

        assert res.status_code == 409
        store.delete_warm_transfer.assert_not_called()

    def test_404_when_no_conference(self, dialer_client):
        store = MagicMock()
        store.get_warm_transfer.return_value = None

        with patch("app.services.dialer_redis_store.get_dialer_store", return_value=store), \
             patch("twilio.rest.Client", return_value=MagicMock()):
            res = dialer_client.post(
                "/auto-dialer/my/conference-end",
                json={"call_sid": "CA_active"},
            )

        assert res.status_code == 404

    def test_continues_when_one_leg_already_ended(self, dialer_client):
        """If a leg has already ended (Twilio raises), keep ending the others."""
        store = MagicMock()
        store.get_warm_transfer.return_value = {
            "kind": "three_way",
            "conference_name": "cf_abc",
            "rep_call_sid": "CA_rep",
            "dest_call_sid": "CA_dest",
            "rep_id": "user_a",
        }
        twilio = MagicMock()
        # First call() returns an object whose update() raises (lead already gone).
        # Subsequent calls return normal mocks.
        bad_call = MagicMock()
        bad_call.update.side_effect = Exception("call already completed")
        twilio.calls.side_effect = [bad_call, MagicMock(), MagicMock()]

        with patch("app.services.dialer_redis_store.get_dialer_store", return_value=store), \
             patch("twilio.rest.Client", return_value=twilio):
            res = dialer_client.post(
                "/auto-dialer/my/conference-end",
                json={"call_sid": "CA_active"},
            )

        # Endpoint swallows per-leg errors and still cleans up.
        assert res.status_code == 200
        store.delete_warm_transfer.assert_called_once_with("CA_active")
