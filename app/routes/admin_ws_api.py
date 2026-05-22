"""
Admin WebSocket API for real-time dialer dashboard.

Provides real-time updates to admin dashboard showing:
- Rep login/logout status
- Dialer start/stop/pause status
- Rep availability changes
- Active call updates

Includes Redis pub/sub listener for cross-instance WebSocket broadcasting.
"""

import asyncio
import json
import os
from typing import Set, Dict, Any, Optional
from datetime import datetime

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Query, HTTPException
from jose import jwt, JWTError
from loguru import logger
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.sqlalchemy_models import User

router = APIRouter(tags=["Admin WebSocket"])

# Track the pub/sub listener task so we can cancel it on shutdown
_pubsub_task: Optional[asyncio.Task] = None

# Pub/sub listener stats — per-process. Diagnostic for why cross-task
# claim-modal delivery is intermittent: if events_dispatched climbs but
# claim modals still miss, the bug is in dispatch or in the rep's WS
# side; if events_dispatched is flat while other instances publish, the
# listener is dead and needs restarting.
# worker-safe: this dict is the intended per-process observability state.
_pubsub_stats: Dict[str, Any] = {
    "started_at": None,
    "last_message_at": None,
    "events_received": 0,      # includes self-published (filtered out)
    "events_dispatched": 0,    # delivered to local WS clients
    "events_self_skipped": 0,  # source_instance == INSTANCE_ID
    "errors": 0,
    "last_error": None,
    "last_error_at": None,
}

_HEARTBEAT_KEY_PREFIX = "dialer:pubsub:health:"
_HEARTBEAT_TTL = 60  # seconds — must be > heartbeat interval (15s) with margin
_HEARTBEAT_INTERVAL = 15
_heartbeat_task: Optional[asyncio.Task] = None


class AdminWebSocketManager:
    """
    Manages WebSocket connections for admin dashboard.

    Singleton pattern to allow broadcasts from auto_dialer_service.
    """

    _instance: Optional['AdminWebSocketManager'] = None

    def __init__(self):
        self.active_connections: Set[WebSocket] = set()
        self._lock = asyncio.Lock()

    @classmethod
    def get_instance(cls) -> 'AdminWebSocketManager':
        """Get or create the singleton instance."""
        if cls._instance is None:
            cls._instance = AdminWebSocketManager()
        return cls._instance

    async def connect(self, websocket: WebSocket):
        """Accept and register a new WebSocket connection."""
        await websocket.accept()
        async with self._lock:
            self.active_connections.add(websocket)
        logger.info(f"Admin WebSocket connected. Total: {len(self.active_connections)}")

    async def disconnect(self, websocket: WebSocket):
        """Remove a WebSocket connection."""
        async with self._lock:
            self.active_connections.discard(websocket)
        logger.info(f"Admin WebSocket disconnected. Total: {len(self.active_connections)}")

    async def broadcast(self, message: Dict[str, Any]):
        """Broadcast a message to all connected admins."""
        if not self.active_connections:
            return

        dead_connections = set()

        for connection in list(self.active_connections):
            try:
                await connection.send_json(message)
            except Exception as e:
                logger.warning(f"Failed to send to WebSocket: {e}")
                dead_connections.add(connection)

        # Clean up dead connections
        if dead_connections:
            async with self._lock:
                self.active_connections -= dead_connections

    async def send_initial_state(self, websocket: WebSocket):
        """Send current state when admin first connects."""
        from app.services.auto_dialer_service import RepDialerSessionManager
        from app.models.sqlalchemy_models import RepDialerSessionDB
        from app.db.session import SessionLocal

        # Get all rep users
        with SessionLocal() as app_db:
            reps = app_db.query(User).filter(
                User.role.in_(['rep', 'rep_admin']),
                User.is_active == True
            ).all()
            rep_list = [(r.id, r.full_name or r.email) for r in reps]

        # Get live sessions
        manager = await RepDialerSessionManager.get_instance()
        live_sessions = {s['rep_id']: s for s in manager.get_all_sessions_status()}

        # Get persisted sessions
        with SessionLocal() as mkt_db:
            persisted = mkt_db.query(RepDialerSessionDB).all()
            persisted_map = {s.rep_id: s for s in persisted}

        reps_status = []
        for rep_id, rep_name in rep_list:
            live = live_sessions.get(rep_id)
            persist = persisted_map.get(rep_id)

            if live:
                reps_status.append({
                    'rep_id': rep_id,
                    'rep_name': rep_name,
                    'is_online': True,
                    'dialer_status': live.get('status', 'stopped'),
                    'is_available': live.get('is_available', False),
                    'active_calls': live.get('active_calls', 0),
                    'completed_today': live.get('completed_today', 0),
                    'transferred_today': live.get('transferred_today', 0),
                    'no_answers_today': live.get('no_answers_today', 0),
                })
            elif persist:
                reps_status.append({
                    'rep_id': rep_id,
                    'rep_name': rep_name,
                    'is_online': False,  # Persisted but not live
                    'dialer_status': persist.status,
                    'is_available': persist.is_available,
                    'active_calls': persist.active_calls,
                    'completed_today': persist.completed_today,
                    'transferred_today': persist.transferred_today,
                    'no_answers_today': persist.no_answers_today,
                })
            else:
                reps_status.append({
                    'rep_id': rep_id,
                    'rep_name': rep_name,
                    'is_online': False,
                    'dialer_status': 'stopped',
                    'is_available': False,
                    'active_calls': 0,
                })

        await websocket.send_json({
            'type': 'initial_state',
            'timestamp': datetime.utcnow().isoformat(),
            'reps': reps_status,
        })


