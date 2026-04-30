"""SNS message signature verification.

Implements the verification algorithm documented at:
  https://docs.aws.amazon.com/sns/latest/dg/sns-verify-signature-of-message.html

This guards the SES bounce/complaint webhook against forged notifications. Without
it, any party that finds the URL could POST fake bounce events and add real users
to our suppression list — effectively a DoS against our outbound mail.

Pure module: no DB, no FastAPI types. Raises SignatureError on any verification
failure; the caller maps to HTTP 403.
"""
from __future__ import annotations

import base64
import re
from threading import Lock
from typing import Dict, Tuple
from urllib.parse import urlparse

import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509 import load_pem_x509_certificate

# Only AWS-hosted signing certificates are accepted. The hostname check is the
# single most important defence — without it, an attacker could supply their own
# cert URL and "sign" forged messages with their own key.
_AWS_SNS_HOST_RE = re.compile(r"^sns\.[a-z0-9\-]+\.amazonaws\.com$", re.IGNORECASE)

# Field order is part of the canonical string per the SNS spec. Different message
# types include different fields and they must be appended in this exact order.
_NOTIFICATION_FIELDS = ("Message", "MessageId", "Subject", "Timestamp", "TopicArn", "Type")
_SUBSCRIPTION_FIELDS = (
    "Message", "MessageId", "SubscribeURL", "Timestamp", "Token", "TopicArn", "Type",
)

# Cache fetched certs per URL — AWS rotates them rarely. A miss costs one HTTPS
# round trip; the cache holds the parsed public key so we skip x509 parsing too.
_CERT_CACHE: Dict[str, Tuple[rsa.RSAPublicKey, float]] = {}
_CERT_CACHE_LOCK = Lock()
_CERT_CACHE_TTL_SECONDS = 3600


class SignatureError(Exception):
    """Raised when an SNS message fails signature verification."""


def verify_sns_message(payload: dict) -> None:
    """Verify an SNS HTTP/HTTPS notification or subscription confirmation.

    Raises SignatureError on any failure. Returns None on success.
    """
    msg_type = payload.get("Type")
    if msg_type not in ("Notification", "SubscriptionConfirmation", "UnsubscribeConfirmation"):
        raise SignatureError(f"unsupported message Type: {msg_type!r}")

    cert_url = payload.get("SigningCertURL") or payload.get("SigningCertUrl")
    if not cert_url:
        raise SignatureError("missing SigningCertURL")
    _require_aws_sns_host(cert_url)

    signature_b64 = payload.get("Signature")
    if not signature_b64:
        raise SignatureError("missing Signature")
    try:
        signature = base64.b64decode(signature_b64)
    except (ValueError, TypeError) as e:
        raise SignatureError(f"signature is not valid base64: {e}")

    sig_version = payload.get("SignatureVersion", "1")
    if sig_version == "1":
        hash_algo = hashes.SHA1()
    elif sig_version == "2":
        hash_algo = hashes.SHA256()
    else:
        raise SignatureError(f"unsupported SignatureVersion: {sig_version!r}")

    public_key = _get_public_key(cert_url)
    canonical = _build_canonical_string(payload, msg_type)

    try:
        public_key.verify(
            signature,
            canonical.encode("utf-8"),
            padding.PKCS1v15(),
            hash_algo,
        )
    except InvalidSignature as e:
        raise SignatureError(f"signature verification failed: {e}")


def _require_aws_sns_host(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme != "https":
        raise SignatureError(f"non-HTTPS URL rejected: {url}")
    if not _AWS_SNS_HOST_RE.match(parsed.hostname or ""):
        raise SignatureError(f"non-AWS SNS host rejected: {parsed.hostname}")


def _get_public_key(cert_url: str) -> rsa.RSAPublicKey:
    import time
    now = time.monotonic()
    with _CERT_CACHE_LOCK:
        cached = _CERT_CACHE.get(cert_url)
        if cached and (now - cached[1]) < _CERT_CACHE_TTL_SECONDS:
            return cached[0]

    try:
        resp = httpx.get(cert_url, timeout=10)
        resp.raise_for_status()
    except httpx.HTTPError as e:
        raise SignatureError(f"failed to fetch signing cert from {cert_url}: {e}")

    try:
        cert = load_pem_x509_certificate(resp.content)
        public_key = cert.public_key()
    except Exception as e:
        raise SignatureError(f"failed to parse signing cert: {e}")

    if not isinstance(public_key, rsa.RSAPublicKey):
        raise SignatureError("signing cert public key is not RSA")

    with _CERT_CACHE_LOCK:
        _CERT_CACHE[cert_url] = (public_key, now)
    return public_key


def _build_canonical_string(payload: dict, msg_type: str) -> str:
    """Build the canonical string per the SNS signing spec.

    Format: for each (key, value) pair in spec-defined order, append
        f"{key}\\n{value}\\n"
    Skip pairs where the key is absent from the payload.
    """
    if msg_type == "Notification":
        fields = _NOTIFICATION_FIELDS
    else:
        fields = _SUBSCRIPTION_FIELDS

    parts = []
    for field in fields:
        if field in payload and payload[field] is not None:
            parts.append(field)
            parts.append(str(payload[field]))
    return "\n".join(parts) + "\n"


def _clear_cert_cache() -> None:
    """Test-only helper. Clears the in-memory certificate cache."""
    with _CERT_CACHE_LOCK:
        _CERT_CACHE.clear()
