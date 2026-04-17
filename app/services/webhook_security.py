"""
Webhook Security Utilities

Reusable FastAPI dependencies for hardening inbound webhook endpoints:
- Payload size limiting (tighter than global 10 MB)
- IP allowlisting (opt-in via env vars)
- Timestamp / replay-attack validation
- Standardised failure logging
"""

import ipaddress
import os
import time
from typing import Callable, Optional

from fastapi import HTTPException, Request
from loguru import logger


# =============================================================================
# Helpers
# =============================================================================

def _client_ip(request: Request) -> str:
    """Best-effort client IP that survives X-Forwarded-For spoofing.

    X-Forwarded-For is appended by every proxy in the chain, so a caller
    that connects directly to the task can forge the first entry. We count
    back from the rightmost entry by TRUSTED_PROXY_COUNT (default 1 for
    AWS ALB). Any entry further left is caller-controlled and is ignored.

    If the XFF chain is shorter than the configured trusted-proxy count,
    the request did not traverse the expected proxies — fall back to the
    direct client IP.
    """
    trusted_proxies = max(0, int(os.getenv("TRUSTED_PROXY_COUNT", "1")))
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded and trusted_proxies > 0:
        hops = [h.strip() for h in forwarded.split(",") if h.strip()]
        # The rightmost `trusted_proxies` entries are from our own
        # infrastructure; the entry just to the left of them is the last
        # untrusted hop and is what we want.
        if len(hops) >= trusted_proxies:
            idx = len(hops) - trusted_proxies - 1
            if idx >= 0:
                return hops[idx]
    if request.client:
        return request.client.host
    return "unknown"


def log_webhook_failure(
    source: str,
    reason: str,
    request: Request,
    *,
    extra: Optional[dict] = None,
) -> None:
    """Structured log line for every webhook rejection."""
    fields = {
        "source": source,
        "reason": reason,
        "ip": _client_ip(request),
        "content_length": request.headers.get("content-length", "?"),
        "user_agent": request.headers.get("user-agent", "?"),
    }
    if extra:
        fields.update(extra)
    logger.warning(f"Webhook rejected: {fields}")


# =============================================================================
# Payload Size Limit
# =============================================================================

def webhook_payload_limit(max_bytes: int = 1_048_576) -> Callable:
    """
    FastAPI dependency factory — rejects requests whose Content-Length
    exceeds *max_bytes* (default 1 MB).

    Usage::

        @router.post("/webhook")
        async def my_webhook(
            request: Request,
            _size=Depends(webhook_payload_limit(1_048_576)),
        ):
            ...
    """
    async def _guard(request: Request) -> None:
        cl = request.headers.get("content-length")
        if cl and int(cl) > max_bytes:
            log_webhook_failure(
                request.url.path, "payload_too_large", request,
                extra={"max_bytes": max_bytes, "actual_bytes": cl},
            )
            raise HTTPException(status_code=413, detail="Payload too large")
    return _guard


# =============================================================================
# IP Allowlist
# =============================================================================

def _parse_cidr_list(raw: str) -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    """Parse comma-separated CIDR ranges, silently skipping bad entries."""
    networks = []
    for entry in raw.split(","):
        entry = entry.strip()
        if entry:
            try:
                networks.append(ipaddress.ip_network(entry, strict=False))
            except ValueError:
                logger.warning(f"Ignoring invalid CIDR in webhook allowlist: {entry}")
    return networks


def webhook_ip_allowlist(env_var: str) -> Callable:
    """
    FastAPI dependency factory — rejects requests from IPs not in the
    allowlist defined by *env_var*.  If the env var is unset or empty the
    check is skipped (opt-in model for gradual rollout).

    Usage::

        @router.post("/webhook")
        async def my_webhook(
            request: Request,
            _ip=Depends(webhook_ip_allowlist("META_WEBHOOK_IP_ALLOWLIST")),
        ):
            ...
    """
    async def _guard(request: Request) -> None:
        raw = os.getenv(env_var, "")
        if not raw:
            return  # Not configured — allow all (opt-in)
        networks = _parse_cidr_list(raw)
        if not networks:
            return
        ip_str = _client_ip(request)
        try:
            ip = ipaddress.ip_address(ip_str)
        except ValueError:
            log_webhook_failure(
                request.url.path, "unparseable_ip", request,
                extra={"env_var": env_var},
            )
            raise HTTPException(status_code=403, detail="Forbidden")
        for net in networks:
            if ip in net:
                return
        log_webhook_failure(
            request.url.path, "ip_not_allowlisted", request,
            extra={"env_var": env_var},
        )
        raise HTTPException(status_code=403, detail="Forbidden")
    return _guard


