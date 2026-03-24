"""
Live Call Coach API

Real-time AI coaching for intake reps during CTM calls.

Flow:
  1. Rep opens /live-coach in browser → connects via WebSocket
  2. CTM fires /live-coach/webhook/call-start → we look up lead, notify rep
     (fallback: rep's WS connect triggers CTM polling every 15s if webhook isn't configured)
  3. Browser streams PCM16 mic audio → OpenAI Realtime API → live transcription + coaching (<1s)
  4. Call ends → CTM fires post_back_url (/live-coach/webhook/transcription)
       → CTM transcript polled → Claude post-call coaching card
  5. CTM fires /live-coach/webhook/call-end → session UI closes

Configure in CTM:
  - Call Start webhook: POST https://api.clarionlabs.ai/live-coach/webhook/call-start?secret=<CTM_WEBHOOK_SECRET>
  - Call End webhook:   POST https://api.clarionlabs.ai/live-coach/webhook/call-end?secret=<CTM_WEBHOOK_SECRET>
  - Call Setting → post_back_url: https://api.clarionlabs.ai/live-coach/webhook/transcription?secret=<CTM_WEBHOOK_SECRET>
  - Call Setting → Transcribe conversations: ON

Polling fallback (when webhooks not configured):
  - If CTM agent_id is resolved at WS connect: polls /calls?agent_id=X every 15s
  - If CTM agent_id is NOT resolved: polls all in-progress calls every 15s, assigns any
    unowned call to the connected rep. Works for single-rep setups without CTM email match.

Testing without a live call:
  - Send {"type": "manual_call_start", "caller_number": "<optional>"} over WS
  - Creates a synthetic call and starts mic capture / Realtime session immediately
"""

import asyncio
import json
from datetime import datetime
from typing import Any, Dict, Optional, Set

import anthropic
import httpx
import redis
import websockets
from fastapi import APIRouter, Depends, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from jose import JWTError, jwt
from loguru import logger

from app.core.config import settings
from app.core.security import verify_ctm_webhook
from app.db.session import SessionLocal
from app.core.pii_encryption import is_pii_encrypted
from app.models.sqlalchemy_models import PowerDialerLead, User, UserEmailPreference

# ─── Redis client for CTM caching ────────────────────────────────────────────
_redis_client: Optional[redis.Redis] = None


def _get_redis() -> Optional[redis.Redis]:
    global _redis_client
    if _redis_client is not None:
        return _redis_client
    try:
        client = redis.from_url(settings.REDIS_URL, decode_responses=True)
        client.ping()
        _redis_client = client
        return _redis_client
    except Exception as e:
        logger.warning(f"[LiveCoach] Redis unavailable, CTM cache disabled: {e}")
        return None


_CTM_AGENT_CACHE_TTL = 3600  # 1 hour

# ─── Async Redis client for cross-task pub/sub ────────────────────────────────
_ACTIVE_REP_TTL = 7200  # 2 hours — how long to keep agent_id→rep_id in Redis


async def _get_aioredis():
    """Return a fresh async Redis connection (each caller owns it)."""
    try:
        import redis.asyncio as aioredis
        r = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
        await r.ping()
        return r
    except Exception as e:
        logger.warning(f"[LiveCoach] Async Redis unavailable: {e}")
        return None


async def _redis_publish(user_id: int, message: dict):
    """
    Publish event to this rep's pub/sub channel so ANY ECS task can deliver it.
    Falls back to direct same-task send if Redis is unavailable.
    """
    r = await _get_aioredis()
    if r:
        try:
            await r.publish(f"live_coach:ch:{user_id}", json.dumps(message))
            await r.aclose()
            return
        except Exception as e:
            logger.warning(f"[LiveCoach] Redis publish failed for rep {user_id}: {e}")
            try:
                await r.aclose()
            except Exception:
                pass
    # Fallback: direct send (works only if WS is on this task)
    await coach_manager.send_to_rep(user_id, message)


async def _ws_pubsub_task(user_id: int, websocket: WebSocket):
    """
    Subscribe to this rep's Redis pub/sub channel and forward messages to their WS.
    Runs as a concurrent task alongside the WS receive loop so the rep receives
    events published by ANY ECS task, not just the one their WS is connected to.
    """
    r = None
    pubsub = None
    try:
        import redis.asyncio as aioredis
        r = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
        pubsub = r.pubsub()
        channel = f"live_coach:ch:{user_id}"
        await pubsub.subscribe(channel)
        logger.info(f"[LiveCoach] Rep {user_id} subscribed to Redis channel {channel}")
        async for message in pubsub.listen():
            if message["type"] == "message":
                try:
                    await websocket.send_json(json.loads(message["data"]))
                except Exception:
                    break
    except asyncio.CancelledError:
        pass
    except Exception as e:
        logger.warning(f"[LiveCoach] Pub/sub error for rep {user_id}: {e}")
    finally:
        try:
            if pubsub:
                await pubsub.unsubscribe()
                await pubsub.aclose()
            if r:
                await r.aclose()
        except Exception:
            pass

router = APIRouter(prefix="/live-coach", tags=["Live Call Coach"])


# ─── WebSocket Manager ────────────────────────────────────────────────────────


class LiveCoachWebSocketManager:
    """Manages per-rep WebSocket connections for live call coaching."""

    _instance: Optional["LiveCoachWebSocketManager"] = None

    def __init__(self):
        self.connections: Dict[int, Set[WebSocket]] = {}
        self._lock = asyncio.Lock()

    @classmethod
    def get_instance(cls) -> "LiveCoachWebSocketManager":
        if cls._instance is None:
            cls._instance = LiveCoachWebSocketManager()
        return cls._instance

    async def connect(self, websocket: WebSocket, rep_id: int):
        await websocket.accept()
        async with self._lock:
            if rep_id not in self.connections:
                self.connections[rep_id] = set()
            self.connections[rep_id].add(websocket)
        logger.info(f"[LiveCoach] Rep {rep_id} connected")

    async def disconnect(self, websocket: WebSocket, rep_id: int):
        async with self._lock:
            if rep_id in self.connections:
                self.connections[rep_id].discard(websocket)
                if not self.connections[rep_id]:
                    del self.connections[rep_id]
        logger.info(f"[LiveCoach] Rep {rep_id} disconnected")

    async def send_to_rep(self, rep_id: int, message: Dict[str, Any]):
        if rep_id not in self.connections:
            logger.warning(f"[LiveCoach] send_to_rep: rep {rep_id} has no connections — dropping {message.get('type')}")
            return
        dead: Set[WebSocket] = set()
        for ws in list(self.connections[rep_id]):
            try:
                await ws.send_json(message)
                logger.debug(f"[LiveCoach] → sent '{message.get('type')}' to rep {rep_id}")
            except Exception as e:
                logger.warning(f"[LiveCoach] send_to_rep: dead socket for rep {rep_id} ({e}) — dropping {message.get('type')}")
                dead.add(ws)
        if dead:
            async with self._lock:
                self.connections[rep_id] -= dead

    async def broadcast(self, message: Dict[str, Any]):
        """Send event to all connected reps."""
        for rep_id in list(self.connections.keys()):
            await self.send_to_rep(rep_id, message)

    def active_rep_count(self) -> int:
        return len(self.connections)


coach_manager = LiveCoachWebSocketManager.get_instance()

# ─── CTM agent_id → clarion user_id map ──────────────────────────────────────
_agent_to_rep: Dict[str, int] = {}

# ─── Per-call state ───────────────────────────────────────────────────────────
_active_calls: Dict[str, Dict[str, Any]] = {}

# ─── OpenAI Realtime API — per-call streaming transcription sessions ──────────
_active_realtime_sessions: Dict[str, "RealtimeSession"] = {}

