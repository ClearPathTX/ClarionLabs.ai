"""
Tests for the listen-in / whisper coaching endpoints (Feature 1).

Mocks the Twilio Conference participants API and the Redis store to verify:
- A coach is added with coaching=True call_sid_to_coach=<rep> (whisper mode —
  Twilio routes coach audio only to the named rep, not the lead)
- Cross-org calls are rejected (tenant isolation)
- Cross-flow records (warm transfer / 3-way) are rejected
- Idempotency: re-listening as the same coach is a no-op
- listen-out removes only the requesting coach
- /my/live-calls returns org-scoped active live_call records
"""

from unittest.mock import patch, MagicMock

import pytest

from fastapi.testclient import TestClient

from app.main import app
from app.core.security import get_current_active_user
from app.core.tenant import get_tenant_context


class _FakeCoach:
    id = "coach_user_1"
    full_name = "Coach Carter"
    email = "coach@example.com"
    is_active = True
    organization_id = "org_a"


class _FakeTenantCtx:
    org_id = "org_a"


@pytest.fixture
def coach_client():
    """TestClient authenticated as a coach in org_a with CSRF header set."""
    async def _override_user():
        return _FakeCoach()

    async def _override_tenant():
        return _FakeTenantCtx()

    app.dependency_overrides[get_current_active_user] = _override_user
    app.dependency_overrides[get_tenant_context] = _override_tenant
    with TestClient(app) as client:
        client.headers.update({"X-Requested-With": "XMLHttpRequest"})
        yield client
    app.dependency_overrides.clear()


def _live_call_state():
    """Standard Redis conference record for an in-progress live_call."""
    return {
        "conference_name": "live_CAabc_xyz",
        "rep_call_sid": "CA_rep_leg",
        "rep_id": "user_rep",
        "started_at": "2026-05-20T00:00:00",
        "kind": "live_call",
        "coach_participants": [],
    }


def _active_call_record(org_id="org_a"):
    rec = MagicMock()
    rec.call_sid = "CA_active"
    rec.from_number = "+15551234567"
    rec.organization_id = org_id
    rec.lead_name = "Test Lead"
    rec.to_number = "+15559998888"
    rec.account_name = "Test Facility"
    rec.transfer_to_name = "Rep Smith"
    return rec


class TestListenIn:
    """POST /auto-dialer/my/listen-in"""

    def test_adds_coaching_participant_with_whisper_flags(self, coach_client):
        store = MagicMock()
        store.get_warm_transfer.return_value = _live_call_state()
        store.get_active_call.return_value = ("user_rep", _active_call_record())

        twilio = MagicMock()
        # conferences(name).participants.create(...) returns an object with .call_sid
        twilio.conferences.return_value.participants.create.return_value = MagicMock(
            call_sid="CA_coach_leg"
        )

        with patch("app.services.dialer_redis_store.get_dialer_store", return_value=store), \
             patch("twilio.rest.Client", return_value=twilio):
            res = coach_client.post(
                "/auto-dialer/my/listen-in",
                json={"call_sid": "CA_active"},
            )

        assert res.status_code == 200, res.text
        body = res.json()
        assert body["coach_participant_sid"] == "CA_coach_leg"
        assert body["conference_name"] == "live_CAabc_xyz"

        # Verify the participant was created with the correct whisper flags.
        # `coaching=True` + `call_sid_to_coach` is the Twilio whisper primitive:
        # the coach's audio goes ONLY to the named rep, not the lead. NO
        # `muted` flag — muted=True would silence the coach for everyone
        # including the rep, defeating the point of whisper coaching.
        twilio.conferences.assert_called_with("live_CAabc_xyz")
        create_kwargs = twilio.conferences.return_value.participants.create.call_args.kwargs
        assert create_kwargs["to"] == "client:coach_coach_user_1"
        assert create_kwargs["coaching"] is True
        assert create_kwargs["call_sid_to_coach"] == "CA_rep_leg"
        # Regression guard: do NOT set muted=True (we shipped that once and
        # the rep couldn't hear the coach).
        assert "muted" not in create_kwargs or create_kwargs.get("muted") is False

        # The Redis record must now include this coach.
        store.set_warm_transfer.assert_called_once()
        _stored_sid, stored_data = store.set_warm_transfer.call_args.args[:2]
        coaches = stored_data["coach_participants"]
        assert len(coaches) == 1
        assert coaches[0]["coach_id"] == "coach_user_1"
        assert coaches[0]["coach_call_sid"] == "CA_coach_leg"

    def test_rejects_cross_org_call(self, coach_client):
        store = MagicMock()
        store.get_warm_transfer.return_value = _live_call_state()
        # The active call belongs to a different org.
        store.get_active_call.return_value = ("user_other", _active_call_record(org_id="org_b"))

        with patch("app.services.dialer_redis_store.get_dialer_store", return_value=store), \
             patch("twilio.rest.Client", return_value=MagicMock()):
            res = coach_client.post(
                "/auto-dialer/my/listen-in",
                json={"call_sid": "CA_active"},
            )

        assert res.status_code == 403
        store.set_warm_transfer.assert_not_called()

    def test_rejects_warm_transfer_kind(self, coach_client):
        store = MagicMock()
        store.get_warm_transfer.return_value = {"kind": "warm_transfer"}

        with patch("app.services.dialer_redis_store.get_dialer_store", return_value=store), \
             patch("twilio.rest.Client", return_value=MagicMock()):
            res = coach_client.post(
                "/auto-dialer/my/listen-in",
                json={"call_sid": "CA_active"},
            )

        assert res.status_code == 409

    def test_404_when_no_conference(self, coach_client):
        store = MagicMock()
        store.get_warm_transfer.return_value = None

        with patch("app.services.dialer_redis_store.get_dialer_store", return_value=store), \
             patch("twilio.rest.Client", return_value=MagicMock()):
            res = coach_client.post(
                "/auto-dialer/my/listen-in",
                json={"call_sid": "CA_missing"},
            )

        assert res.status_code == 404

    def test_idempotent_when_already_coaching(self, coach_client):
        state = _live_call_state()
        state["coach_participants"] = [
            {
                "coach_id": "coach_user_1",
                "coach_name": "Coach Carter",
                "coach_call_sid": "CA_existing_coach_leg",
            }
        ]
        store = MagicMock()
        store.get_warm_transfer.return_value = state
        store.get_active_call.return_value = ("user_rep", _active_call_record())

        twilio = MagicMock()

        with patch("app.services.dialer_redis_store.get_dialer_store", return_value=store), \
             patch("twilio.rest.Client", return_value=twilio):
            res = coach_client.post(
                "/auto-dialer/my/listen-in",
                json={"call_sid": "CA_active"},
            )

        assert res.status_code == 200
        body = res.json()
        assert body.get("already_coaching") is True
        assert body["coach_participant_sid"] == "CA_existing_coach_leg"
        # No new participant should have been created.
        twilio.conferences.return_value.participants.create.assert_not_called()

    def test_rejects_missing_call_sid(self, coach_client):
        res = coach_client.post("/auto-dialer/my/listen-in", json={})
        assert res.status_code == 400


