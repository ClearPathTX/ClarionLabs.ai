"""
Redis-backed OAuth CSRF state management.

Replaces in-memory dictionaries (_salesforce_oauth_states, _meta_oauth_states)
with Redis-backed state that survives process restarts and works across
multiple ECS tasks.

Key schema:
  oauth_state:{token}  STRING (JSON payload, TTL 15 min)
"""
import json
import secrets
import logging
from datetime import datetime, timezone
from typing import Optional

from app.services.cache_service import get_redis_client

logger = logging.getLogger(__name__)

_PREFIX = "oauth_state"
_DEFAULT_EXPIRY_MINUTES = 15


def create_oauth_state(
    user_id: int,
    organization_id: str,
    service: str,
    redirect_after: Optional[str] = None,
    connection_id: Optional[str] = None,
    expiry_minutes: int = _DEFAULT_EXPIRY_MINUTES,
) -> str:
    """
    Store OAuth state in Redis with TTL. Returns a short state token
    to include in the OAuth authorization URL.

    Args:
        connection_id: If provided, the callback will update this existing
            connection instead of creating a new one (reconnect flow).

    Falls back to a longer token with embedded data if Redis is unavailable.
    """
    state_token = secrets.token_urlsafe(32)
    state_data = {
        "user_id": user_id,
        "organization_id": organization_id,
        "service": service,
        "redirect_after": redirect_after,
        "connection_id": connection_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }

    redis_client = get_redis_client()
    if redis_client:
        try:
            redis_client.setex(
                f"{_PREFIX}:{state_token}",
                expiry_minutes * 60,
                json.dumps(state_data),
            )
            return state_token
        except Exception as e:
            logger.warning(f"Redis OAuth state write failed, using fallback: {e}")

    # Fallback: embed state data in token (less secure but functional)
    logger.warning("OAuth state using in-memory fallback — Redis unavailable")
    _fallback_store[state_token] = state_data
    return state_token


def consume_oauth_state(
    state_token: str,
    expected_service: Optional[str] = None,
) -> Optional[dict]:
    """
    Get and delete OAuth state (one-time use). Returns None if the state
    is invalid, expired, or doesn't match the expected service.
    """
    redis_client = get_redis_client()
    state_data = None

    if redis_client:
        try:
            key = f"{_PREFIX}:{state_token}"
            raw = redis_client.get(key)
            if raw:
                redis_client.delete(key)
                state_data = json.loads(raw)
        except Exception as e:
            logger.warning(f"Redis OAuth state read failed: {e}")

    # Check fallback store
    if state_data is None:
        state_data = _fallback_store.pop(state_token, None)

    if state_data is None:
        return None

    if expected_service and state_data.get("service") != expected_service:
        logger.warning(
            f"OAuth state service mismatch: expected {expected_service}, "
            f"got {state_data.get('service')}"
        )
        return None

    return state_data


# In-memory fallback for when Redis is unavailable (dev / startup race)
# worker-safe: only used when Redis is down; Redis is the primary store.
# Fragmentation during a Redis outage means OAuth flows may fail if the
# callback lands on a different worker than the initiate call, but this
# is already the graceful-degradation path (OAuth-during-Redis-outage).
_fallback_store: dict[str, dict] = {}