def verify_admin_token(token: str) -> Optional[User]:
    """
    Verify JWT token and return user if they have rep_admin role.

    Returns None if token is invalid or user is not an admin.
    """
    try:
        # Disable subject validation since our tokens use integer sub claims
        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=["HS256"],
            options={"verify_sub": False}
        )
        user_id = payload.get("sub")
        if user_id is None:
            return None

        with SessionLocal() as db:
            user = db.query(User).filter(User.id == int(user_id)).first()
            if not user:
                return None
            # Capability-first: SaaS-tenant admins/managers resolve via their
            # org-membership role. Clarion-internal staff fall through to the
            # legacy `User.role` axis below for accounts that pre-date org
            # backfill.
            from app.core.security import user_has_capability
            if user_has_capability(user, "dialer.admin", db):
                return user
            if (
                getattr(user, "user_type", "internal") == "internal"
                and user.role in ('admin', 'rep_admin')
            ):
                return user
            return None

    except JWTError as e:
        logger.warning(f"JWT verification failed: {e}")
        return None
    except Exception as e:
        logger.error(f"Error in verify_admin_token: {e}")
        return None


def verify_rep_token(token: str) -> Optional[User]:
    """
    Verify JWT token and return user if they hold the `dialer.session.start`
    capability (SaaS reps) OR are a Clarion-internal staff/rep account.

    Returns None if token is invalid or the user can't place dialer calls.
    """
    try:
        # Disable subject validation since our tokens use integer sub claims
        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=["HS256"],
            options={"verify_sub": False}
        )
        user_id = payload.get("sub")
        if user_id is None:
            return None

        with SessionLocal() as db:
            user = db.query(User).filter(User.id == int(user_id)).first()
            if not user:
                return None
            from app.core.security import user_has_capability
            if user_has_capability(user, "dialer.session.start", db):
                return user
            if (
                getattr(user, "user_type", "internal") == "internal"
                and user.role in ('admin', 'rep', 'rep_admin')
            ):
                return user
            return None

    except JWTError as e:
        logger.warning(f"JWT verification failed: {e}")
        return None
    except Exception as e:
        logger.error(f"Error in verify_rep_token: {e}")
        return None


@router.websocket("/admin/ws/dashboard")
async def admin_dashboard_websocket(
    websocket: WebSocket,
    token: str = Query(...),
):
    """
    WebSocket endpoint for admin dashboard.

    Requires JWT token with rep_admin role.

    Events sent to client:
    - initial_state: Full state when first connecting
    - rep_status_update: When a rep's status changes
    - rep_availability_changed: When rep marks available/unavailable
    - call_started: When a new call is placed
    - call_ended: When a call completes

    Example client connection:
    ```javascript
    const ws = new WebSocket('ws://localhost:8000/admin/ws/dashboard?token=<jwt>')
    ws.onmessage = (e) => {
        const data = JSON.parse(e.data)
        if (data.type === 'rep_status_update') {
            updateRepCard(data.rep_id, data.status)
        }
    }
    ```
    """
    # Verify admin access
    user = verify_admin_token(token)
    if not user:
        await websocket.close(code=4003, reason="Unauthorized")
        return

    manager = AdminWebSocketManager.get_instance()

    try:
        await manager.connect(websocket)
        logger.info(f"Admin user_id={user.id} connected to dashboard WebSocket")

        # Send initial state
        await manager.send_initial_state(websocket)

        # Keep connection alive with heartbeat
        while True:
            try:
                # Wait for any message (ping/pong or commands)
                data = await asyncio.wait_for(
                    websocket.receive_json(),
                    timeout=30.0
                )

                # Handle client messages
                if data.get('type') == 'ping':
                    await websocket.send_json({
                        'type': 'pong',
                        'timestamp': datetime.utcnow().isoformat()
                    })
                elif data.get('type') == 'refresh':
                    # Client requests full state refresh
                    await manager.send_initial_state(websocket)

            except asyncio.TimeoutError:
                # Send heartbeat
                try:
                    await websocket.send_json({
                        'type': 'heartbeat',
                        'timestamp': datetime.utcnow().isoformat()
                    })
                except Exception:
                    break

    except WebSocketDisconnect:
        logger.info(f"Admin user_id={user.id} disconnected from dashboard WebSocket")
    except Exception as e:
        logger.error(f"WebSocket error: {e}")
    finally:
        await manager.disconnect(websocket)


