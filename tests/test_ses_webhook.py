"""Integration tests for the SES bounce/complaint webhook.

Sets AWS_SES_SIGNATURE_VERIFY_ENABLED=false so we can POST synthetic SNS
payloads without forging a real signing certificate. Signature verification
itself is exercised in test_sns_signature.py.
"""
import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-tenant-isolation-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ["AWS_SES_SIGNATURE_VERIFY_ENABLED"] = "false"

import json
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool


# SQLite doesn't have JSONB — render it as TEXT for the test database. The
# main conftest does the same; we duplicate it here so this file runs
# standalone without depending on the broader test fixture chain.
@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "TEXT"

from app.core.config import settings
from app.db.session import Base, get_db
from app.models.sqlalchemy_models import EmailDeliveryEvent, EmailSuppression
from app.routes import ses_webhook_api
from app.services import email_suppression as email_suppression_module


# Force the loaded settings instance to honor the env var we set above —
# Settings is constructed at app import time, so we patch the live attribute.
settings.AWS_SES_SIGNATURE_VERIFY_ENABLED = False


@pytest.fixture
def client():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(
        bind=engine,
        tables=[EmailDeliveryEvent.__table__, EmailSuppression.__table__],
    )
    TestSession = sessionmaker(bind=engine)

    app = FastAPI()
    app.include_router(ses_webhook_api.router)

    def _get_test_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _get_test_db

    with patch.object(email_suppression_module, "SessionLocal", TestSession):
        yield TestClient(app), TestSession


def _bounce_payload(message_id: str = "sns-msg-1", bounce_type: str = "Permanent",
                    recipients=None, original_message_id: str = "ses-msg-1") -> dict:
    inner = {
        "notificationType": "Bounce",
        "bounce": {
            "bounceType": bounce_type,
            "bounceSubType": "General",
            "bouncedRecipients": [
                {"emailAddress": addr} for addr in (recipients or ["bounce@example.com"])
            ],
        },
        "mail": {
            "messageId": original_message_id,
            "destination": recipients or ["bounce@example.com"],
        },
    }
    return {
        "Type": "Notification",
        "MessageId": message_id,
        "TopicArn": "arn:aws:sns:us-east-2:111:bounces",
        "Message": json.dumps(inner),
        "Timestamp": "2026-04-29T00:00:00.000Z",
        "SignatureVersion": "1",
        "Signature": "ZmFrZQ==",
        "SigningCertURL": "https://sns.us-east-2.amazonaws.com/cert.pem",
    }


def _complaint_payload(message_id: str = "sns-msg-c1", recipients=None) -> dict:
    inner = {
        "notificationType": "Complaint",
        "complaint": {
            "complaintFeedbackType": "abuse",
            "complainedRecipients": [
                {"emailAddress": addr} for addr in (recipients or ["complainer@example.com"])
            ],
        },
        "mail": {
            "messageId": "ses-msg-c1",
            "destination": recipients or ["complainer@example.com"],
        },
    }
    return {
        "Type": "Notification",
        "MessageId": message_id,
        "TopicArn": "arn:aws:sns:us-east-2:111:bounces",
        "Message": json.dumps(inner),
        "Timestamp": "2026-04-29T00:00:00.000Z",
        "SignatureVersion": "1",
        "Signature": "ZmFrZQ==",
        "SigningCertURL": "https://sns.us-east-2.amazonaws.com/cert.pem",
    }


class TestPermanentBounce:
    def test_creates_event_and_suppression(self, client):
        test_client, TestSession = client
        resp = test_client.post("/webhooks/ses", json=_bounce_payload())
        assert resp.status_code == 200
        body = resp.json()
        assert body["processed"] == 1
        assert body["suppressed"] == 1
        assert body["notification_type"] == "Bounce"

        db = TestSession()
        events = db.query(EmailDeliveryEvent).all()
        assert len(events) == 1
        assert events[0].event_type == "Bounce"
        assert events[0].bounce_type == "Permanent"
        assert events[0].recipient_email == "bounce@example.com"

        suppressions = db.query(EmailSuppression).all()
        assert len(suppressions) == 1
        assert suppressions[0].email == "bounce@example.com"
        assert suppressions[0].reason == "hard_bounce"
        db.close()


class TestTransientBounce:
    def test_records_event_but_does_not_suppress(self, client):
        test_client, TestSession = client
        resp = test_client.post(
            "/webhooks/ses",
            json=_bounce_payload(message_id="sns-transient-1", bounce_type="Transient"),
        )
        assert resp.status_code == 200
        assert resp.json()["suppressed"] == 0

        db = TestSession()
        assert db.query(EmailDeliveryEvent).count() == 1
        assert db.query(EmailSuppression).count() == 0
        db.close()


