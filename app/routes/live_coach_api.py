"""
Live Call Coach API

Real-time AI coaching for intake reps during CTM calls.

Flow:
  1. Rep opens /live-coach in browser → connects via WebSocket
  2. CTM fires /live-coach/webhook/call-start → we look up lead, notify rep
  3. CTM fires /live-coach/webhook/transcription → we send to Claude → push coaching card
  4. CTM fires /live-coach/webhook/call-end → session closes

Configure in CTM:
  - Call Start webhook: POST https://api.clarionlabs.ai/live-coach/webhook/call-start
  - Transcription webhook: POST https://api.clarionlabs.ai/live-coach/webhook/transcription
  - Call End webhook: POST https://api.clarionlabs.ai/live-coach/webhook/call-end
"""

import asyncio
import json
from datetime import datetime
from typing import Any, Dict, Optional, Set

import anthropic
from fastapi import APIRouter, Query, Request, WebSocket, WebSocketDisconnect
from jose import JWTError, jwt
from loguru import logger

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.sqlalchemy_models import PowerDialerLead, RepDialerSessionDB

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
            return
        dead: Set[WebSocket] = set()
        for ws in list(self.connections[rep_id]):
            try:
                await ws.send_json(message)
            except Exception:
                dead.add(ws)
        if dead:
            async with self._lock:
                self.connections[rep_id] -= dead

    async def broadcast(self, message: Dict[str, Any]):
        """Send coaching event to all connected reps."""
        for rep_id in list(self.connections.keys()):
            await self.send_to_rep(rep_id, message)

    def active_rep_count(self) -> int:
        return len(self.connections)


coach_manager = LiveCoachWebSocketManager.get_instance()

# ─── CTM queue number → rep_id reverse map ───────────────────────────────────
# Populated on WebSocket connect; used to route webhooks to the right rep.
# e.g. { "+13105551234": 42, "+13105555678": 17 }
_queue_to_rep: Dict[str, int] = {}

# ─── Per-call state ───────────────────────────────────────────────────────────
# ctm_call_id → call state dict (includes rep_id once resolved)
_active_calls: Dict[str, Dict[str, Any]] = {}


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

    # Register this rep's CTM queue number so we can route webhooks to them
    ctm_queue = _get_rep_ctm_queue_number(user_id)
    if ctm_queue:
        _queue_to_rep[ctm_queue] = user_id
        logger.info(f"[LiveCoach] Rep {user_id} registered queue number {ctm_queue}")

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

    try:
        await websocket.send_json({
            "type": "connected",
            "rep_id": user_id,
            "ctm_queue_number": ctm_queue,
        })
        while True:
            raw = await websocket.receive_text()
            try:
                msg = json.loads(raw)
                if msg.get("type") == "ping":
                    await websocket.send_json({"type": "pong"})
            except json.JSONDecodeError:
                pass
    except WebSocketDisconnect:
        pass
    except Exception as e:
        logger.error(f"[LiveCoach] WS error rep {user_id}: {e}")
    finally:
        await coach_manager.disconnect(websocket, user_id)
        # Clean up reverse map entry for this rep
        if ctm_queue and _queue_to_rep.get(ctm_queue) == user_id:
            _queue_to_rep.pop(ctm_queue, None)


# ─── CTM Webhook: Call Start ──────────────────────────────────────────────────


@router.post("/webhook/call-start")
async def webhook_call_start(request: Request):
    """
    CTM fires this at the start of every call on a tracked number.
    We match the caller to a lead and alert all connected reps.
    """
    try:
        payload = await _parse_ctm_payload(request)
        ctm_call_id = str(payload.get("id", ""))
        caller_number = payload.get("caller_number", "")
        tracking_number = payload.get("called_number", payload.get("tracking_number", ""))

        logger.info(f"[LiveCoach] Call start: id={ctm_call_id} caller={caller_number} raw_payload={payload}")

        lead_info = _lookup_lead(caller_number)

        # Resolve which rep owns this tracking number
        rep_id = _resolve_rep_from_tracking_number(tracking_number)

        _active_calls[ctm_call_id] = {
            "caller_number": caller_number,
            "tracking_number": tracking_number,
            "lead_info": lead_info,
            "transcript_segments": [],
            "started_at": datetime.utcnow().isoformat(),
            "segment_count": 0,
            "rep_id": rep_id,
        }

        event = {
            "type": "call_started",
            "ctm_call_id": ctm_call_id,
            "caller_number": caller_number,
            "lead": lead_info,
            "started_at": _active_calls[ctm_call_id]["started_at"],
        }

        if rep_id:
            await coach_manager.send_to_rep(rep_id, event)
            logger.info(f"[LiveCoach] Call {ctm_call_id} routed to rep {rep_id}")
        else:
            # No queue match — broadcast to all (inbound call not via auto-dialer)
            await coach_manager.broadcast(event)
            logger.info(f"[LiveCoach] Call {ctm_call_id} unmatched tracking number '{tracking_number}' — broadcast to all")

        return {"status": "ok"}

    except Exception as e:
        logger.error(f"[LiveCoach] call-start error: {e}")
        return {"status": "error", "message": str(e)}