# ─── Caller-side Realtime sessions (from browser tab audio capture) ───────────
_active_caller_sessions: Dict[str, "RealtimeSession"] = {}

_OPENAI_REALTIME_URL = "wss://api.openai.com/v1/realtime?model=gpt-4o-realtime-preview-2024-12-17"
_AUDIO_QUEUE_MAX = 500  # Max buffered chunks before OpenAI WS connects (~100s of audio)


class RealtimeSession:
    """
    Per-call OpenAI Realtime API session.
    Streams PCM16 mic audio from the rep's browser → real-time transcription deltas (<1s).
    Triggers Claude coaching on each completed speech turn.
    """

    def __init__(self, call_id: str, rep_id: int, speaker: str = "agent"):
        self.call_id = call_id
        self.rep_id = rep_id
        self.speaker = speaker  # "agent" or "caller"
        self._ws = None
        self._task: Optional[asyncio.Task] = None
        self._running = False
        self._audio_queue: list = []  # Buffer chunks received before WS connects (capped at _AUDIO_QUEUE_MAX)
        self._current_turn_deltas: list = []  # Accumulate deltas for current speech turn

    async def start(self):
        self._running = True
        self._task = asyncio.create_task(self._run())

    async def _run(self):
        headers = {
            "Authorization": f"Bearer {settings.OPENAI_API_KEY}",
            "OpenAI-Beta": "realtime=v1",
        }
        try:
            async with websockets.connect(
                _OPENAI_REALTIME_URL,
                additional_headers=headers,
            ) as ws:
                self._ws = ws

                # Transcription-only session:
                # - No audio output (modalities omitted — server default is audio+text, but we
                #   suppress responses entirely via turn_detection so the model never generates)
                # - VAD threshold 0.55: high enough to ignore ambient office noise / keyboard /
                #   background chatter, low enough to catch a rep speaking at normal volume.
                #   0.3 was too aggressive and triggered on any room noise.
                # - silence_duration_ms 800 gives a natural pause before committing a turn
                # - instructions: suppress response generation so we ONLY get transcription events
                await ws.send(json.dumps({
                    "type": "session.update",
                    "session": {
                        "modalities": ["text"],
                        "input_audio_format": "pcm16",
                        "input_audio_transcription": {"model": "whisper-1"},
                        "instructions": "Transcribe only. Do not generate any response text.",
                        "turn_detection": {
                            "type": "server_vad",
                            "threshold": 0.55,
                            "prefix_padding_ms": 300,
                            "silence_duration_ms": 800,
                        },
                    },
                }))
                logger.info(f"[LiveCoach] Realtime session started for call {self.call_id} (speaker={self.speaker})")

                # Flush any audio that arrived before the WS connected
                if self._audio_queue:
                    logger.info(f"[LiveCoach] Flushing {len(self._audio_queue)} queued audio chunks for {self.call_id} ({self.speaker})")
                    for queued_b64 in self._audio_queue:
                        await ws.send(json.dumps({"type": "input_audio_buffer.append", "audio": queued_b64}))
                    self._audio_queue.clear()

                async for raw in ws:
                    if not self._running:
                        break
                    try:
                        await self._handle_event(json.loads(raw))
                    except Exception as e:
                        logger.debug(f"[LiveCoach] Realtime event error for call {self.call_id}: {e}")

        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.warning(f"[LiveCoach] Realtime session error for call {self.call_id}: {e}")
            # Notify the rep so they know transcription is unavailable (silent failures are worst)
            try:
                await _redis_publish(self.rep_id, {
                    "type": "realtime_status",
                    "ctm_call_id": self.call_id,
                    "speaker": self.speaker,
                    "status": "error",
                    "error": str(e),
                })
            except Exception:
                pass
        finally:
            self._ws = None
            logger.info(f"[LiveCoach] Realtime session ended for call {self.call_id}")

    async def _handle_event(self, event: Dict[str, Any]):
        event_type = event.get("type", "")

        if event_type == "session.created":
            # Connection confirmed — notify frontend so the rep knows transcription is live
            logger.info(f"[LiveCoach] OpenAI Realtime session created for call {self.call_id} ({self.speaker})")
            await _redis_publish(self.rep_id, {
                "type": "realtime_status",
                "ctm_call_id": self.call_id,
                "speaker": self.speaker,
                "status": "connected",
            })

        elif event_type == "conversation.item.input_audio_transcription.delta":
            # Stream each delta immediately to the rep's transcript panel.
            # This fires as soon as Whisper starts transcribing, WITHOUT waiting for
            # VAD silence detection.  The frontend renders these as a live-updating
            # "partial" line that gets replaced when the completed event arrives.
            delta = event.get("delta", "")
            if delta:
                self._current_turn_deltas.append(delta)
                partial_text = "".join(self._current_turn_deltas)
                await _redis_publish(self.rep_id, {
                    "type": "transcript_delta",
                    "ctm_call_id": self.call_id,
                    "speaker": self.speaker,
                    "text": partial_text,
                    "timestamp": datetime.utcnow().isoformat(),
                })

        elif event_type == "conversation.item.input_audio_transcription.completed":
            transcript = event.get("transcript", "").strip()
            # Fall back to accumulated deltas if completed transcript is empty
            if not transcript and self._current_turn_deltas:
                transcript = "".join(self._current_turn_deltas).strip()
            self._current_turn_deltas.clear()
            if not transcript:
                return
            logger.info(f"[LiveCoach] Realtime turn complete ({self.speaker}) for call {self.call_id}: '{transcript[:80]}'")
            call_state = _active_calls.get(self.call_id)
            if call_state is None:
                # Cross-ECS or lazy-init race: webhook registered call on a different task.
                # Create a minimal stub so this transcript is not silently dropped.
                call_state = {
                    "rep_id": self.rep_id,
                    "caller_number": "",
                    "started_at": datetime.utcnow().isoformat(),
                    "transcript_segments": [],
                    "segment_count": 0,
                    "lead_info": None,
                }
                _active_calls[self.call_id] = call_state
                logger.warning(f"[LiveCoach] Created stub call_state for {self.call_id} ({self.speaker}) — webhook may have hit another ECS task")
            # Add one clean segment per completed turn (not per delta)
            call_state["transcript_segments"].append({"speaker": self.speaker, "text": transcript})
            if len(call_state["transcript_segments"]) > 200:
                call_state["transcript_segments"] = call_state["transcript_segments"][-200:]
            call_state["segment_count"] += 1
            # Send the finalized line — frontend replaces the partial delta line with this
            await _redis_publish(self.rep_id, {
                "type": "transcript_chunk",
                "ctm_call_id": self.call_id,
                "speaker": self.speaker,
                "text": transcript,
                "timestamp": datetime.utcnow().isoformat(),
            })
            coaching = await _generate_coaching(
                transcript_segments=call_state["transcript_segments"],
                lead_info=call_state.get("lead_info"),
            )
            if coaching:
                await _redis_publish(self.rep_id, {
                    "type": "coaching_suggestion",
                    "ctm_call_id": self.call_id,
                    "suggestion": coaching,
                    "speaker": self.speaker,
                    "trigger_text": transcript[:100],
                    "timestamp": datetime.utcnow().isoformat(),
                })

        elif event_type == "response.created":
            # The model started generating a text response — cancel it immediately.
            # We only want transcription; responses waste tokens and add latency.
            try:
                await self._ws.send(json.dumps({"type": "response.cancel"}))
            except Exception:
                pass

        elif event_type == "error":
            error_info = event.get("error", {})
            logger.warning(f"[LiveCoach] Realtime API error for call {self.call_id}: {error_info}")
            await _redis_publish(self.rep_id, {
                "type": "realtime_status",
                "ctm_call_id": self.call_id,
                "speaker": self.speaker,
                "status": "error",
                "error": str(error_info.get("message", error_info)),
            })

    async def send_audio(self, audio_b64: str):
        if not self._running:
            return
        if self._ws is None:
            # WS not connected yet — buffer the chunk and flush once connected
            if len(self._audio_queue) < _AUDIO_QUEUE_MAX:
                self._audio_queue.append(audio_b64)
            return
        try:
            await self._ws.send(json.dumps({
                "type": "input_audio_buffer.append",
                "audio": audio_b64,
            }))
        except Exception as e:
            logger.debug(f"[LiveCoach] Realtime audio send failed for {self.call_id}: {e}")

    async def stop(self):
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._ws = None


