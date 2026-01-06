"""
ElevenLabs Media Stream Handler.

Bridges Twilio Media Streams to a hybrid AI system:
- OpenAI Whisper for speech-to-text
- GPT-4 for conversation intelligence
- ElevenLabs for high-quality voice synthesis

This provides more natural, human-like voice quality compared to
OpenAI's built-in TTS.
"""

import asyncio
import json
import base64
import io
from typing import Optional, Dict, Any, Callable, List
from datetime import datetime

import httpx
from openai import AsyncOpenAI
from elevenlabs import ElevenLabs
from loguru import logger

from app.core.config import settings


class ElevenLabsMediaHandler:
    """
    Handles bridging between Twilio Media Streams and AI services.

    Uses:
    - OpenAI Whisper for speech-to-text
    - GPT-4 for generating responses
    - ElevenLabs for text-to-speech
    """

    def __init__(
        self,
        openai_api_key: Optional[str] = None,
        elevenlabs_api_key: Optional[str] = None,
        on_transcript_update: Optional[Callable[[str, str], None]] = None,
        on_call_end: Optional[Callable[[Dict[str, Any]], None]] = None,
    ):
        self._openai_key = openai_api_key or settings.OPENAI_API_KEY
        self._elevenlabs_key = elevenlabs_api_key or settings.ELEVENLABS_API_KEY
        self._on_transcript_update = on_transcript_update
        self._on_call_end = on_call_end

        self._openai_client: Optional[AsyncOpenAI] = None
        self._elevenlabs_client: Optional[ElevenLabs] = None

        self._twilio_ws = None
        self._stream_sid: Optional[str] = None
        self._call_sid: Optional[str] = None

        self._transcript: List[Dict] = []
        self._conversation_history: List[Dict] = []
        self._is_connected = False
        self._ai_speaking = False

        # Audio buffer for accumulating caller speech
        self._audio_buffer: List[bytes] = []
        self._silence_frames = 0
        self._speech_detected = False

        # Voice settings
        self._voice_id = settings.ELEVENLABS_VOICE_ID
        self._system_prompt = ""
        self._first_message = ""

        # Collected call data for Google Sheets
        self._collected_data: Dict[str, str] = {
            'caller_name': '',
            'self_or_loved_one': '',
            'substance': '',
            'insurance_type': '',
            'holder_first_name': '',
            'holder_last_name': '',
            'insurance_company': '',
            'member_id': '',
            'dob': '',
        }
        self._caller_phone = ""
        self._sheet_id = "15j-j_OhfL7WngEwMvHZHq8NVL4jbknGU-Hb6BkdjgCU"

        # Transfer handling
        self._transfer_requested = False
        self._transfer_hold_seconds = 120  # 2 minutes hold time

        # Flag to prevent duplicate sheet writes
        self._data_saved = False

    async def handle_twilio_connection(
        self,
        twilio_websocket,
        assistant_config: Dict[str, Any],
    ):
        """Handle incoming Twilio Media Stream WebSocket connection."""
        self._twilio_ws = twilio_websocket
        logger.info("Twilio WebSocket connected (ElevenLabs handler)")

        try:
            # Initialize clients
            self._openai_client = AsyncOpenAI(api_key=self._openai_key)
            self._elevenlabs_client = ElevenLabs(api_key=self._elevenlabs_key)

            # Store config
            self._system_prompt = assistant_config.get("system_prompt", "You are a helpful assistant.")
            self._first_message = assistant_config.get("first_message", "")
            self._voice_id = assistant_config.get("elevenlabs_voice_id", settings.ELEVENLABS_VOICE_ID)

            # Initialize conversation with system prompt
            self._conversation_history = [
                {"role": "system", "content": self._system_prompt}
            ]

            self._is_connected = True
            logger.info("ElevenLabs handler initialized")

            # Start listening to Twilio
            await self._listen_to_twilio()

        except Exception as e:
            logger.error(f"Error in ElevenLabs handler: {e}")
            raise

        finally:
            await self._cleanup()

    async def _listen_to_twilio(self):
        """Listen for messages from Twilio."""
        try:
            while True:
                message = await self._twilio_ws.receive_text()
                data = json.loads(message)
                event_type = data.get("event")

                if event_type == "start":
                    start_data = data.get("start", {})
                    self._stream_sid = start_data.get("streamSid")
                    self._call_sid = start_data.get("callSid")

                    # Capture phone number from custom parameters
                    # For outbound calls: to_phone is the person being called
                    custom_params = start_data.get("customParameters", {})
                    self._caller_phone = custom_params.get("to_phone", "") or custom_params.get("from_phone", "")

                    logger.info(f"Twilio stream started: {self._stream_sid}, phone: {self._caller_phone}")

                    # Send first message immediately and add to conversation history
                    if self._first_message:
                        await self._speak(self._first_message)
                        # Add to conversation history so GPT-4 knows what was said
                        self._conversation_history.append({
                            "role": "assistant",
                            "content": self._first_message
                        })
                        self._add_to_transcript("assistant", self._first_message)

                elif event_type == "media":
                    # Audio from caller - process even if AI is speaking to detect interruptions
                    if self._is_connected:
                        payload = data.get("media", {}).get("payload")
                        if payload:
                            await self._process_caller_audio(payload)

                elif event_type == "stop":
                    logger.info("Twilio stream stopped")
                    break

                elif event_type == "mark":
                    mark_name = data.get("mark", {}).get("name")
                    if mark_name == "speech_done":
                        self._ai_speaking = False
                        logger.debug("AI finished speaking (mark received)")

        except Exception as e:
            logger.info(f"Twilio WebSocket closed: {e}")

    async def _process_caller_audio(self, audio_base64: str):
        """
        Process incoming audio from caller.

        Accumulates audio and detects speech end using silence detection.
        """
        import audioop

        # Decode audio
        audio_bytes = base64.b64decode(audio_base64)

        # Convert ulaw to linear PCM for proper energy detection
        try:
            pcm_data = audioop.ulaw2lin(audio_bytes, 2)
            # Get RMS (root mean square) energy level
            energy = audioop.rms(pcm_data, 2)
        except Exception:
            energy = 0

        # Threshold for speech detection (adjust based on testing)
        # Background noise/conversations: 800-1500, direct speech into phone: 2000+
        # Set threshold high enough to filter out background noise
        speech_threshold = 1800

        if energy > speech_threshold:
            # If AI is speaking and user starts talking, interrupt immediately
            # Any detected speech should stop the AI
            if self._ai_speaking and not self._speech_detected:
                logger.info(f"User interrupting AI (energy: {energy}) - stopping playback")
                await self._stop_ai_speech()

            self._speech_detected = True
            self._silence_frames = 0
            self._audio_buffer.append(audio_bytes)
            logger.debug(f"Speech detected, energy: {energy}")
        else:
            if self._speech_detected:
                self._silence_frames += 1
                self._audio_buffer.append(audio_bytes)

                # After ~1.5 seconds of silence, process the speech
                # Twilio sends ~50 packets per second, so 75 frames = 1.5s
                if self._silence_frames > 75:
                    logger.info(f"Silence detected after {self._silence_frames} frames, processing speech")
                    await self._process_speech()
                    self._speech_detected = False
                    self._silence_frames = 0

    async def _process_speech(self):
        """Process accumulated speech buffer through Whisper and generate response."""
        if not self._audio_buffer:
            return

        logger.info(f"Processing speech: {len(self._audio_buffer)} frames")

        try:
            # Combine audio buffer
            combined_audio = b''.join(self._audio_buffer)
            self._audio_buffer = []

            # Convert ulaw to wav for Whisper
            wav_audio = self._ulaw_to_wav(combined_audio)

            # Transcribe with Whisper
            transcript = await self._transcribe_audio(wav_audio)

            if transcript and transcript.strip():
                logger.info(f"User said: {transcript}")

                # Update transcript
                self._add_to_transcript("user", transcript)
                if self._on_transcript_update:
                    self._on_transcript_update("user", transcript)

                # Generate AI response
                response = await self._generate_response(transcript)

                if response:
                    logger.info(f"AI response: {response[:100]}...")

                    # Check for transfer command
                    if "TRANSFER_NOW" in response:
                        # Remove the command from spoken text
                        spoken_text = response.replace("TRANSFER_NOW", "").strip()

                        # Update transcript with the spoken part only
                        if spoken_text:
                            self._add_to_transcript("assistant", spoken_text)
                            if self._on_transcript_update:
                                self._on_transcript_update("assistant", spoken_text)
                            await self._speak(spoken_text)

                        # Handle transfer sequence
                        await self._handle_transfer_sequence()
                    elif "SAVE_NO_CALLBACK" in response:
                        # State/Medicaid or No Insurance - save and mark as no callback needed
                        spoken_text = response.replace("SAVE_NO_CALLBACK", "").strip()

                        if spoken_text:
                            self._add_to_transcript("assistant", spoken_text)
                            if self._on_transcript_update:
                                self._on_transcript_update("assistant", spoken_text)
                            await self._speak(spoken_text)

                        logger.info("=== SAVE_NO_CALLBACK - No callback needed ===")
                        await self._save_to_google_sheet(status="No Callback")
                    elif "SAVE_CALLBACK" in response:
                        # Don't know insurance - save and mark for callback
                        spoken_text = response.replace("SAVE_CALLBACK", "").strip()

                        if spoken_text:
                            self._add_to_transcript("assistant", spoken_text)
                            if self._on_transcript_update:
                                self._on_transcript_update("assistant", spoken_text)
                            await self._speak(spoken_text)

                        logger.info("=== SAVE_CALLBACK - Queue for callback ===")
                        await self._save_to_google_sheet(status="Callback")
                    else:
                        # Normal response
                        self._add_to_transcript("assistant", response)
                        if self._on_transcript_update:
                            self._on_transcript_update("assistant", response)

                        # Speak the response
                        await self._speak(response)

        except Exception as e:
            logger.error(f"Error processing speech: {e}")

    def _ulaw_to_wav(self, ulaw_data: bytes) -> bytes:
        """Convert G.711 ulaw audio to WAV format for Whisper."""
        import struct
        import audioop

        # Convert ulaw to linear PCM
        pcm_data = audioop.ulaw2lin(ulaw_data, 2)

        # Create WAV header
        sample_rate = 8000
        num_channels = 1
        bits_per_sample = 16

        wav_header = struct.pack(
            '<4sI4s4sIHHIIHH4sI',
            b'RIFF',
            36 + len(pcm_data),
            b'WAVE',
            b'fmt ',
            16,  # PCM format size
            1,   # Audio format (PCM)
            num_channels,
            sample_rate,
            sample_rate * num_channels * bits_per_sample // 8,
            num_channels * bits_per_sample // 8,
            bits_per_sample,
            b'data',
            len(pcm_data)
        )

        return wav_header + pcm_data

    async def _transcribe_audio(self, wav_audio: bytes) -> str:
        """Transcribe audio using OpenAI Whisper."""
        try:
            # Create a file-like object
            audio_file = io.BytesIO(wav_audio)
            audio_file.name = "audio.wav"

            response = await self._openai_client.audio.transcriptions.create(
                model="whisper-1",
                file=audio_file,
                language="en"
            )

            return response.text

        except Exception as e:
            logger.error(f"Whisper transcription error: {e}")
            return ""

    async def _generate_response(self, user_message: str) -> str:
        """Generate AI response using GPT-4 and extract data."""
        try:
            # Add user message to history
            self._conversation_history.append({
                "role": "user",
                "content": user_message
            })

            # Add data extraction instruction to system message
            extraction_prompt = """
After your spoken response, output a JSON block with any NEW data collected in this exchange.
Format: {"field": "value"}
Fields: caller_name, self_or_loved_one, substance, insurance_type, holder_first_name, holder_last_name, insurance_company, member_id, dob
Only include fields that were just provided. Example response format:
"Hi John, nice to meet you."
{"caller_name": "John"}
"""
            messages_with_extraction = self._conversation_history.copy()
            messages_with_extraction[0]["content"] += extraction_prompt

            # Generate response - use gpt-4o-mini for faster responses
            response = await self._openai_client.chat.completions.create(
                model="gpt-4o-mini",
                messages=messages_with_extraction,
                max_tokens=250,
                temperature=0.7
            )

            full_response = response.choices[0].message.content

            # Parse out JSON data if present
            spoken_response = full_response
            if "{" in full_response and "}" in full_response:
                try:
                    # Find JSON block
                    json_start = full_response.rfind("{")
                    json_end = full_response.rfind("}") + 1
                    json_str = full_response[json_start:json_end]

                    # Extract spoken part (before JSON)
                    spoken_response = full_response[:json_start].strip()
                    if not spoken_response:
                        spoken_response = full_response[json_end:].strip()

                    # Parse and store data
                    import json
                    extracted = json.loads(json_str)
                    for key, value in extracted.items():
                        if key in self._collected_data and value:
                            self._collected_data[key] = value
                            logger.info(f"Collected {key}: {value}")
                except (json.JSONDecodeError, Exception) as e:
                    logger.debug(f"No JSON data extracted: {e}")
                    spoken_response = full_response

            # Clean up spoken response
            spoken_response = spoken_response.strip().strip('"').strip()

            # Add to history (just the spoken part)
            self._conversation_history.append({
                "role": "assistant",
                "content": spoken_response
            })

            return spoken_response

        except Exception as e:
            logger.error(f"GPT-4 response error: {e}")
            return "I'm sorry, I didn't catch that. Could you please repeat?"

    async def _speak(self, text: str):
        """Convert text to speech using ElevenLabs and send to Twilio."""
        self._ai_speaking = True

        try:
            logger.info(f"Generating ElevenLabs speech: {text[:50]}...")

            # Generate audio with ElevenLabs
            # Use the streaming API for lower latency
            audio_stream = self._elevenlabs_client.text_to_speech.convert(
                voice_id=self._voice_id,
                text=text,
                model_id="eleven_turbo_v2_5",  # Fast, low latency model
                output_format="ulaw_8000",  # Twilio-compatible format
            )

            # Send audio chunks to Twilio
            for chunk in audio_stream:
                if chunk and self._stream_sid:
                    # ElevenLabs returns raw audio, encode to base64
                    audio_base64 = base64.b64encode(chunk).decode('utf-8')

                    message = {
                        "event": "media",
                        "streamSid": self._stream_sid,
                        "media": {
                            "payload": audio_base64,
                        }
                    }

                    await self._twilio_ws.send_text(json.dumps(message))

            # Send mark to know when speech is done
            mark_message = {
                "event": "mark",
                "streamSid": self._stream_sid,
                "mark": {
                    "name": "speech_done"
                }
            }
            await self._twilio_ws.send_text(json.dumps(mark_message))

            logger.info("ElevenLabs speech sent to Twilio")

        except Exception as e:
            logger.error(f"ElevenLabs TTS error: {e}")
            self._ai_speaking = False

    async def _stop_ai_speech(self):
        """Stop AI speech playback when user interrupts."""
        self._ai_speaking = False

        # Send clear event to Twilio to stop audio playback
        if self._twilio_ws and self._stream_sid:
            clear_message = {
                "event": "clear",
                "streamSid": self._stream_sid,
            }
            await self._twilio_ws.send_text(json.dumps(clear_message))
            logger.info("Cleared Twilio audio buffer (user interrupted)")

    async def _handle_transfer_sequence(self):
        """
        Handle the transfer sequence:
        1. Play hold message
        2. Wait for 2 minutes (simulating transfer attempt)
        3. Come back with callback message
        4. Save data to Google Sheet
        """
        self._transfer_requested = True
        logger.info("=== TRANSFER SEQUENCE STARTED ===")

        # Play initial hold message
        hold_message = "Please hold while I connect you with a verification specialist."
        await self._speak(hold_message)
        self._add_to_transcript("assistant", hold_message)

        # Wait a few seconds, then play hold music message periodically
        # In production, you'd actually attempt to transfer to a live agent here
        # For now, we'll simulate the hold period
        hold_interval = 30  # Play hold message every 30 seconds
        total_wait = 0

        while total_wait < self._transfer_hold_seconds:
            await asyncio.sleep(hold_interval)
            total_wait += hold_interval

            if total_wait < self._transfer_hold_seconds:
                # Play intermittent hold message
                interim_message = "Thank you for holding. We're still working on connecting you."
                await self._speak(interim_message)
                logger.info(f"Hold: {total_wait}s of {self._transfer_hold_seconds}s")

        # After hold period expires, deliver callback message
        caller_name = self._collected_data.get('caller_name', '')
        name_part = f", {caller_name}" if caller_name else ""

        callback_message = (
            f"Thank you for your patience{name_part}. "
            "All of our verification specialists are currently helping other callers. "
            "We have all of your information and a representative will call you back "
            "within the next 15 to 30 minutes to complete the verification. "
            "Thank you for calling and we look forward to speaking with you soon. Goodbye."
        )

        await self._speak(callback_message)
        self._add_to_transcript("assistant", callback_message)

        logger.info("=== TRANSFER SEQUENCE COMPLETE - CALLBACK SCHEDULED ===")

        # Save data to Google Sheet with callback status
        await self._save_to_google_sheet()

    def _add_to_transcript(self, speaker: str, text: str):
        """Add to running transcript."""
        if text.strip():
            self._transcript.append({
                "speaker": speaker,
                "text": text,
                "timestamp": datetime.utcnow().isoformat(),
            })

    def get_full_transcript(self) -> str:
        """Get full transcript as formatted text."""
        lines = []
        for entry in self._transcript:
            speaker = "Customer" if entry["speaker"] == "user" else "AI Agent"
            lines.append(f"{speaker}: {entry['text']}")
        return "\n".join(lines)

    async def _cleanup(self):
        """Clean up connections and save data to Google Sheet."""
        self._is_connected = False

        # Save collected data to Google Sheet
        await self._save_to_google_sheet()

        if self._on_call_end:
            self._on_call_end({
                "call_sid": self._call_sid,
                "stream_sid": self._stream_sid,
                "transcript": self._transcript,
                "full_text": self.get_full_transcript(),
                "collected_data": self._collected_data,
            })

    async def _extract_data_from_transcript(self):
        """Use GPT-4 to extract structured data from the transcript."""
        try:
            transcript = self.get_full_transcript()
            if not transcript:
                return

            extraction_prompt = """Extract the following information from this call transcript. Return ONLY a JSON object with these fields (use empty string if not found):

{
    "caller_name": "full name of the caller",
    "self_or_loved_one": "Self or Loved One",
    "substance": "what they're struggling with (alcohol, drugs, etc)",
    "insurance_type": "Private, State/Medicaid, or None",
    "holder_first_name": "insurance holder's first name",
    "holder_last_name": "insurance holder's last name",
    "insurance_company": "name of insurance company",
    "member_id": "insurance member ID number",
    "dob": "date of birth of policy holder"
}

Transcript:
""" + transcript

            response = await self._openai_client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[{"role": "user", "content": extraction_prompt}],
                max_tokens=300,
                temperature=0
            )

            result = response.choices[0].message.content
            logger.info(f"Extraction result: {result}")

            # Parse JSON from response
            import json as json_module
            # Find JSON in response
            if "{" in result and "}" in result:
                json_start = result.find("{")
                json_end = result.rfind("}") + 1
                json_str = result[json_start:json_end]
                extracted = json_module.loads(json_str)

                # Update collected data
                for key, value in extracted.items():
                    if key in self._collected_data and value:
                        self._collected_data[key] = value
                        logger.info(f"Extracted {key}: {value}")

        except Exception as e:
            logger.error(f"Error extracting data from transcript: {e}")

    async def _save_to_google_sheet(self, status: str = "Callback Needed"):
        """Save collected call data to Google Sheet.

        Args:
            status: The status to save. Options:
                - "Callback Needed" (default) - for transfers where no one picked up
                - "Callback" - for "I don't know" insurance responses
                - "No Callback" - for state/medicaid or no insurance
        """
        # Prevent duplicate writes
        if self._data_saved:
            logger.info("Data already saved to Google Sheet, skipping duplicate write")
            return

        # First extract data from transcript if not already collected
        await self._extract_data_from_transcript()

        call_data = {
            'timestamp': datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            'phone': self._caller_phone,
            'caller_name': self._collected_data.get('caller_name', ''),
            'self_or_loved_one': self._collected_data.get('self_or_loved_one', ''),
            'substance': self._collected_data.get('substance', ''),
            'insurance_type': self._collected_data.get('insurance_type', ''),
            'holder_first_name': self._collected_data.get('holder_first_name', ''),
            'holder_last_name': self._collected_data.get('holder_last_name', ''),
            'insurance_company': self._collected_data.get('insurance_company', ''),
            'member_id': self._collected_data.get('member_id', ''),
            'dob': self._collected_data.get('dob', ''),
            'status': status,
        }

        # Log the collected data (always)
        logger.info(f"=== CALL DATA COLLECTED ===")
        for key, value in call_data.items():
            if value:
                logger.info(f"  {key}: {value}")
        logger.info(f"===========================")

        # Try to save to Google Sheet if credentials are available
        try:
            from app.services.google_sheets_service import get_sheets_service

            sheets_service = get_sheets_service()
            sheets_service.append_call_data(
                sheet_id=self._sheet_id,
                sheet_name="Sheet1",
                call_data=call_data,
            )
            self._data_saved = True
            logger.info(f"Saved call data to Google Sheet")

        except Exception as e:
            logger.warning(f"Could not save to Google Sheet (credentials may not be set up): {e}")
