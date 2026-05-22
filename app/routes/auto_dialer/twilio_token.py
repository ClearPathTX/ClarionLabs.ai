"""
Twilio Access Token endpoint for standalone dialer mode.

Generates JWT tokens with Voice Grant so the rep's browser can register
a Twilio Device and receive incoming calls via <Dial><Client>.
"""

import logging

from fastapi import APIRouter, Depends, HTTPException
from twilio.jwt.access_token import AccessToken
from twilio.jwt.access_token.grants import VoiceGrant

from app.core.config import settings
from app.core.security import get_current_active_user
from app.models.sqlalchemy_models import User

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Auto-Dialer - Twilio Token"])


@router.post("/my/twilio-token")
async def get_twilio_token(
    as_role: str = "rep",
    current_user: User = Depends(get_current_active_user),
):
    """
    Generate a Twilio Access Token with Voice Grant for browser-based calling.

    Two identity flavors:
      - `?as_role=rep`   (default) → identity `rep_{user_id}` for receiving
        normal dialer calls bridged into a Conference.
      - `?as_role=coach` → identity `coach_{user_id}` for whisper-coaching
        on the LiveCalls page (Feature 1). The /my/listen-in endpoint dials
        this identity into the call's Conference as a muted+coaching participant.

    Both flavors get `incoming_allow=True` so the browser can accept inbound
    legs from a Conference participant.create call. Only the rep flavor also
    needs `outgoing_application_sid` (coaches don't originate outbound dials).
    """
    if settings.DIALER_MODE != "standalone":
        raise HTTPException(
            status_code=400,
            detail="Standalone dialer mode is not enabled. Set DIALER_MODE=standalone.",
        )

    if not settings.TWILIO_API_KEY or not settings.TWILIO_API_SECRET:
        raise HTTPException(
            status_code=500,
            detail="Twilio API Key and Secret are not configured.",
        )

    if not settings.TWILIO_ACCOUNT_SID:
        raise HTTPException(
            status_code=500,
            detail="Twilio Account SID is not configured.",
        )

    role = (as_role or "rep").lower().strip()
    if role not in ("rep", "coach"):
        raise HTTPException(
            status_code=400,
            detail="as_role must be 'rep' or 'coach'",
        )

    identity = f"{role}_{current_user.id}"

    token = AccessToken(
        settings.TWILIO_ACCOUNT_SID,
        settings.TWILIO_API_KEY,
        settings.TWILIO_API_SECRET,
        identity=identity,
        ttl=3600,  # 1 hour
    )

    # Coaches don't originate outbound calls — they're only ever the receiving
    # end of a Conference participant.create. Reps do, so they need the
    # outgoing application grant.
    if role == "coach":
        voice_grant = VoiceGrant(incoming_allow=True)
    else:
        voice_grant = VoiceGrant(
            incoming_allow=True,
            outgoing_application_sid=settings.TWILIO_TWIML_APP_SID,
        )
    token.add_grant(voice_grant)

    logger.info(
        f"[TWILIO-TOKEN] Generated {role} token for {identity} "
        f"(user {current_user.id})"
    )

    return {
        "token": token.to_jwt(),
        "identity": identity,
        "role": role,
    }