async def _start_realtime_session(call_id: str, rep_id: int):
    if call_id in _active_realtime_sessions:
        return
    session = RealtimeSession(call_id, rep_id, speaker="agent")
    _active_realtime_sessions[call_id] = session
    await session.start()


async def _stop_realtime_session(call_id: str):
    session = _active_realtime_sessions.pop(call_id, None)
    if session:
        await session.stop()
    caller_session = _active_caller_sessions.pop(call_id, None)
    if caller_session:
        await caller_session.stop()

# ─── Speaker diarization helper ───────────────────────────────────────────────


def _speaker_matches_rep(speaker_name: str, rep_display_name: str) -> bool:
    """
    Return True if CTM's speaker_name refers to the rep.
    Handles partial / first-name-only mismatches (e.g. CTM returns "Benjamin C."
    but the Clarion display name is "Benjamin Castro").
    """
    if not speaker_name or not rep_display_name:
        return False
    s = speaker_name.lower().strip()
    r = rep_display_name.lower().strip()
    if s == r:
        return True
    # First name match
    rep_first = r.split()[0] if r.split() else ""
    if rep_first and s.startswith(rep_first):
        return True
    # CTM name is contained in rep name or vice versa
    return s in r or r in s


# ─── CTM API helper ───────────────────────────────────────────────────────────
_CTM_AUTH = settings.CTM_BASIC_AUTH_TOKEN
_CTM_ACCOUNT_ID = settings.CTM_ACCOUNT_ID


async def _lookup_ctm_agent_id_by_email(email: str) -> Optional[str]:
    """Find a CTM user's agent_id by matching their email. Checks Redis cache first, then CTM API."""
    cache_key = f"live_coach:ctm_agent:{email.lower()}"
    r = _get_redis()
    if r:
        try:
            cached = r.get(cache_key)
            if cached:
                logger.debug(f"[LiveCoach] CTM agent_id cache hit for {email}: {cached}")
                return cached
        except Exception as e:
            logger.warning(f"[LiveCoach] Redis get failed for {cache_key}: {e}")

    try:
        page = 1
        async with httpx.AsyncClient(timeout=5) as client:
            while True:
                resp = await client.get(
                    f"https://api.calltrackingmetrics.com/api/v1/accounts/{_CTM_ACCOUNT_ID}/users",
                    headers={"Authorization": f"Basic {_CTM_AUTH}"},
                    params={"page": page},
                )
                data = resp.json()
                users = data.get("users", [])
                for u in users:
                    if (u.get("email") or "").lower() == email.lower():
                        agent_id = u.get("id")
                        if agent_id and r:
                            try:
                                r.setex(cache_key, _CTM_AGENT_CACHE_TTL, str(agent_id))
                                logger.debug(f"[LiveCoach] CTM agent_id cached for {email}: {agent_id}")
                            except Exception as e:
                                logger.warning(f"[LiveCoach] Redis set failed for {cache_key}: {e}")
                        return agent_id
                if page >= data.get("total_pages", 1):
                    break
                page += 1
    except Exception as e:
        logger.warning(f"[LiveCoach] CTM user lookup failed for {email}: {e}")
    return None


def _get_user_email_blocking(user_id: int) -> Optional[str]:
    """Sync DB lookup for user email — call via _get_user_email() to avoid blocking the event loop."""
    try:
        with SessionLocal() as db:
            user = db.query(User).filter(User.id == user_id).first()
            if not user:
                return None
            email = user.email
            if email and is_pii_encrypted(email):
                logger.warning(
                    f"[LiveCoach] User {user_id} email is still encrypted "
                    f"(PII_ENCRYPTION_KEY missing in ECS?) — trying UserEmailPreference"
                )
                pref = (
                    db.query(UserEmailPreference)
                    .filter(
                        UserEmailPreference.user_id == user_id,
                        UserEmailPreference.is_primary.is_(True),
                    )
                    .first()
                ) or (
                    db.query(UserEmailPreference)
                    .filter(UserEmailPreference.user_id == user_id)
                    .first()
                )
                return pref.email if pref else None
            return email
    except Exception as e:
        logger.warning(f"[LiveCoach] DB email lookup failed for user {user_id}: {e}")
        return None


async def _get_user_email(user_id: int) -> Optional[str]:
    """Get a Clarion user's email from DB without blocking the event loop.

    Falls back to UserEmailPreference (plain-text column) when User.email is
    still encrypted — happens when PII_ENCRYPTION_KEY is absent from the ECS
    task definition and decrypt_pii() returns raw ciphertext.
    """
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, _get_user_email_blocking, user_id)


# ─── Auth helper ─────────────────────────────────────────────────────────────


def _get_user_id_from_token(token: str) -> Optional[int]:
    try:
        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=["HS256"],
            options={"verify_sub": False},
        )
        sub = payload.get("sub")
        if sub is None:
            logger.warning("[LiveCoach] Token rejected: missing 'sub' claim")
            return None
        return int(sub)
    except JWTError as e:
        logger.warning(f"[LiveCoach] Token rejected: JWT error — {e}")
        return None
    except ValueError as e:
        logger.warning(f"[LiveCoach] Token rejected: sub not an int — {e}")
        return None


def _get_email_from_token(token: str) -> Optional[str]:
    """Extract email directly from JWT payload — SaaS tokens include it, avoiding DB lookup."""
    try:
        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=["HS256"],
            options={"verify_sub": False},
        )
        return payload.get("email")
    except (JWTError, ValueError):
        return None


# ─── WebSocket Endpoint ───────────────────────────────────────────────────────


