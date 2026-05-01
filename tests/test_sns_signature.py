"""Unit tests for SNS message signature verification.

The verifier is the trust boundary for the SES bounce/complaint webhook —
without it, anyone reaching the URL could forge bounces and add real users
to the suppression list. These tests cover the security-critical edges:
non-AWS cert hosts, non-HTTPS URLs, missing fields, bad signature versions.

End-to-end RSA verification against a real cert is not exercised here — that
would require either a fixture cert or hitting AWS in CI. The webhook tests
flip AWS_SES_SIGNATURE_VERIFY_ENABLED=false to bypass this layer; the
verifier itself is exercised at the level we control.
"""
import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-tenant-isolation-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")

import pytest

from app.services.sns_signature import (
    SignatureError,
    _build_canonical_string,
    _require_aws_sns_host,
    verify_sns_message,
)


class TestRequireAwsSnsHost:
    def test_accepts_us_east_2(self):
        _require_aws_sns_host("https://sns.us-east-2.amazonaws.com/cert.pem")

    def test_accepts_us_east_1(self):
        _require_aws_sns_host("https://sns.us-east-1.amazonaws.com/cert.pem")

    def test_accepts_eu_west_1(self):
        _require_aws_sns_host("https://sns.eu-west-1.amazonaws.com/cert.pem")

    def test_rejects_non_aws_host(self):
        with pytest.raises(SignatureError, match="non-AWS SNS host"):
            _require_aws_sns_host("https://attacker.example.com/cert.pem")

    def test_rejects_lookalike_host(self):
        # Common typosquat target — must not match.
        with pytest.raises(SignatureError, match="non-AWS SNS host"):
            _require_aws_sns_host("https://sns.us-east-2.amazonaws.com.evil.com/cert.pem")

    def test_rejects_subdomain_of_amazonaws(self):
        with pytest.raises(SignatureError, match="non-AWS SNS host"):
            _require_aws_sns_host("https://malicious.sns.us-east-2.amazonaws.com/cert.pem")

    def test_rejects_http(self):
        with pytest.raises(SignatureError, match="non-HTTPS"):
            _require_aws_sns_host("http://sns.us-east-2.amazonaws.com/cert.pem")

    def test_rejects_no_scheme(self):
        with pytest.raises(SignatureError):
            _require_aws_sns_host("sns.us-east-2.amazonaws.com/cert.pem")


class TestVerifySnsMessage:
    def _base_payload(self) -> dict:
        return {
            "Type": "Notification",
            "MessageId": "abc-123",
            "TopicArn": "arn:aws:sns:us-east-2:111:bounces",
            "Message": "{}",
            "Timestamp": "2026-04-29T00:00:00.000Z",
            "SignatureVersion": "1",
            "Signature": "ZmFrZQ==",
            "SigningCertURL": "https://sns.us-east-2.amazonaws.com/cert.pem",
        }

    def test_rejects_unsupported_type(self):
        payload = self._base_payload()
        payload["Type"] = "Garbage"
        with pytest.raises(SignatureError, match="unsupported message Type"):
            verify_sns_message(payload)

    def test_rejects_missing_signing_cert_url(self):
        payload = self._base_payload()
        del payload["SigningCertURL"]
        with pytest.raises(SignatureError, match="missing SigningCertURL"):
            verify_sns_message(payload)

    def test_rejects_non_aws_signing_cert_url(self):
        payload = self._base_payload()
        payload["SigningCertURL"] = "https://evil.com/cert.pem"
        with pytest.raises(SignatureError, match="non-AWS SNS host"):
            verify_sns_message(payload)

    def test_rejects_missing_signature(self):
        payload = self._base_payload()
        del payload["Signature"]
        with pytest.raises(SignatureError, match="missing Signature"):
            verify_sns_message(payload)

    def test_rejects_non_base64_signature(self):
        payload = self._base_payload()
        payload["Signature"] = "!!!not-base64!!!"
        with pytest.raises(SignatureError, match="not valid base64"):
            verify_sns_message(payload)

    def test_rejects_unsupported_signature_version(self):
        payload = self._base_payload()
        payload["SignatureVersion"] = "99"
        with pytest.raises(SignatureError, match="unsupported SignatureVersion"):
            verify_sns_message(payload)


class TestBuildCanonicalString:
    def test_notification_field_order(self):
        payload = {
            "Type": "Notification",
            "MessageId": "abc-123",
            "TopicArn": "arn:aws:sns:us-east-2:111:bounces",
            "Subject": "Bounce",
            "Message": "{}",
            "Timestamp": "2026-04-29T00:00:00.000Z",
            # Extra fields that should NOT appear in the canonical string.
            "Signature": "should-be-ignored",
            "SignatureVersion": "1",
        }
        canonical = _build_canonical_string(payload, "Notification")
        # Spec order: Message, MessageId, Subject, Timestamp, TopicArn, Type
        assert canonical == (
            "Message\n{}\n"
            "MessageId\nabc-123\n"
            "Subject\nBounce\n"
            "Timestamp\n2026-04-29T00:00:00.000Z\n"
            "TopicArn\narn:aws:sns:us-east-2:111:bounces\n"
            "Type\nNotification\n"
        )

    def test_notification_skips_optional_subject(self):
        payload = {
            "Type": "Notification",
            "MessageId": "abc-123",
            "TopicArn": "arn:aws:sns:us-east-2:111:bounces",
            "Message": "{}",
            "Timestamp": "2026-04-29T00:00:00.000Z",
        }
        canonical = _build_canonical_string(payload, "Notification")
        assert "Subject" not in canonical

    def test_subscription_confirmation_field_order(self):
        payload = {
            "Type": "SubscriptionConfirmation",
            "MessageId": "sub-1",
            "Token": "tkn",
            "TopicArn": "arn:aws:sns:us-east-2:111:bounces",
            "Message": "Hello",
            "SubscribeURL": "https://sns.us-east-2.amazonaws.com/?Action=ConfirmSubscription",
            "Timestamp": "2026-04-29T00:00:00.000Z",
        }
        canonical = _build_canonical_string(payload, "SubscriptionConfirmation")
        # Spec order: Message, MessageId, SubscribeURL, Timestamp, Token, TopicArn, Type
        lines = canonical.split("\n")
        # Verify pairs appear in order, regardless of content.
        keys_in_order = [lines[i] for i in range(0, len(lines) - 1, 2)]
        assert keys_in_order == [
            "Message", "MessageId", "SubscribeURL", "Timestamp", "Token", "TopicArn", "Type"
        ]
