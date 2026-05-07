"""
Celery task: dialer watchdog.

Hard-kills calls for reps whose browser has gone away while the dialer is
parked on `awaiting_decision=True` AND no active call has actually bridged
to the rep yet. The dialing loop's own CLIENT_STALL recovery fires at 75s,
but the in-flight Twilio call leg keeps ringing or drops to voicemail in
the dead browser the whole time. This task is a narrower safety net that
hangs up the active call and clears state once the rep has been silent
beyond the threshold.

Two guards keep this from killing live conversations:
  * rep_picked_up_at is set the moment the rep's softphone answers (the
    rep-dial-status webhook stamps it on CallStatus=in-progress). If it's
    set on any active call, the rep is currently in a live conversation —
    leave it alone. Twilio's WebRTC audio is independent of the
    heartbeat-polling tab, so a backgrounded tab during a real call is
    fine. NOTE: do not use `rep_connected` for this guard — that flag is
    set only after the dial leg COMPLETES, so it's always False during a
    live conversation and provides no protection.
  * The threshold sits above Chrome's backgrounded-tab setInterval throttle
    floor (~60s) so a rep glancing at Salesforce or notes mid-call doesn't
    age out and lose the call.
"""

from loguru import logger

from app.workers.celery_app import celery_app


# 90s > Chrome's ~60s backgrounded-tab setInterval throttle floor.
# Lines up with the dialing-loop's 75s CLIENT_HEARTBEAT_TIMEOUT_SECONDS.
_STUCK_HEARTBEAT_THRESHOLD = 90  # seconds


@celery_app.task(name="app.workers.dialer_watchdog_tasks.kill_stuck_calls")
def kill_stuck_calls() -> dict:
    """
    Force-clear awaiting_decision + hang up active Twilio calls for any rep
    whose client heartbeat is stale beyond the threshold AND who has no
    rep-connected call in progress.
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
    skipped_live = 0

    for rep_id in rep_ids:
        try:
            awaiting = store.get_meta_field(rep_id, "awaiting_decision") in ("1", "True", "true")
            if not awaiting:
                continue

            heartbeat_age = store.get_client_heartbeat_age(rep_id)
            if heartbeat_age is None or heartbeat_age <= _STUCK_HEARTBEAT_THRESHOLD:
                continue

            sids = store.get_active_call_sids(rep_id)

            # Skip if the rep is in a real conversation. The signal we want is
            # rep_picked_up_at — stamped by the rep-dial-status webhook the
            # moment the rep's softphone answers, so it's set DURING a live
            # call (unlike rep_connected, which only flips after the dial leg
            # completes). rep_connected is checked too as belt-and-suspenders
            # against schema drift / older call records.
            has_live_call = False
            for sid in sids:
                try:
                    result = store.get_active_call(sid)
                    if not result:
                        continue
                    call = result[1]
                    if getattr(call, "rep_picked_up_at", None) is not None:
                        has_live_call = True
                        break
                    if getattr(call, "rep_connected", False):
                        has_live_call = True
                        break
                except Exception as e:
                    logger.warning(f"[WATCHDOG] Failed to inspect call {sid} for rep {rep_id}: {e}")
            if has_live_call:
                logger.info(
                    f"[WATCHDOG] Rep {rep_id} heartbeat stale ({heartbeat_age:.0f}s) but "
                    f"active call has rep_picked_up_at/rep_connected set — leaving live "
                    f"conversation alone"
                )
                skipped_live += 1
                continue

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
        "skipped_live": skipped_live,
    }