# Rep WebSocket Manager for per-rep call notifications
class RepWebSocketManager:
    """
    Manages WebSocket connections for individual reps.

    Each rep has their own connection to receive call notifications.
    """

    _instance: Optional['RepWebSocketManager'] = None

    def __init__(self):
        # Map of rep_id -> set of WebSocket connections
        self.connections: Dict[int, Set[WebSocket]] = {}
        self._lock = asyncio.Lock()

    @classmethod
    def get_instance(cls) -> 'RepWebSocketManager':
        """Get or create the singleton instance."""
        if cls._instance is None:
            cls._instance = RepWebSocketManager()
        return cls._instance

    async def connect(self, rep_id: int, websocket: WebSocket):
        """Accept and register a new WebSocket connection for a rep."""
        await websocket.accept()
        async with self._lock:
            if rep_id not in self.connections:
                self.connections[rep_id] = set()
            self.connections[rep_id].add(websocket)
        logger.info(f"Rep {rep_id} WebSocket connected. Total connections: {len(self.connections.get(rep_id, set()))}")

    async def disconnect(self, rep_id: int, websocket: WebSocket):
        """Remove a WebSocket connection for a rep."""
        async with self._lock:
            if rep_id in self.connections:
                self.connections[rep_id].discard(websocket)
                if not self.connections[rep_id]:
                    del self.connections[rep_id]
        logger.info(f"Rep {rep_id} WebSocket disconnected")

    async def send_to_rep(self, rep_id: int, message: Dict[str, Any]):
        """Send a message to a specific rep. Returns number of sockets delivered to."""
        if rep_id not in self.connections:
            return 0

        dead_connections = set()
        delivered = 0

        for connection in list(self.connections.get(rep_id, [])):
            try:
                await connection.send_json(message)
                delivered += 1
            except Exception as e:
                logger.warning(f"Failed to send to rep {rep_id} WebSocket: {e}")
                dead_connections.add(connection)

        # Clean up dead connections
        if dead_connections:
            async with self._lock:
                if rep_id in self.connections:
                    self.connections[rep_id] -= dead_connections

        return delivered

    async def broadcast_all(self, message: Dict[str, Any]):
        """Broadcast a message to all connected reps."""
        for rep_id in list(self.connections.keys()):
            await self.send_to_rep(rep_id, message)


@router.websocket("/rep/ws/calls")
async def rep_calls_websocket(
    websocket: WebSocket,
    token: str = Query(...),
):
    """
    WebSocket endpoint for rep call notifications.

    Allows reps to receive real-time notifications when calls are answered/transferred.

    Events sent to client:
    - call_transferred: When a lead answers and is being transferred to the rep
    - heartbeat: Keep-alive ping

    Example client connection:
    ```javascript
    const ws = new WebSocket('ws://localhost:8000/rep/ws/calls?token=<jwt>')
    ws.onmessage = (e) => {
        const data = JSON.parse(e.data)
        if (data.type === 'call_transferred') {
            showCallNotification(data)
        }
    }
    ```
    """
    # Verify rep access
    user = verify_rep_token(token)
    if not user:
        await websocket.close(code=4003, reason="Unauthorized")
        return

    manager = RepWebSocketManager.get_instance()

    try:
        await manager.connect(user.id, websocket)
        logger.info(f"Rep id={user.id} connected to calls WebSocket")

        # Keep connection alive with heartbeat
        while True:
            try:
                # Wait for any message (ping/pong)
                data = await asyncio.wait_for(
                    websocket.receive_json(),
                    timeout=30.0
                )

                # Handle client messages
                if data.get('type') == 'ping':
                    await websocket.send_json({
                        'type': 'pong',
                        'timestamp': datetime.utcnow().isoformat()
                    })

            except asyncio.TimeoutError:
                # Send heartbeat
                try:
                    await websocket.send_json({
                        'type': 'heartbeat',
                        'timestamp': datetime.utcnow().isoformat()
                    })
                except Exception:
                    break

    except WebSocketDisconnect:
        logger.info(f"Rep id={user.id} disconnected from calls WebSocket")
    except Exception as e:
        logger.error(f"Rep WebSocket error: {e}")
    finally:
        await manager.disconnect(user.id, websocket)


