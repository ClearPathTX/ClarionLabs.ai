"""
Celery task: dialer watchdog.

Hard-kills calls for reps whose browser has gone away while the dialer is
parked on `awaiting_decision=True`. The dialing loop's own CLIENT_STALL
recovery fires at 75s, but the in-flight Twilio call leg keeps ringing or
drops to voicemail in the dead browser the whole time. This task is a
shorter, narrower safety net that hangs up the active call and clears
state once the rep has been silent for >30s, so the next rep (or the
same rep on a fresh tab) can pick up where things left off.
"""

from loguru import logger

from app.workers.celery_app import celery_app


_STUCK_HEARTBEAT_THRESHOLD = 30  # seconds


@celery_app.task(name="app.workers.dialer_watchdog_tasks.kill_stuck_calls")
def kill_stuck_calls() -> dict:
    """
    Force-clear awaiting_decision + hang up active Twilio calls for any rep
    whose client heartbeat is stale beyond the threshold.
    """
    from app.services.dialer_redis_store import get_dialer_store
    from app.core.config import settings

    store = get_dialer_store()
    if store.client is None:
        return {"status": "skipped", "reason": "redis_unavailable"}

    rep_ids = store.get_active_rep_ids()
    if not rep_ids:
        return {"status": "ok", "reps_checked": 0, "reps_cleared": 0}

    twilio_client = None
    cleared = 0
    hangups = 0

    for rep_id in rep_ids:
        try:
            awaiting = store.get_meta_field(rep_id, "awaiting_decision") in ("1", "True", "true")
            if not awaiting:
                continue

            heartbeat_age = store.get_client_heartbeat_age(rep_id)
            if heartbeat_age is None or heartbeat_age <= _STUCK_HEARTBEAT_THRESHOLD:
                continue

            sids = store.get_active_call_sids(rep_id)
            logger.warning(
                f"[WATCHDOG] Rep {rep_id} awaiting_decision=True with stale heartbeat "
                f"({heartbeat_age:.0f}s) — hanging up {len(sids)} active call(s) and clearing state"
            )

            if sids:
                if twilio_client is None:
                    from twilio.rest import Client
                    twilio_client = Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)
                for sid in sids:
                    try:
                        twilio_client.calls(sid).update(status="completed")
                        store.remove_active_call(rep_id, sid)
                        hangups += 1
                    except Exception as e:
                        logger.error(f"[WATCHDOG] Failed to hang up {sid} for rep {rep_id}: {e}")

            store.set_meta(rep_id, awaiting_decision=False, pending_decision_lead_id="")
            store.update_state_fields(rep_id, rep_available=True)
            cleared += 1
        except Exception as e:
            logger.error(f"[WATCHDOG] Error checking rep {rep_id}: {e}")

    return {
        "status": "ok",
        "reps_checked": len(rep_ids),
        "reps_cleared": cleared,
        "hangups": hangups,
    }
