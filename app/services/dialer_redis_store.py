"""
Redis-backed state store for the auto-dialer.

Migrates all in-memory dialer state to Redis to enable:
- Horizontal scaling (multiple backend instances)
- Safe rolling deploys (session state survives restarts)
- O(1) webhook routing (call_sid -> rep_id lookup)
- Cross-instance admin dashboard via pub/sub

Key schema:
  dialer:active_reps                         SET of rep_ids
  dialer:session:{rep_id}:owner              STRING instance_id (TTL 30s)
  dialer:session:{rep_id}:state              HASH (DialerState fields)
  dialer:session:{rep_id}:meta               HASH (rep_name, org_id, etc.)
  dialer:session:{rep_id}:config             STRING (DialerConfig JSON)
  dialer:call:{call_sid}                     HASH {rep_id, lead_id, call_json} (TTL 2h)
  dialer:session:{rep_id}:active_calls       SET of call_sids
  dialer:session:{rep_id}:lead:{lead_id}     STRING DialerLead JSON (TTL 2h)
  dialer:timeout_handled:{call_sid}          STRING "1" (TTL 30s)
  dialer:session:{rep_id}:history            LIST of DialerCall JSON (max 50)
  dialer:events                              PUB/SUB channel
"""

import json
import logging
import os
from datetime import datetime
from typing import Optional, Set, List, Tuple, Any, Dict

import redis

from app.services.cache_service import get_redis_client
from app.models.auto_dialer_schemas import (
    DialerState,
    DialerConfig,
    DialerCall,
    DialerLead,
    DialerStatus,
)

logger = logging.getLogger(__name__)

_ENVIRONMENT = os.getenv("ENVIRONMENT", "development")
_AWS_REGION = os.getenv("AWS_REGION", "us-east-2")
_cw_client = None


def _publish_lease_failure_metric() -> None:
    """Fire-and-forget CloudWatch metric for DialerSessionLeaseFailures.

    Emits only in production; silently no-ops locally or on any error so
    dialer hot paths are never affected by CloudWatch hiccups.
    """
    if _ENVIRONMENT != "production":
        return
    global _cw_client
    try:
        if _cw_client is None:
            import boto3
            _cw_client = boto3.client("cloudwatch", region_name=_AWS_REGION)
        _cw_client.put_metric_data(
            Namespace="ClarionLabs/Dialer",
            MetricData=[{
                "MetricName": "DialerSessionLeaseFailures",
                "Value": 1.0,
                "Unit": "Count",
            }],
        )
    except Exception:
        pass

# Key prefixes
_PREFIX = "dialer"
_ACTIVE_REPS = f"{_PREFIX}:active_reps"
_SESSION = f"{_PREFIX}:session"
_CALL = f"{_PREFIX}:call"
_TIMEOUT = f"{_PREFIX}:timeout_handled"
_EVENTS = f"{_PREFIX}:events"

# TTLs in seconds
_OWNER_TTL = 60
_CALL_TTL = 7200  # 2 hours
_TIMEOUT_TTL = 30
_HISTORY_MAX = 50


def _session_key(rep_id: int, suffix: str) -> str:
    return f"{_SESSION}:{rep_id}:{suffix}"


def _call_key(call_sid: str) -> str:
    return f"{_CALL}:{call_sid}"


def _timeout_key(call_sid: str) -> str:
    return f"{_TIMEOUT}:{call_sid}"


def _serialize_datetime(dt: Optional[datetime]) -> str:
    if dt is None:
        return ""
    return dt.isoformat()


def _deserialize_datetime(s: str) -> Optional[datetime]:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s)
    except (ValueError, TypeError):
        return None