class TestListenOut:
    """POST /auto-dialer/my/listen-out"""

    def test_ends_only_requesting_coach_leg(self, coach_client):
        state = _live_call_state()
        state["coach_participants"] = [
            {"coach_id": "coach_user_1", "coach_name": "Coach Carter", "coach_call_sid": "CA_carter"},
            {"coach_id": "coach_user_2", "coach_name": "Other Coach", "coach_call_sid": "CA_other"},
        ]
        store = MagicMock()
        store.get_warm_transfer.return_value = state

        twilio = MagicMock()

        with patch("app.services.dialer_redis_store.get_dialer_store", return_value=store), \
             patch("twilio.rest.Client", return_value=twilio):
            res = coach_client.post(
                "/auto-dialer/my/listen-out",
                json={"call_sid": "CA_active"},
            )

        assert res.status_code == 200
        assert res.json()["stopped_coaching"] is True
        # Only Carter's leg should have been ended.
        twilio.calls.assert_called_once_with("CA_carter")
        twilio.calls("CA_carter").update.assert_called_once_with(status="completed")

        # The other coach is preserved in the Redis record.
        store.set_warm_transfer.assert_called_once()
        _sid, updated = store.set_warm_transfer.call_args.args[:2]
        remaining = updated["coach_participants"]
        assert len(remaining) == 1
        assert remaining[0]["coach_id"] == "coach_user_2"

    def test_404_when_not_coaching(self, coach_client):
        state = _live_call_state()  # empty coach_participants
        store = MagicMock()
        store.get_warm_transfer.return_value = state

        with patch("app.services.dialer_redis_store.get_dialer_store", return_value=store), \
             patch("twilio.rest.Client", return_value=MagicMock()):
            res = coach_client.post(
                "/auto-dialer/my/listen-out",
                json={"call_sid": "CA_active"},
            )

        assert res.status_code == 404


class TestLiveCalls:
    """GET /auto-dialer/my/live-calls"""

    def test_returns_only_org_scoped_live_calls(self, coach_client):
        store = MagicMock()
        # Two active calls in this org, one is a warm transfer (should be filtered out).
        store.get_all_active_calls_for_org.return_value = [
            ("user_rep_1", _active_call_record()),
        ]
        # Conference state for the only call.
        store.get_warm_transfer.return_value = _live_call_state()

        with patch("app.services.dialer_redis_store.get_dialer_store", return_value=store):
            res = coach_client.get("/auto-dialer/my/live-calls")

        assert res.status_code == 200
        calls = res.json()["calls"]
        assert len(calls) == 1
        row = calls[0]
        assert row["call_sid"] == "CA_active"
        assert row["lead_name"] == "Test Lead"
        assert row["is_conference_ready"] is True
        assert row["active_coaches"] == []
        assert row["i_am_coaching"] is False

    def test_filters_out_warm_transfer_kinds(self, coach_client):
        store = MagicMock()
        store.get_all_active_calls_for_org.return_value = [
            ("user_rep_1", _active_call_record()),
        ]
        # Conference exists but it's a warm transfer — should not appear in
        # the listen-in surface.
        store.get_warm_transfer.return_value = {"kind": "warm_transfer"}

        with patch("app.services.dialer_redis_store.get_dialer_store", return_value=store):
            res = coach_client.get("/auto-dialer/my/live-calls")

        assert res.status_code == 200
        assert res.json()["calls"] == []

    def test_shows_i_am_coaching_when_user_is_already_in_call(self, coach_client):
        state = _live_call_state()
        state["coach_participants"] = [
            {"coach_id": "coach_user_1", "coach_name": "Coach Carter", "coach_call_sid": "CA_x"},
        ]
        store = MagicMock()
        store.get_all_active_calls_for_org.return_value = [
            ("user_rep_1", _active_call_record()),
        ]
        store.get_warm_transfer.return_value = state

        with patch("app.services.dialer_redis_store.get_dialer_store", return_value=store):
            res = coach_client.get("/auto-dialer/my/live-calls")

        row = res.json()["calls"][0]
        assert row["i_am_coaching"] is True
        assert len(row["active_coaches"]) == 1
        assert row["active_coaches"][0]["coach_id"] == "coach_user_1"