# Helper function for broadcasting call transferred events to specific rep
async def broadcast_call_transferred_to_rep(
    rep_id: int,
    call_sid: str,
    lead_name: Optional[str],
    lead_phone: str,
    facility_name: Optional[str],
    lead_state: Optional[str] = None,
    form_responses: Optional[Dict[str, Any]] = None,
    transfer_to_number: Optional[str] = None,
    lead_id: str = None,
    campaign_name: Optional[str] = None,
    ad_name: Optional[str] = None,
    form_name: Optional[str] = None,
    attempts: int = 0,
    last_outcome: Optional[str] = None,
    agent_id: Optional[int] = None,
    agent_name: Optional[str] = None,
    salesforce_lead_id: Optional[str] = None,
    salesforce_instance_url: Optional[str] = None,
    from_number: Optional[str] = None,
):
    """
    Broadcast call_transferred event to a specific rep.

    Called when a lead answers and is being transferred.
    Includes comprehensive lead data for the claim modal.
    """
    message_payload = {
        'type': 'call_transferred',
        'timestamp': datetime.utcnow().isoformat(),
        'rep_id': rep_id,
        'call_sid': call_sid,
        'lead_id': lead_id,
        'lead_name': lead_name,
        'lead_phone': lead_phone,
        'facility_name': facility_name,
        'lead_state': lead_state,
        'form_responses': form_responses,
        'transfer_to_number': transfer_to_number,
        'campaign_name': campaign_name,
        'ad_name': ad_name,
        'form_name': form_name,
        'attempts': attempts,
        'last_outcome': last_outcome,
        'agent_id': agent_id,
        'agent_name': agent_name,
        'salesforce_lead_id': salesforce_lead_id,
        'salesforce_instance_url': salesforce_instance_url,
        'from_number': from_number,
    }

    # Three delivery paths for call_transferred — each independently logged so
    # "modal didn't pop" debugging can tell which path(s) actually fired and
    # which dropped silently. The rep's WS may be on a different instance
    # than the webhook handler, so cross-instance delivery is expected.
    manager = RepWebSocketManager.get_instance()
    local_rep_delivered = await manager.send_to_rep(rep_id, message_payload)

    admin_manager = AdminWebSocketManager.get_instance()
    admin_count = len(admin_manager.active_connections) if hasattr(admin_manager, 'active_connections') else 0
    await admin_manager.broadcast(message_payload)

    pubsub_ok = False
    try:
        from app.services.dialer_redis_store import get_dialer_store
        from app.services.auto_dialer_service import INSTANCE_ID
        store = get_dialer_store()
        store.publish_event('call_transferred', message_payload, source_instance=INSTANCE_ID)
        pubsub_ok = True
    except Exception as e:
        logger.warning(f"[PUBSUB] Failed to publish call_transferred: {e}")

    logger.info(
        f"[BROADCAST call_transferred] rep_id={rep_id} call_sid={call_sid} "
        f"local_rep_sockets={local_rep_delivered} admin_sockets={admin_count} "
        f"pubsub_published={pubsub_ok}"
    )


# Helper function for broadcasting call dialing events to specific rep
async def broadcast_call_dialing_to_rep(
    rep_id: int,
    call_sid: str,
    lead_name: Optional[str],
    lead_phone: str,
    facility_name: Optional[str],
):
    """
    Broadcast call_dialing event to a specific rep when a call is placed.

    Enables the frontend to show the dialing banner immediately without
    waiting for the next polling cycle.
    """
    message_payload = {
        'type': 'call_dialing',
        'timestamp': datetime.utcnow().isoformat(),
        'rep_id': rep_id,
        'call_sid': call_sid,
        'lead_name': lead_name,
        'lead_phone': lead_phone,
        'facility_name': facility_name,
    }

    manager = RepWebSocketManager.get_instance()
    await manager.send_to_rep(rep_id, message_payload)

    # Publish to Redis pub/sub for cross-instance delivery
    try:
        from app.services.dialer_redis_store import get_dialer_store
        from app.services.auto_dialer_service import INSTANCE_ID
        store = get_dialer_store()
        store.publish_event('call_dialing', message_payload, source_instance=INSTANCE_ID)
    except Exception as e:
        logger.warning(f"[PUBSUB] Failed to publish call_dialing: {e}")


