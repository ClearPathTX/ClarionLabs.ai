import logging
from typing import Optional

from app.services.auto_dialer_service import RepDialerSessionManager, AutoDialerService

logger = logging.getLogger(__name__)


def get_dialer_service(rep_id: int) -> Optional[AutoDialerService]:
    """
    Get an existing dialer service for a rep without creating a new one.

    Used for checking service state (e.g., pending decisions) when we don't
    want to create a new session if one doesn't exist.
    """
    manager = RepDialerSessionManager.get_instance_sync()
    if rep_id in manager._sessions:
        return manager._sessions[rep_id]
    return None


async def _clear_active_calls_for_lead(service: AutoDialerService, lead_id: str):
    """
    Clear any active calls associated with a lead from the service's _active_calls dict.

    This is called after a rep makes a claim/keep decision to ensure the dialer
    doesn't get stuck waiting for a call that has already ended.
    """
    try:
        async with service._active_calls_lock:
            # Find and remove any calls for this lead
            calls_to_remove = []
            for call_sid, call_record in service._active_calls.items():
                if str(call_record.lead_id) == str(lead_id):
                    calls_to_remove.append(call_sid)

            for call_sid in calls_to_remove:
                del service._active_calls[call_sid]
                logger.info(f"Cleared active call {call_sid} for lead {lead_id} after decision")
    except Exception as e:
        logger.warning(f"Error clearing active calls for lead {lead_id}: {e}")
