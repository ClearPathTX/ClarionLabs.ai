"""Two-tier email rate limiter.

A storm-shaped event (mass CRM status change, bug in a loop, runaway Celery
retry) can trigger hundreds of emails before anyone notices. SES will start
throttling at the account level long before that happens, which throttles
EVERY tenant's mail — a noisy-neighbor amplifier. We cap two ways:

  per-recipient/hour  → blocks "user X got 50 emails in 5 minutes"
  per-org/hour        → blocks tenant-wide blast (still allows SES to
                          remain healthy for other tenants)

Implementation: Redis INCR with EXPIRE on first increment, ~O(1) per check.
If Redis is unreachable we fail OPEN (allow the send) — losing a rate
limit is preferable to silently dropping a password-reset email when
Redis is down. The startup-warning + OutboundEmailLog audit will surface
the issue.
"""
from __future__ import annotations

import time
from typing import Optional

from loguru import logger

from app.core.config import settings
from app.services.cache_service import get_redis_client


def _hour_bucket() -> int:
    """Current hour-of-epoch — used as a slot key. Rolls cleanly each hour."""
    return int(time.time() // 3600)


def _check_and_increment(redis_client, key: str, limit: int) -> bool:
    """Return True if under limit (and increment). False if over limit.

    Lazy expire: set TTL only on the first increment of the slot, so the key
    auto-deletes ~70min after first use (slop covers clock skew).
    """
    try:
        # INCR returns the new value. On first increment the key is created.
        new_val = redis_client.incr(key)
        if new_val == 1:
            # Window is 1h; expire at 70min so the slot fully clears.
            redis_client.expire(key, 4200)
        return new_val <= limit
    except Exception as e:  # pragma: no cover - Redis hiccup → fail open
        logger.warning(f"email_rate_limit: Redis check failed for key={key}: {e}")
        return True


def check_email_quota(
    to_email: str,
    organization_id: Optional[str],
) -> Optional[str]:
    """Returns None if the send is allowed, or a reason string if it's blocked.

    Reasons are short and stable so callers can attribute drops by category
    in the OutboundEmailLog audit table.
    """
    redis_client = get_redis_client()
    if redis_client is None:
        # Fail open — see module docstring.
        return None

    per_recipient_limit = getattr(settings, "EMAIL_RATE_LIMIT_PER_RECIPIENT_HOUR", 20)
    per_org_limit       = getattr(settings, "EMAIL_RATE_LIMIT_PER_ORG_HOUR", 1000)

    bucket = _hour_bucket()
    normalized = (to_email or "").strip().lower()

    # Per-recipient guard. Cheap and high-signal — most storms target the
    # same recipient.
    if normalized:
        key = f"email:rl:recipient:{bucket}:{normalized}"
        if not _check_and_increment(redis_client, key, per_recipient_limit):
            return f"per_recipient_quota_exceeded ({per_recipient_limit}/hr)"

    # Per-org guard. Skipped when org_id is unknown (auth flows, etc.) —
    # the per-recipient cap is the primary defense in that case.
    if organization_id:
        key = f"email:rl:org:{bucket}:{organization_id}"
        if not _check_and_increment(redis_client, key, per_org_limit):
            return f"per_org_quota_exceeded ({per_org_limit}/hr)"

    return None
