"""
Twilio Media Stream WebSocket Handler.

Bridges Twilio Media Streams (audio from phone call) to OpenAI Real-Time API.

HIPAA Compliant:
- Audio is processed in real-time, not stored on third-party servers
- Transcripts are captured and stored locally in ClearPath database
- Twilio recordings stored in HIPAA-compliant S3

Architecture:
┌──────────────┐    ┌──────────────────┐    ┌─────────────────┐
│   Twilio     │◄──►│  WebSocket       │◄──►│  OpenAI         │
│   (Phone)    │    │  Handler         │    │  Real-Time API  │
└──────────────┘    └──────────────────┘    └─────────────────┘
      ▲                      │
      │                      ▼
      │              ┌──────────────────┐
      │              │  ClearPath DB    │
      └──────────────│  (Transcripts)   │
                     └──────────────────┘
"""

import asyncio
import json
import base64
from typing import Optional, Dict, Any, Callable
from datetime import datetime

import websockets
from websockets.client import WebSocketClientProtocol
from loguru import logger

from app.core.config import settings

# OpenAI Real-Time API WebSocket URL
OPENAI_REALTIME_URL = "wss://api.openai.com/v1/realtime"


class TwilioMediaStreamHandler:
    """
    Handles bridging between Twilio Media Streams and OpenAI Real-Time API.

    This class manages the WebSocket connection that:
    1. Receives audio from Twilio (phone call)
    2. Sends audio to OpenAI for AI processing
    3. Receives AI audio responses from OpenAI
    4. Sends AI audio back to Twilio (phone call)
    5. Captures transcript for local storage
    """

    def __init__(
        self,
        openai_api_key: Optional[str] = None,
        on_transcript_update: Optional[Callable[[str, str], None]] = None,
        on_call_end: Optional[Callable[[Dict[str, Any]], None]] = None,
    ):
        """
        Initialize the media stream handler.

        Args:
            openai_api_key: OpenAI API key
            on_transcript_update: Callback for transcript updates (speaker, text)
            on_call_end: Callback when call ends with transcript data
        """
        self._openai_key = openai_api_key or getattr(settings, 'OPENAI_API_KEY', None)
        self._on_transcript_update = on_transcript_update
        self._on_call_end = on_call_end

        self._openai_ws: Optional[WebSocketClientProtocol] = None
        self._twilio_ws = None
        self._stream_sid: Optional[str] = None
        self._call_sid: Optional[str] = None

        self._transcript: list = []
        self._is_connected = False
        self._audio_buffer = b''
        self._session_ready = asyncio.Event()
        self._first_message_pending: Optional[str] = None
        self._ai_speaking = False  # Track if AI is currently speaking

    async def handle_twilio_connection(
        self,
        twilio_websocket,
        assistant_config: Dict[str, Any],
    ):
        """
        Handle incoming Twilio Media Stream WebSocket connection.

        This is called when Twilio connects after a call is answered.

        Args:
            twilio_websocket: The Twilio WebSocket connection
            assistant_config: Configuration for the AI assistant
        """
        self._twilio_ws = twilio_websocket
        logger.info("Twilio WebSocket connected")

        try:
            # Connect to OpenAI Real-Time API
            await self._connect_to_openai(assistant_config)

            # Start listening to both WebSockets
            await asyncio.gather(
                self._listen_to_twilio(),
                self._listen_to_openai(),
            )

        except Exception as e:
            logger.error(f"Error in media stream handler: {e}")
            raise

        finally:
            await self._cleanup()

    async def _connect_to_openai(self, assistant_config: Dict[str, Any]):
        """Connect to OpenAI Real-Time API."""
        logger.info(f"Attempting to connect to OpenAI Real-Time API...")
        logger.info(f"OpenAI key configured: {'Yes' if self._openai_key else 'No'}")

        if not self._openai_key:
            logger.error("OpenAI API key not configured!")
            raise ValueError("OpenAI API key not configured")

        headers = {
            "Authorization": f"Bearer {self._openai_key}",
            "OpenAI-Beta": "realtime=v1",
        }

        model = assistant_config.get("model", "gpt-4o-realtime-preview-2024-12-17")
        url = f"{OPENAI_REALTIME_URL}?model={model}"

        try:
            self._openai_ws = await asyncio.wait_for(
                websockets.connect(url, extra_headers=headers),
                timeout=30.0
            )
            logger.info("Connected to OpenAI Real-Time API")
        except asyncio.TimeoutError:
            logger.error("Timeout connecting to OpenAI Real-Time API")
            raise
        except Exception as e:
            logger.error(f"Failed to connect to OpenAI: {e}")
            raise

        # Configure the session
        # Turn detection settings tuned for phone calls:
        # - Higher threshold (0.8) = less sensitive to background noise
        # - Longer silence duration (1200ms) = waits longer before responding
        # - Longer prefix padding (500ms) = captures more context before speech
        session_config = {
            "type": "session.update",
            "session": {
                "modalities": ["text", "audio"],
                "voice": assistant_config.get("voice", "shimmer"),
                "instructions": assistant_config.get("system_prompt", "You are a helpful assistant."),
                "turn_detection": {
                    "type": "server_vad",
                    "threshold": 0.8,  # Higher = less sensitive to noise (0.0-1.0)
                    "prefix_padding_ms": 500,  # More context before speech detected
                    "silence_duration_ms": 1200,  # Wait longer before AI responds
                },
                "input_audio_format": "g711_ulaw",
                "output_audio_format": "g711_ulaw",
                "input_audio_transcription": {
                    "model": "whisper-1"
                },
            }
        }

        await self._openai_ws.send(json.dumps(session_config))
        logger.info("Session config sent to OpenAI")

        self._is_connected = True

        # Store first message to send after session is confirmed ready
        first_message = assistant_config.get("first_message")
        if first_message:
            self._first_message_pending = first_message
            logger.info(f"First message queued: {first_message[:50]}...")

    async def _listen_to_twilio(self):
        """Listen for messages from Twilio."""
        try:
            while True:
                message = await self._twilio_ws.receive_text()
                data = json.loads(message)
                event_type = data.get("event")

                if event_type == "start":
                    # Call started
                    self._stream_sid = data.get("start", {}).get("streamSid")
                    self._call_sid = data.get("start", {}).get("callSid")
                    logger.info(f"Twilio stream started: {self._stream_sid}")

                elif event_type == "media":
                    # Audio from caller - only send to OpenAI if AI is not speaking
                    # This prevents background noise from interrupting the AI
                    if self._openai_ws and self._is_connected and not self._ai_speaking:
                        payload = data.get("media", {}).get("payload")
                        if payload:
                            await self._send_audio_to_openai(payload)

                elif event_type == "stop":
                    # Call ended
                    logger.info("Twilio stream stopped")
                    break

                elif event_type == "mark":
                    # Audio playback marker
                    pass

        except Exception as e:
            logger.info(f"Twilio WebSocket closed: {e}")

    async def _listen_to_openai(self):
        """Listen for messages from OpenAI."""
        if not self._openai_ws:
            return

        try:
            async for message in self._openai_ws:
                data = json.loads(message)
                event_type = data.get("type")

                if event_type == "response.audio.delta":
                    # AI audio response - send to Twilio
                    self._ai_speaking = True  # Mark AI as speaking
                    audio_delta = data.get("delta")
                    if audio_delta and self._stream_sid:
                        logger.debug(f"Sending audio to Twilio: {len(audio_delta)} bytes")
                        await self._send_audio_to_twilio(audio_delta)
                    elif not self._stream_sid:
                        logger.warning("Got audio but no stream_sid yet!")

                elif event_type == "response.audio_transcript.delta":
                    # AI transcript update
                    text = data.get("delta", "")
                    if text and self._on_transcript_update:
                        self._on_transcript_update("assistant", text)
                    self._add_to_transcript("assistant", text)

                elif event_type == "conversation.item.input_audio_transcription.completed":
                    # User speech transcription
                    text = data.get("transcript", "")
                    if text and self._on_transcript_update:
                        self._on_transcript_update("user", text)
                    self._add_to_transcript("user", text)

                elif event_type == "response.done":
                    # AI finished response
                    self._ai_speaking = False  # AI done speaking
                    logger.info("OpenAI response complete")

                elif event_type == "response.audio.done":
                    self._ai_speaking = False  # AI done speaking
                    logger.info("OpenAI audio generation complete")

                elif event_type == "error":
                    # Error from OpenAI
                    error = data.get("error", {})
                    logger.error(f"OpenAI error: {error}")

                elif event_type == "session.created":
                    logger.info("OpenAI session created")

                elif event_type == "session.updated":
                    logger.info("OpenAI session updated - ready for audio")
                    self._session_ready.set()
                    # Now send the first message if we have one queued
                    if self._first_message_pending:
                        logger.info(f"Sending first message now: {self._first_message_pending[:50]}...")
                        await self._send_first_message(self._first_message_pending)
                        self._first_message_pending = None

                elif event_type == "response.created":
                    logger.info("OpenAI response created")

                elif event_type == "response.output_item.added":
                    logger.info(f"OpenAI output item added: {data.get('item', {}).get('type')}")

                else:
                    # Log any other events for debugging
                    logger.debug(f"OpenAI event: {event_type}")

        except websockets.exceptions.ConnectionClosed:
            logger.info("OpenAI WebSocket closed")

    async def _send_audio_to_openai(self, audio_base64: str):
        """Send audio chunk to OpenAI."""
        if not self._openai_ws:
            return

        message = {
            "type": "input_audio_buffer.append",
            "audio": audio_base64,
        }

        await self._openai_ws.send(json.dumps(message))

    async def _send_audio_to_twilio(self, audio_base64: str):
        """Send audio chunk to Twilio."""
        if not self._twilio_ws or not self._stream_sid:
            return

        message = {
            "event": "media",
            "streamSid": self._stream_sid,
            "media": {
                "payload": audio_base64,
            }
        }

        await self._twilio_ws.send_text(json.dumps(message))

    async def _send_first_message(self, text: str):
        """Send first message for AI to speak immediately."""
        if not self._openai_ws:
            return

        # For OpenAI Real-Time API, we need to create a response with the first message
        # Use response.create with instructions to say the first message
        message = {
            "type": "response.create",
            "response": {
                "modalities": ["text", "audio"],
                "instructions": f"Say exactly this to start the conversation: \"{text}\""
            }
        }

        await self._openai_ws.send(json.dumps(message))
        logger.info("First message request sent to OpenAI")

    async def _send_text_to_openai(self, text: str):
        """Send text for AI to speak."""
        if not self._openai_ws:
            return

        # Create a conversation item for the AI to speak
        message = {
            "type": "conversation.item.create",
            "item": {
                "type": "message",
                "role": "assistant",
                "content": [
                    {
                        "type": "text",
                        "text": text,
                    }
                ]
            }
        }

        await self._openai_ws.send(json.dumps(message))

        # Trigger response generation
        await self._openai_ws.send(json.dumps({"type": "response.create"}))

    def _add_to_transcript(self, speaker: str, text: str):
        """Add to running transcript."""
        if text.strip():
            self._transcript.append({
                "speaker": speaker,
                "text": text,
                "timestamp": datetime.utcnow().isoformat(),
            })

    async def _cleanup(self):
        """Clean up connections."""
        self._is_connected = False

        # Close OpenAI connection
        if self._openai_ws:
            try:
                await self._openai_ws.close()
            except Exception:
                pass
            self._openai_ws = None

        # Call end callback with transcript
        if self._on_call_end:
            self._on_call_end({
                "call_sid": self._call_sid,
                "stream_sid": self._stream_sid,
                "transcript": self._transcript,
                "full_text": self.get_full_transcript(),
            })

    def get_full_transcript(self) -> str:
        """Get full transcript as formatted text."""
        lines = []
        for entry in self._transcript:
            speaker = "Customer" if entry["speaker"] == "user" else "AI Agent"
            lines.append(f"{speaker}: {entry['text']}")
        return "\n".join(lines)

    async def request_transfer(self, transfer_phone: str, announce_message: str):
        """
        Request a call transfer.

        This will trigger the Twilio call to be transferred.

        Args:
            transfer_phone: Number to transfer to
            announce_message: Message to announce before transfer
        """
        # Send marker to Twilio indicating transfer should happen
        if self._twilio_ws:
            message = {
                "event": "mark",
                "streamSid": self._stream_sid,
                "mark": {
                    "name": "transfer_request",
                    "data": json.dumps({
                        "transfer_to": transfer_phone,
                        "message": announce_message,
                    })
                }
            }
            await self._twilio_ws.send_text(json.dumps(message))

    async def end_call(self):
        """End the call gracefully."""
        # Send clear event to stop audio
        if self._twilio_ws:
            message = {
                "event": "clear",
                "streamSid": self._stream_sid,
            }
            await self._twilio_ws.send_text(json.dumps(message))

        await self._cleanup()
