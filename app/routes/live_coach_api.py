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

Polling (when webhooks not configured):
  - If CTM agent_id is resolved at WS connect: polls /calls?agent_id=X every 15s
  - If CTM agent_id is NOT resolved (email mismatch): call detection is disabled.
    Rep sees an error on the idle screen. No fallback account-wide polling.

Testing without a live call:
  - Send {"type": "manual_call_start", "caller_number": "<optional>"} over WS
  - Creates a synthetic call and starts mic capture / Realtime session immediately
"""

import asyncio
import json
import re
import threading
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
from app.services.rate_limit_service import rate_limit
from app.services.webhook_security import webhook_payload_limit

# ─── PII helpers ─────────────────────────────────────────────────────────────

def _mask_phone(phone: str) -> str:
    """Return last 4 digits of phone for logging — e.g. '***-***-1234'."""
    digits = "".join(c for c in (phone or "") if c.isdigit())
    return f"***-***-{digits[-4:]}" if len(digits) >= 4 else "***"


# ─── Redis client for CTM caching ────────────────────────────────────────────
_redis_client: Optional[redis.Redis] = None
_redis_lock = threading.Lock()


def _get_redis() -> Optional[redis.Redis]:
    """Return the shared sync Redis client, initializing it on first call.
    Uses double-checked locking so concurrent callers from the thread pool
    never create two pools and leak the first one.
    """
    global _redis_client
    if _redis_client is not None:
        return _redis_client
    with _redis_lock:
        if _redis_client is not None:  # re-check after acquiring lock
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
_ACTIVE_REP_TTL = 7200      # 2 hours — how long to keep agent_id→rep_id in Redis
_PENDING_COACHING_TTL = 14400  # 4 hours — undelivered post-call coaching cards

_aioredis_pool = None


def _get_aioredis_pool():
    """Return a persistent async Redis connection pool, creating it once on first call."""
    global _aioredis_pool
    if _aioredis_pool is None:
        import redis.asyncio as aioredis
        _aioredis_pool = aioredis.from_url(
            settings.REDIS_URL,
            decode_responses=True,
            max_connections=10,
        )
    return _aioredis_pool


async def _get_aioredis():
    """Return a fresh async Redis connection (used by pubsub subscriber — needs dedicated connection)."""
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
    Uses a persistent connection pool — no TCP open/close per publish.
    Falls back to direct same-task send if Redis is unavailable.
    """
    try:
        r = _get_aioredis_pool()
        await r.publish(f"live_coach:ch:{user_id}", json.dumps(message))
        return
    except Exception as e:
        # ERROR not WARNING — Redis down means ~50% of events are silently lost in a
        # 2-task ECS setup. This should trigger a CloudWatch alarm.
        logger.error(f"[LiveCoach] Redis publish failed for rep {user_id}: {e}")
    # Fallback: direct send (works only if WS is on this task)
    await coach_manager.send_to_rep(user_id, message)


async def _ws_pubsub_task(user_id: int, websocket: WebSocket):
    """
    Subscribe to this rep's Redis pub/sub channel and forward messages to their WS.
    Runs as a concurrent task alongside the WS receive loop so the rep receives
    events published by ANY ECS task, not just the one their WS is connected to.
    Automatically reconnects on Redis errors so a brief network blip doesn't
    silently kill coaching for the rest of the session.
    """
    import redis.asyncio as aioredis
    channel = f"live_coach:ch:{user_id}"

    while True:
        r = None
        pubsub = None
        try:
            r = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
            pubsub = r.pubsub()
            await pubsub.subscribe(channel)
            logger.info(f"[LiveCoach] Rep {user_id} subscribed to Redis channel {channel}")
            async for message in pubsub.listen():
                if message["type"] == "message":
                    try:
                        await websocket.send_json(json.loads(message["data"]))
                    except Exception:
                        return  # WebSocket is dead — stop retrying
        except asyncio.CancelledError:
            return  # Normal shutdown when WS disconnects
        except Exception as e:
            logger.warning(f"[LiveCoach] Pub/sub error for rep {user_id}, reconnecting in 2s: {e}")
            await asyncio.sleep(2)
        finally:
            try:
                if pubsub:
                    await pubsub.unsubscribe()
                    await pubsub.aclose()
                if r:
                    await r.aclose()
            except Exception:
                pass

async def _store_pending_coaching(rep_id: int, coaching_event: dict):
    """
    Persist a post-call coaching card so it survives rep page navigation.
    Stored in Redis as a capped list; delivered on next WS connect.
    Only used for post_call events — live coaching is only relevant in-call.
    """
    try:
        r = _get_aioredis_pool()
        key = f"live_coach:pending_coaching:{rep_id}"
        await r.rpush(key, json.dumps(coaching_event))
        await r.ltrim(key, -5, -1)   # keep at most 5 pending cards
        await r.expire(key, _PENDING_COACHING_TTL)
    except Exception as e:
        logger.warning(f"[LiveCoach] Failed to store pending coaching for rep {rep_id}: {e}")


async def _deliver_pending_coaching(rep_id: int, websocket: WebSocket):
    """
    On WS connect: pop any coaching cards that were generated while the rep
    was away (navigated off page before post-call coaching finished).
    """
    try:
        r = _get_aioredis_pool()
        key = f"live_coach:pending_coaching:{rep_id}"
        items = await r.lrange(key, 0, -1)
        if not items:
            return
        await r.delete(key)
        for item in items:
            try:
                await websocket.send_json(json.loads(item))
            except Exception:
                pass
        logger.info(f"[LiveCoach] Delivered {len(items)} pending coaching card(s) to rep {rep_id}")
    except Exception as e:
        logger.warning(f"[LiveCoach] Failed to deliver pending coaching for rep {rep_id}: {e}")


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
        # WebSocket is already accepted by the endpoint before calling connect()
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