class DialerRedisStore:
    """Redis-backed state store for auto-dialer sessions."""

    def __init__(self, client: Optional[redis.Redis] = None):
        self._client = client

    @property
    def client(self) -> Optional[redis.Redis]:
        if self._client is None:
            self._client = get_redis_client()
        return self._client

    def _safe(self, func_name: str, default=None):
        """Log and return default if Redis is unavailable."""
        if self.client is None:
            logger.warning(f"DialerRedisStore.{func_name}: Redis unavailable")
        return default

    # =========================================================================
    # Session Registry
    # =========================================================================

    def register_session(
        self,
        rep_id: int,
        rep_name: Optional[str],
        organization_id: Optional[str],
        session_db_id: Optional[int],
    ) -> None:
        """Register a rep as having an active dialer session."""
        if not self.client:
            return self._safe("register_session")
        pipe = self.client.pipeline()
        pipe.sadd(_ACTIVE_REPS, str(rep_id))
        meta = {
            "rep_name": rep_name or "",
            "organization_id": organization_id or "",
            "session_db_id": str(session_db_id) if session_db_id else "",
            "selected_age_group": "all",
            "ctm_queue_number": "",
            "consecutive_failures": "0",
            "awaiting_decision": "0",
            "pending_decision_lead_id": "",
        }
        pipe.hset(_session_key(rep_id, "meta"), mapping=meta)
        pipe.execute()

    def unregister_session(self, rep_id: int) -> None:
        """Remove a rep from the active sessions registry."""
        if not self.client:
            return self._safe("unregister_session")
        self.client.srem(_ACTIVE_REPS, str(rep_id))

    def get_active_rep_ids(self) -> Set[int]:
        """Get all rep IDs with active dialer sessions."""
        if not self.client:
            return self._safe("get_active_rep_ids", set())
        members = self.client.smembers(_ACTIVE_REPS)
        return {int(m) for m in members}

    # =========================================================================
    # Session Ownership (Leasing)
    # =========================================================================

    def try_claim_session(self, rep_id: int, instance_id: str, ttl: int = _OWNER_TTL) -> bool:
        """Atomically claim ownership of a rep's dialing loop. Returns True if claimed."""
        if not self.client:
            return self._safe("try_claim_session", False)
        key = _session_key(rep_id, "owner")
        # SET NX: only succeeds if key doesn't exist (no current owner)
        result = self.client.set(key, instance_id, nx=True, ex=ttl)
        if result:
            logger.info(f"[REDIS] Claimed session for rep {rep_id} (instance {instance_id[:8]})")
            return True
        # Check if we already own it (idempotent)
        current = self.client.get(key)
        if current == instance_id:
            self.client.expire(key, ttl)
            return True
        _publish_lease_failure_metric()
        return False

    def refresh_lease(self, rep_id: int, instance_id: str, ttl: int = _OWNER_TTL) -> bool:
        """Refresh the session ownership lease. Returns False if we lost ownership."""
        if not self.client:
            return self._safe("refresh_lease", False)
        key = _session_key(rep_id, "owner")
        current = self.client.get(key)
        if current == instance_id:
            self.client.expire(key, ttl)
            return True
        if current is None:
            # Lease expired but nobody else claimed — reclaim
            return self.try_claim_session(rep_id, instance_id, ttl)
        # Another instance owns it
        logger.warning(f"[REDIS] Lost lease for rep {rep_id}: owned by {current[:8]}")
        _publish_lease_failure_metric()
        return False

    def release_session(self, rep_id: int, instance_id: str) -> None:
        """Release session ownership (only if we own it)."""
        if not self.client:
            return self._safe("release_session")
        key = _session_key(rep_id, "owner")
        current = self.client.get(key)
        if current == instance_id:
            self.client.delete(key)

    def force_release_session(self, rep_id: int) -> None:
        """Force-release session ownership regardless of which instance owns it.
        Used when stop() is called from a different ECS task than the one running the loop."""
        if not self.client:
            return self._safe("force_release_session")
        key = _session_key(rep_id, "owner")
        self.client.delete(key)
        logger.info(f"[REDIS] Force-released session lease for rep {rep_id}")

    def get_session_owner(self, rep_id: int) -> Optional[str]:
        """Get the instance_id that owns this rep's session, or None if expired."""
        if not self.client:
            return self._safe("get_session_owner")
        return self.client.get(_session_key(rep_id, "owner"))

    # =========================================================================
    # Session State
    # =========================================================================

    def set_state(self, rep_id: int, state: DialerState) -> None:
        """Write the full DialerState to Redis."""
        if not self.client:
            return self._safe("set_state")
        mapping = {
            "status": state.status.value if isinstance(state.status, DialerStatus) else str(state.status),
            "is_paused": "1" if state.is_paused else "0",
            "rep_available": "1" if state.rep_available else "0",
            "active_calls": str(state.active_calls),
            "queued_leads": str(state.queued_leads),
            "completed_today": str(state.completed_today),
            "transferred_today": str(state.transferred_today),
            "no_answers_today": str(state.no_answers_today),
            "started_at": _serialize_datetime(state.started_at),
            "paused_at": _serialize_datetime(state.paused_at),
            "last_call_at": _serialize_datetime(state.last_call_at),
        }
        self.client.hset(_session_key(rep_id, "state"), mapping=mapping)

    def get_state(self, rep_id: int) -> Optional[DialerState]:
        """Read the full DialerState from Redis."""
        if not self.client:
            return self._safe("get_state")
        data = self.client.hgetall(_session_key(rep_id, "state"))
        if not data:
            return None
        return DialerState(
            status=DialerStatus(data.get("status", "stopped")),
            is_paused=data.get("is_paused") == "1",
            rep_available=data.get("rep_available") == "1",
            active_calls=int(data.get("active_calls", 0)),
            queued_leads=int(data.get("queued_leads", 0)),
            completed_today=int(data.get("completed_today", 0)),
            transferred_today=int(data.get("transferred_today", 0)),
            no_answers_today=int(data.get("no_answers_today", 0)),
            started_at=_deserialize_datetime(data.get("started_at", "")),
            paused_at=_deserialize_datetime(data.get("paused_at", "")),
            last_call_at=_deserialize_datetime(data.get("last_call_at", "")),
        )

    def update_state_fields(self, rep_id: int, **kwargs) -> None:
        """Update one or more DialerState fields without reading the full state."""
        if not self.client:
            return self._safe("update_state_fields")
        mapping = {}
        for field, value in kwargs.items():
            if isinstance(value, bool):
                mapping[field] = "1" if value else "0"
            elif isinstance(value, datetime):
                mapping[field] = _serialize_datetime(value)
            elif isinstance(value, DialerStatus):
                mapping[field] = value.value
            else:
                mapping[field] = str(value)
        if mapping:
            # DEBUG: trace who writes 'stopped' for rep 33
            if rep_id == 33 and mapping.get("status") == "stopped":
                import traceback
                print(f"[DEBUG-33] WRITING stopped to Redis! caller stack:", flush=True)
                traceback.print_stack()
            self.client.hset(_session_key(rep_id, "state"), mapping=mapping)

    def increment_counter(self, rep_id: int, field: str) -> int:
        """Atomically increment a counter field in the state hash (e.g. completed_today)."""
        if not self.client:
            return self._safe("increment_counter", 0)
        return self.client.hincrby(_session_key(rep_id, "state"), field, 1)

    def set_loop_heartbeat(self, rep_id: int) -> None:
        """Write a heartbeat timestamp so we can detect stalled loops."""
        if not self.client:
            return self._safe("set_loop_heartbeat")
        self.client.hset(_session_key(rep_id, "state"), "loop_heartbeat_at", datetime.utcnow().isoformat())

    def get_loop_heartbeat_age(self, rep_id: int) -> Optional[float]:
        """Return seconds since last loop heartbeat, or None if no heartbeat exists."""
        if not self.client:
            return self._safe("get_loop_heartbeat_age", None)
        val = self.client.hget(_session_key(rep_id, "state"), "loop_heartbeat_at")
        if not val:
            return None
        try:
            hb = datetime.fromisoformat(val)
            return (datetime.utcnow() - hb).total_seconds()
        except (ValueError, TypeError):
            return None

    def set_client_heartbeat(self, rep_id: int) -> None:
        """Record that the rep's browser tab is alive (called from /my/status).

        Companion to set_loop_heartbeat: loop_heartbeat says "the dialing
        coroutine is alive"; client_heartbeat says "a human-controlled tab is
        watching." If the client heartbeat ages out, _dialing_loop auto-stops
        the session. Prevents orphaned loops when a rep closes their laptop
        without clicking Stop.
        """
        if not self.client:
            return self._safe("set_client_heartbeat")
        self.client.hset(_session_key(rep_id, "state"), "client_heartbeat_at", datetime.utcnow().isoformat())

    def get_client_heartbeat_age(self, rep_id: int) -> Optional[float]:
        """Return seconds since last client heartbeat, or None if none recorded."""
        if not self.client:
            return self._safe("get_client_heartbeat_age", None)
        val = self.client.hget(_session_key(rep_id, "state"), "client_heartbeat_at")
        if not val:
            return None
        try:
            hb = datetime.fromisoformat(val)
            return (datetime.utcnow() - hb).total_seconds()
        except (ValueError, TypeError):
            return None

    # =========================================================================
    # Blocked Numbers (shared across instances via Redis)
    # =========================================================================

    def add_blocked_number(self, rep_id: int, phone: str, reason: str, ttl: int = 7200) -> None:
        """Block a phone number for this rep's dialer session (shared across all instances)."""
        if not self.client:
            return self._safe("add_blocked_number")
        key = _session_key(rep_id, "blocked")
        self.client.hset(key, phone, reason)
        self.client.expire(key, ttl)

    def is_number_blocked(self, rep_id: int, phone: str) -> bool:
        """Check if a phone number is blocked for this rep."""
        if not self.client:
            return self._safe("is_number_blocked", False)
        return self.client.hexists(_session_key(rep_id, "blocked"), phone)

    def get_blocked_reason(self, rep_id: int, phone: str) -> Optional[str]:
        """Get the reason a number is blocked, or None if not blocked."""
        if not self.client:
            return self._safe("get_blocked_reason", None)
        return self.client.hget(_session_key(rep_id, "blocked"), phone)

    # =========================================================================
    # Session Meta
    # =========================================================================

    def set_meta(self, rep_id: int, **kwargs) -> None:
        """Update one or more meta fields for a session."""
        if not self.client:
            return self._safe("set_meta")
        mapping = {}
        for field, value in kwargs.items():
            if isinstance(value, bool):
                mapping[field] = "1" if value else "0"
            elif value is None:
                mapping[field] = ""
            else:
                mapping[field] = str(value)
        if mapping:
            self.client.hset(_session_key(rep_id, "meta"), mapping=mapping)

    def get_meta(self, rep_id: int) -> Dict[str, str]:
        """Get all meta fields for a session."""
        if not self.client:
            return self._safe("get_meta", {})
        return self.client.hgetall(_session_key(rep_id, "meta")) or {}

    def get_meta_field(self, rep_id: int, field: str) -> Optional[str]:
        """Get a single meta field."""
        if not self.client:
            return self._safe("get_meta_field")
        return self.client.hget(_session_key(rep_id, "meta"), field)

    # =========================================================================
    # Config
    # =========================================================================

    def set_config(self, rep_id: int, config: DialerConfig) -> None:
        """Store the DialerConfig as a JSON blob."""
        if not self.client:
            return self._safe("set_config")
        self.client.set(
            _session_key(rep_id, "config"),
            config.model_dump_json(),
        )

    def get_config(self, rep_id: int) -> Optional[DialerConfig]:
        """Load the DialerConfig from Redis."""
        if not self.client:
            return self._safe("get_config")
        raw = self.client.get(_session_key(rep_id, "config"))
        if not raw:
            return None
        return DialerConfig.model_validate_json(raw)

    # =========================================================================
    # Active Calls (Critical Path - Webhook Routing)
    # =========================================================================

    def add_active_call(
        self,
        rep_id: int,
        call_sid: str,
        call: DialerCall,
        lead: Optional[DialerLead] = None,
    ) -> None:
        """
        Atomically register an active call across all lookup structures.

        Sets:
          dialer:call:{call_sid}               -> {rep_id, lead_id, call_json}
          dialer:session:{rep_id}:active_calls  -> SADD call_sid
          dialer:session:{rep_id}:lead:{lead_id} -> lead JSON
        """
        if not self.client:
            return self._safe("add_active_call")
        pipe = self.client.pipeline()
        # Global call lookup (for webhook routing)
        call_data = {
            "rep_id": str(rep_id),
            "lead_id": str(call.lead_id),
            "call_json": call.model_dump_json(),
        }
        pipe.hset(_call_key(call_sid), mapping=call_data)
        pipe.expire(_call_key(call_sid), _CALL_TTL)
        # Per-session active calls set
        pipe.sadd(_session_key(rep_id, "active_calls"), call_sid)
        # Lead lookup (for webhook handlers to get lead context)
        if lead:
            lead_key = _session_key(rep_id, f"lead:{call.lead_id}")
            pipe.set(lead_key, lead.model_dump_json(), ex=_CALL_TTL)
        pipe.execute()
        logger.debug(f"[REDIS] Added active call {call_sid} for rep {rep_id}")

    def update_active_call(self, call_sid: str, call: DialerCall) -> None:
        """Update the call JSON for an existing active call."""
        if not self.client:
            return self._safe("update_active_call")
        key = _call_key(call_sid)
        if self.client.exists(key):
            self.client.hset(key, "call_json", call.model_dump_json())

    def remove_active_call(self, rep_id: int, call_sid: str) -> Optional[DialerCall]:
        """
        Remove an active call and return it (for moving to history).

        Cleans up:
          dialer:call:{call_sid}
          dialer:session:{rep_id}:active_calls
        """
        if not self.client:
            return self._safe("remove_active_call")
        pipe = self.client.pipeline()
        pipe.hgetall(_call_key(call_sid))
        pipe.delete(_call_key(call_sid))
        pipe.srem(_session_key(rep_id, "active_calls"), call_sid)
        results = pipe.execute()
        call_data = results[0]
        if call_data and call_data.get("call_json"):
            logger.debug(f"[REDIS] Removed active call {call_sid} for rep {rep_id}")
            return DialerCall.model_validate_json(call_data["call_json"])
        return None

    def get_active_call(self, call_sid: str) -> Optional[Tuple[int, DialerCall]]:
        """
        O(1) webhook routing: look up a call by SID.

        Returns (rep_id, DialerCall) or None.
        """
        if not self.client:
            return self._safe("get_active_call")
        data = self.client.hgetall(_call_key(call_sid))
        if not data or not data.get("call_json"):
            return None
        rep_id = int(data["rep_id"])
        call = DialerCall.model_validate_json(data["call_json"])
        return (rep_id, call)

    def get_active_call_sids(self, rep_id: int) -> Set[str]:
        """Get all active call SIDs for a rep."""
        if not self.client:
            return self._safe("get_active_call_sids", set())
        return self.client.smembers(_session_key(rep_id, "active_calls")) or set()

    def get_active_calls_count(self, rep_id: int) -> int:
        """Get count of active calls for a rep.

        Prunes stale SIDs whose call data has expired (e.g. webhook never
        fired due to CSRF or network issues) so the dialer doesn't get stuck.
        """
        if not self.client:
            return self._safe("get_active_calls_count", 0)
        set_key = _session_key(rep_id, "active_calls")
        sids = self.client.smembers(set_key)
        if not sids:
            return 0
        # Verify each SID still has call data; prune orphans
        stale = []
        pipe = self.client.pipeline()
        for sid in sids:
            pipe.exists(_call_key(sid))
        results = pipe.execute()
        for sid, exists in zip(sids, results):
            if not exists:
                stale.append(sid)
        if stale:
            self.client.srem(set_key, *stale)
            logger.warning(f"[REDIS] Pruned {len(stale)} stale active call SIDs for rep {rep_id}: {stale}")
        return len(sids) - len(stale)

    def get_all_active_calls(self, rep_id: int) -> List[DialerCall]:
        """Get all active DialerCall objects for a rep (for /my/calls endpoint)."""
        if not self.client:
            return self._safe("get_all_active_calls", [])
        sids = self.client.smembers(_session_key(rep_id, "active_calls"))
        if not sids:
            return []
        pipe = self.client.pipeline()
        for sid in sids:
            pipe.hget(_call_key(sid), "call_json")
        results = pipe.execute()
        calls = []
        for raw in results:
            if raw:
                try:
                    calls.append(DialerCall.model_validate_json(raw))
                except Exception:
                    continue
        return calls

    def get_all_active_calls_for_org(
        self, org_id: str
    ) -> List[Tuple[int, DialerCall]]:
        """
        Get every active rep<->lead call across the entire org.

        Used by the /my/live-calls endpoint (Feature 1) to populate the
        org-wide LiveCalls page. Scans the dialer:call:* key space and
        filters by organization_id. At typical dialer volumes (<1000
        concurrent calls per org) this is O(n) on the active-call count
        and runs in a few ms; if call volumes grow much higher we should
        maintain a `dialer:org:{org_id}:active_calls` index set instead.
        """
        if not self.client:
            return self._safe("get_all_active_calls_for_org", [])
        results: List[Tuple[int, DialerCall]] = []
        # SCAN to avoid blocking Redis on large key spaces; KEYS would also
        # work but SCAN is the idiomatic non-blocking choice.
        pattern = f"{_CALL}:*"
        for key in self.client.scan_iter(match=pattern, count=500):
            try:
                data = self.client.hgetall(key)
                if not data or not data.get("call_json"):
                    continue
                rep_id = int(data["rep_id"])
                call = DialerCall.model_validate_json(data["call_json"])
                if getattr(call, "organization_id", None) == org_id:
                    results.append((rep_id, call))
            except Exception:
                continue
        return results

    def get_lead_for_call(self, rep_id: int, lead_id: str) -> Optional[DialerLead]:
        """Get the DialerLead associated with an active call."""
        if not self.client:
            return self._safe("get_lead_for_call")
        raw = self.client.get(_session_key(rep_id, f"lead:{lead_id}"))
        if not raw:
            return None
        return DialerLead.model_validate_json(raw)

    # =========================================================================
    # Warm Transfer State
    # =========================================================================

    def set_warm_transfer(self, call_sid: str, data: Dict[str, Any], ttl: int = 1800) -> None:
        """Store warm transfer state (conference_name, rep_call_sid, dest_call_sid, etc)."""
        if not self.client:
            return self._safe("set_warm_transfer")
        key = f"{_PREFIX}:warm_transfer:{call_sid}"
        self.client.set(key, json.dumps(data), ex=ttl)

    def get_warm_transfer(self, call_sid: str) -> Optional[Dict[str, Any]]:
        """Get warm transfer state for a call."""
        if not self.client:
            return self._safe("get_warm_transfer")
        key = f"{_PREFIX}:warm_transfer:{call_sid}"
        raw = self.client.get(key)
        if not raw:
            return None
        try:
            return json.loads(raw)
        except Exception:
            return None

    def delete_warm_transfer(self, call_sid: str) -> None:
        """Clear warm transfer state."""
        if not self.client:
            return self._safe("delete_warm_transfer")
        key = f"{_PREFIX}:warm_transfer:{call_sid}"
        self.client.delete(key)

    # =========================================================================
    # Timeout Tracking (Race Condition Prevention)
    # =========================================================================

    def mark_timeout_handled(self, call_sid: str, ttl: int = _TIMEOUT_TTL) -> None:
        """Mark a call as handled by the timeout handler (prevents double webhook processing)."""
        if not self.client:
            return self._safe("mark_timeout_handled")
        self.client.set(_timeout_key(call_sid), "1", ex=ttl)

    def is_timeout_handled(self, call_sid: str) -> bool:
        """Check if a call was already handled by the timeout handler."""
        if not self.client:
            return self._safe("is_timeout_handled", False)
        result = self.client.get(_timeout_key(call_sid))
        if result:
            # Clean up after checking
            self.client.delete(_timeout_key(call_sid))
            return True
        return False

    # =========================================================================
    # Call History
    # =========================================================================

    def push_call_history(self, rep_id: int, call: DialerCall, max_size: int = _HISTORY_MAX) -> None:
        """Add a completed call to history (capped LIFO list)."""
        if not self.client:
            return self._safe("push_call_history")
        key = _session_key(rep_id, "history")
        pipe = self.client.pipeline()
        pipe.lpush(key, call.model_dump_json())
        pipe.ltrim(key, 0, max_size - 1)
        pipe.execute()

    def get_call_history(self, rep_id: int, limit: int = _HISTORY_MAX) -> List[DialerCall]:
        """Get recent call history for a rep."""
        if not self.client:
            return self._safe("get_call_history", [])
        key = _session_key(rep_id, "history")
        raw_list = self.client.lrange(key, 0, limit - 1)
        calls = []
        for raw in raw_list:
            try:
                calls.append(DialerCall.model_validate_json(raw))
            except Exception:
                continue
        return calls

    # =========================================================================
    # Pipelined Batch Read (Dialing Loop)
    # =========================================================================

    def get_loop_state(self, rep_id: int) -> Optional[Dict[str, Any]]:
        """
        Single pipelined Redis call to fetch all state needed by the dialing loop.

        Returns a dict with:
          - state: dict of DialerState hash fields
          - meta: dict of session meta hash fields
          - active_count: int count of active calls (SCARD)

        Returns None if Redis is unavailable.
        """
        if not self.client:
            return self._safe("get_loop_state")
        pipe = self.client.pipeline()
        pipe.hgetall(_session_key(rep_id, "state"))
        pipe.hgetall(_session_key(rep_id, "meta"))
        pipe.scard(_session_key(rep_id, "active_calls"))
        results = pipe.execute()
        return {
            "state": results[0] or {},
            "meta": results[1] or {},
            "active_count": results[2] or 0,
        }

    # =========================================================================
    # Session Snapshot (Admin Dashboard)
    # =========================================================================

    def get_session_snapshot(self, rep_id: int) -> Optional[Dict[str, Any]]:
        """Get a status snapshot for a single rep's session (for admin dashboard)."""
        if not self.client:
            return self._safe("get_session_snapshot")
        pipe = self.client.pipeline()
        pipe.hgetall(_session_key(rep_id, "state"))
        pipe.hgetall(_session_key(rep_id, "meta"))
        pipe.scard(_session_key(rep_id, "active_calls"))
        results = pipe.execute()

        state_data = results[0]
        meta_data = results[1]
        active_count = results[2] or 0

        if not state_data:
            return None

        return {
            "rep_id": rep_id,
            "rep_name": meta_data.get("rep_name", ""),
            "status": state_data.get("status", "stopped"),
            "is_available": state_data.get("rep_available") == "1",
            "is_paused": state_data.get("is_paused") == "1",
            "active_calls": active_count,
            "completed_today": int(state_data.get("completed_today", 0)),
            "transferred_today": int(state_data.get("transferred_today", 0)),
            "no_answers_today": int(state_data.get("no_answers_today", 0)),
            "queued_leads": int(state_data.get("queued_leads", 0)),
            "started_at": state_data.get("started_at") or None,
            "paused_at": state_data.get("paused_at") or None,
            "last_call_at": state_data.get("last_call_at") or None,
            "selected_age_group": meta_data.get("selected_age_group", "all"),
        }

    def get_all_sessions_snapshot(self) -> List[Dict[str, Any]]:
        """Get snapshots for all active sessions (for admin dashboard)."""
        rep_ids = self.get_active_rep_ids()
        snapshots = []
        for rep_id in rep_ids:
            snap = self.get_session_snapshot(rep_id)
            if snap:
                snapshots.append(snap)
        return snapshots

    # =========================================================================
    # Pub/Sub (Cross-Instance WebSocket Broadcasting)
    # =========================================================================

    def publish_event(self, event_type: str, data: Dict[str, Any], source_instance: str = "") -> None:
        """Publish a dialer event for cross-instance WebSocket broadcasting."""
        if not self.client:
            return self._safe("publish_event")
        message = json.dumps({
            "event_type": event_type,
            "source_instance": source_instance,
            "timestamp": datetime.utcnow().isoformat(),
            "data": data,
        }, default=str)
        try:
            self.client.publish(_EVENTS, message)
            _increment_publish_stat(event_type)
        except Exception as e:
            logger.warning(f"[REDIS] Failed to publish event: {e}")

    def subscribe_events(self) -> Optional[redis.client.PubSub]:
        """Subscribe to the dialer events channel. Returns a PubSub object."""
        if not self.client:
            return self._safe("subscribe_events")
        pubsub = self.client.pubsub()
        pubsub.subscribe(_EVENTS)
        return pubsub

    # =========================================================================
    # Cleanup
    # =========================================================================

    def cleanup_session(self, rep_id: int) -> None:
        """Remove ALL Redis keys for a rep's session."""
        if not self.client:
            return self._safe("cleanup_session")
        # Get active call SIDs to clean up call keys
        call_sids = self.get_active_call_sids(rep_id)

        pipe = self.client.pipeline()
        # Remove global call lookup keys
        for sid in call_sids:
            pipe.delete(_call_key(sid))
        # Remove session keys
        pipe.delete(_session_key(rep_id, "state"))
        pipe.delete(_session_key(rep_id, "meta"))
        pipe.delete(_session_key(rep_id, "config"))
        pipe.delete(_session_key(rep_id, "active_calls"))
        pipe.delete(_session_key(rep_id, "history"))
        pipe.delete(_session_key(rep_id, "owner"))
        # Remove from active reps registry
        pipe.srem(_ACTIVE_REPS, str(rep_id))

        # Clean up lead keys (scan for pattern)
        lead_pattern = _session_key(rep_id, "lead:*")
        for key in self.client.scan_iter(match=lead_pattern, count=100):
            pipe.delete(key)

        pipe.execute()
        logger.info(f"[REDIS] Cleaned up all keys for rep {rep_id} session")

    def cleanup_stale_calls(self, rep_id: int, max_age_seconds: int = 300) -> int:
        """
        Clean up active calls that are older than max_age_seconds.

        Used during session recovery when the owning instance died.
        """
        if not self.client:
            return self._safe("cleanup_stale_calls", 0)
        call_sids = self.get_active_call_sids(rep_id)
        cleaned = 0
        now = datetime.utcnow()

        for sid in call_sids:
            result = self.get_active_call(sid)
            if not result:
                # Key expired or missing — remove from set
                self.client.srem(_session_key(rep_id, "active_calls"), sid)
                cleaned += 1
                continue
            _, call = result
            if call.started_at:
                age = (now - call.started_at).total_seconds()
                if age > max_age_seconds:
                    self.remove_active_call(rep_id, sid)
                    self.push_call_history(rep_id, call)
                    cleaned += 1

        if cleaned:
            logger.info(f"[REDIS] Cleaned {cleaned} stale calls for rep {rep_id}")
        return cleaned


def _increment_publish_stat(event_type: str) -> None:
    """Update per-process publish counters for /health/pubsub.

    Lives here (not in admin_ws_api) to avoid a circular import — the
    stats dict lives in admin_ws_api but every pub/sub publish goes
    through publish_event, so this is the only chokepoint that sees
    them all. Lazy-imports the stats dict so missing-import scenarios
    degrade to a no-op instead of breaking publishes.
    """
    try:
        from app.routes.admin_ws_api import _pubsub_stats
        _pubsub_stats["events_published"] = _pubsub_stats.get("events_published", 0) + 1
        _pubsub_stats["last_publish_at"] = datetime.utcnow().isoformat()
        by_type = _pubsub_stats.setdefault("events_published_by_type", {})
        by_type[event_type] = by_type.get(event_type, 0) + 1
    except Exception:
        pass


# Module-level singleton
_store_instance: Optional[DialerRedisStore] = None


def get_dialer_store() -> DialerRedisStore:
    """Get or create the DialerRedisStore singleton."""
    global _store_instance
    if _store_instance is None:
        _store_instance = DialerRedisStore()
    return _store_instance
