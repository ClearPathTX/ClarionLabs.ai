"""
Twilio + OpenAI Real-Time Voice AI Service for Outbound Calling.

HIPAA Compliant Configuration:
- Twilio HIPAA-eligible products enabled on account
- BAA signed with Twilio
- PHI stored locally in ClearPath database
- Call recordings stored in HIPAA-compliant S3 bucket
- OpenAI used for real-time voice AI (gpt-4o-realtime)

Architecture:
- Twilio provides HIPAA-compliant telephony (phone numbers, call routing)
- OpenAI Real-Time API provides voice AI conversation
- WebSocket connection between Twilio Media Streams and OpenAI
- All transcripts and recordings stored locally for HIPAA compliance

Twilio HIPAA: https://www.twilio.com/en-us/hipaa
OpenAI API: https://platform.openai.com/docs/guides/realtime
"""

import logging
import asyncio
import json
import base64
import re
from datetime import datetime, time, timedelta
from typing import Optional, Dict, Any, List
from pytz import timezone
import httpx
from twilio.rest import Client as TwilioClient
from twilio.twiml.voice_response import VoiceResponse, Connect, Stream

from app.core.config import settings

logger = logging.getLogger(__name__)


class TwilioOpenAIService:
    """
    Service for making AI-powered outbound calls using Twilio + OpenAI.

    HIPAA Compliant:
    - Twilio account must have HIPAA features enabled and BAA signed
    - All PHI (transcripts, recordings) stored locally
    - OpenAI processes audio in real-time but doesn't store PHI
    """

    def __init__(
        self,
        twilio_account_sid: Optional[str] = None,
        twilio_auth_token: Optional[str] = None,
        openai_api_key: Optional[str] = None,
    ):
        """
        Initialize the Twilio + OpenAI service.

        Args:
            twilio_account_sid: Twilio Account SID
            twilio_auth_token: Twilio Auth Token
            openai_api_key: OpenAI API Key
        """
        self._twilio_sid = twilio_account_sid or getattr(settings, 'TWILIO_ACCOUNT_SID', None)
        self._twilio_token = twilio_auth_token or getattr(settings, 'TWILIO_AUTH_TOKEN', None)
        self._openai_key = openai_api_key or getattr(settings, 'OPENAI_API_KEY', None)

        self._twilio_client = None

        if not self._twilio_sid or not self._twilio_token:
            logger.warning("Twilio credentials not configured. Set TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN")
        if not self._openai_key:
            logger.warning("OpenAI API key not configured. Set OPENAI_API_KEY")

    def _get_twilio_client(self) -> TwilioClient:
        """Get or create Twilio client."""
        if self._twilio_client is None:
            if not self._twilio_sid or not self._twilio_token:
                raise ValueError("Twilio credentials not configured")
            self._twilio_client = TwilioClient(self._twilio_sid, self._twilio_token)
        return self._twilio_client

    # =========================================================================
    # OUTBOUND CALL INITIATION
    # =========================================================================

    async def initiate_call(
        self,
        to_phone: str,
        from_phone: str,
        webhook_url: str,
        assistant_config: Dict[str, Any],
        customer_name: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Initiate an outbound call using Twilio with OpenAI voice AI.

        The call flow:
        1. Twilio places outbound call
        2. When answered, Twilio connects to our WebSocket handler
        3. WebSocket handler connects Twilio Media Streams to OpenAI Real-Time API
        4. OpenAI handles the conversation with the AI assistant
        5. On call end, transcripts and recordings are saved locally

        Args:
            to_phone: Customer phone number (E.164 format)
            from_phone: Outbound phone number (E.164 format)
            webhook_url: Base URL for webhooks (e.g., https://www.clarionlabs.ai)
            assistant_config: AI assistant configuration (system_prompt, first_message, etc.)
            customer_name: Optional customer name for personalization
            metadata: Optional metadata to pass through

        Returns:
            Dict with call_sid and status
        """
        client = self._get_twilio_client()

        # Format phone numbers
        to_formatted = self._format_phone_e164(to_phone)
        from_formatted = self._format_phone_e164(from_phone)

        # Encode metadata for passing through
        encoded_metadata = base64.b64encode(json.dumps({
            "customer_name": customer_name,
            "assistant_config": assistant_config,
            **(metadata or {}),
        }).encode()).decode()

        # Build TwiML URL with metadata
        twiml_url = f"{webhook_url}/outbound-calling/webhooks/twilio/twiml?data={encoded_metadata}"
        status_callback = f"{webhook_url}/outbound-calling/webhooks/twilio/status"

        try:
            # Place the call
            call = client.calls.create(
                to=to_formatted,
                from_=from_formatted,
                url=twiml_url,
                status_callback=status_callback,
                status_callback_event=['initiated', 'ringing', 'answered', 'completed', 'no-answer', 'busy', 'failed'],
                status_callback_method='POST',
                record=True,  # Enable recording for HIPAA storage
                recording_status_callback=f"{webhook_url}/outbound-calling/webhooks/twilio/recording",
                recording_status_callback_event=['completed'],
            )

            logger.info(f"Initiated Twilio call: {call.sid} to {to_formatted}")

            return {
                "call_sid": call.sid,
                "status": call.status,
                "to": to_formatted,
                "from_": from_formatted,
            }

        except Exception as e:
            logger.error(f"Failed to initiate Twilio call: {e}")
            raise TwilioOpenAIError(f"Failed to initiate call: {str(e)}")

    def generate_twiml_for_ai_call(
        self,
        websocket_url: str,
        assistant_config: Dict[str, Any],
    ) -> str:
        """
        Generate TwiML to connect call to OpenAI via WebSocket.

        This TwiML response tells Twilio to:
        1. Connect to our WebSocket server
        2. Stream audio bidirectionally
        3. Our WebSocket bridges to OpenAI Real-Time API

        Args:
            websocket_url: WebSocket URL for media streaming
            assistant_config: Assistant configuration for the call

        Returns:
            TwiML XML string
        """
        response = VoiceResponse()

        # Connect to WebSocket for media streaming
        connect = Connect()
        stream = Stream(url=websocket_url)
        stream.parameter(name='assistant_config', value=base64.b64encode(
            json.dumps(assistant_config).encode()
        ).decode())
        connect.append(stream)
        response.append(connect)

        return str(response)

    # =========================================================================
    # CALL MANAGEMENT
    # =========================================================================

    async def get_call(self, call_sid: str) -> Dict[str, Any]:
        """
        Get call details from Twilio.

        Args:
            call_sid: Twilio Call SID

        Returns:
            Call details dictionary
        """
        client = self._get_twilio_client()

        try:
            call = client.calls(call_sid).fetch()

            return {
                "sid": call.sid,
                "status": call.status,
                "to": call.to,
                "from_": call.from_,
                "direction": call.direction,
                "duration": call.duration,
                "start_time": call.start_time.isoformat() if call.start_time else None,
                "end_time": call.end_time.isoformat() if call.end_time else None,
            }

        except Exception as e:
            logger.error(f"Failed to get call {call_sid}: {e}")
            raise TwilioOpenAIError(f"Failed to get call: {str(e)}")

    async def end_call(self, call_sid: str) -> bool:
        """
        End an active call.

        Args:
            call_sid: Twilio Call SID

        Returns:
            True if successful
        """
        client = self._get_twilio_client()

        try:
            client.calls(call_sid).update(status='completed')
            logger.info(f"Ended call {call_sid}")
            return True

        except Exception as e:
            logger.error(f"Failed to end call {call_sid}: {e}")
            return False

    async def transfer_call(
        self,
        call_sid: str,
        transfer_to: str,
        announce_message: str = "Please hold while I transfer you.",
    ) -> bool:
        """
        Transfer an active call to another number.

        Args:
            call_sid: Twilio Call SID
            transfer_to: Phone number to transfer to
            announce_message: Message to play before transfer

        Returns:
            True if successful
        """
        client = self._get_twilio_client()

        try:
            # Generate TwiML for transfer
            response = VoiceResponse()
            response.say(announce_message)
            response.dial(self._format_phone_e164(transfer_to))

            # Update the call with new TwiML
            client.calls(call_sid).update(twiml=str(response))

            logger.info(f"Transferred call {call_sid} to {transfer_to}")
            return True

        except Exception as e:
            logger.error(f"Failed to transfer call {call_sid}: {e}")
            return False

    # =========================================================================
    # PHONE NUMBER MANAGEMENT
    # =========================================================================

    async def list_phone_numbers(self) -> List[Dict[str, Any]]:
        """
        List all phone numbers in the Twilio account.

        Returns:
            List of phone number data
        """
        client = self._get_twilio_client()

        try:
            numbers = client.incoming_phone_numbers.list()

            return [
                {
                    "sid": num.sid,
                    "phone_number": num.phone_number,
                    "friendly_name": num.friendly_name,
                    "capabilities": {
                        "voice": num.capabilities.get("voice", False),
                        "sms": num.capabilities.get("sms", False),
                    },
                }
                for num in numbers
            ]

        except Exception as e:
            logger.error(f"Failed to list phone numbers: {e}")
            raise TwilioOpenAIError(f"Failed to list phone numbers: {str(e)}")

    async def purchase_phone_number(
        self,
        area_code: str,
        voice_url: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Purchase a new phone number with a specific area code.

        Args:
            area_code: Area code for the number
            voice_url: Optional webhook URL for incoming calls

        Returns:
            Purchased number details
        """
        client = self._get_twilio_client()

        try:
            # Search for available numbers
            available = client.available_phone_numbers("US").local.list(
                area_code=area_code,
                voice_enabled=True,
                limit=1,
            )

            if not available:
                raise TwilioOpenAIError(f"No numbers available for area code {area_code}")

            # Purchase the number
            number = client.incoming_phone_numbers.create(
                phone_number=available[0].phone_number,
                voice_url=voice_url,
            )

            logger.info(f"Purchased phone number: {number.phone_number}")

            return {
                "sid": number.sid,
                "phone_number": number.phone_number,
                "area_code": area_code,
            }

        except TwilioOpenAIError:
            raise
        except Exception as e:
            logger.error(f"Failed to purchase phone number: {e}")
            raise TwilioOpenAIError(f"Failed to purchase phone number: {str(e)}")

    # =========================================================================
    # RECORDING MANAGEMENT (HIPAA - LOCAL STORAGE)
    # =========================================================================

    async def get_recording(self, recording_sid: str) -> Dict[str, Any]:
        """
        Get recording details and download URL.

        HIPAA: Recordings should be downloaded and stored in HIPAA-compliant S3.

        Args:
            recording_sid: Twilio Recording SID

        Returns:
            Recording details
        """
        client = self._get_twilio_client()

        try:
            recording = client.recordings(recording_sid).fetch()

            return {
                "sid": recording.sid,
                "call_sid": recording.call_sid,
                "duration": recording.duration,
                "status": recording.status,
                "uri": f"https://api.twilio.com{recording.uri.replace('.json', '.mp3')}",
            }

        except Exception as e:
            logger.error(f"Failed to get recording {recording_sid}: {e}")
            raise TwilioOpenAIError(f"Failed to get recording: {str(e)}")

    async def download_recording(self, recording_sid: str) -> bytes:
        """
        Download recording audio file.

        HIPAA: Store downloaded recordings in HIPAA-compliant S3.

        Args:
            recording_sid: Twilio Recording SID

        Returns:
            Audio file bytes
        """
        recording = await self.get_recording(recording_sid)

        async with httpx.AsyncClient() as client:
            response = await client.get(
                recording["uri"],
                auth=(self._twilio_sid, self._twilio_token),
            )
            response.raise_for_status()
            return response.content

    async def delete_recording_from_twilio(self, recording_sid: str) -> bool:
        """
        Delete recording from Twilio after storing locally.

        HIPAA: Delete from Twilio after downloading to our HIPAA-compliant storage.

        Args:
            recording_sid: Twilio Recording SID

        Returns:
            True if successful
        """
        client = self._get_twilio_client()

        try:
            client.recordings(recording_sid).delete()
            logger.info(f"Deleted recording {recording_sid} from Twilio")
            return True

        except Exception as e:
            logger.error(f"Failed to delete recording {recording_sid}: {e}")
            return False

    # =========================================================================
    # OPENAI REAL-TIME API INTEGRATION
    # =========================================================================

    async def create_openai_realtime_session(
        self,
        system_prompt: str,
        first_message: str,
        voice: str = "alloy",
    ) -> Dict[str, Any]:
        """
        Create an OpenAI Real-Time API session for voice AI.

        This is called by the WebSocket handler when a call connects.

        Args:
            system_prompt: System instructions for the AI
            first_message: Opening message to speak
            voice: Voice to use (alloy, echo, shimmer)

        Returns:
            Session configuration for OpenAI connection
        """
        return {
            "model": "gpt-4o-realtime-preview-2024-12-17",
            "voice": voice,
            "instructions": system_prompt,
            "turn_detection": {
                "type": "server_vad",
                "threshold": 0.5,
                "prefix_padding_ms": 300,
                "silence_duration_ms": 500,
            },
            "input_audio_format": "g711_ulaw",  # Twilio uses G.711 μ-law
            "output_audio_format": "g711_ulaw",
            "first_message": first_message,
        }

    # =========================================================================
    # UTILITY METHODS
    # =========================================================================

    def is_within_calling_hours(
        self,
        calling_hours_start: str = "10:00",
        calling_hours_end: str = "20:00",
        tz: str = "America/New_York",
    ) -> bool:
        """
        Check if current time is within calling hours.

        Args:
            calling_hours_start: Start time (HH:MM)
            calling_hours_end: End time (HH:MM)
            tz: Timezone string

        Returns:
            True if within calling hours
        """
        try:
            tz_obj = timezone(tz)
            now = datetime.now(tz_obj)
            current_time = now.time()

            start = time.fromisoformat(calling_hours_start)
            end = time.fromisoformat(calling_hours_end)

            return start <= current_time <= end
        except Exception as e:
            logger.error(f"Error checking calling hours: {e}")
            return False

    def calculate_next_retry_time(
        self,
        attempt_count: int,
        retry_intervals: List[int],
        calling_hours_start: str = "10:00",
        calling_hours_end: str = "20:00",
        tz: str = "America/New_York",
    ) -> Optional[datetime]:
        """
        Calculate the next retry time based on attempt count.

        Args:
            attempt_count: Current attempt number (1-based)
            retry_intervals: List of retry intervals in minutes
            calling_hours_start: Start of calling hours
            calling_hours_end: End of calling hours
            tz: Timezone

        Returns:
            Next retry datetime or None if max attempts reached
        """
        if attempt_count >= len(retry_intervals):
            return None

        minutes = retry_intervals[attempt_count]
        tz_obj = timezone(tz)
        now = datetime.now(tz_obj)
        next_time = now + timedelta(minutes=minutes)

        # Check if within calling hours
        start = time.fromisoformat(calling_hours_start)
        end = time.fromisoformat(calling_hours_end)

        if next_time.time() < start:
            next_time = next_time.replace(
                hour=start.hour,
                minute=start.minute,
                second=0,
                microsecond=0,
            )
        elif next_time.time() > end:
            next_time = (next_time + timedelta(days=1)).replace(
                hour=start.hour,
                minute=start.minute,
                second=0,
                microsecond=0,
            )

        return next_time

    def _format_phone_e164(self, phone: str) -> str:
        """
        Format phone number to E.164 format.

        Args:
            phone: Phone number in any format

        Returns:
            Phone in E.164 format (+1XXXXXXXXXX)
        """
        digits = re.sub(r'\D', '', phone)

        if len(digits) == 10:
            digits = "1" + digits

        return f"+{digits}"


class TwilioOpenAIError(Exception):
    """Exception for Twilio/OpenAI errors."""

    def __init__(self, message: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(message)
        self.details = details or {}


# Singleton instance
_twilio_openai_service: Optional[TwilioOpenAIService] = None


def get_twilio_openai_service() -> TwilioOpenAIService:
    """Get the singleton Twilio + OpenAI service instance."""
    global _twilio_openai_service
    if _twilio_openai_service is None:
        _twilio_openai_service = TwilioOpenAIService()
    return _twilio_openai_service