@router.websocket("/ws")
async def live_coach_ws(websocket: WebSocket, token: str = Query(...)):
    """
    Rep connects here to receive live coaching events.
    ws://api.clarionlabs.ai/live-coach/ws?token=<jwt>
    """
    user_id = _get_user_id_from_token(token)
    if not user_id:
        await websocket.close(code=4001, reason="Unauthorized")
        return

    await coach_manager.connect(websocket, user_id)

    # Resolve email: SaaS tokens carry it in the payload (avoids PII-encrypted DB lookup).
    # Fall back to DB lookup for internal tokens that don't include email.
    email = _get_email_from_token(token) or await _get_user_email(user_id)

    # Retry CTM agent_id lookup up to 3 times — CTM API can be momentarily slow.
    ctm_agent_id = None
    if email:
        for attempt in range(3):
            ctm_agent_id = await _lookup_ctm_agent_id_by_email(email)
            if ctm_agent_id:
                break
            if attempt < 2:
                logger.debug(f"[LiveCoach] CTM agent_id lookup attempt {attempt + 1} failed for {email}, retrying...")
                await asyncio.sleep(2)

    if ctm_agent_id:
        _agent_to_rep[ctm_agent_id] = user_id
        # Store in Redis so other ECS tasks can route webhooks to this rep
        r = await _get_aioredis()
        if r:
            try:
                await r.setex(f"live_coach:active_rep:{ctm_agent_id}", _ACTIVE_REP_TTL, str(user_id))
            except Exception as e:
                logger.warning(f"[LiveCoach] Redis store failed for agent {ctm_agent_id}: {e}")
            finally:
                await r.aclose()
        logger.info(f"[LiveCoach] Rep {user_id} ({email}) mapped to CTM agent {ctm_agent_id}")
    else:
        logger.warning(
            f"[LiveCoach] Rep {user_id} ({email}) not found in CTM after 3 attempts — "
            f"falling back to account-wide call polling"
        )

    # Catch up: send any active calls already in progress for this rep.
    # Snapshot the dict to avoid "dictionary changed size during iteration" if
    # webhook_call_end() pops an entry while we await send_json inside this loop.
    for call_id, state in list(_active_calls.items()):
        if state.get("rep_id") == user_id:
            await websocket.send_json({
                "type": "call_started",
                "ctm_call_id": call_id,
                "caller_number": state.get("caller_number", ""),
                "lead": state.get("lead_info"),
                "started_at": state.get("started_at"),
            })

    # Start polling CTM for this rep's active calls.
    # With agent_id: targeted poll (filtered to this rep's calls).
    # Without agent_id: account-wide fallback poll (assigns any unowned call to this rep).
    if ctm_agent_id:
        poll_task = asyncio.create_task(_poll_rep_calls(user_id, ctm_agent_id))
    else:
        poll_task = asyncio.create_task(_poll_all_active_calls(user_id))

    # Subscribe to this rep's Redis pub/sub channel so events from any ECS task are delivered
    pubsub_task = asyncio.create_task(_ws_pubsub_task(user_id, websocket))

    try:
        await websocket.send_json({
            "type": "connected",
            "rep_id": user_id,
            "ctm_agent_id": ctm_agent_id,
            "ctm_agent_resolved": ctm_agent_id is not None,
            "polling_active": True,
            "polling_mode": "targeted" if ctm_agent_id else "fallback",
        })
        while True:
            raw = await websocket.receive_text()
            try:
                msg = json.loads(raw)
                if msg.get("type") == "ping":
                    await websocket.send_json({"type": "pong"})
                elif msg.get("type") == "audio_stream":
                    call_id = msg.get("call_id", "")
                    audio_b64 = msg.get("audio", "")
                    if audio_b64 and call_id:
                        # Lazy-init rep Realtime session on first audio chunk — handles the case
                        # where the call-start webhook hit a different ECS task (session not yet
                        # created here) or the poll hasn't fired yet (up to 15s delay).
                        if call_id not in _active_realtime_sessions:
                            if call_id not in _active_calls:
                                _active_calls[call_id] = {
                                    "rep_id": user_id,
                                    "caller_number": "",
                                    "started_at": datetime.utcnow().isoformat(),
                                    "transcript_segments": [],
                                    "segment_count": 0,
                                    "lead_info": None,
                                }
                            asyncio.create_task(_start_realtime_session(call_id, user_id))
                            logger.info(f"[LiveCoach] Rep Realtime session lazy-init for call {call_id}")
                        session = _active_realtime_sessions.get(call_id)
                        if session:
                            asyncio.create_task(session.send_audio(audio_b64))
                elif msg.get("type") == "caller_audio_stream":
                    call_id = msg.get("call_id", "")
                    audio_b64 = msg.get("audio", "")
                    if audio_b64 and call_id:
                        # Lazy-init caller Realtime session on first audio chunk
                        if call_id not in _active_caller_sessions:
                            if call_id not in _active_calls:
                                _active_calls[call_id] = {
                                    "rep_id": user_id,
                                    "caller_number": "",
                                    "started_at": datetime.utcnow().isoformat(),
                                    "transcript_segments": [],
                                    "segment_count": 0,
                                    "lead_info": None,
                                }
                            caller_session = RealtimeSession(call_id, user_id, speaker="caller")
                            _active_caller_sessions[call_id] = caller_session
                            asyncio.create_task(caller_session.start())
                            logger.info(f"[LiveCoach] Caller Realtime session started for call {call_id}")
                        session = _active_caller_sessions.get(call_id)
                        if session:
                            asyncio.create_task(session.send_audio(audio_b64))
                elif msg.get("type") == "manual_call_start":
                    # Test mode: synthesize a call to validate the audio→transcript pipeline
                    # without needing a live CTM call or configured webhook.
                    import uuid as _uuid
                    test_call_id = f"manual-{_uuid.uuid4().hex[:8]}"
                    caller_number = msg.get("caller_number", "")
                    lead_info = _lookup_lead(caller_number) if caller_number else None
                    started_at = datetime.utcnow().isoformat()
                    _active_calls[test_call_id] = {
                        "caller_number": caller_number,
                        "tracking_number": "",
                        "lead_info": lead_info,
                        "transcript_segments": [],
                        "started_at": started_at,
                        "segment_count": 0,
                        "rep_id": user_id,
                    }
                    await websocket.send_json({
                        "type": "call_started",
                        "ctm_call_id": test_call_id,
                        "caller_number": caller_number,
                        "lead": lead_info,
                        "started_at": started_at,
                        "test_mode": True,
                    })
                    asyncio.create_task(_start_realtime_session(test_call_id, user_id))
                    logger.info(f"[LiveCoach] Manual test call started: {test_call_id} for rep {user_id}")
                elif msg.get("type") == "manual_call_end":
                    # End a manual test call
                    call_id = msg.get("call_id", "")
                    if call_id and call_id in _active_calls:
                        call_state = _active_calls.pop(call_id, {})
                        asyncio.create_task(_stop_realtime_session(call_id))
                        await websocket.send_json({
                            "type": "call_ended",
                            "ctm_call_id": call_id,
                            "duration_seconds": 0,
                            "total_segments": len(call_state.get("transcript_segments", [])),
                        })
                        logger.info(f"[LiveCoach] Manual test call ended: {call_id} for rep {user_id}")
            except json.JSONDecodeError:
                pass
    except WebSocketDisconnect:
        pass
    except Exception as e:
        logger.error(f"[LiveCoach] WS error rep {user_id}: {e}")
    finally:
        if poll_task:
            poll_task.cancel()
        pubsub_task.cancel()
        await coach_manager.disconnect(websocket, user_id)
        if ctm_agent_id and _agent_to_rep.get(ctm_agent_id) == user_id:
            _agent_to_rep.pop(ctm_agent_id, None)
            # Keep the Redis key alive at its natural TTL so that the CTM post-call
            # postback (which fires 10-60s after hang-up) can still resolve rep_id
            # even after the WS disconnects. The key expires on its own after 2 hours.



