"""
Live Call Coach API

Real-time AI coaching for intake reps during CTM calls.

Flow:
  1. Rep opens /live-coach in browser → connects via WebSocket
  2. CTM fires /live-coach/webhook/call-start → we look up lead, notify rep
  3. Browser streams PCM16 mic audio → OpenAI Realtime API → live transcription + coaching (<1s)
  4. CTM live transcript polled every 3s (both sides, diarized)
  5. Call ends → CTM fires post_back_url (/live-coach/webhook/transcription)
       → CTM transcript polled → Claude post-call coaching card
  6. CTM fires /live-coach/webhook/call-end → session UI closes

Configure in CTM:
  - Call Start webhook: POST https://api.clarionlabs.ai/live-coach/webhook/call-start
  - Call End webhook:   POST https://api.clarionlabs.ai/live-coach/webhook/call-end
  - Call Setting → post_back_url: https://api.clarionlabs.ai/live-coach/webhook/transcription
  - Call Setting → Transcribe conversations: ON
"""

import asyncio
import json
from datetime import datetime
from typing import Any, Dict, Optional, Set

import anthropic
import httpx
import websockets
from fastapi import APIRouter, Query, Request, WebSocket, WebSocketDisconnect
from jose import JWTError, jwt
from loguru import logger

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.sqlalchemy_models import PowerDialerLead, User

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

_OPENAI_REALTIME_URL = "wss://api.openai.com/v1/realtime?model=gpt-4o-realtime-preview-2024-12-17"


class RealtimeSession:
    """
    Per-call OpenAI Realtime API session.
    Streams PCM16 mic audio from the rep's browser → real-time transcription deltas (<1s).
    Triggers Claude coaching on each completed speech turn.
    """

    def __init__(self, call_id: str, rep_id: int):
        self.call_id = call_id
        self.rep_id = rep_id
        self._ws = None
        self._task: Optional[asyncio.Task] = None
        self._running = False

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

                # Transcription-only: no audio output, VAD handles turn detection
                await ws.send(json.dumps({
                    "type": "session.update",
                    "session": {
                        "modalities": ["text"],
                        "input_audio_format": "pcm16",
                        "input_audio_transcription": {"model": "whisper-1"},
                        "turn_detection": {
                            "type": "server_vad",
                            "threshold": 0.5,
                            "prefix_padding_ms": 300,
                            "silence_duration_ms": 500,
                        },
                    },
                }))
                logger.info(f"[LiveCoach] Realtime session started for call {self.call_id}")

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
        finally:
            self._ws = None
            logger.info(f"[LiveCoach] Realtime session ended for call {self.call_id}")

    async def _handle_event(self, event: Dict[str, Any]):
        event_type = event.get("type", "")

        if event_type == "conversation.item.input_audio_transcription.delta":
            delta = event.get("delta", "").strip()
            if not delta:
                return
            call_state = _active_calls.get(self.call_id)
            if call_state is None:
                return
            call_state["transcript_segments"].append({"speaker": "agent", "text": delta})
            call_state["segment_count"] += 1
            await coach_manager.send_to_rep(self.rep_id, {
                "type": "transcript_chunk",
                "ctm_call_id": self.call_id,
                "speaker": "agent",
                "text": delta,
                "timestamp": datetime.utcnow().isoformat(),
            })

        elif event_type == "conversation.item.input_audio_transcription.completed":
            transcript = event.get("transcript", "").strip()
            if not transcript:
                return
            logger.info(f"[LiveCoach] Realtime turn complete for call {self.call_id}: '{transcript[:80]}'")
            call_state = _active_calls.get(self.call_id)
            if call_state is None:
                return
            coaching = await _generate_coaching(
                transcript_segments=call_state["transcript_segments"],
                lead_info=call_state.get("lead_info"),
            )
            if coaching:
                await coach_manager.send_to_rep(self.rep_id, {
                    "type": "coaching_suggestion",
                    "ctm_call_id": self.call_id,
                    "suggestion": coaching,
                    "speaker": "agent",
                    "trigger_text": transcript[:100],
                    "timestamp": datetime.utcnow().isoformat(),
                })

        elif event_type == "error":
            logger.warning(f"[LiveCoach] Realtime API error for call {self.call_id}: {event.get('error')}")

    async def send_audio(self, audio_b64: str):
        if self._ws is not None and self._running:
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
    session = RealtimeSession(call_id, rep_id)
    _active_realtime_sessions[call_id] = session
    await session.start()


