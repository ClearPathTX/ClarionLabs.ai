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
    current_user: User = Depends(get_current_active_user),
):
    """
    Generate a Twilio Access Token with Voice Grant for browser-based calling.

    The token allows the rep's browser to register a Twilio Device that can
    receive incoming calls bridged via <Dial><Client>rep_{id}</Client></Dial>.

    Only available when DIALER_MODE=standalone.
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

    identity = f"rep_{current_user.id}"

    token = AccessToken(
        settings.TWILIO_ACCOUNT_SID,
        settings.TWILIO_API_KEY,
        settings.TWILIO_API_SECRET,
        identity=identity,
        ttl=3600,  # 1 hour
    )

    voice_grant = VoiceGrant(
        incoming_allow=True,
        outgoing_application_sid=settings.TWILIO_TWIML_APP_SID,
    )
    token.add_grant(voice_grant)

    logger.info(f"[TWILIO-TOKEN] Generated token for {identity} (user {current_user.id})")

    return {
        "token": token.to_jwt(),
        "identity": identity,
    }