async def _poll_rep_calls(rep_id: int, ctm_agent_id: str):
    """
    Poll CTM every 15s for this rep's active calls.
    Handles outbound calls (which don't fire the call-start webhook)
    and inbound calls where agent_id wasn't set at call-start time.
    """
    seen_calls: set = set()
    try:
        while True:
            await asyncio.sleep(15)
            try:
                async with httpx.AsyncClient(timeout=5) as client:
                    resp = await client.get(
                        f"https://api.calltrackingmetrics.com/api/v1/accounts/{_CTM_ACCOUNT_ID}/calls",
                        headers={"Authorization": f"Basic {_CTM_AUTH}"},
                        params={"agent_id": ctm_agent_id, "per_page": 10},
                    )
                    calls = resp.json().get("calls", [])

                active_ids = set()
                for call in calls:
                    if call.get("status") != "in progress":
                        continue
                    # Only skip if CTM has explicitly assigned the call to a DIFFERENT agent.
                    # If agent_id is empty the call is still connecting — include it.
                    call_agent_id = call.get("agent_id") or ""
                    if call_agent_id and call_agent_id != ctm_agent_id:
                        continue
                    call_id = str(call["id"])
                    active_ids.add(call_id)

                    if call_id not in seen_calls and call_id not in _active_calls:
                        caller_number = call.get("caller_number", "")
                        lead_info = _lookup_lead(caller_number)
                        started_at = datetime.utcnow().isoformat()
                        agent_obj = call.get("agent") or {}
                        rep_display_name = agent_obj.get("name", "")
                        _active_calls[call_id] = {
                            "caller_number": caller_number,
                            "tracking_number": call.get("tracking_number", ""),
                            "lead_info": lead_info,
                            "transcript_segments": [],
                            "started_at": started_at,
                            "segment_count": 0,
                            "rep_id": rep_id,
                            "rep_display_name": rep_display_name,
                        }
                        # Persist call→rep in Redis so any ECS task can resolve it
                        r_poll = await _get_aioredis()
                        if r_poll:
                            try:
                                await r_poll.setex(f"live_coach:call_rep:{call_id}", _ACTIVE_REP_TTL, str(rep_id))
                            except Exception as e:
                                logger.warning(f"[LiveCoach] Redis call_rep store failed for {call_id}: {e}")
                            finally:
                                await r_poll.aclose()
                        await _redis_publish(rep_id, {
                            "type": "call_started",
                            "ctm_call_id": call_id,
                            "caller_number": caller_number,
                            "lead": lead_info,
                            "started_at": started_at,
                            "direction": call.get("direction", ""),
                        })
                        asyncio.create_task(_start_realtime_session(call_id, rep_id))
                        logger.info(f"[LiveCoach] Poll detected call {call_id} for rep {rep_id} ({call.get('direction')})")
                    elif call_id in _active_calls:
                        _active_calls[call_id]["rep_id"] = rep_id

                    seen_calls.add(call_id)

                # Prune seen_calls to only in-progress calls so the set stays bounded
                seen_calls &= active_ids

            except asyncio.CancelledError:
                raise
            except Exception as e:
                logger.warning(f"[LiveCoach] Poll error for rep {rep_id}: {e}")
    except asyncio.CancelledError:
        pass


async def _poll_all_active_calls(rep_id: int):
    """
    Fallback poll used when CTM agent_id could not be resolved at WS connect time.
    Polls all in-progress calls for the account every 15s and assigns any unowned
    call to this rep.  Works for single-rep setups and for cases where the rep's
    Clarion email doesn't match their CTM user email.
    """
    seen_calls: set = set()
    try:
        while True:
            await asyncio.sleep(15)
            try:
                async with httpx.AsyncClient(timeout=5) as client:
                    resp = await client.get(
                        f"https://api.calltrackingmetrics.com/api/v1/accounts/{_CTM_ACCOUNT_ID}/calls",
                        headers={"Authorization": f"Basic {_CTM_AUTH}"},
                        params={"per_page": 10},
                    )
                    calls = resp.json().get("calls", [])

                active_ids = set()
                for call in calls:
                    if call.get("status") != "in progress":
                        continue
                    call_id = str(call["id"])
                    active_ids.add(call_id)

                    if call_id not in seen_calls and call_id not in _active_calls:
                        # New untracked call — assign to this rep
                        caller_number = call.get("caller_number", "")
                        lead_info = _lookup_lead(caller_number)
                        started_at = datetime.utcnow().isoformat()
                        _active_calls[call_id] = {
                            "caller_number": caller_number,
                            "tracking_number": call.get("tracking_number", ""),
                            "lead_info": lead_info,
                            "transcript_segments": [],
                            "started_at": started_at,
                            "segment_count": 0,
                            "rep_id": rep_id,
                        }
                        r_poll = await _get_aioredis()
                        if r_poll:
                            try:
                                await r_poll.setex(f"live_coach:call_rep:{call_id}", _ACTIVE_REP_TTL, str(rep_id))
                            except Exception as e:
                                logger.warning(f"[LiveCoach] Redis call_rep store failed for {call_id}: {e}")
                            finally:
                                await r_poll.aclose()
                        await _redis_publish(rep_id, {
                            "type": "call_started",
                            "ctm_call_id": call_id,
                            "caller_number": caller_number,
                            "lead": lead_info,
                            "started_at": started_at,
                            "direction": call.get("direction", ""),
                        })
                        asyncio.create_task(_start_realtime_session(call_id, rep_id))
                        logger.info(f"[LiveCoach] Fallback poll detected call {call_id} for rep {rep_id}")
                    elif call_id in _active_calls:
                        _active_calls[call_id]["rep_id"] = rep_id

                    seen_calls.add(call_id)

                seen_calls &= active_ids

            except asyncio.CancelledError:
                raise
            except Exception as e:
                logger.warning(f"[LiveCoach] Fallback poll error for rep {rep_id}: {e}")
    except asyncio.CancelledError:
        pass


# ─── CTM Webhook: Call Start ──────────────────────────────────────────────────


@router.post("/webhook/call-start")
async def webhook_call_start(request: Request, _auth: str = Depends(verify_ctm_webhook)):
    """
    CTM fires this at the start of every call on a tracked number.
    """
    try:
        payload = await _parse_ctm_payload(request)
        ctm_call_id = str(payload.get("id", ""))
        caller_number = payload.get("caller_number", "")
        tracking_number = payload.get("called_number", payload.get("tracking_number", ""))

        ctm_agent_id = str(payload.get("agent_id", payload.get("user_id", ""))).strip()
        logger.info(f"[LiveCoach] Call start: id={ctm_call_id} caller={caller_number} agent_id='{ctm_agent_id}'")

        # If the poll task already registered this call, skip — rep already got call_started
        if ctm_call_id in _active_calls:
            logger.debug(f"[LiveCoach] Call {ctm_call_id} already tracked (poll detected first) — skipping duplicate start")
            return {"status": "ok"}

        lead_info = _lookup_lead(caller_number)
        started_at = datetime.utcnow().isoformat()

        _active_calls[ctm_call_id] = {
            "caller_number": caller_number,
            "tracking_number": tracking_number,
            "lead_info": lead_info,
            "transcript_segments": [],
            "started_at": started_at,
            "segment_count": 0,
            "rep_id": None,
        }

        asyncio.create_task(_resolve_and_notify_call(ctm_call_id, caller_number, lead_info, started_at, ctm_agent_id or None))
        return {"status": "ok"}

    except Exception as e:
        logger.error(f"[LiveCoach] call-start error: {e}")
        return {"status": "error", "message": str(e)}