# =============================================================================
# Timestamp / Replay Guard
# =============================================================================

def validate_webhook_timestamps(
    entries: list[dict],
    *,
    time_field: str = "time",
    tolerance_seconds: Optional[int] = None,
    source_label: str = "webhook",
    request: Optional[Request] = None,
    require_field: bool = False,
) -> None:
    """
    Reject webhook payloads whose entry timestamps are too old or in the future.

    Works with Meta-style payloads where ``entry[].time`` is a Unix epoch.

    When ``require_field`` is True, entries missing the timestamp field are
    also rejected — use this for sources that always provide a timestamp,
    so a replayer cannot strip the field to bypass the check.
    """
    from app.core.config import settings
    if tolerance_seconds is None:
        tolerance_seconds = settings.WEBHOOK_TIMESTAMP_TOLERANCE_SECONDS

    now = time.time()
    for entry in entries:
        entry_time = entry.get(time_field)
        if entry_time is None:
            if require_field:
                if request:
                    log_webhook_failure(
                        source_label, "missing_timestamp", request,
                        extra={"time_field": time_field},
                    )
                raise HTTPException(status_code=403, detail="Missing timestamp")
            continue
        age = now - entry_time
        if age > tolerance_seconds:
            if request:
                log_webhook_failure(
                    source_label, "replay_rejected", request,
                    extra={"age_seconds": int(age), "tolerance": tolerance_seconds},
                )
            raise HTTPException(status_code=403, detail="Request too old")
        if age < -60:
            if request:
                log_webhook_failure(
                    source_label, "future_timestamp", request,
                    extra={"age_seconds": int(age)},
                )
            raise HTTPException(status_code=403, detail="Invalid timestamp")


def validate_stripe_timestamp(
    signature_header: Optional[str],
    *,
    tolerance_seconds: Optional[int] = None,
    request: Optional[Request] = None,
) -> None:
    """Validate the ``t=`` timestamp embedded in a Stripe-Signature header.

    Stripe docs: the header format is ``t=<unix_ts>,v1=<sig>,v0=<sig>``.
    This guards against replay independent of the signature check (which
    the Stripe SDK performs separately). Raises 403 if the timestamp is
    missing, malformed, too old, or in the future.
    """
    from app.core.config import settings
    if tolerance_seconds is None:
        tolerance_seconds = settings.WEBHOOK_TIMESTAMP_TOLERANCE_SECONDS

    if not signature_header:
        if request:
            log_webhook_failure("stripe", "missing_signature_header", request)
        raise HTTPException(status_code=403, detail="Missing Stripe-Signature")

    timestamp: Optional[int] = None
    for part in signature_header.split(","):
        part = part.strip()
        if part.startswith("t="):
            try:
                timestamp = int(part[2:])
            except ValueError:
                timestamp = None
            break

    if timestamp is None:
        if request:
            log_webhook_failure("stripe", "malformed_timestamp", request)
        raise HTTPException(status_code=403, detail="Invalid Stripe-Signature")

    age = time.time() - timestamp
    if age > tolerance_seconds:
        if request:
            log_webhook_failure(
                "stripe", "replay_rejected", request,
                extra={"age_seconds": int(age), "tolerance": tolerance_seconds},
            )
        raise HTTPException(status_code=403, detail="Request too old")
    if age < -60:
        if request:
            log_webhook_failure(
                "stripe", "future_timestamp", request,
                extra={"age_seconds": int(age)},
            )
        raise HTTPException(status_code=403, detail="Invalid timestamp")