# Helper function for broadcasting call ended events to specific rep
async def broadcast_call_ended_to_rep(rep_id: int, call_sid: str, reason: Optional[str] = None):
    """
    Broadcast call_ended event to a specific rep when a call completes.

    Enables the frontend claim modal to detect call-end instantly
    instead of waiting for the next polling cycle.

    Args:
        reason: Optional human-readable disconnect reason (e.g., "Lead hung up")
    """
    message_payload = {
        'type': 'call_ended',
        'timestamp': datetime.utcnow().isoformat(),
        'rep_id': rep_id,
        'call_sid': call_sid,
    }
    if reason:
        message_payload['reason'] = reason

    manager = RepWebSocketManager.get_instance()
    await manager.send_to_rep(rep_id, message_payload)

    # Publish to Redis pub/sub for cross-instance delivery
    try:
        from app.services.dialer_redis_store import get_dialer_store
        from app.services.auto_dialer_service import INSTANCE_ID
        store = get_dialer_store()
        store.publish_event('call_ended', message_payload, source_instance=INSTANCE_ID)
    except Exception as e:
        logger.warning(f"[PUBSUB] Failed to publish call_ended: {e}")


async def broadcast_coach_joined_to_rep(
    rep_id: int,
    call_sid: str,
    coach_id: str,
    coach_name: Optional[str] = None,
):
    """
    Notify a rep that a coach has joined their call. Drives the persistent
    "Coaching: <name>" indicator and the join chime in the rep's UI.
    """
    payload = {
        'type': 'coach_joined',
        'timestamp': datetime.utcnow().isoformat(),
        'rep_id': rep_id,
        'call_sid': call_sid,
        'coach_id': coach_id,
        'coach_name': coach_name,
    }
    manager = RepWebSocketManager.get_instance()
    await manager.send_to_rep(rep_id, payload)
    try:
        from app.services.dialer_redis_store import get_dialer_store
        from app.services.auto_dialer_service import INSTANCE_ID
        get_dialer_store().publish_event('coach_joined', payload, source_instance=INSTANCE_ID)
    except Exception as e:
        logger.debug(f"[PUBSUB] coach_joined publish skipped: {e}")


async def broadcast_coach_left_to_rep(
    rep_id: int,
    call_sid: str,
    coach_id: str,
    coach_name: Optional[str] = None,
):
    """Notify a rep that a coach has left their call."""
    payload = {
        'type': 'coach_left',
        'timestamp': datetime.utcnow().isoformat(),
        'rep_id': rep_id,
        'call_sid': call_sid,
        'coach_id': coach_id,
        'coach_name': coach_name,
    }
    manager = RepWebSocketManager.get_instance()
    await manager.send_to_rep(rep_id, payload)
    try:
        from app.services.dialer_redis_store import get_dialer_store
        from app.services.auto_dialer_service import INSTANCE_ID
        get_dialer_store().publish_event('coach_left', payload, source_instance=INSTANCE_ID)
    except Exception as e:
        logger.debug(f"[PUBSUB] coach_left publish skipped: {e}")


# Helper function for broadcasting from auto_dialer_service
async def broadcast_to_admins(message: Dict[str, Any]):
    """
    Broadcast a message to all connected admin dashboards.

    Called from auto_dialer_service when rep status changes.

    Multi-worker / multi-task safe: first delivers to admins connected to
    THIS process, then publishes to Redis pub/sub so other uvicorn workers
    and other ECS tasks can deliver to their own local admin connections.
    Without the Redis hop, admins connected to a different worker than the
    one handling the event would miss it.
    """
    manager = AdminWebSocketManager.get_instance()
    await manager.broadcast(message)

    # Publish for cross-process delivery. event_type is taken from message['type']
    # so the pub/sub listener knows how to dispatch (admin-only vs rep-targeted).
    try:
        from app.services.dialer_redis_store import get_dialer_store
        from app.services.auto_dialer_service import INSTANCE_ID
        store = get_dialer_store()
        store.publish_event(
            message.get('type', 'admin_broadcast'),
            message,
            source_instance=INSTANCE_ID,
        )
    except Exception as e:
        logger.debug(f"[PUBSUB] broadcast_to_admins publish skipped: {e}")