async def _resolve_and_notify_call(
    ctm_call_id: str,
    caller_number: str,
    lead_info: Optional[Dict[str, Any]],
    started_at: str,
    webhook_agent_id: Optional[str] = None,
):
    """
    Route an incoming call to the correct connected rep.

    If agent_id was already present in the CTM webhook payload, use it immediately
    (no CTM API call needed). Otherwise poll CTM API up to 3× to resolve it.
    """
    async def _notify(agent_id: str, agent_name: str, rep_id: int, attempt: int):
        _active_calls[ctm_call_id]["rep_id"] = rep_id
        if agent_name:
            _active_calls[ctm_call_id]["rep_display_name"] = agent_name
        # Persist call→rep in Redis so any ECS task can resolve it (postback, call-end)
        r = await _get_aioredis()
        if r:
            try:
                await r.setex(f"live_coach:call_rep:{ctm_call_id}", _ACTIVE_REP_TTL, str(rep_id))
            except Exception as e:
                logger.warning(f"[LiveCoach] Redis call_rep store failed for {ctm_call_id}: {e}")
            finally:
                await r.aclose()
        await _redis_publish(rep_id, {
            "type": "call_started",
            "ctm_call_id": ctm_call_id,
            "caller_number": caller_number,
            "lead": lead_info,
            "started_at": started_at,
        })
        asyncio.create_task(_start_realtime_session(ctm_call_id, rep_id))
        logger.info(f"[LiveCoach] Call {ctm_call_id} routed to rep {rep_id} (agent {agent_id}) on attempt {attempt}")

    async def _redis_lookup_rep(agent_id: str) -> Optional[int]:
        """Look up rep_id from in-memory map first, then Redis (cross-task)."""
        rep_id = _agent_to_rep.get(agent_id)
        if rep_id:
            return rep_id
        r = await _get_aioredis()
        if r:
            try:
                val = await r.get(f"live_coach:active_rep:{agent_id}")
                if val:
                    return int(val)
            except Exception as e:
                logger.warning(f"[LiveCoach] Redis rep lookup failed for agent {agent_id}: {e}")
            finally:
                await r.aclose()
        return None

    # Fast path: agent_id already in the webhook payload
    if webhook_agent_id:
        rep_id = await _redis_lookup_rep(webhook_agent_id)
        if rep_id:
            await _notify(webhook_agent_id, "", rep_id, 0)
            return
        logger.debug(f"[LiveCoach] Webhook agent_id {webhook_agent_id} not in _agent_to_rep or Redis — falling through to CTM API")

    # Slow path: poll CTM API to get agent_id (CTM sometimes omits it at call-start)
    for attempt in range(1, 4):
        await asyncio.sleep(1 if attempt == 1 else 3)
        if ctm_call_id not in _active_calls:
            return

        agent_id, agent_name = await _fetch_ctm_call_agent_id(ctm_call_id)
        rep_id = await _redis_lookup_rep(agent_id) if agent_id else None

        if rep_id:
            await _notify(agent_id, agent_name, rep_id, attempt)
            return

        logger.debug(f"[LiveCoach] Call {ctm_call_id} agent not resolved yet (attempt {attempt}), retrying...")

    logger.debug(f"[LiveCoach] Call {ctm_call_id} agent unresolved after 3 attempts — poller will handle")


async def _fetch_ctm_call_agent_id(ctm_call_id: str) -> tuple[Optional[str], str]:
    """Fetch a call record from CTM API and return (agent_id, agent_display_name)."""
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            resp = await client.get(
                f"https://api.calltrackingmetrics.com/api/v1/accounts/{_CTM_ACCOUNT_ID}/calls/{ctm_call_id}",
                headers={"Authorization": f"Basic {_CTM_AUTH}"},
            )
            if resp.status_code == 200:
                data = resp.json()
                agent_id = data.get("agent_id") or None
                agent_obj = data.get("agent") or {}
                agent_name = agent_obj.get("name", "") or data.get("agent_name", "")
                return agent_id, agent_name
    except Exception as e:
        logger.warning(f"[LiveCoach] CTM call fetch failed for {ctm_call_id}: {type(e).__name__}: {e}")
    return None, ""


# ─── CTM Webhook: Transcription / Post-call postback ─────────────────────────


@router.post("/webhook/transcription")
async def webhook_transcription(request: Request, _auth: str = Depends(verify_ctm_webhook)):
    """
    Two modes:
    1. CTM post_back_url (post-call): payload has 'call' key with JSON string.
       → download recording → Whisper → Claude coaching card.
    2. Real-time chunk (test script): payload has 'transcript'/'text' field.
       → immediate coaching during call.
    """
    payload = await _parse_ctm_payload(request)

    # CTM post_back_url: full call record as JSON string in 'call' key
    if "call" in payload and isinstance(payload.get("call"), str):
        return await _handle_ctm_postback(payload)

    # Real-time chunk (test script / future real-time source)
    return await _handle_realtime_chunk(payload)


async def _handle_ctm_postback(payload: Dict[str, Any]):
    """Handle CTM post_back_url payload — full call record sent after call ends."""
    try:
        call_data = json.loads(payload["call"])
        ctm_call_id = str(call_data.get("id", ""))
        audio_url = call_data.get("audio")
        talk_time = int(call_data.get("talk_time", 0))
        status = call_data.get("status", "")
        direction = call_data.get("direction", "inbound")

        logger.info(
            f"[LiveCoach] Post-call record: id={ctm_call_id} status={status} "
            f"talk_time={talk_time}s direction={direction} audio={'yes' if audio_url else 'no'}"
        )

        # Skip calls with no audio or too short to be meaningful
        if not audio_url or talk_time < 10:
            logger.info(f"[LiveCoach] Skipping {ctm_call_id}: no audio or talk_time={talk_time}s")
            return {"status": "ok", "skipped": f"talk_time={talk_time}"}

        # Resolve rep: in-memory → Redis call_rep → Redis active_rep
        ctm_agent_id = call_data.get("agent_id")
        if not ctm_agent_id and isinstance(call_data.get("agent"), dict):
            ctm_agent_id = call_data["agent"].get("id")

        rep_id = _agent_to_rep.get(ctm_agent_id) if ctm_agent_id else None
        if not rep_id:
            rep_id = _active_calls.get(ctm_call_id, {}).get("rep_id")
        if not rep_id:
            # Cross-ECS fallback: check Redis keys written by any task
            r_post = await _get_aioredis()
            if r_post:
                try:
                    val = await r_post.get(f"live_coach:call_rep:{ctm_call_id}")
                    if val:
                        rep_id = int(val)
                    elif ctm_agent_id:
                        val = await r_post.get(f"live_coach:active_rep:{ctm_agent_id}")
                        if val:
                            rep_id = int(val)
                except Exception as e:
                    logger.warning(f"[LiveCoach] Redis rep lookup failed in postback for {ctm_call_id}: {e}")
                finally:
                    await r_post.aclose()

        if not rep_id:
            logger.info(f"[LiveCoach] No connected rep for call {ctm_call_id} (agent {ctm_agent_id}) — skipping coaching")
            return {"status": "ok", "skipped": "no_connected_rep"}

        # Notify rep that transcription is in progress
        await _redis_publish(rep_id, {
            "type": "processing_transcript",
            "ctm_call_id": ctm_call_id,
            "message": "Transcribing call... coaching card coming shortly.",
        })

        # Grab cached lead_info before _active_calls is potentially popped by call-end
        cached_lead_info = _active_calls.get(ctm_call_id, {}).get("lead_info")
        asyncio.create_task(
            _transcribe_and_coach_recording(ctm_call_id, rep_id, call_data, lead_info=cached_lead_info)
        )
        return {"status": "ok", "processing": True}

    except Exception as e:
        logger.error(f"[LiveCoach] Post-call record error: {e}")
        return {"status": "error", "message": str(e)}