async def _stop_realtime_session(call_id: str):
    session = _active_realtime_sessions.pop(call_id, None)
    if session:
        await session.stop()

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
    """Find a CTM user's agent_id by matching their email. Checks all pages."""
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
                    if u.get("email", "").lower() == email.lower():
                        return u.get("id")
                if page >= data.get("total_pages", 1):
                    break
                page += 1
    except Exception as e:
        logger.warning(f"[LiveCoach] CTM user lookup failed for {email}: {e}")
    return None


def _get_user_email(user_id: int) -> Optional[str]:
    """Get a Clarion user's email from DB."""
    try:
        with SessionLocal() as db:
            user = db.query(User).filter(User.id == user_id).first()
            return user.email if user else None
    except Exception as e:
        logger.warning(f"[LiveCoach] DB email lookup failed for user {user_id}: {e}")
        return None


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
        return int(sub) if sub is not None else None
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

    # Resolve this rep's CTM agent_id via email lookup
    email = _get_user_email(user_id)
    ctm_agent_id = await _lookup_ctm_agent_id_by_email(email) if email else None
    if ctm_agent_id:
        _agent_to_rep[ctm_agent_id] = user_id
        logger.info(f"[LiveCoach] Rep {user_id} ({email}) mapped to CTM agent {ctm_agent_id}")
    else:
        logger.warning(f"[LiveCoach] Rep {user_id} ({email}) not found in CTM")

    # Catch up: send any active calls already in progress for this rep
    for call_id, state in _active_calls.items():
        if state.get("rep_id") == user_id:
            await websocket.send_json({
                "type": "call_started",
                "ctm_call_id": call_id,
                "caller_number": state.get("caller_number", ""),
                "lead": state.get("lead_info"),
                "started_at": state.get("started_at"),
            })

    # Start polling CTM for this rep's active calls (covers outbound + inbound)
    poll_task = None
    if ctm_agent_id:
        poll_task = asyncio.create_task(_poll_rep_calls(user_id, ctm_agent_id))

    try:
        await websocket.send_json({
            "type": "connected",
            "rep_id": user_id,
            "ctm_agent_id": ctm_agent_id,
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
                        session = _active_realtime_sessions.get(call_id)
                        if session:
                            asyncio.create_task(session.send_audio(audio_b64))
            except json.JSONDecodeError:
                pass
    except WebSocketDisconnect:
        pass
    except Exception as e:
        logger.error(f"[LiveCoach] WS error rep {user_id}: {e}")
    finally:
        if poll_task:
            poll_task.cancel()
        await coach_manager.disconnect(websocket, user_id)
        if ctm_agent_id and _agent_to_rep.get(ctm_agent_id) == user_id:
            _agent_to_rep.pop(ctm_agent_id, None)



async def _poll_rep_calls(rep_id: int, ctm_agent_id: str):
    """
    Poll CTM every 5s for this rep's active calls.
    Handles outbound calls (which don't fire the call-start webhook)
    and inbound calls where agent_id wasn't set at call-start time.
    """
    seen_calls: set = set()
    try:
        while True:
            await asyncio.sleep(5)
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
                        await coach_manager.send_to_rep(rep_id, {
                            "type": "call_started",
                            "ctm_call_id": call_id,
                            "caller_number": caller_number,
                            "lead": lead_info,
                            "started_at": started_at,
                            "direction": call.get("direction", ""),
                        })
                        asyncio.create_task(_poll_ctm_transcript_live(call_id, rep_id))
                        asyncio.create_task(_start_realtime_session(call_id, rep_id))
                        logger.info(f"[LiveCoach] Poll detected call {call_id} for rep {rep_id} ({call.get('direction')})")
                    elif call_id in _active_calls:
                        _active_calls[call_id]["rep_id"] = rep_id

                    seen_calls.add(call_id)

            except asyncio.CancelledError:
                raise
            except Exception as e:
                logger.warning(f"[LiveCoach] Poll error for rep {rep_id}: {e}")
    except asyncio.CancelledError:
        pass


async def _poll_ctm_transcript_live(ctm_call_id: str, rep_id: int):
    """
    Poll CTM's transcription endpoint every 8s while a call is active.
    CTM diarizes both sides (caller + agent) with real speaker names.
    Pushes incremental transcript_chunk events and triggers Claude coaching.
    Stops automatically when the call leaves _active_calls.
    """
    transcript_url = (
        f"https://api.calltrackingmetrics.com/api/v1/accounts"
        f"/{_CTM_ACCOUNT_ID}/calls/{ctm_call_id}/transcription.json"
    )
    sent_count = 0
    empty_polls = 0  # Track consecutive polls with no data
    try:
        while ctm_call_id in _active_calls:
            await asyncio.sleep(3)
            if ctm_call_id not in _active_calls:
                break
            try:
                async with httpx.AsyncClient(timeout=10) as client:
                    resp = await client.get(
                        transcript_url,
                        headers={"Authorization": f"Basic {_CTM_AUTH}"},
                    )
                if resp.status_code != 200:
                    continue

                data = resp.json()
                outline = data.get("outline") or []
                new_segs = outline[sent_count:]
                if not new_segs:
                    empty_polls += 1
                    if empty_polls == 3:
                        # CTM transcription.json likely requires real-time webhook config
                        # (post_back_url / "Transcribe conversations" toggle in CTM UI).
                        # Without it this endpoint is empty until the call ends.
                        # Post-call coaching via _transcribe_and_coach_recording still works.
                        logger.info(
                            f"[LiveCoach] CTM live transcript empty after 3 polls for call "
                            f"{ctm_call_id} — real-time transcription webhook may not be configured"
                        )
                    continue
                empty_polls = 0

                call_state = _active_calls.get(ctm_call_id)
                if call_state is None:
                    break

                # Determine the rep's display name for diarization
                # (stored by _resolve_and_notify_call when it fetches agent info)
                rep_display_name = call_state.get("rep_display_name", "")

                new_transcript_segments = []
                for seg in new_segs:
                    text = seg.get("text", "").strip()
                    if not text:
                        continue
                    speaker_name = seg.get("speaker", "")
                    # If CTM's speaker name matches the rep's name → agent, else caller
                    if _speaker_matches_rep(speaker_name, rep_display_name):
                        speaker = "agent"
                    elif speaker_name:
                        speaker = "caller"
                    else:
                        speaker = "unknown"

                    segment = {"speaker": speaker, "speaker_name": speaker_name, "text": text}
                    new_transcript_segments.append(segment)
                    call_state["transcript_segments"].append(segment)
                    call_state["segment_count"] += 1

                    await coach_manager.send_to_rep(rep_id, {
                        "type": "transcript_chunk",
                        "ctm_call_id": ctm_call_id,
                        "speaker": speaker,
                        "speaker_name": speaker_name,
                        "text": text,
                        "timestamp": datetime.utcnow().isoformat(),
                    })

                sent_count = len(outline)
                logger.info(
                    f"[LiveCoach] CTM live transcript: {len(new_transcript_segments)} new segments "
                    f"for call {ctm_call_id} (total={sent_count})"
                )

                # Trigger coaching on new content
                if new_transcript_segments:
                    coaching = await _generate_coaching(
                        transcript_segments=call_state["transcript_segments"],
                        lead_info=call_state.get("lead_info"),
                    )
                    if coaching:
                        await coach_manager.send_to_rep(rep_id, {
                            "type": "coaching_suggestion",
                            "ctm_call_id": ctm_call_id,
                            "suggestion": coaching,
                            "speaker": new_transcript_segments[-1]["speaker"],
                            "trigger_text": new_transcript_segments[-1]["text"][:100],
                            "timestamp": datetime.utcnow().isoformat(),
                        })

            except asyncio.CancelledError:
                raise
            except Exception as e:
                logger.debug(f"[LiveCoach] CTM live transcript poll error for {ctm_call_id}: {e}")
    except asyncio.CancelledError:
        pass
    logger.info(f"[LiveCoach] CTM live transcript polling ended for call {ctm_call_id}")


# ─── CTM Webhook: Call Start ──────────────────────────────────────────────────


@router.post("/webhook/call-start")
async def webhook_call_start(request: Request):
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

        asyncio.create_task(_resolve_and_notify_call(ctm_call_id, caller_number, lead_info, started_at))
        return {"status": "ok"}

    except Exception as e:
        logger.error(f"[LiveCoach] call-start error: {e}")
        return {"status": "error", "message": str(e)}


async def _resolve_and_notify_call(
    ctm_call_id: str,
    caller_number: str,
    lead_info: Optional[Dict[str, Any]],
    started_at: str,
):
    """Fetch the call from CTM API after a short delay to get agent_id, retry 3×."""
    for attempt in range(3):
        # First attempt after 1s (CTM usually has agent_id by then),
        # subsequent retries after 3s each.
        await asyncio.sleep(1 if attempt == 0 else 3)
        if ctm_call_id not in _active_calls:
            return

        agent_id, agent_name = await _fetch_ctm_call_agent_id(ctm_call_id)
        rep_id = _agent_to_rep.get(agent_id) if agent_id else None

        if rep_id:
            _active_calls[ctm_call_id]["rep_id"] = rep_id
            if agent_name:
                _active_calls[ctm_call_id]["rep_display_name"] = agent_name
            await coach_manager.send_to_rep(rep_id, {
                "type": "call_started",
                "ctm_call_id": ctm_call_id,
                "caller_number": caller_number,
                "lead": lead_info,
                "started_at": started_at,
            })
            asyncio.create_task(_poll_ctm_transcript_live(ctm_call_id, rep_id))
            asyncio.create_task(_start_realtime_session(ctm_call_id, rep_id))
            logger.info(f"[LiveCoach] Call {ctm_call_id} routed to rep {rep_id} (agent {agent_id}) on attempt {attempt + 1}")
            return

        logger.debug(f"[LiveCoach] Call {ctm_call_id} agent not resolved yet (attempt {attempt + 1}), retrying...")

    logger.debug(f"[LiveCoach] Call {ctm_call_id} agent unresolved after 3 attempts — poller will handle")


async def _fetch_ctm_call_agent_id(ctm_call_id: str) -> tuple[Optional[str], str]:
    """Fetch a call record from CTM API and return (agent_id, agent_display_name)."""
    try:
        async with httpx.AsyncClient(timeout=15) as client:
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
async def webhook_transcription(request: Request):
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

        # Resolve rep: try agent_id from call record first, then active_calls
        ctm_agent_id = call_data.get("agent_id")
        if not ctm_agent_id and isinstance(call_data.get("agent"), dict):
            ctm_agent_id = call_data["agent"].get("id")

        rep_id = _agent_to_rep.get(ctm_agent_id) if ctm_agent_id else None
        if not rep_id:
            rep_id = _active_calls.get(ctm_call_id, {}).get("rep_id")

        if not rep_id:
            logger.info(f"[LiveCoach] No connected rep for call {ctm_call_id} (agent {ctm_agent_id}) — skipping coaching")
            return {"status": "ok", "skipped": "no_connected_rep"}

        # Notify rep that transcription is in progress
        await coach_manager.send_to_rep(rep_id, {
            "type": "processing_transcript",
            "ctm_call_id": ctm_call_id,
            "message": "Transcribing call... coaching card coming shortly.",
        })

        asyncio.create_task(
            _transcribe_and_coach_recording(ctm_call_id, rep_id, call_data)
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
        raw_speaker = payload.get("speaker", payload.get("who", payload.get("role", "unknown"))).lower()
        speaker_map = {"customer": "caller", "callee": "caller", "rep": "agent", "employee": "agent"}
        speaker = speaker_map.get(raw_speaker, raw_speaker)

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

        rep_id = call_state.get("rep_id")

        async def _send(msg: Dict[str, Any]):
            if rep_id:
                await coach_manager.send_to_rep(rep_id, msg)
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
        await coach_manager.send_to_rep(rep_id, {
            "type": "transcript_ready",
            "ctm_call_id": ctm_call_id,
            "segments": segments,
            "full_text": full_text,
            "direction": call_data.get("direction", "inbound"),
            "talk_time": call_data.get("talk_time", 0),
        })

        # Generate post-call coaching
        lead_info = _lookup_lead(call_data.get("caller_number", ""))
        coaching = await _generate_coaching(transcript_segments=segments, lead_info=lead_info)

        if coaching:
            await coach_manager.send_to_rep(rep_id, {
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
async def webhook_call_end(request: Request):
    """CTM fires this when the call hangs up."""
    try:
        payload = await _parse_ctm_payload(request)
        ctm_call_id = str(payload.get("id", ""))
        duration = payload.get("duration", 0)

        call_state = _active_calls.pop(ctm_call_id, {})
        rep_id = call_state.get("rep_id")
        asyncio.create_task(_stop_realtime_session(ctm_call_id))

        event = {
            "type": "call_ended",
            "ctm_call_id": ctm_call_id,
            "duration_seconds": int(duration),
            "total_segments": len(call_state.get("transcript_segments", [])),
        }

        if rep_id:
            await coach_manager.send_to_rep(rep_id, event)
        else:
            logger.debug(f"[LiveCoach] Call {ctm_call_id} ended with no matched rep — not broadcasting")

        logger.info(f"[LiveCoach] Call ended: {ctm_call_id} ({duration}s)")
        return {"status": "ok"}

    except Exception as e:
        logger.error(f"[LiveCoach] call-end error: {e}")
        return {"status": "error", "message": str(e)}


# ─── Status Endpoint ──────────────────────────────────────────────────────────


@router.get("/status")
async def live_coach_status():
    """Health check — shows active reps and calls."""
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