# Specific event broadcasters
async def broadcast_rep_status_update(
    rep_id: int,
    rep_name: str,
    status: str,
    is_available: bool,
    active_calls: int,
    completed_today: int = 0,
    transferred_today: int = 0,
    no_answers_today: int = 0,
):
    """Broadcast rep status change to admins."""
    await broadcast_to_admins({
        'type': 'rep_status_update',
        'timestamp': datetime.utcnow().isoformat(),
        'rep_id': rep_id,
        'rep_name': rep_name,
        'dialer_status': status,
        'is_available': is_available,
        'active_calls': active_calls,
        'completed_today': completed_today,
        'transferred_today': transferred_today,
        'no_answers_today': no_answers_today,
    })


async def broadcast_call_started(
    rep_id: int,
    call_sid: str,
    lead_name: Optional[str],
    facility_name: Optional[str],
    phone_number: str,
):
    """Broadcast new call to admins."""
    await broadcast_to_admins({
        'type': 'call_started',
        'timestamp': datetime.utcnow().isoformat(),
        'rep_id': rep_id,
        'call_sid': call_sid,
        'lead_name': lead_name,
        'facility_name': facility_name,
        'phone_number': phone_number,
    })


async def broadcast_call_ended(
    rep_id: int,
    call_sid: str,
    outcome: str,  # 'transferred', 'no_answer', 'completed', etc.
    duration_seconds: Optional[int],
):
    """Broadcast call completion to admins."""
    await broadcast_to_admins({
        'type': 'call_ended',
        'timestamp': datetime.utcnow().isoformat(),
        'rep_id': rep_id,
        'call_sid': call_sid,
        'outcome': outcome,
        'duration_seconds': duration_seconds,
    })


# =============================================================================
# Remote Dialer Command Handler (Cross-Instance)
# =============================================================================

async def _handle_remote_dialer_command(data: dict):
    """
    Handle a dialer command forwarded from a remote proxy instance via pub/sub.

    When a rep's request hits the wrong ECS task (sticky session failed), the
    proxy forwards start/stop/pause/resume commands here. This instance executes
    the command on the actual local session that owns the dialing loop.
    """
    command = data.get("command")
    rep_id = data.get("rep_id")
    if not command or not rep_id:
        return

    from app.services.auto_dialer_service import RepDialerSessionManager, INSTANCE_ID
    manager = RepDialerSessionManager.get_instance_sync()
    sessions = manager.get_all_sessions()
    session = sessions.get(rep_id)

    if not session or getattr(session, '_is_remote_proxy', False):
        logger.debug(f"[PUBSUB] Ignoring command '{command}' for rep {rep_id} — not owned locally")
        return

    logger.info(f"[PUBSUB] Executing remote command '{command}' for rep {rep_id}")
    try:
        if command == "start":
            await session.start()
        elif command == "stop":
            await session.stop()
        elif command == "pause":
            await session.pause()
        elif command == "resume":
            await session.resume()
        else:
            logger.warning(f"[PUBSUB] Unknown dialer command: {command}")
    except Exception as e:
        logger.error(f"[PUBSUB] Failed to execute '{command}' for rep {rep_id}: {e}")


# =============================================================================
# Redis Pub/Sub Listener for Cross-Instance WebSocket Broadcasting
# =============================================================================