_OPENAI_REALTIME_URL = f"wss://api.openai.com/v1/realtime?model={settings.OPENAI_REALTIME_MODEL}"
_AUDIO_QUEUE_MAX = 500  # Max buffered chunks before OpenAI WS connects (~100s of audio)
_COACHING_MIN_INTERVAL = 2  # Minimum seconds between Claude coaching calls per active call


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
        self._last_published_transcript: str = ""  # Dedup: suppress OpenAI duplicate completed events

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
                # - VAD threshold: agent mic uses 0.78 — tight noise gate so keyboard clicks,
                #   background office voices, and caller bleed through the mic don't trigger
                #   transcription. Caller session uses 0.60 — system audio is cleaner so a
                #   lower gate is fine without triggering noise.
                # - silence_duration_ms 900: 800ms was cutting words too early; 900ms gives
                #   natural pauses within a sentence more room before committing the turn.
                # - gpt-4o-transcribe: better proper-noun handling than whisper-1.
                # - create_response: False — suppress generation, transcription events only.
                vad_threshold = 0.78 if self.speaker == "agent" else 0.60
                await ws.send(json.dumps({
                    "type": "session.update",
                    "session": {
                        "modalities": ["text"],
                        "input_audio_format": "pcm16",
                        "input_audio_transcription": {"model": "gpt-4o-transcribe", "language": "en"},
                        "instructions": "Transcribe only. Do not generate any response text.",
                        "turn_detection": {
                            "type": "server_vad",
                            "threshold": vad_threshold,
                            "prefix_padding_ms": 300,
                            "silence_duration_ms": 900,
                            "create_response": False,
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
            # OpenAI occasionally fires completed twice for the same turn.
            # Deduplicate: skip if this exact text was the last thing published for this speaker.
            if transcript == self._last_published_transcript:
                logger.debug(f"[LiveCoach] Duplicate completed event suppressed for {self.call_id} ({self.speaker})")
                return
            self._last_published_transcript = transcript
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
                # Notify rep that coaching resumed after ECS task transition so they know
                # there may be a gap in the transcript from before this task picked up the call.
                asyncio.create_task(_redis_publish(self.rep_id, {
                    "type": "session_resumed",
                    "ctm_call_id": self.call_id,
                    "message": "Coaching session resumed — some audio may have been missed during the transition.",
                }))
            # Add one clean segment per completed turn (not per delta)
            call_state["transcript_segments"].append({"speaker": self.speaker, "text": transcript})
            if len(call_state["transcript_segments"]) > 200:
                call_state["transcript_segments"] = call_state["transcript_segments"][-200:]
            call_state["segment_count"] = len(call_state["transcript_segments"])
            # Also sync to Redis so postback on any ECS task can use live segments as fallback
            # when CTM transcript is unavailable and _active_calls is empty on that task.
            try:
                r_seg = _get_aioredis_pool()
                seg_key = f"live_coach:call_segments:{self.call_id}"
                await r_seg.rpush(seg_key, json.dumps({"speaker": self.speaker, "text": transcript}))
                await r_seg.ltrim(seg_key, -200, -1)
                await r_seg.expire(seg_key, _ACTIVE_REP_TTL)
            except Exception as e:
                logger.debug(f"[LiveCoach] Redis segment sync failed for {self.call_id}: {e}")
            # Send the finalized line — frontend replaces the partial delta line with this
            await _redis_publish(self.rep_id, {
                "type": "transcript_chunk",
                "ctm_call_id": self.call_id,
                "speaker": self.speaker,
                "text": transcript,
                "timestamp": datetime.utcnow().isoformat(),
            })
            # Fire coaching after CALLER turn ends — card appears the moment patient finishes
            # speaking. Fallback to agent turns if caller audio capture is not active.
            caller_capture_active = self.call_id in _active_caller_sessions
            should_coach = (self.speaker == "caller") or (
                self.speaker == "agent" and not caller_capture_active
            )
            if should_coach:
                now = datetime.utcnow().timestamp()
                last_coached = call_state.get("last_coached_at", 0)
                if now - last_coached >= _COACHING_MIN_INTERVAL:
                    # Reserve the throttle slot optimistically to avoid flooding; the
                    # background task will update it again only if coaching fires.
                    call_state["last_coached_at"] = now
                    asyncio.create_task(self._coach_and_publish(
                        transcript_segments=list(call_state["transcript_segments"]),
                        trigger_text=transcript[:100],
                        lead_info=call_state.get("lead_info"),
                        rep_name=call_state.get("rep_display_name"),
                        call_direction=call_state.get("direction", "inbound"),
                        org_name=call_state.get("org_name"),
                    ))

        elif event_type == "response.created":
            # The model started generating a text response — cancel it immediately.
            # We only want transcription; responses waste tokens and add latency.
            try:
                await self._ws.send(json.dumps({"type": "response.cancel"}))
            except Exception as e:
                logger.warning(
                    f"[LiveCoach] response.cancel failed for call {self.call_id} ({self.speaker}): {e} — "
                    f"model may inject generated text into transcription stream"
                )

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

    async def _coach_and_publish(
        self,
        transcript_segments: list,
        trigger_text: str,
        lead_info: Optional[Dict[str, Any]],
        rep_name: Optional[str],
        call_direction: str,
        org_name: Optional[str],
    ):
        """Run coaching generation off the WebSocket receive loop."""
        try:
            coaching = await _generate_coaching(
                transcript_segments=transcript_segments,
                lead_info=lead_info,
                rep_name=rep_name,
                call_direction=call_direction,
                org_name=org_name,
            )
            if coaching:
                call_state = _active_calls.get(self.call_id, {})
                if call_state:
                    call_state["last_coached_at"] = datetime.utcnow().timestamp()
                await _redis_publish(self.rep_id, {
                    "type": "coaching_suggestion",
                    "ctm_call_id": self.call_id,
                    "suggestion": coaching,
                    "speaker": self.speaker,
                    "trigger_text": trigger_text,
                    "timestamp": datetime.utcnow().isoformat(),
                })
        except Exception as e:
            logger.debug(f"[LiveCoach] Background coaching task failed for {self.call_id}: {e}")

    async def send_audio(self, audio_b64: str):
        if not self._running:
            return
        if self._ws is None:
            # WS not connected yet — buffer the chunk and flush once connected
            if len(self._audio_queue) < _AUDIO_QUEUE_MAX:
                self._audio_queue.append(audio_b64)
            else:
                logger.warning(
                    f"[LiveCoach] Audio queue full ({_AUDIO_QUEUE_MAX} chunks) for call {self.call_id} "
                    f"({self.speaker}) — dropping chunk. OpenAI WS may be stalled."
                )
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

    Matching rules (in order):
    1. Exact match (case-insensitive)
    2. Two-part match: same first AND same last name
    3. CTM abbreviates last name: "Benjamin C." matches "Benjamin Castro"
    4. Full-name containment (one is a substring of the other)

    Intentionally avoids first-name-prefix-only matching ("Maria" would match
    "Maria Rodriguez" the caller as agent — a false positive in behavioral health calls).
    """
    if not speaker_name or not rep_display_name:
        return False
    s = speaker_name.lower().strip()
    r = rep_display_name.lower().strip()
    if s == r:
        return True
    s_parts = s.split()
    r_parts = r.split()
    if len(s_parts) >= 2 and len(r_parts) >= 2:
        # Same first name + same last name (e.g. "jesse peterson" == "Jesse Peterson")
        if s_parts[0] == r_parts[0] and s_parts[-1] == r_parts[-1]:
            return True
        # CTM abbreviated last name: "Benjamin C." → last part = "c", rep last = "castro"
        s_last = s_parts[-1].rstrip(".")
        if s_parts[0] == r_parts[0] and len(s_last) >= 1 and r_parts[-1].startswith(s_last):
            return True
    # Full-name substring (e.g. "Jesse" not matched alone; "Jesse Peterson" contained in full name)
    return s in r or r in s


# ─── CTM API helper ───────────────────────────────────────────────────────────
# Read credentials from settings on each call rather than capturing at import time.
# This ensures rotated Secrets Manager values are picked up after an ECS task restart
# without requiring a code redeploy.
def _get_ctm_auth() -> str:
    return settings.CTM_BASIC_AUTH_TOKEN

def _get_ctm_account_id() -> str:
    return settings.CTM_ACCOUNT_ID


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
        # CTM supports ?email= filter — direct lookup avoids paginating all users
        async with httpx.AsyncClient(timeout=5) as client:
            resp = await client.get(
                f"https://api.calltrackingmetrics.com/api/v1/accounts/{_get_ctm_account_id()}/users",
                headers={"Authorization": f"Basic {_get_ctm_auth()}"},
                params={"email": email},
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
                    return str(agent_id)
            # If email filter returned nothing, log and return None — caller will fall back to polling
            logger.debug(f"[LiveCoach] CTM email filter returned no match for {email} (total users in response: {len(users)})")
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


def _get_user_display_name_blocking(user_id: int) -> Optional[str]:
    """Sync DB lookup for user display name."""
    try:
        with SessionLocal() as db:
            user = db.query(User).filter(User.id == user_id).first()
            if not user:
                return None
            return user.full_name or user.first_name or None
    except Exception as e:
        logger.warning(f"[LiveCoach] DB display name lookup failed for user {user_id}: {e}")
        return None


async def _get_user_display_name(user_id: int) -> Optional[str]:
    """Get a rep's display name from DB without blocking the event loop."""
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, _get_user_display_name_blocking, user_id)


def _get_ctm_agent_id_override_blocking(user_id: int) -> Optional[str]:
    """Return the rep's ctm_agent_id override column if set (bypasses email lookup)."""
    try:
        with SessionLocal() as db:
            user = db.query(User).filter(User.id == user_id).first()
            return str(user.ctm_agent_id) if user and user.ctm_agent_id else None
    except Exception as e:
        logger.warning(f"[LiveCoach] DB ctm_agent_id lookup failed for user {user_id}: {e}")
        return None


async def _get_ctm_agent_id_override(user_id: int) -> Optional[str]:
    """Get a rep's ctm_agent_id override without blocking the event loop."""
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, _get_ctm_agent_id_override_blocking, user_id)


def _get_user_org_name_blocking(user_id: int) -> Optional[str]:
    """Return the rep's company_name for coaching context — no join needed."""
    try:
        with SessionLocal() as db:
            user = db.query(User).filter(User.id == user_id).first()
            return user.company_name if user and user.company_name else None
    except Exception as e:
        logger.warning(f"[LiveCoach] DB org name lookup failed for user {user_id}: {e}")
        return None


async def _get_user_org_name(user_id: int) -> Optional[str]:
    """Get rep's org/facility name without blocking the event loop."""
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, _get_user_org_name_blocking, user_id)


def _is_superuser_blocking(user_id: int) -> bool:
    """Sync DB check for superuser flag."""
    try:
        with SessionLocal() as db:
            user = db.query(User).filter(User.id == user_id).first()
            return bool(user and user.is_superuser)
    except Exception:
        return False


async def _is_superuser(user_id: int) -> bool:
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, _is_superuser_blocking, user_id)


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
async def live_coach_ws(websocket: WebSocket):
    """
    Rep connects here to receive live coaching events.
    Connect to wss://api.clarionlabs.ai/live-coach/ws (no token in URL).
    First message must be: {"type": "auth", "token": "<jwt>"}
    Token is sent in the payload, not the URL, to prevent JWT exposure in nginx/CloudWatch logs.
    """
    await websocket.accept()

    # Wait up to 10s for the auth message — close immediately if it doesn't arrive
    try:
        raw = await asyncio.wait_for(websocket.receive_text(), timeout=10.0)
        auth_msg = json.loads(raw)
    except asyncio.TimeoutError:
        await websocket.close(code=4001, reason="Auth timeout")
        return
    except Exception:
        await websocket.close(code=4001, reason="Unauthorized")
        return

    if auth_msg.get("type") != "auth" or not auth_msg.get("token"):
        await websocket.close(code=4001, reason="Unauthorized")
        return

    token = auth_msg["token"]
    user_id = _get_user_id_from_token(token)
    if not user_id:
        await websocket.close(code=4001, reason="Unauthorized")
        return

    await coach_manager.connect(websocket, user_id)

    # Resolve email: SaaS tokens carry it in the payload (avoids PII-encrypted DB lookup).
    # Fall back to DB lookup for internal tokens that don't include email.
    email = _get_email_from_token(token) or await _get_user_email(user_id)

    # Resolve CTM agent_id:
    # 1. Check DB override first — set when rep's CTM email differs from Clarion login.
    #    If set, use it directly and skip the CTM API call entirely.
    # 2. Otherwise, query CTM API by email (with Redis cache + 3 retries).
    ctm_agent_id = await _get_ctm_agent_id_override(user_id)
    if ctm_agent_id:
        logger.info(f"[LiveCoach] Rep {user_id} using ctm_agent_id override: {ctm_agent_id}")
    elif email:
        for attempt in range(3):
            ctm_agent_id = await _lookup_ctm_agent_id_by_email(email)
            if ctm_agent_id:
                break
            if attempt < 2:
                logger.debug(f"[LiveCoach] CTM agent_id lookup attempt {attempt + 1} failed for {email}, retrying...")
                await asyncio.sleep(2)

    if ctm_agent_id:
        _agent_to_rep[str(ctm_agent_id)] = user_id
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
            f"call detection disabled (email mismatch between ClarionLabs and CTM)"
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

    # Only poll if agent_id was resolved. If not, the rep's ClarionLabs email does not
    # match their CTM email — call detection is disabled rather than falling back to
    # account-wide polling, which would risk routing another rep's call to this user.
    if ctm_agent_id:
        poll_task = asyncio.create_task(_poll_rep_calls(user_id, ctm_agent_id))
    else:
        poll_task = None

    # Subscribe to this rep's Redis pub/sub channel so events from any ECS task are delivered
    pubsub_task = asyncio.create_task(_ws_pubsub_task(user_id, websocket))

    try:
        await websocket.send_json({
            "type": "connected",
            "rep_id": user_id,
            "ctm_agent_id": ctm_agent_id,
            "ctm_agent_resolved": ctm_agent_id is not None,
            "polling_active": ctm_agent_id is not None,
            "polling_mode": "targeted" if ctm_agent_id else "disabled",
        })
        # Deliver any post-call coaching cards stored while the rep was away
        await _deliver_pending_coaching(user_id, websocket)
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
                        # Session is registered synchronously so the first audio chunk isn't lost
                        # (create_task schedules but doesn't run until the next await, so getting
                        # the session from the dict immediately after create_task returns None).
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
                            new_session = RealtimeSession(call_id, user_id, speaker="agent")
                            _active_realtime_sessions[call_id] = new_session
                            asyncio.create_task(new_session.start())
                            logger.info(f"[LiveCoach] Rep Realtime session lazy-init for call {call_id}")
                        session = _active_realtime_sessions.get(call_id)
                        if session:
                            asyncio.create_task(session.send_audio(audio_b64))
                elif msg.get("type") == "caller_audio_stream":
                    call_id = msg.get("call_id", "")
                    audio_b64 = msg.get("audio", "")
                    if audio_b64 and call_id:
                        # Lazy-init caller Realtime session on first audio chunk.
                        # Same synchronous registration pattern as agent lazy-init above.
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
                    lead_info = await _lookup_lead_async(caller_number) if caller_number else None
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
                elif msg.get("type") == "request_status":
                    # Rep clicked "Ready for next call" — resend any active call so the UI reconnects.
                    # This handles the race where call_started fired while rep was on the ended screen,
                    # they reset, and now need to re-sync without a new call_started from the poller.
                    for active_call_id, active_state in list(_active_calls.items()):
                        if active_state.get("rep_id") == user_id:
                            await websocket.send_json({
                                "type": "call_started",
                                "ctm_call_id": active_call_id,
                                "caller_number": active_state.get("caller_number", ""),
                                "lead": active_state.get("lead_info"),
                                "started_at": active_state.get("started_at"),
                                "direction": active_state.get("direction", "inbound"),
                            })
                            logger.info(f"[LiveCoach] Sent status resync call_started for {active_call_id} to rep {user_id}")
                            break
                elif msg.get("type") in ("end_call", "manual_call_end"):
                    # Rep clicked Hang Up — end the coaching session locally.
                    # Does NOT hang up the actual CTM phone line (rep controls that via
                    # the CTM softphone). Stops transcription, fires call_ended to the UI.
                    call_id = msg.get("call_id", "")
                    if call_id and call_id in _active_calls:
                        call_state = _active_calls.pop(call_id, {})
                        asyncio.create_task(_stop_realtime_session(call_id))
                        duration = 0
                        started_at = call_state.get("started_at", "")
                        if started_at:
                            try:
                                duration = int((datetime.utcnow() - datetime.fromisoformat(started_at)).total_seconds())
                            except Exception:
                                pass
                        await websocket.send_json({
                            "type": "call_ended",
                            "ctm_call_id": call_id,
                            "duration_seconds": duration,
                            "total_segments": len(call_state.get("transcript_segments", [])),
                        })
                        logger.info(f"[LiveCoach] Rep {user_id} ended coaching session for call {call_id} ({duration}s)")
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
    Poll CTM every 5s for this rep's active calls.
    Handles outbound calls (which don't fire the call-start webhook),
    inbound calls where agent_id wasn't set at call-start time, and
    call-end detection when the CTM call-end webhook is not delivered.
    """
    seen_calls: set = set()
    try:
        while True:
            try:
                async with httpx.AsyncClient(timeout=5) as client:
                    resp = await client.get(
                        f"https://api.calltrackingmetrics.com/api/v1/accounts/{_get_ctm_account_id()}/calls",
                        headers={"Authorization": f"Basic {_get_ctm_auth()}"},
                        params={"agent_id": ctm_agent_id, "per_page": 10},
                    )
                    calls = resp.json().get("calls", [])

                active_ids = set()
                now_utc = datetime.utcnow()
                for call in calls:
                    if call.get("status") != "in progress":
                        continue
                    # Skip zombie calls — CTM occasionally leaves calls stuck in "in progress"
                    # for hours after they ended. Ignore any call older than 4 hours.
                    raw_ts = call.get("created_at") or call.get("start_time") or ""
                    if raw_ts:
                        try:
                            call_age = (now_utc - datetime.fromisoformat(raw_ts.replace("Z", "+00:00").replace("+00:00", ""))).total_seconds()
                            if call_age > 14400:  # 4 hours
                                logger.debug(f"[LiveCoach] Skipping zombie call {call.get('id')} — {int(call_age/3600)}h old")
                                continue
                        except Exception:
                            pass
                    # Only skip if CTM has explicitly assigned the call to a DIFFERENT agent.
                    # If agent_id is empty the call is still connecting — include it.
                    call_agent_id = call.get("agent_id") or ""
                    if call_agent_id and call_agent_id != ctm_agent_id:
                        continue
                    call_id = str(call["id"])
                    active_ids.add(call_id)

                    if call_id not in seen_calls and call_id not in _active_calls:
                        caller_number = call.get("caller_number", "")
                        direction = call.get("direction", "inbound")
                        lead_info = await _lookup_lead_async(caller_number)
                        started_at = datetime.utcnow().isoformat()
                        agent_obj = call.get("agent") or {}
                        rep_display_name = agent_obj.get("name", "")

                        # Cross-ECS dedup: claim before firing call_started
                        r_pool = _get_aioredis_pool()
                        try:
                            claimed = await r_pool.set(
                                f"live_coach:call_claimed:{call_id}", "1",
                                ex=_ACTIVE_REP_TTL, nx=True,
                            )
                        except Exception:
                            claimed = True

                        _active_calls[call_id] = {
                            "caller_number": caller_number,
                            "tracking_number": call.get("tracking_number", ""),
                            "lead_info": lead_info,
                            "transcript_segments": [],
                            "started_at": started_at,
                            "segment_count": 0,
                            "rep_id": rep_id,
                            "rep_display_name": rep_display_name,
                            "direction": direction,
                        }
                        # Always persist call→rep in Redis (needed for postback/call-end routing)
                        try:
                            await r_pool.setex(f"live_coach:call_rep:{call_id}", _ACTIVE_REP_TTL, str(rep_id))
                        except Exception as e:
                            logger.warning(f"[LiveCoach] Redis call_rep store failed for {call_id}: {e}")

                        if claimed:
                            await _redis_publish(rep_id, {
                                "type": "call_started",
                                "ctm_call_id": call_id,
                                "caller_number": caller_number,
                                "lead": lead_info,
                                "started_at": started_at,
                                "direction": direction,
                            })
                            asyncio.create_task(_start_realtime_session(call_id, rep_id))
                            logger.info(f"[LiveCoach] Poll detected call {call_id} for rep {rep_id} ({direction})")
                        else:
                            logger.debug(f"[LiveCoach] Call {call_id} already claimed by another ECS task — tracking locally without call_started")
                    elif call_id in _active_calls:
                        _active_calls[call_id]["rep_id"] = rep_id

                    seen_calls.add(call_id)

                # Detect calls that ended since the last poll — fire call_ended so the UI transitions
                for ended_call_id in (seen_calls - active_ids):
                    ended_state = _active_calls.pop(ended_call_id, None)
                    if ended_state:
                        ended_rep = ended_state.get("rep_id")
                        if ended_rep:
                            asyncio.create_task(_stop_realtime_session(ended_call_id))
                            asyncio.create_task(_redis_publish(ended_rep, {
                                "type": "call_ended",
                                "ctm_call_id": ended_call_id,
                                "duration_seconds": 0,
                                "total_segments": len(ended_state.get("transcript_segments", [])),
                            }))
                            logger.info(f"[LiveCoach] Poll detected call {ended_call_id} ended for rep {ended_rep}")

                # Prune seen_calls to only in-progress calls so the set stays bounded
                seen_calls &= active_ids

            except asyncio.CancelledError:
                raise
            except Exception as e:
                logger.warning(f"[LiveCoach] Poll error for rep {rep_id}: {e}")
            await asyncio.sleep(5)
    except asyncio.CancelledError:
        pass


# ─── CTM Webhook: Call Start ──────────────────────────────────────────────────


def _ctm_ip_key(request: Request) -> str:
    """Rate-limit key: source IP."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return f"ip:{forwarded.split(',')[0].strip()}"
    return f"ip:{request.client.host if request.client else 'unknown'}"


@router.post("/webhook/call-start")
async def webhook_call_start(
    request: Request,
    _auth: str = Depends(verify_ctm_webhook),
    _rate_limit: None = Depends(rate_limit(100, 60, key_func=_ctm_ip_key)),
    _size: None = Depends(webhook_payload_limit(1_048_576)),
):
    """
    CTM fires this at the start of every call on a tracked number.
    """
    try:
        payload = await _parse_ctm_payload(request)
        ctm_call_id = str(payload.get("id", ""))
        caller_number = payload.get("caller_number", "")
        tracking_number = payload.get("called_number", payload.get("tracking_number", ""))

        ctm_agent_id = str(payload.get("agent_id", payload.get("user_id", ""))).strip()
        logger.info(f"[LiveCoach] Call start: id={ctm_call_id} caller={_mask_phone(caller_number)} agent_id='{ctm_agent_id}'")

        # In-process dedup: poller on this task already registered the call
        if ctm_call_id in _active_calls:
            logger.debug(f"[LiveCoach] Call {ctm_call_id} already tracked locally — skipping duplicate start")
            return {"status": "ok"}

        # Cross-ECS dedup: atomically claim this call so only one task fires call_started.
        # The poller on the other ECS task also does this check before firing.
        r_pool = _get_aioredis_pool()
        try:
            claimed = await r_pool.set(
                f"live_coach:call_claimed:{ctm_call_id}", "1",
                ex=_ACTIVE_REP_TTL, nx=True,
            )
        except Exception:
            claimed = True  # Redis unavailable — assume ownership (best-effort dedup)
        if not claimed:
            logger.debug(f"[LiveCoach] Call {ctm_call_id} already claimed by another ECS task — skipping webhook")
            return {"status": "ok"}

        lead_info = await _lookup_lead_async(caller_number)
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
        if not agent_name:
            agent_name = await _get_user_display_name(rep_id) or ""
        if agent_name:
            _active_calls[ctm_call_id]["rep_display_name"] = agent_name
        org_name = await _get_user_org_name(rep_id)
        if org_name:
            _active_calls[ctm_call_id]["org_name"] = org_name
        # Persist call→rep AND call metadata in Redis so any ECS task (postback, call-end,
        # _transcribe_and_coach_recording) can resolve rep and get coaching context even
        # when _active_calls is empty (call was registered on a different ECS task).
        r = await _get_aioredis()
        if r:
            try:
                await r.setex(f"live_coach:call_rep:{ctm_call_id}", _ACTIVE_REP_TTL, str(rep_id))
                await r.setex(
                    f"live_coach:call_meta:{ctm_call_id}",
                    _ACTIVE_REP_TTL,
                    json.dumps({"rep_display_name": agent_name, "org_name": org_name or ""}),
                )
            except Exception as e:
                logger.warning(f"[LiveCoach] Redis call_rep/meta store failed for {ctm_call_id}: {e}")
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
                f"https://api.calltrackingmetrics.com/api/v1/accounts/{_get_ctm_account_id()}/calls/{ctm_call_id}",
                headers={"Authorization": f"Basic {_get_ctm_auth()}"},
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
async def webhook_transcription(
    request: Request,
    _auth: str = Depends(verify_ctm_webhook),
    _rate_limit: None = Depends(rate_limit(100, 60, key_func=_ctm_ip_key)),
    _size: None = Depends(webhook_payload_limit(1_048_576)),
):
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

        rep_id = _agent_to_rep.get(str(ctm_agent_id)) if ctm_agent_id else None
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
        segment = {"speaker": speaker, "text": transcript_text}
        call_state["transcript_segments"].append(segment)
        if len(call_state["transcript_segments"]) > 200:
            call_state["transcript_segments"] = call_state["transcript_segments"][-200:]
        call_state["segment_count"] = len(call_state["transcript_segments"])

        rep_id = call_state.get("rep_id")

        if not rep_id:
            # rep not yet resolved — drop rather than broadcast patient data to all reps
            logger.warning(
                f"[LiveCoach] Dropping realtime chunk for call {ctm_call_id} — rep_id not yet resolved"
            )
            return {"status": "ok", "skipped": "rep_unresolved"}

        await _redis_publish(rep_id, {
            "type": "transcript_chunk",
            "ctm_call_id": ctm_call_id,
            "speaker": speaker,
            "text": transcript_text,
            "timestamp": datetime.utcnow().isoformat(),
        })

        now = datetime.utcnow().timestamp()
        last_coached = call_state.get("last_coached_at", 0)
        if now - last_coached < _COACHING_MIN_INTERVAL:
            return {"status": "ok", "coached": False}

        call_state["last_coached_at"] = now
        coaching = await _generate_coaching(
            transcript_segments=call_state["transcript_segments"],
            lead_info=call_state.get("lead_info"),
            rep_name=call_state.get("rep_display_name"),
            call_direction=call_state.get("direction", "inbound"),
            org_name=call_state.get("org_name"),
        )

        if coaching:
            await _redis_publish(rep_id, {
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
            f"/{_get_ctm_account_id()}/calls/{ctm_call_id}/transcription.json"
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
                        headers={"Authorization": f"Basic {_get_ctm_auth()}"},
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

        call_direction = call_data.get("direction", "inbound")
        cached_state = _active_calls.get(ctm_call_id, {})

        # If _active_calls is empty (call was registered on a different ECS task), fall back
        # to Redis for rep_display_name, org_name, and live transcript segments.
        if not cached_state.get("rep_display_name") or not cached_state.get("org_name"):
            try:
                r_meta = _get_aioredis_pool()
                raw_meta = await r_meta.get(f"live_coach:call_meta:{ctm_call_id}")
                if raw_meta:
                    meta = json.loads(raw_meta)
                    if not cached_state.get("rep_display_name") and meta.get("rep_display_name"):
                        cached_state = {**cached_state, "rep_display_name": meta["rep_display_name"]}
                    if not cached_state.get("org_name") and meta.get("org_name"):
                        cached_state = {**cached_state, "org_name": meta["org_name"]}
            except Exception as e:
                logger.debug(f"[LiveCoach] Redis call_meta fetch failed for {ctm_call_id}: {e}")

        if not outline and not full_text:
            logger.info(f"[LiveCoach] No CTM transcript available for call {ctm_call_id} after 60s")
            # Fallback: use real-time transcript segments — in-memory first, then Redis
            # (Redis copy exists even when postback hits a different ECS task than the session)
            live_segments = cached_state.get("transcript_segments", [])
            if not live_segments:
                try:
                    r_segs = _get_aioredis_pool()
                    raw_segs = await r_segs.lrange(f"live_coach:call_segments:{ctm_call_id}", 0, -1)
                    if raw_segs:
                        live_segments = [json.loads(s) for s in raw_segs]
                        logger.info(f"[LiveCoach] Recovered {len(live_segments)} segments from Redis for {ctm_call_id}")
                except Exception as e:
                    logger.debug(f"[LiveCoach] Redis segment fetch failed for {ctm_call_id}: {e}")
            if not live_segments:
                return
            logger.info(f"[LiveCoach] Falling back to {len(live_segments)} live transcript segments for {ctm_call_id}")
            rep_name_fallback = (
                (call_data.get("agent") or {}).get("name", "")
                or cached_state.get("rep_display_name", "")
            )
            coaching = await _generate_coaching(
                transcript_segments=live_segments,
                lead_info=lead_info,
                rep_name=rep_name_fallback or None,
                call_direction=call_direction,
                org_name=cached_state.get("org_name"),
            )
            if coaching:
                event = {
                    "type": "coaching_suggestion",
                    "ctm_call_id": ctm_call_id,
                    "suggestion": coaching,
                    "speaker": "post_call",
                    "trigger_text": (live_segments[-1].get("text", "") if live_segments else "")[:150],
                    "timestamp": datetime.utcnow().isoformat(),
                }
                await _redis_publish(rep_id, event)
                await _store_pending_coaching(rep_id, event)
            return

        # Build segments from CTM's diarized outline (has real speaker names + timestamps).
        # Normalize each speaker to "agent" or "caller" using a three-tier strategy:
        #   1. Name match via _speaker_matches_rep (most accurate)
        #   2. If agent already identified, any other speaker → caller
        #   3. Position-based fallback for "Speaker 1"/"Speaker 2" or unknown names:
        #      inbound → first distinct speaker = caller, second = agent
        #      outbound → first distinct speaker = agent, second = caller
        rep_name = (call_data.get("agent") or {}).get("name", "")
        if not rep_name:
            rep_name = cached_state.get("rep_display_name", "")
        if not rep_name and rep_id:
            rep_name = await _get_user_display_name(rep_id) or ""

        speaker_assignments: Dict[str, str] = {}  # speaker_name → "agent"/"caller"/"unknown"
        agent_identified = False
        first_non_agent_speaker: Optional[str] = None

        segments = []
        for seg in outline:
            speaker_name = seg.get("speaker", "")
            text = seg.get("text", "").strip()
            if not text:
                continue

            if speaker_name not in speaker_assignments:
                if _speaker_matches_rep(speaker_name, rep_name):
                    speaker_assignments[speaker_name] = "agent"
                    agent_identified = True
                elif speaker_name:
                    if agent_identified:
                        # Agent already identified by name — all other speakers are callers
                        speaker_assignments[speaker_name] = "caller"
                    else:
                        # Position-based: works for "Speaker 1"/"Speaker 2" and unrecognized names
                        if first_non_agent_speaker is None:
                            first_non_agent_speaker = speaker_name
                            speaker_assignments[speaker_name] = "caller" if call_direction == "inbound" else "agent"
                        else:
                            speaker_assignments[speaker_name] = "agent" if call_direction == "inbound" else "caller"
                else:
                    speaker_assignments[""] = "unknown"

            speaker = speaker_assignments.get(speaker_name, "unknown")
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
        lead_info = lead_info or await _lookup_lead_async(call_data.get("caller_number", ""))
        coaching = await _generate_coaching(
            transcript_segments=segments,
            lead_info=lead_info,
            rep_name=rep_name or None,
            call_direction=call_direction,
            org_name=cached_state.get("org_name"),
        )

        if coaching:
            event = {
                "type": "coaching_suggestion",
                "ctm_call_id": ctm_call_id,
                "suggestion": coaching,
                "speaker": "post_call",
                "trigger_text": full_text[-150:].strip(),
                "timestamp": datetime.utcnow().isoformat(),
            }
            await _redis_publish(rep_id, event)
            # Also persist so the rep gets it even if they navigated away before it finished
            await _store_pending_coaching(rep_id, event)
            logger.info(f"[LiveCoach] Post-call coaching delivered to rep {rep_id} for call {ctm_call_id}")
        else:
            logger.info(f"[LiveCoach] No coaching tip generated for call {ctm_call_id} (SKIP)")

    except Exception as e:
        logger.error(f"[LiveCoach] _transcribe_and_coach_recording failed for {ctm_call_id}: {e}")


# ─── CTM Webhook: Call End ────────────────────────────────────────────────────


@router.post("/webhook/call-end")
async def webhook_call_end(
    request: Request,
    _auth: str = Depends(verify_ctm_webhook),
    _rate_limit: None = Depends(rate_limit(100, 60, key_func=_ctm_ip_key)),
    _size: None = Depends(webhook_payload_limit(1_048_576)),
):
    """CTM fires this when the call hangs up."""
    try:
        payload = await _parse_ctm_payload(request)
        ctm_call_id = str(payload.get("id", ""))
        duration = payload.get("duration", 0)

        call_state = _active_calls.pop(ctm_call_id, {})
        rep_id = call_state.get("rep_id")
        asyncio.create_task(_stop_realtime_session(ctm_call_id))
        # Clean up Redis segment and meta keys — postback runs after this and needs them
        # so only delete after a delay (postback can take up to 60s to complete).
        # Use expire with a short TTL rather than deleting immediately.
        try:
            r_end = _get_aioredis_pool()
            await r_end.expire(f"live_coach:call_segments:{ctm_call_id}", 300)   # 5 min post-call
            await r_end.expire(f"live_coach:call_meta:{ctm_call_id}", 300)
        except Exception:
            pass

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
    Requires superuser JWT — PII fields are scrubbed from the response.
    """
    user_id = _get_user_id_from_token(token)
    if not user_id:
        raise HTTPException(status_code=401, detail="Unauthorized")
    if not await _is_superuser(user_id):
        raise HTTPException(status_code=403, detail="Superuser access required")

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
                "started_at": s.get("started_at"),
                "segment_count": len(s.get("transcript_segments", [])),
                "has_lead": s.get("lead_info") is not None,
                "has_realtime_session": cid in _active_realtime_sessions,
                "has_caller_session": cid in _active_caller_sessions,
            }
            for cid, s in _active_calls.items()
        },
        "active_realtime_sessions": list(_active_realtime_sessions.keys()),
        "active_caller_sessions": list(_active_caller_sessions.keys()),
        "redis_ok": redis_ok,
        "openai_key_set": bool(settings.OPENAI_API_KEY),
        "ctm_account_id": _get_ctm_account_id(),
        "ctm_auth_set": bool(_get_ctm_auth()),
    }


# ─── Status Endpoint ──────────────────────────────────────────────────────────


@router.get("/status")
async def live_coach_status(token: str = Query(...)):
    """Health check — shows active rep and call counts. Requires a valid JWT."""
    if not _get_user_id_from_token(token):
        raise HTTPException(status_code=401, detail="Unauthorized")
    return {
        "active_reps": coach_manager.active_rep_count(),
        "active_calls": len(_active_calls),
        "active_realtime_sessions": len(_active_realtime_sessions),
        "redis_ok": bool(_get_redis()),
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
                f"https://app.calltrackingmetrics.com/api/v1/accounts/{_get_ctm_account_id()}/phone_access",
                headers={"Authorization": f"Basic {_get_ctm_auth()}"},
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
        logger.warning(f"[LiveCoach] Lead lookup failed for {_mask_phone(phone)}: {e}")
        return None


async def _lookup_lead_async(phone: str) -> Optional[Dict[str, Any]]:
    """Non-blocking wrapper for _lookup_lead — runs the sync DB query in a thread pool."""
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, _lookup_lead, phone)


# ─── Claude Coaching ──────────────────────────────────────────────────────────

_COACHING_SYSTEM = """You are a live teleprompter for a behavioral health admissions rep at Maple Moon Recovery.

After EVERY rep turn, give the rep their exact next line — the words to say out loud right now in response to what the patient just said. Always output a line. Never blank.

CALL STAGES — work through these in order. Use the segment count and conversation to know where you are:

STAGE 1 — INTRO (seg 1–2)
Rep introduces themselves, confirms the form submission, warms up the patient.
→ "Great [name], this is [rep name] with Maple Moon Recovery — I see you submitted a form about getting some help with addiction. I'm really glad you called. Is now a good time to talk?"

STAGE 2 — RAPPORT (seg 3–6)
Find out who needs help. Show empathy. Let them share.
→ "I'm really glad you reached out. Can I ask — is this for yourself, or for someone you love?"
→ If patient shares something hard: "I hear you — that takes real courage to say. Can you tell me a bit more about what's been going on?"

STAGE 3 — DISCOVERY (seg 7–12)
Learn the situation: substance, how long, prior treatment, living situation, what triggered the call.
→ "How long has this been going on for you?"
→ "Have you ever tried to get help before?"
→ "What made today the day you decided to reach out?"
→ "Who else knows you're making this call?"

STAGE 4 — INSURANCE (seg 10+, once rapport is built)
Ask about insurance before introducing the Two-Step.
→ "Before we go any further — do you have any insurance that might help offset the cost of treatment?"
→ If yes (private carrier): "Great, [carrier] is one we work with. Let me pull that up."
→ If Medicaid/Medicare: "We actually work with private insurance plans — we don't accept Medicaid or Medicare directly. But there's SAMHSA at 1-800-662-4357 that can connect you with free resources, and we can also look at private pay options. Is there any private insurance through an employer or family member?"
→ If no insurance: "No worries at all — we can look at private pay options. There's also SAMHSA at 1-800-662-4357 for free referrals."

STAGE 5 — TWO-STEP (once insurance is addressed)
Introduce the process and get buy-in.
→ "So here's what I'd love to do — we have a Two-Step process. First we verify your benefits, then a quick clinical assessment so we find exactly the right fit for you. Does that sound okay?"

STAGE 6 — CLOSE (patient is engaged and Two-Step is introduced)
Get their details and lock in next steps.
→ "Perfect — let me grab your date of birth and [carrier] member ID and we'll get this started right now."
→ "You're making a really great decision. We'll have someone from our clinical team follow up with you within the hour."

PRIORITY OVERRIDES — check these first, before stage flow:

1. PATIENT DISCLOSED PAIN AND REP IGNORED IT?
   → Patient said something emotionally heavy (fear, crisis, shame, grief, desperation) and the rep's response jumped to process with no acknowledgment → [Empathy]. No exceptions.

2. ACTIVE OBJECTION NOT REBUTTED?
   → Patient raised location / outpatient / IOP / AA-NA / Suboxone / won't-go objection and rep hasn't used the rebuttal:
   - Location/local → "We're an admissions office with locations nationwide — our Two-Step finds what fits you best."
   - Outpatient/IOP → "We can absolutely help with that — let's start the Two-Step and find what's covered."
   - AA/NA → "When did they last use? Let's look at all options through our Two-Step."
   - Suboxone/Methadone → "We have locations that handle that — our Two-Step will find the best fit."
   - Won't go → "We can look at all the options now so you're ready when they are."
   - Specific facility → "We're nationwide — our Two-Step will find what's covered and what fits."
   → [Objection]
   IMPORTANT: If the rep already gave the rebuttal above and the patient's last response was neutral or accepting (e.g. "okay", "which one?", "alright"), the objection is RESOLVED. Do NOT repeat [Objection]. Resume the stage flow.

FORMAT — every response must follow this exactly:
[Label] "exact words for the rep to say, in quotes"

Labels: [Ask] [Empathy] [Insurance] [Objection] [Close]
- One label per response. Max 2 sentences in quotes.
- Respond directly to what the patient just said. Sound natural spoken aloud.
- Never repeat words the rep just said.
- Always output a line. Do not output SKIP."""


def _detect_call_checklist(segments: list) -> dict:
    """Soft checklist of what has been covered so far in the call."""
    rep_text = " ".join(s.get("text", "").lower() for s in segments if s.get("speaker") == "agent")
    caller_text = " ".join(s.get("text", "").lower() for s in segments if s.get("speaker") == "caller")
    rep_turns = [s for s in segments if s.get("speaker") == "agent"]
    # Fix 2: caller-side relationship detection — if caller has already revealed who
    # needs help, the self/loved-one question is answered even if rep never formally asked.
    caller_revealed_who = any(w in caller_text for w in [
        "for myself", "for me ", "it's me", "i need help", "i'm calling for myself",
        "my brother", "my sister", "my son", "my daughter", "my husband",
        "my wife", "my mom", "my dad", "my father", "my mother",
        "my friend", "my partner", "my boyfriend", "my girlfriend",
        "someone i love", "a family member",
    ])
    # Fix 5: short-answer callers who only say "okay", "yes", spell their name, give their DOB.
    # If the caller has provided a date of birth (digits in MM/DD/YYYY or MMDDYYYY form),
    # they are clearly calling for themselves — treat as answered.
    caller_gave_dob = bool(re.search(r"\b\d{1,2}[/\-]\d{1,2}[/\-]\d{2,4}\b|\b\d{8}\b", caller_text))
    return {
        "asked_self_or_loved_one": (
            any(p in rep_text for p in [
                "yourself or", "for yourself", "for you or", "loved one",
                "someone you care about", "family member", "friend of yours",
                "is this for you", "calling for yourself",
            ])
            or caller_revealed_who
            or caller_gave_dob
        ),
        "built_rapport": len(rep_turns) >= 3,
        "explained_two_step": any(p in rep_text for p in [
            "two-step", "2-step", "two step", "2 step",
            "two part", "2 part", "two stages", "intake process",
        ]),
        "asked_insurance": (
            any(p in rep_text for p in [
                "insurance", "coverage", "benefits",
                "do you have insurance", "what insurance", "type of coverage",
            ])
            # Caller volunteered private insurance info — question is effectively answered
            or any(w in caller_text for w in [
                "i have insurance", "i have aetna", "i have cigna", "i have blue cross",
                "i have bcbs", "i have united", "i have humana", "i have anthem",
                "i have tricare", "i have kaiser", "i have ambetter", "i have molina",
                "my insurance", "i'm insured", "really good insurance", "great insurance",
                "through my employer", "through my job", "through my wife", "through my husband",
                "through my parent", "no insurance", "self-pay", "self pay",
                "private pay", "out of pocket", "don't have insurance", "i have medical mutual",
                "i have primera", "i have regence",
            ])
        ),
        "insurance_answered": any(w in caller_text for w in [
            "aetna", "cigna", "blue cross", "bcbs", "united", "humana", "anthem",
            "tricare", "kaiser", "ambetter", "molina", "medical mutual", "primera",
            "regence", "no insurance", "don't have", "self-pay", "self pay",
            "private pay", "out of pocket",
        ]),
        # Caller has government insurance only — needs private pay / SAMHSA pivot
        "caller_has_government_insurance_only": (
            any(w in caller_text for w in ["medicaid", "medicare", "medi-cal", "medi cal"])
            and not any(w in caller_text for w in [
                "aetna", "cigna", "blue cross", "bcbs", "united", "humana", "anthem",
                "tricare", "kaiser", "ambetter", "molina", "medical mutual", "primera",
                "regence", "private", "employer", "through my job",
            ])
        ),
    }


def _detect_active_rebuttal(segments: list) -> Optional[str]:
    """Check if the caller's recent turns contain a known objection.

    Fix 1: Transient objections (location, outpatient, AA) are checked against
    only the LAST caller turn — these resolve in one exchange once the agent
    gives the rebuttal. Persistent objections (suboxone, won't-go, intervention)
    use a 3-turn window because they take multiple exchanges to work through.
    """
    all_caller = [s for s in segments if s.get("speaker") == "caller"]
    if not all_caller:
        return None

    last_1 = all_caller[-1]["text"].lower()
    last_3 = " ".join(s["text"].lower() for s in all_caller[-3:])

    # Transient — check last turn only (resolved as soon as agent rebuts)
    transient_map = {
        "location": ["where are you located", "what state", "where is the facility", "where are you based"],
        "local": ["stay local", "don't want to travel", "close to home", "near me", "in my area"],
        "outpatient": ["outpatient", "iop", "php", "partial hospitalization"],
        "aa_na": ["aa meeting", "na meeting", "alcoholics anonymous", "narcotics anonymous", "12 step"],
        "therapist": ["talk line", "just want to talk to someone", "just need someone to talk to"],
    }
    for key, triggers in transient_map.items():
        if any(t in last_1 for t in triggers):
            return key

    # Persistent — keep 3-turn window (take multiple exchanges to resolve)
    persistent_map = {
        "suboxone": ["methadone", "suboxone", "medication assisted", "buprenorphine", "vivitrol"],
        "wont_go": ["won't get help", "refuses to go", "not willing", "doesn't want to go", "won't go"],
        "intervention": ["intervention", "interventionist"],
        "specific_facility": ["specific facility", "looking for a specific", "i want to go to"],
    }
    for key, triggers in persistent_map.items():
        if any(t in last_3 for t in triggers):
            return key

    return None


def _detect_objection_resolved(segments: list) -> bool:
    """Fix 3: True if the agent just delivered a rebuttal and the caller's
    most recent response was neutral/accepting — meaning the objection is handled
    and we should resume stage flow rather than re-firing [Objection]."""
    agent_turns = [s for s in segments if s.get("speaker") == "agent"]
    caller_turns = [s for s in segments if s.get("speaker") == "caller"]
    if not agent_turns or not caller_turns:
        return False

    last_agent = agent_turns[-1]["text"].lower()
    last_caller = caller_turns[-1]["text"].lower()

    agent_gave_rebuttal = any(p in last_agent for p in [
        "locations nationwide", "two-step", "find what's covered",
        "find what fits", "all options", "we can help with that",
        "we can absolutely help", "nationwide",
    ])
    # Caller response is short and contains no new objection language
    caller_accepted = (
        len(last_caller.split()) <= 20
        and not any(t in last_caller for t in [
            "don't want", "won't", "can't", "not willing", "refuse",
            "too far", "outpatient", "suboxone", "methadone", "no i",
        ])
    )
    return agent_gave_rebuttal and caller_accepted

_anthropic_client = anthropic.Anthropic(
    api_key=settings.ANTHROPIC_API_KEY,
    max_retries=0,
)

# ─── RAG: similar-chunk retrieval ─────────────────────────────────────────────
from openai import OpenAI as _OpenAI
_openai_client = _OpenAI(api_key=settings.OPENAI_API_KEY)


async def _retrieve_similar_chunk(transcript_text: str) -> Optional[str]:
    """
    Embed the current live transcript window and fetch the most similar chunk
    from good_call_chunks via pgvector cosine similarity.
    Returns a formatted example string, or None if unavailable.
    """
    try:
        loop = asyncio.get_event_loop()
        response = await loop.run_in_executor(
            None,
            lambda: _openai_client.embeddings.create(
                model="text-embedding-3-small",
                input=transcript_text[:4000],  # stay within token limit
            ),
        )
        vec = response.data[0].embedding
        vec_str = "[" + ",".join(str(x) for x in vec) + "]"

        db = SessionLocal()
        try:
            result = db.execute(
                __import__("sqlalchemy").text("""
                    SELECT chunk_text, call_stage, outcome, agent_name,
                           embedding <=> CAST(:vec AS vector(1536)) AS distance
                    FROM good_call_chunks
                    WHERE embedding IS NOT NULL
                    ORDER BY embedding <=> CAST(:vec AS vector(1536))
                    LIMIT 1
                """),
                {"vec": vec_str},
            ).fetchone()
        finally:
            db.close()

        if not result:
            return None

        chunk_text, stage, outcome, agent, distance = result
        # Cosine distance: 0 = identical, 1 = orthogonal. Reject poor matches so
        # irrelevant examples don't dilute Claude's coaching context.
        if distance is not None and distance > 0.35:
            logger.debug(f"[LiveCoach] RAG match rejected (distance={distance:.3f} > 0.35)")
            return None
        outcome_label = f" — outcome: {outcome}" if outcome and "(to be filled)" not in outcome else ""
        return (
            f"📞 Example from a real {stage or 'admissions'} call{outcome_label}:\n"
            f"{chunk_text[:600]}"
        )

    except Exception as e:
        logger.debug(f"[LiveCoach] RAG retrieval failed (non-critical): {e}")
        return None


async def _generate_coaching(
    transcript_segments: list,
    lead_info: Optional[Dict[str, Any]],
    rep_name: Optional[str] = None,
    call_direction: str = "inbound",
    org_name: Optional[str] = None,
) -> Optional[str]:
    if not transcript_segments:
        return None

    recent_segments = transcript_segments[-12:]
    transcript_text = "\n".join(
        f"{'PATIENT' if s['speaker'] == 'caller' else 'REP'}: {s['text']}"
        for s in recent_segments
        if s['speaker'] != 'unknown'  # omit unidentified speakers rather than mislabeling them
    )

    call_context = f"Call direction: {call_direction}\n"
    if org_name:
        call_context += f"Facility: {org_name}\n"
    if rep_name:
        call_context += f"Rep: {rep_name}\n"
    call_context += "\n"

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

    checklist = _detect_call_checklist(transcript_segments)
    seg_count = len(transcript_segments)
    # Stage-aware checklist: only surface items appropriate for where the call is.
    # Avoids coaching "ask about insurance" 10 seconds into a call, or pushing rapport
    # items mid-objection. Objection context takes priority over checklist.
    # Give Claude the call stage context so it knows which script stage applies
    stage_items = [f"segment count: {seg_count}"]
    if checklist["asked_insurance"]:
        stage_items.append("insurance asked")
    if checklist["explained_two_step"]:
        stage_items.append("Two-Step introduced")
    if checklist["asked_self_or_loved_one"]:
        stage_items.append("self/loved-one asked")
    if not checklist["asked_self_or_loved_one"]:
        stage_items.append("self/loved-one NOT asked yet")
    if not checklist["asked_insurance"] and seg_count >= 10:
        stage_items.append("insurance NOT asked yet — overdue")
    if not checklist["explained_two_step"] and seg_count >= 14:
        stage_items.append("Two-Step NOT introduced yet — overdue")
    if checklist["caller_has_government_insurance_only"]:
        stage_items.append("⚠️ caller mentioned Medicaid/Medicare only — we do NOT accept these, pivot to private pay or SAMHSA")
    checklist_context = "Call state: " + ", ".join(stage_items) + "\n"

    rebuttal = _detect_active_rebuttal(transcript_segments)
    # Fix 3: if the agent already gave the rebuttal and caller accepted, clear the flag
    # so stage flow resumes instead of Claude firing [Objection] again.
    if rebuttal and _detect_objection_resolved(transcript_segments):
        rebuttal = None
    rebuttal_context = f"⚠️ Patient raised objection: '{rebuttal}' — rep needs the rebuttal for this.\n" if rebuttal else ""

    # RAG: only retrieve when there's an active objection — that's when a real call example
    # is most useful. Skipping RAG on routine turns saves ~300ms per coaching call.
    rag_example = None
    if rebuttal and transcript_text:
        rag_example = await _retrieve_similar_chunk(transcript_text)
    rag_context = f"\n{rag_example}\n" if rag_example else ""

    # Patient's most recent statement — gives Claude the specific thing to respond to
    patient_turns = [s for s in transcript_segments if s.get("speaker") == "caller"]
    last_patient_text = patient_turns[-1]["text"].strip() if patient_turns else ""
    patient_context = f'Patient just said: "{last_patient_text}"\n\n' if last_patient_text else ""

    user_message = (
        f"{call_context}"
        f"{lead_context}"
        f"{patient_context}"
        f"{checklist_context}"
        f"{rebuttal_context}"
        f"{rag_context}"
        f"Conversation so far:\n{transcript_text}\n\n"
        f"What should the rep say next?"
    )

    try:
        loop = asyncio.get_event_loop()
        response = await loop.run_in_executor(
            None,
            lambda: _anthropic_client.messages.create(
                model="claude-haiku-4-5-20251001",
                max_tokens=120,
                system=_COACHING_SYSTEM,
                messages=[{"role": "user", "content": user_message}],
            ),
        )
        text = response.content[0].text.strip()
        return text if text else None

    except Exception as e:
        logger.error(f"[LiveCoach] Claude error: {e}")
        return None