# ─── CTM Webhook: Transcription ───────────────────────────────────────────────


@router.post("/webhook/transcription")
async def webhook_transcription(request: Request):
    """
    CTM fires this with real-time transcription chunks.
    We forward each chunk to Claude and push a coaching card to reps.

    CTM transcription payload fields:
      - id / call_id: the CTM call ID
      - transcript / text: the transcribed text
      - speaker: "caller" | "agent" | "unknown"
    """
    try:
        payload = await _parse_ctm_payload(request)
        # Log full payload on first real CTM calls so we can verify field names
        logger.info(f"[LiveCoach] Transcription webhook raw_payload={payload}")

        ctm_call_id = str(payload.get("id", payload.get("call_id", payload.get("ctm_id", ""))))
        transcript_text = payload.get("transcript", payload.get("text", payload.get("content", ""))).strip()
        # CTM may use "agent"/"caller" or "rep"/"customer" — normalize to caller/agent
        raw_speaker = payload.get("speaker", payload.get("who", payload.get("role", "unknown"))).lower()
        speaker_map = {"customer": "caller", "callee": "caller", "rep": "agent", "employee": "agent"}
        speaker = speaker_map.get(raw_speaker, raw_speaker)

        if not transcript_text:
            return {"status": "ok", "skipped": "empty"}

        # Get or create call state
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

        # Echo transcript to the rep on this call
        await _send({
            "type": "transcript_chunk",
            "ctm_call_id": ctm_call_id,
            "speaker": speaker,
            "text": transcript_text,
            "timestamp": datetime.utcnow().isoformat(),
        })

        # Coach on every caller segment; on rep segments every 3rd chunk
        # to avoid firing Claude on every word.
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
        logger.error(f"[LiveCoach] transcription webhook error: {e}")
        return {"status": "error", "message": str(e)}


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

        event = {
            "type": "call_ended",
            "ctm_call_id": ctm_call_id,
            "duration_seconds": int(duration),
            "total_segments": len(call_state.get("transcript_segments", [])),
        }

        if rep_id:
            await coach_manager.send_to_rep(rep_id, event)
        else:
            await coach_manager.broadcast(event)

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


def _get_rep_ctm_queue_number(rep_id: int) -> Optional[str]:
    """Look up the CTM queue number assigned to this rep."""
    try:
        with SessionLocal() as db:
            session = (
                db.query(RepDialerSessionDB)
                .filter(RepDialerSessionDB.rep_id == rep_id)
                .first()
            )
            return session.ctm_queue_number if session else None
    except Exception as e:
        logger.warning(f"[LiveCoach] Could not fetch CTM queue for rep {rep_id}: {e}")
        return None


def _resolve_rep_from_tracking_number(tracking_number: str) -> Optional[int]:
    """
    Match a CTM called_number to a rep_id.

    First checks the in-memory map (populated on WebSocket connect).
    Falls back to DB lookup so webhooks work even if the rep isn't connected yet.
    """
    if not tracking_number:
        return None

    # Normalize to digits only for comparison
    digits = "".join(c for c in tracking_number if c.isdigit())

    # Check in-memory map first (fast path)
    for queue_num, rep_id in _queue_to_rep.items():
        q_digits = "".join(c for c in queue_num if c.isdigit())
        if q_digits and q_digits == digits:
            return rep_id

    # Fallback: DB lookup (rep may not have opened the app yet)
    try:
        with SessionLocal() as db:
            sessions = db.query(RepDialerSessionDB).filter(
                RepDialerSessionDB.ctm_queue_number.isnot(None)
            ).all()
            for s in sessions:
                q_digits = "".join(c for c in (s.ctm_queue_number or "") if c.isdigit())
                if q_digits and q_digits == digits:
                    return s.rep_id
    except Exception as e:
        logger.warning(f"[LiveCoach] DB queue number lookup failed: {e}")

    return None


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