async def _run_pubsub_session():
    """
    Run a single pub/sub subscription session.

    Returns normally if the session exits cleanly (e.g., subscribe failed
    so there's nothing to do yet — the supervisor will retry).
    Raises CancelledError if the task was cancelled for shutdown.
    Raises any other exception so the supervisor can log and retry.
    """
    from app.services.auto_dialer_service import INSTANCE_ID
    from app.services.dialer_redis_store import get_dialer_store

    store = get_dialer_store()
    pubsub = store.subscribe_events()
    if pubsub is None:
        # Redis unavailable or subscribe failed — bail out, supervisor retries.
        raise RuntimeError("subscribe_events() returned None")

    _pubsub_stats["started_at"] = datetime.utcnow().isoformat()
    logger.info(f"[PUBSUB] Redis pub/sub listener session started for dialer:events (instance={INSTANCE_ID[:12]})")
    try:
        while True:
            try:
                message = pubsub.get_message(ignore_subscribe_messages=True, timeout=0.1)
            except Exception as e:
                # Connection-level failure — propagate so the supervisor can
                # tear down the subscription and reconnect with a fresh one.
                raise RuntimeError(f"get_message failed: {e}") from e

            if message and message.get('type') == 'message':
                _pubsub_stats["events_received"] += 1
                _pubsub_stats["last_message_at"] = datetime.utcnow().isoformat()
                try:
                    event = json.loads(message['data'])
                except (json.JSONDecodeError, TypeError):
                    await asyncio.sleep(0)
                    continue

                # Skip events published by THIS instance (we already broadcast locally)
                if event.get('source_instance') == INSTANCE_ID:
                    _pubsub_stats["events_self_skipped"] += 1
                    await asyncio.sleep(0)
                    continue

                event_type = event.get('event_type', 'rep_status_update')
                event_data = event.get('data', {})

                try:
                    # Handle dialer commands forwarded from remote proxy instances
                    if event_type == 'dialer_command':
                        await _handle_remote_dialer_command(event_data)
                    else:
                        # Forward rep-targeted events (call_transferred, call_dialing)
                        # to RepWebSocketManager so reps on this instance receive them.
                        # This is critical for cross-instance delivery: the webhook may
                        # be handled by instance A, but the rep's WS is on instance B.
                        if event_type in ('call_transferred', 'call_dialing', 'call_ended'):
                            rep_id = event_data.get('rep_id')
                            if rep_id:
                                rep_manager = RepWebSocketManager.get_instance()
                                delivered = await rep_manager.send_to_rep(rep_id, event_data)
                                if event_type == 'call_transferred':
                                    logger.info(
                                        f"[PUBSUB-FORWARD call_transferred] rep_id={rep_id} "
                                        f"call_sid={event_data.get('call_sid')} "
                                        f"delivered_to_local_sockets={delivered}"
                                    )

                        # Forward to local admin WebSocket clients
                        admin_manager = AdminWebSocketManager.get_instance()
                        await admin_manager.broadcast({
                            'type': event_type,
                            'timestamp': event.get('timestamp', datetime.utcnow().isoformat()),
                            **event_data,
                        })
                    _pubsub_stats["events_dispatched"] += 1
                except Exception as e:
                    # Per-event handler failure — log but keep the session alive.
                    # One bad event should not tear down the whole listener.
                    _pubsub_stats["errors"] += 1
                    _pubsub_stats["last_error"] = f"dispatch {event_type}: {e}"
                    _pubsub_stats["last_error_at"] = datetime.utcnow().isoformat()
                    logger.error(
                        f"[PUBSUB] Failed to dispatch event_type={event_type}: {e}"
                    )

            await asyncio.sleep(0.05)
    finally:
        try:
            pubsub.unsubscribe()
            pubsub.close()
        except Exception:
            pass


async def start_redis_pubsub_listener():
    """
    Supervisor for the Redis pub/sub listener.

    Runs a pub/sub session, and if it dies (Redis hiccup, subscribe failure,
    unexpected exception), logs loudly and reconnects with exponential backoff
    capped at 30 seconds.  Only a task cancellation stops the supervisor.

    This is critical for cross-instance WebSocket broadcasting — if this task
    silently dies, reps connected to this ECS task stop receiving call events
    from webhooks handled by other tasks.
    """
    backoff = 1.0
    MAX_BACKOFF = 30.0
    failure_count = 0

    while True:
        try:
            await _run_pubsub_session()
            # Session returned cleanly — unusual but not an error. Reset backoff.
            logger.warning(
                "[PUBSUB] Listener session exited without error — restarting"
            )
            backoff = 1.0
            failure_count = 0
        except asyncio.CancelledError:
            logger.info("[PUBSUB] Listener supervisor cancelled — shutting down")
            raise
        except Exception as e:
            failure_count += 1
            logger.error(
                f"[PUBSUB] Listener session crashed (failure #{failure_count}): {e} — "
                f"retrying in {backoff:.1f}s"
            )

        try:
            await asyncio.sleep(backoff)
        except asyncio.CancelledError:
            logger.info("[PUBSUB] Listener supervisor cancelled during backoff")
            raise
        backoff = min(backoff * 2, MAX_BACKOFF)


def schedule_pubsub_listener():
    """Schedule the Redis pub/sub listener + heartbeat writer as background tasks."""
    global _pubsub_task, _heartbeat_task
    if _pubsub_task and not _pubsub_task.done():
        logger.warning("[PUBSUB] Listener task already running — skipping duplicate schedule")
    else:
        _pubsub_task = asyncio.create_task(start_redis_pubsub_listener())
        logger.info("[PUBSUB] Scheduled Redis pub/sub listener supervisor task")

    if _heartbeat_task and not _heartbeat_task.done():
        logger.warning("[PUBSUB] Heartbeat task already running — skipping duplicate schedule")
    else:
        _heartbeat_task = asyncio.create_task(_heartbeat_writer_loop())
        logger.info("[PUBSUB] Scheduled pub/sub health heartbeat writer")