class TestComplaint:
    def test_creates_event_and_suppression(self, client):
        test_client, TestSession = client
        resp = test_client.post("/webhooks/ses", json=_complaint_payload())
        assert resp.status_code == 200
        body = resp.json()
        assert body["suppressed"] == 1

        db = TestSession()
        suppression = db.query(EmailSuppression).first()
        assert suppression.email == "complainer@example.com"
        assert suppression.reason == "complaint"
        db.close()


class TestIdempotency:
    def test_replayed_message_id_is_deduped(self, client):
        test_client, TestSession = client
        payload = _bounce_payload(message_id="sns-replay-1")
        first = test_client.post("/webhooks/ses", json=payload)
        second = test_client.post("/webhooks/ses", json=payload)

        assert first.status_code == 200
        assert first.json()["processed"] == 1
        assert second.status_code == 200
        assert second.json() == {"deduped": True}

        db = TestSession()
        assert db.query(EmailDeliveryEvent).count() == 1
        assert db.query(EmailSuppression).count() == 1
        db.close()


class TestSubscriptionConfirmation:
    def test_auto_confirms_aws_subscribe_url(self, client):
        test_client, _ = client
        payload = {
            "Type": "SubscriptionConfirmation",
            "MessageId": "sub-1",
            "Token": "tkn",
            "TopicArn": "arn:aws:sns:us-east-2:111:bounces",
            "Message": "Hello",
            "SubscribeURL": "https://sns.us-east-2.amazonaws.com/?Action=ConfirmSubscription",
            "Timestamp": "2026-04-29T00:00:00.000Z",
            "SignatureVersion": "1",
            "Signature": "ZmFrZQ==",
            "SigningCertURL": "https://sns.us-east-2.amazonaws.com/cert.pem",
        }
        with patch("app.routes.ses_webhook_api.httpx.get") as mock_get:
            mock_get.return_value.raise_for_status.return_value = None
            resp = test_client.post("/webhooks/ses", json=payload)

        assert resp.status_code == 200
        assert resp.json() == {"confirmed": True}
        mock_get.assert_called_once_with(
            "https://sns.us-east-2.amazonaws.com/?Action=ConfirmSubscription",
            timeout=10,
        )

    def test_rejects_non_aws_subscribe_url(self, client):
        test_client, _ = client
        payload = {
            "Type": "SubscriptionConfirmation",
            "MessageId": "sub-2",
            "Token": "tkn",
            "TopicArn": "arn:aws:sns:us-east-2:111:bounces",
            "Message": "Hello",
            "SubscribeURL": "https://attacker.example.com/?Action=ConfirmSubscription",
            "Timestamp": "2026-04-29T00:00:00.000Z",
            "SignatureVersion": "1",
            "Signature": "ZmFrZQ==",
            "SigningCertURL": "https://sns.us-east-2.amazonaws.com/cert.pem",
        }
        with patch("app.routes.ses_webhook_api.httpx.get") as mock_get:
            resp = test_client.post("/webhooks/ses", json=payload)
        assert resp.status_code == 403
        mock_get.assert_not_called()


class TestSignatureVerification:
    """Confirms signature verification is honored when toggled on."""

    def test_invalid_signature_returns_403_when_verification_enabled(self, client):
        test_client, TestSession = client
        # Re-enable verification just for this test.
        with patch.object(settings, "AWS_SES_SIGNATURE_VERIFY_ENABLED", True):
            resp = test_client.post("/webhooks/ses", json=_bounce_payload())
        assert resp.status_code == 403

        # No DB writes on rejection.
        db = TestSession()
        assert db.query(EmailDeliveryEvent).count() == 0
        assert db.query(EmailSuppression).count() == 0
        db.close()


class TestMalformedPayloads:
    def test_non_json_body_returns_400(self, client):
        test_client, _ = client
        resp = test_client.post(
            "/webhooks/ses",
            content=b"not json",
            headers={"Content-Type": "application/json"},
        )
        assert resp.status_code == 400

    def test_unsupported_type_returns_400(self, client):
        test_client, _ = client
        resp = test_client.post(
            "/webhooks/ses",
            json={"Type": "Garbage", "MessageId": "x"},
        )
        assert resp.status_code == 400

    def test_missing_message_id_returns_400(self, client):
        test_client, _ = client
        payload = _bounce_payload()
        del payload["MessageId"]
        resp = test_client.post("/webhooks/ses", json=payload)
        assert resp.status_code == 400