async def _handle_realtime_chunk(payload: Dict[str, Any]):
    """Handle real-time transcription chunk (test script or future real-time source)."""
    try:
        logger.info(f"[LiveCoach] Real-time chunk payload={payload}")

        ctm_call_id = str(payload.get("id", payload.get("call_id", payload.get("ctm_id", ""))))
        transcript_text = payload.get("transcript", payload.get("text", payload.get("content", ""))).strip()
        raw_speaker = str(payload.get("speaker", payload.get("who", payload.get("role", "unknown")))).lower()
        speaker_map = {
            "left": "caller",      # CTM real-time transcription: left = the person who dialed in
            "right": "agent",      # CTM real-time transcription: right = the rep who answered
            "caller": "caller",
            "customer": "caller",
            "callee": "caller",
            "agent": "agent",
            "rep": "agent",
            "employee": "agent",
        }
        speaker = speaker_map.get(raw_speaker, "caller" if raw_speaker == "left" else "agent")

        if not transcript_text:
            return {"status": "ok", "skipped": "empty"}

        if ctm_call_id not in _active_calls:
            _active_calls[ctm_call_id] = {
                "lead_info": None,
                "transcript_segments": [],
                "started_at": datetime.utcnow().isoformat(),
                "segment_count": 0,
            }
        call_state = _active_calls[ctm_call_id]
        call_state["segment_count"] += 1

        segment = {"speaker": speaker, "text": transcript_text}
        call_state["transcript_segments"].append(segment)
        if len(call_state["transcript_segments"]) > 200:
            call_state["transcript_segments"] = call_state["transcript_segments"][-200:]

        rep_id = call_state.get("rep_id")

        async def _send(msg: Dict[str, Any]):
            if rep_id:
                await _redis_publish(rep_id, msg)
            else:
                await coach_manager.broadcast(msg)

        await _send({
            "type": "transcript_chunk",
            "ctm_call_id": ctm_call_id,
            "speaker": speaker,
            "text": transcript_text,
            "timestamp": datetime.utcnow().isoformat(),
        })

        is_caller = speaker in ("caller", "unknown")
        should_coach = is_caller or (call_state["segment_count"] % 3 == 0)
        if not should_coach:
            return {"status": "ok", "coached": False}

        coaching = await _generate_coaching(
            transcript_segments=call_state["transcript_segments"],
            lead_info=call_state.get("lead_info"),
        )

        if coaching:
            await _send({
                "type": "coaching_suggestion",
                "ctm_call_id": ctm_call_id,
                "suggestion": coaching,
                "speaker": speaker,
                "trigger_text": transcript_text,
                "timestamp": datetime.utcnow().isoformat(),
            })

        return {"status": "ok", "coached": bool(coaching)}

    except Exception as e:
        logger.error(f"[LiveCoach] realtime chunk error: {e}")
        return {"status": "error", "message": str(e)}


async def _transcribe_and_coach_recording(
    ctm_call_id: str,
    rep_id: int,
    call_data: Dict[str, Any],
    lead_info: Optional[Dict[str, Any]] = None,
):
    """
    Poll CTM's transcription endpoint (already running on their side) until data appears,
    then generate a coaching card and push it to the rep.
    CTM processes transcription in ~10-30s after call ends — much faster than Whisper.
    Actual speaker names are diarized by CTM (e.g. "Jesse Peterson" / "Sergio Valles").
    """
    try:
        # Poll CTM transcription endpoint — retry every 5s, up to 12 attempts (60s total)
        transcript_url = (
            f"https://api.calltrackingmetrics.com/api/v1/accounts"
            f"/{_CTM_ACCOUNT_ID}/calls/{ctm_call_id}/transcription.json"
        )
        outline = []
        full_text = ""

        logger.info(f"[LiveCoach] Waiting for CTM transcription on call {ctm_call_id}")
        for attempt in range(12):
            await asyncio.sleep(5)
            try:
                async with httpx.AsyncClient(timeout=10) as client:
                    resp = await client.get(
                        transcript_url,
                        headers={"Authorization": f"Basic {_CTM_AUTH}"},
                    )
                if resp.status_code == 200:
                    data = resp.json()
                    outline = data.get("outline") or []
                    full_text = data.get("text", "").strip()
                    if outline or full_text:
                        logger.info(
                            f"[LiveCoach] Got CTM transcript for {ctm_call_id} "
                            f"on attempt {attempt + 1}: {len(outline)} segments"
                        )
                        break
            except Exception as e:
                logger.debug(f"[LiveCoach] Transcript poll attempt {attempt + 1} failed: {e}")

        if not outline and not full_text:
            logger.info(f"[LiveCoach] No CTM transcript available for call {ctm_call_id} after 60s")
            return

        # Build segments from CTM's diarized outline (has real speaker names + timestamps)
        # Normalize speaker to caller/agent based on whether they're the rep
        rep_name = (call_data.get("agent") or {}).get("name", "")
        segments = []
        for seg in outline:
            speaker_name = seg.get("speaker", "")
            text = seg.get("text", "").strip()
            if not text:
                continue
            # If speaker name matches the agent, label as agent; else caller
            if _speaker_matches_rep(speaker_name, rep_name):
                speaker = "agent"
            elif speaker_name:
                speaker = "caller"
            else:
                speaker = "unknown"
            segments.append({
                "speaker": speaker,
                "speaker_name": speaker_name,
                "text": text,
                "start": seg.get("s", 0),
            })

        logger.info(f"[LiveCoach] CTM transcript ready for {ctm_call_id}: {len(segments)} segments")

        # Push transcript to rep
        await _redis_publish(rep_id, {
            "type": "transcript_ready",
            "ctm_call_id": ctm_call_id,
            "segments": segments,
            "full_text": full_text,
            "direction": call_data.get("direction", "inbound"),
            "talk_time": call_data.get("talk_time", 0),
        })

        # Generate post-call coaching — use cached lead_info if available (avoids redundant DB query)
        lead_info = lead_info or _lookup_lead(call_data.get("caller_number", ""))
        coaching = await _generate_coaching(transcript_segments=segments, lead_info=lead_info)

        if coaching:
            await _redis_publish(rep_id, {
                "type": "coaching_suggestion",
                "ctm_call_id": ctm_call_id,
                "suggestion": coaching,
                "speaker": "post_call",
                "trigger_text": full_text[-150:].strip(),
                "timestamp": datetime.utcnow().isoformat(),
            })
            logger.info(f"[LiveCoach] Post-call coaching delivered to rep {rep_id} for call {ctm_call_id}")
        else:
            logger.info(f"[LiveCoach] No coaching tip generated for call {ctm_call_id} (SKIP)")

    except Exception as e:
        logger.error(f"[LiveCoach] _transcribe_and_coach_recording failed for {ctm_call_id}: {e}")


# ─── CTM Webhook: Call End ────────────────────────────────────────────────────


@router.post("/webhook/call-end")
async def webhook_call_end(request: Request, _auth: str = Depends(verify_ctm_webhook)):
    """CTM fires this when the call hangs up."""
    try:
        payload = await _parse_ctm_payload(request)
        ctm_call_id = str(payload.get("id", ""))
        duration = payload.get("duration", 0)

        call_state = _active_calls.pop(ctm_call_id, {})
        rep_id = call_state.get("rep_id")
        asyncio.create_task(_stop_realtime_session(ctm_call_id))

        # If rep_id is missing (call was handled by a different ECS task), resolve via
        # the agent_id in the call-end payload → Redis lookup
        if not rep_id:
            agent_id = str(payload.get("agent_id", payload.get("user_id", ""))).strip()
            if agent_id:
                rep_id = _agent_to_rep.get(agent_id)
                if not rep_id:
                    r = _get_redis()
                    if r:
                        try:
                            val = r.get(f"live_coach:active_rep:{agent_id}")
                            if val:
                                rep_id = int(val)
                        except Exception:
                            pass

        event = {
            "type": "call_ended",
            "ctm_call_id": ctm_call_id,
            "duration_seconds": int(duration),
            "total_segments": len(call_state.get("transcript_segments", [])),
        }

        if rep_id:
            await _redis_publish(rep_id, event)
        else:
            logger.warning(f"[LiveCoach] Call {ctm_call_id} ended but could not resolve rep — event not delivered")

        logger.info(f"[LiveCoach] Call ended: {ctm_call_id} ({duration}s)")
        return {"status": "ok"}

    except Exception as e:
        logger.error(f"[LiveCoach] call-end error: {e}")
        return {"status": "error", "message": str(e)}


# ─── Debug Endpoint ───────────────────────────────────────────────────────────