async def _heartbeat_writer_loop():
    """
    Periodically write this process's pub/sub listener stats to Redis so
    `GET /health/pubsub` can aggregate across all ECS tasks.

    Key:  dialer:pubsub:health:{INSTANCE_ID}
    TTL:  60s (heartbeat every 15s — 4× margin, so a dead instance falls
          out of the health view within one minute).
    """
    from app.services.auto_dialer_service import INSTANCE_ID
    from app.services.dialer_redis_store import get_dialer_store

    key = f"{_HEARTBEAT_KEY_PREFIX}{INSTANCE_ID}"
    while True:
        try:
            store = get_dialer_store()
            if store.client is None:
                await asyncio.sleep(_HEARTBEAT_INTERVAL)
                continue

            task_alive = _pubsub_task is not None and not _pubsub_task.done()
            task_exception = None
            if _pubsub_task is not None and _pubsub_task.done():
                try:
                    exc = _pubsub_task.exception()
                    if exc is not None:
                        task_exception = f"{type(exc).__name__}: {exc}"
                except (asyncio.CancelledError, asyncio.InvalidStateError):
                    task_exception = "cancelled"

            payload = {
                "instance_id": INSTANCE_ID,
                "hostname": os.uname().nodename if hasattr(os, "uname") else None,
                "pid": os.getpid(),
                "heartbeat_at": datetime.utcnow().isoformat(),
                "listener_alive": task_alive,
                "listener_exception": task_exception,
                "active_admin_ws": len(AdminWebSocketManager.get_instance().active_connections),
                "active_rep_ws_reps": len(RepWebSocketManager.get_instance().connections),
                **_pubsub_stats,
            }
            store.client.setex(key, _HEARTBEAT_TTL, json.dumps(payload, default=str))
        except asyncio.CancelledError:
            logger.info("[PUBSUB] Heartbeat writer cancelled")
            # Best-effort delete our key so we don't linger in the aggregate view
            try:
                store = get_dialer_store()
                if store.client is not None:
                    store.client.delete(key)
            except Exception:
                pass
            raise
        except Exception as e:
            logger.warning(f"[PUBSUB] Heartbeat write failed (non-fatal): {e}")

        try:
            await asyncio.sleep(_HEARTBEAT_INTERVAL)
        except asyncio.CancelledError:
            raise


@router.get("/health/pubsub", tags=["Health"])
async def health_pubsub():
    """
    Report pub/sub listener state across ALL backend instances.

    Each process writes its stats to Redis every 15s with a 60s TTL. This
    endpoint scans those keys and returns them, so you get visibility into
    every ECS task regardless of which one the ALB picked to answer this
    request. Instances whose heartbeat has lapsed (>60s) drop out.

    Key fields per instance:
      - listener_alive:       pub/sub listener task running?
      - listener_exception:   if listener is dead, why
      - events_received:      all pub/sub messages seen (includes self)
      - events_dispatched:    delivered to local WS clients
      - events_self_skipped:  filtered out as own-instance echoes
      - last_message_at:      newest pub/sub message this instance saw
      - errors / last_error:  dispatch failures
      - active_admin_ws / active_rep_ws_reps: WS connection counts

    Use: if events_dispatched is 0 on a process that has active rep WS
    connections while other instances are publishing, that process's
    listener is broken and cross-task delivery will fail for any rep
    whose WS happens to be connected to it.
    """
    from app.services.dialer_redis_store import get_dialer_store
    store = get_dialer_store()
    if store.client is None:
        return {"error": "Redis unavailable", "instances": [], "count": 0}

    instances = []
    try:
        for key in store.client.scan_iter(match=f"{_HEARTBEAT_KEY_PREFIX}*", count=100):
            raw = store.client.get(key)
            if not raw:
                continue
            try:
                instances.append(json.loads(raw))
            except (json.JSONDecodeError, TypeError):
                continue
    except Exception as e:
        return {"error": f"scan failed: {e}", "instances": [], "count": 0}

    # Sort deterministically: by pid then instance_id prefix
    instances.sort(key=lambda d: (d.get("pid", 0), d.get("instance_id", "")))
    return {"count": len(instances), "instances": instances}