@router.get("/debug")
async def live_coach_debug(token: str = Query(...)):
    """
    Full internal state dump for diagnosing transcript / call detection issues.
    Requires a valid JWT.
    """
    if not _get_user_id_from_token(token):
        raise HTTPException(status_code=401, detail="Unauthorized")

    r = _get_redis()
    redis_ok = False
    if r:
        try:
            r.ping()
            redis_ok = True
        except Exception:
            pass

    return {
        "connected_reps": list(coach_manager.connections.keys()),
        "agent_to_rep": dict(_agent_to_rep),
        "active_calls": {
            cid: {
                "rep_id": s.get("rep_id"),
                "caller_number": s.get("caller_number"),
                "started_at": s.get("started_at"),
                "segment_count": s.get("segment_count", 0),
                "has_realtime_session": cid in _active_realtime_sessions,
                "has_caller_session": cid in _active_caller_sessions,
                "lead_name": (s.get("lead_info") or {}).get("name"),
            }
            for cid, s in _active_calls.items()
        },
        "active_realtime_sessions": list(_active_realtime_sessions.keys()),
        "active_caller_sessions": list(_active_caller_sessions.keys()),
        "redis_ok": redis_ok,
        "openai_key_set": bool(settings.OPENAI_API_KEY),
        "ctm_account_id": _CTM_ACCOUNT_ID,
        "ctm_auth_set": bool(_CTM_AUTH),
    }


# ─── Status Endpoint ──────────────────────────────────────────────────────────


@router.get("/status")
async def live_coach_status(token: str = Query(...)):
    """Health check — shows active reps and calls. Requires a valid JWT."""
    if not _get_user_id_from_token(token):
        raise HTTPException(status_code=401, detail="Unauthorized")
    return {
        "active_reps": coach_manager.active_rep_count(),
        "active_calls": len(_active_calls),
        "calls": [
            {
                "ctm_call_id": cid,
                "started_at": s.get("started_at"),
                "segments": len(s.get("transcript_segments", [])),
                "has_lead": s.get("lead_info") is not None,
            }
            for cid, s in _active_calls.items()
        ],
    }


# ─── CTM Phone Access Proxy ───────────────────────────────────────────────────


@router.api_route("/ctm-phone-access", methods=["GET", "POST"])
async def ctm_phone_access(token: str = Query(...)):
    """
    Proxy for the CTM softphone web component.
    <ctm-phone-embed access="https://api.clarionlabs.ai/live-coach/ctm-phone-access?token=<jwt>">
    calls this endpoint to get a short-lived phone access token scoped to the rep's CTM agent.
    Accepts both GET and POST — CTM's web component version determines which it uses.
    We exchange our CTM API credentials server-side so they never hit the browser.
    """
    user_id = _get_user_id_from_token(token)
    if not user_id:
        raise HTTPException(status_code=401, detail="Unauthorized")

    # Look up the rep's CTM agent_id so the softphone is scoped to them
    email = await _get_user_email(user_id)
    ctm_agent_id = await _lookup_ctm_agent_id_by_email(email) if email else None
    if ctm_agent_id:
        logger.info(f"[LiveCoach] ctm-phone-access for user {user_id} ({email}) → agent {ctm_agent_id}")
    else:
        logger.warning(f"[LiveCoach] ctm-phone-access: no CTM agent found for user {user_id} ({email})")

    try:
        body: Dict[str, Any] = {}
        if ctm_agent_id:
            body["user_id"] = ctm_agent_id
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.post(
                f"https://app.calltrackingmetrics.com/api/v1/accounts/{_CTM_ACCOUNT_ID}/phone_access",
                headers={"Authorization": f"Basic {_CTM_AUTH}"},
                json=body if body else None,
            )
        if resp.status_code not in (200, 201):
            logger.error(f"[LiveCoach] CTM phone_access API {resp.status_code}: {resp.text[:200]}")
            raise HTTPException(status_code=502, detail="CTM phone access unavailable")
        return resp.json()
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[LiveCoach] CTM phone access proxy error: {e}")
        raise HTTPException(status_code=500, detail="Internal error")


# ─── Helpers ──────────────────────────────────────────────────────────────────


async def _parse_ctm_payload(request: Request) -> Dict[str, Any]:
    content_type = request.headers.get("content-type", "")
    if "json" in content_type:
        return await request.json()
    form = await request.form()
    return dict(form)


def _lookup_lead(phone: str) -> Optional[Dict[str, Any]]:
    """Find the most recent lead matching this phone number."""
    if not phone:
        return None
    digits = "".join(c for c in phone if c.isdigit())
    if len(digits) < 10:
        return None
    last_ten = digits[-10:]
    try:
        with SessionLocal() as db:
            lead = (
                db.query(PowerDialerLead)
                .filter(PowerDialerLead.phone_number.contains(last_ten))
                .order_by(PowerDialerLead.created_time.desc())
                .first()
            )
            if not lead:
                return None
            return {
                "id": lead.id,
                "name": lead.full_name or getattr(lead, "first_name", None) or "Unknown Caller",
                "phone": lead.phone_number,
                "status": getattr(lead, "status", None),
                "insurance": getattr(lead, "insurance_provider", None),
                "source": getattr(lead, "lead_source", None),
                "campaign": getattr(lead, "campaign_name", None),
                "state": getattr(lead, "state", None),
            }
    except Exception as e:
        logger.warning(f"[LiveCoach] Lead lookup failed for {phone}: {e}")
        return None


# ─── Claude Coaching ──────────────────────────────────────────────────────────

_COACHING_SYSTEM = """You are an expert behavioral health intake coach giving real-time guidance to an intake rep while they are live on a call with a potential patient seeking treatment.

Rules:
- Give ONE short, specific, actionable tip based on the conversation so far
- Max 2 sentences — the rep is on the phone right now and needs a quick cue
- Use plain language, no jargon
- If there is nothing useful to say right now, respond with exactly: SKIP

Always start your tip with one of these labels:
[Ask] — suggest a qualifying question to ask
[Empathy] — cue the rep to slow down and connect emotionally
[Insurance] — prompt to ask about insurance/VOB
[Objection] — how to handle a concern the patient raised
[Close] — push toward scheduling or admission
[Warning] — flag something the rep might be missing"""

_anthropic_client = anthropic.Anthropic(
    api_key=settings.ANTHROPIC_API_KEY,
    max_retries=0,
)


async def _generate_coaching(
    transcript_segments: list,
    lead_info: Optional[Dict[str, Any]],
) -> Optional[str]:
    if not transcript_segments:
        return None

    recent_segments = transcript_segments[-12:]
    transcript_text = "\n".join(
        f"{'PATIENT' if s['speaker'] in ('caller', 'unknown') else 'REP'}: {s['text']}"
        for s in recent_segments
    )

    lead_context = ""
    if lead_info:
        lead_context = (
            f"Lead on file:\n"
            f"  Name: {lead_info.get('name', 'Unknown')}\n"
            f"  Status: {lead_info.get('status', 'Unknown')}\n"
            f"  Insurance: {lead_info.get('insurance') or 'Not on file'}\n"
            f"  Source: {lead_info.get('source') or 'Unknown'}\n"
            f"  Campaign: {lead_info.get('campaign') or 'Unknown'}\n"
            f"  State: {lead_info.get('state') or 'Unknown'}\n\n"
        )

    user_message = f"{lead_context}Conversation so far:\n{transcript_text}\n\nGive your coaching tip now."

    try:
        loop = asyncio.get_event_loop()
        response = await loop.run_in_executor(
            None,
            lambda: _anthropic_client.messages.create(
                model=settings.ANTHROPIC_MODEL,
                max_tokens=120,
                system=_COACHING_SYSTEM,
                messages=[{"role": "user", "content": user_message}],
            ),
        )
        text = response.content[0].text.strip()
        return None if text == "SKIP" or not text else text

    except Exception as e:
        logger.error(f"[LiveCoach] Claude error: {e}")
        return None
