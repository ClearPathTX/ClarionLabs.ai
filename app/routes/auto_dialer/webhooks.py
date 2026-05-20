"""
Twilio Webhook Endpoints for Auto-Dialer

This module handles all Twilio webhook callbacks for the auto-dialer system,
including call answered, status updates, queue management, and inbound calls.
"""

import logging
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Request, Form
from fastapi.responses import Response
from app.core.security import verify_twilio_signature, verify_ctm_webhook
from app.services.auto_dialer_service import get_service_for_call, get_call_from_redis
from app.services.rate_limit_service import rate_limit
from app.services.webhook_security import webhook_payload_limit

logger = logging.getLogger(__name__)


def _webhook_ip_key(request: Request) -> str:
    """Rate-limit key: source IP."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return f"ip:{forwarded.split(',')[0].strip()}"
    return f"ip:{request.client.host if request.client else 'unknown'}"


def _record_analytics_write_failure(source: str) -> None:
    """
    Increment a Redis counter when a webhook's analytics DB write fails.

    The webhook still returns 200 (we can't fail the webhook) and the
    finalize_pending_call_attempts Celery task recovers the NULL row within
    15min. This counter feeds the CloudWatch metric published by
    publish-db-pool-metrics so a spike in write failures can be alerted on.
    """
    from datetime import datetime, timezone
    try:
        from app.services.cache_service import get_redis_client
        r = get_redis_client()
        if not r:
            return
        hour_key = datetime.now(timezone.utc).strftime('%Y%m%d_%H')
        key = f"dialer:analytics_write_failures:{hour_key}"
        r.incr(key)
        r.expire(key, 7200)  # 2h TTL
        # Per-source breakdown for debugging
        src_key = f"dialer:analytics_write_failures_by_source:{hour_key}:{source}"
        r.incr(src_key)
        r.expire(src_key, 7200)
    except Exception:
        # Best effort — must never raise
        pass


async def _finalize_status_via_db(call_sid: str, call_status: str, duration) -> None:
    """
    Fallback for /webhook/status when the call isn't in any Redis.

    Writes the terminal outcome directly to dialer_call_attempts using the
    webhook payload, mapping Twilio CallStatus → our outcome taxonomy.
    """
    # Only terminal statuses carry useful outcome info — ignore intermediates
    # so we don't prematurely finalize a still-live call.
    status_to_outcome = {
        'completed': 'completed',  # refined below if rep-bridged + short talk
        'busy': 'busy',
        'failed': 'failed',
        'no-answer': 'no_answer',
        'canceled': 'no_answer',
    }
    outcome = status_to_outcome.get(call_status)
    if not outcome:
        return

    try:
        from datetime import datetime
        from app.constants.dialer_outcomes import MIN_TALK_SECONDS
        from app.models.sqlalchemy_models import DialerCallAttemptDB
        from app.services.rep_analytics_service import RepAnalyticsService
        from app.db.session import SessionLocal

        with SessionLocal() as db:
            row = db.query(DialerCallAttemptDB).filter_by(call_sid=call_sid).first()
            if not row:
                logger.warning(f"[DB-FALLBACK] No dialer_call_attempts row for {call_sid}")
                return
            if row.outcome is not None:
                # Another path already finalized this row — nothing to do.
                return

            # If the row shows the rep was bridged (transferred_at set) and
            # the full call duration is short, this is the "rep heard
            # voicemail" case → outcome='voicemail'.
            if (
                outcome == 'completed'
                and row.transferred_at is not None
                and duration is not None
                and duration < MIN_TALK_SECONDS
            ):
                outcome = 'voicemail'

            RepAnalyticsService.complete_call_attempt(
                call_sid=call_sid,
                outcome=outcome,
                ended_at=datetime.utcnow(),
                total_duration=duration or 0,
                transfer_success=(outcome == 'completed'),
                organization_id=row.organization_id,
                db=db,
            )
    except Exception as e:
        logger.error(f"[DB-FALLBACK] status fallback failed for {call_sid}: {e}")
        _record_analytics_write_failure("status_db_fallback")


async def _finalize_dial_status_via_db(call_sid: str, dial_status, dial_duration) -> None:
    """
    Fallback for /webhook/dial-status when the call isn't in any Redis.

    /dial-status reports whether the rep leg of the transfer answered. If the
    rep never connected we record screening_detected; completed with short
    talk is reclassified to voicemail.
    """
    if not dial_status:
        return

    duration = int(dial_duration) if dial_duration and str(dial_duration).isdigit() else 0

    try:
        from datetime import datetime
        from app.constants.dialer_outcomes import MIN_TALK_SECONDS
        from app.models.sqlalchemy_models import DialerCallAttemptDB
        from app.services.rep_analytics_service import RepAnalyticsService
        from app.db.session import SessionLocal

        with SessionLocal() as db:
            row = db.query(DialerCallAttemptDB).filter_by(call_sid=call_sid).first()
            if not row:
                logger.warning(f"[DB-FALLBACK] No dialer_call_attempts row for {call_sid}")
                return
            if row.outcome is not None:
                return

            if dial_status == "completed" and duration > 0:
                outcome = 'voicemail' if duration < MIN_TALK_SECONDS else 'completed'
                transfer_success = True
            elif dial_status in ("no-answer", "busy", "canceled", "failed"):
                # Rep leg didn't answer → iPhone screening or rep unavailable
                outcome = 'screening_detected'
                transfer_success = False
            else:
                return

            RepAnalyticsService.complete_call_attempt(
                call_sid=call_sid,
                outcome=outcome,
                ended_at=datetime.utcnow(),
                total_duration=duration,
                transfer_success=transfer_success,
                organization_id=row.organization_id,
                db=db,
            )
    except Exception as e:
        logger.error(f"[DB-FALLBACK] dial-status fallback failed for {call_sid}: {e}")
        _record_analytics_write_failure("dial_status_db_fallback")


router = APIRouter(
    tags=["Auto-Dialer - Webhooks"],
    dependencies=[
        Depends(webhook_payload_limit(1_048_576)),
        Depends(rate_limit(200, 60, key_func=_webhook_ip_key)),
    ],
)


# =============================================================================
# Twilio Webhooks
# =============================================================================

@router.post("/webhook/answered")
async def webhook_call_answered(
    request: Request,
    CallSid: str = Form(...),
    AnsweredBy: str = Form(None),  # AMD result: human, machine_start, machine_end_beep, etc.
    _sig=Depends(verify_twilio_signature),
):
    """
    Twilio webhook: Called after SYNC AMD completes detection.

    With sync AMD (Enable mode, 2.5s timeout), this fires after AMD decides
    whether the answerer is human or machine.
    - If human: Transfer to rep immediately
    - If machine: Record outcome=no_answer (rep was never bridged — lead did
      not pick up, call went to voicemail machine), hang up, schedule retry.
    """
    from twilio.twiml.voice_response import VoiceResponse
    import sys

    # Find the service that owns this call (per-rep or legacy singleton)
    service = get_service_for_call(CallSid)

    logger.info(f"[AMD] Webhook: Call answered - {CallSid}, AnsweredBy: {AnsweredBy}")

    # Handle case where call is not found in local memory
    if service is None:
        # Try Redis O(1) lookup — call may be on another instance
        redis_result = get_call_from_redis(CallSid)
        if redis_result is None:
            logger.warning(f"[AMD] Call {CallSid} not found in any session or Redis - returning hangup")
            response = VoiceResponse()
            response.hangup()
            return Response(content=str(response), media_type="application/xml")

        # Call exists in Redis but belongs to another instance
        # Handle via Redis-only path (cross-instance webhook handling)
        rep_id, call_record = redis_result
        logger.info(f"[AMD] Call {CallSid} found in Redis for rep {rep_id} (cross-instance)")
        return await _handle_answered_via_redis(CallSid, AnsweredBy, rep_id, call_record)

    # Check AMD result - only hang up on DEFINITIVE machine detections
    # Possible AnsweredBy values: human, machine_start, machine_end_beep, machine_end_silence, fax, unknown, None
    # Only hang up on definitive machine/fax detections
    # Treat "unknown" and None as potential humans (proceed with call)
    machine_detected = AnsweredBy in ["machine_start", "machine_end_beep", "machine_end_silence", "fax"]

    if machine_detected:
        # Machine/voicemail detected - hang up immediately, don't transfer
        logger.info(f"[AMD] Machine detected ({AnsweredBy}) for {CallSid} - hanging up, will retry later")
        sys.stderr.write(f"[AMD] Machine/voicemail detected ({AnsweredBy}) for {CallSid}\n")
        sys.stderr.flush()

        # Pre-bridge AMD machine detection = lead didn't answer; call went to
        # their voicemail box. This writes outcome='no_answer' in the DB (the
        # 'voicemail' outcome is reserved for calls where the rep was bridged
        # in but talked <MIN_TALK_SECONDS). The in-memory "voicemail" status
        # below is an internal signal to handle_call_status.
        from app.services.dialer_redis_store import get_dialer_store
        try:
            store = get_dialer_store()
            redis_result = store.get_active_call(CallSid)
            if redis_result:
                _rep_id, call_record = redis_result
                call_record.status = "voicemail"
                call_record.was_transferred = False
                store.update_active_call(CallSid, call_record)
        except Exception as e:
            logger.warning(f"[REDIS] Failed to update AMD status for {CallSid}: {e}")

        await service.handle_call_status(
            call_sid=CallSid,
            status="voicemail",
            duration=0,
        )

        # Return TwiML to hang up
        response = VoiceResponse()
        response.hangup()
        return Response(
            content=str(response),
            media_type="application/xml"
        )

    # Human answered (or AMD uncertain) - INSTANT transfer to rep
    logger.info(f"[AMD] Human/Unknown detected ({AnsweredBy}) for {CallSid} - INSTANT TRANSFER")
    twiml = service.handle_call_answered(CallSid)

    return Response(
        content=str(twiml),
        media_type="application/xml"
    )


@router.post("/webhook/async-amd-result")
async def webhook_async_amd_result(
    request: Request,
    CallSid: str = Form(...),
    AnsweredBy: str = Form(None),
    MachineDetectionDuration: str = Form(None),
    _sig=Depends(verify_twilio_signature),
):
    """
    Twilio webhook: Async AMD result for standalone dialer mode.

    Fires 2-5 seconds AFTER the call is already connected to the rep's browser.
    If machine/voicemail detected, we auto-hang up both legs. If human, do nothing.
    """
    from app.services.dialer_redis_store import get_dialer_store
    from app.core.config import settings
    from datetime import datetime
    import sys

    sys.stderr.write(f"[ASYNC-AMD] CallSid={CallSid}, AnsweredBy={AnsweredBy}, Duration={MachineDetectionDuration}ms\n")
    sys.stderr.flush()
    logger.info(f"[ASYNC-AMD] Call {CallSid}: AnsweredBy={AnsweredBy}, Duration={MachineDetectionDuration}ms")

    # Determine if machine/voicemail. Only treat confident signals as machine:
    # - machine_start / machine_end_* / fax: Twilio is confident this is a
    #   voicemail/beep.
    # - unknown: AMBIGUOUS — could be a silent human (they picked up but
    #   haven't spoken yet) OR an unclassifiable voicemail. Reps reported
    #   quiet pickups were getting hung up on, so we now give the benefit
    #   of the doubt and bridge the call. If the "unknown" was actually a
    #   voicemail, the rep will hear it briefly and can hang up manually.
    machine_types = ["machine_start", "machine_end_beep", "machine_end_silence", "machine_end_other", "fax"]
    amd_duration = int(MachineDetectionDuration) if MachineDetectionDuration and MachineDetectionDuration.isdigit() else 0
    machine_detected = AnsweredBy in machine_types

    if not machine_detected:
        sys.stderr.write(f"[ASYNC-AMD] Call {CallSid}: Human ({AnsweredBy}, {amd_duration}ms) — promoting to connected state + emitting broadcast\n")
        sys.stderr.flush()

        # In standalone mode, handle_call_answered left the call in DIALING
        # state and skipped the connected-counter bump. Now that AMD has
        # confirmed a human, promote the call to ANSWERED, bump the counter,
        # and emit the deferred call_transferred broadcast (shows claim modal).
        try:
            store_local = get_dialer_store()
            redis_result = store_local.get_active_call(CallSid)
            if redis_result:
                rep_id, call_record = redis_result

                # Promote call status + increment connected counter
                try:
                    from app.services.auto_dialer_service import CallOutcome
                    prev_status = getattr(call_record, 'status', None)
                    if prev_status != CallOutcome.ANSWERED:
                        call_record.status = CallOutcome.ANSWERED
                        store_local.update_active_call(CallSid, call_record)
                        store_local.increment_counter(rep_id, "transferred_today")
                        sys.stderr.write(f"[ASYNC-AMD] Promoted {CallSid} DIALING -> ANSWERED, bumped transferred_today for rep {rep_id}\n")
                        sys.stderr.flush()
                    else:
                        sys.stderr.write(f"[ASYNC-AMD] Call {CallSid} already ANSWERED (prev_status={prev_status}) — skipping counter bump\n")
                        sys.stderr.flush()
                except Exception as e:
                    sys.stderr.write(f"[ASYNC-AMD] Failed to promote call to ANSWERED: {e}\n")
                    sys.stderr.flush()

                lead = store_local.get_lead_for_call(rep_id, str(call_record.lead_id)) if call_record.lead_id else None
                lead_attempts = lead.attempts if lead and hasattr(lead, 'attempts') else 0
                lead_last_outcome = None
                if lead and hasattr(lead, 'last_outcome') and lead.last_outcome:
                    lead_last_outcome = lead.last_outcome.value if hasattr(lead.last_outcome, 'value') else str(lead.last_outcome)

                from app.routes.admin_ws_api import broadcast_call_transferred_to_rep
                await broadcast_call_transferred_to_rep(
                    rep_id=rep_id,
                    call_sid=CallSid,
                    lead_name=call_record.lead_name,
                    lead_phone=call_record.to_number,
                    facility_name=call_record.account_name,
                    lead_state=getattr(call_record, 'lead_state', None),
                    form_responses=getattr(call_record, 'form_responses', None),
                    transfer_to_number=getattr(call_record, 'transfer_to_number', None),
                    lead_id=call_record.lead_id,
                    campaign_name=getattr(call_record, 'campaign_name', None),
                    ad_name=getattr(call_record, 'ad_name', None),
                    form_name=getattr(call_record, 'form_name', None),
                    attempts=lead_attempts,
                    last_outcome=lead_last_outcome,
                    agent_id=getattr(call_record, 'agent_id', None),
                    agent_name=getattr(call_record, 'agent_name', None),
                    salesforce_lead_id=getattr(lead, 'salesforce_lead_id', None) if lead else None,
                    salesforce_instance_url=getattr(lead, 'salesforce_instance_url', None) if lead else None,
                    from_number=getattr(call_record, 'from_number', None),
                )
        except Exception as e:
            logger.warning(f"[ASYNC-AMD] Failed to emit deferred broadcast for {CallSid}: {e}")

        return {"status": "ok", "action": "human_confirmed", "answered_by": AnsweredBy}

    # Machine/voicemail/fax detected — auto-hang up
    logger.info(f"[ASYNC-AMD] Call {CallSid}: Machine detected ({AnsweredBy}) — ending call")

    store = get_dialer_store()

    # Look up call in Redis
    redis_result = store.get_active_call(CallSid)
    if not redis_result:
        logger.warning(f"[ASYNC-AMD] Call {CallSid} not found in Redis — may already be ended")
        return {"status": "ok", "action": "not_found"}

    rep_id, call_record = redis_result

    # Mark as handled so transfer-complete doesn't double-write analytics
    store.mark_timeout_handled(CallSid)

    # End the outbound call via Twilio API. Under the legacy <Dial><Client>
    # bridge, killing the parent CallSid cascaded to kill the child rep leg
    # automatically. Under eager Conference (Feature 1), the rep leg is a
    # SEPARATE Twilio Call resource and must be ended explicitly — otherwise
    # the rep's softphone keeps ringing into an empty conference until they
    # manually hang up.
    try:
        from twilio.rest import Client
        twilio_client = Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)
        twilio_client.calls(CallSid).update(status="completed")
        sys.stderr.write(f"[ASYNC-AMD] Ended call {CallSid} (voicemail auto-hangup)\n")
        sys.stderr.flush()

        # If this is a live_call conference, also end the rep's separate
        # participant call. Lookup is cheap and the early-return path above
        # already gave us the call_record but not the conference state.
        wt = store.get_warm_transfer(CallSid)
        if wt and wt.get("kind") == "live_call":
            rep_call_sid = wt.get("rep_call_sid")
            if rep_call_sid:
                try:
                    twilio_client.calls(rep_call_sid).update(status="completed")
                    sys.stderr.write(
                        f"[ASYNC-AMD] Ended rep leg {rep_call_sid} for live_call {CallSid}\n"
                    )
                    sys.stderr.flush()
                except Exception as rep_end_err:
                    # Common: rep call already ended (e.g., user-initiated hangup).
                    logger.warning(
                        f"[ASYNC-AMD] Rep leg end failed for {CallSid} "
                        f"(likely already ended): {rep_end_err}"
                    )
            # Conference state cleanup so /webhook/conference-status doesn't
            # try to process this call as a still-active conference.
            store.delete_warm_transfer(CallSid)
    except Exception as e:
        logger.error(f"[ASYNC-AMD] Failed to end call {CallSid}: {e}")

    # Pre-bridge AMD machine detection → outcome='no_answer'.
    # ('voicemail' is reserved for rep-bridged + talk_time < MIN_TALK_SECONDS.)
    try:
        from app.services.rep_analytics_service import RepAnalyticsService
        from app.db.session import SessionLocal
        with SessionLocal() as analytics_db:
            RepAnalyticsService.complete_call_attempt(
                call_sid=CallSid,
                outcome='no_answer',
                ended_at=datetime.utcnow(),
                total_duration=0,
                transfer_success=False,
                organization_id=call_record.organization_id if hasattr(call_record, 'organization_id') else None,
                db=analytics_db,
            )
    except Exception as e:
        logger.error(f"[ASYNC-AMD] Analytics write failed for {CallSid}: {e}")
        _record_analytics_write_failure("async_amd")

    # Clean up Redis state: make rep available, clear decision, remove active call
    store.update_state_fields(rep_id, rep_available=True)
    store.set_meta(rep_id, awaiting_decision=False, pending_decision_lead_id="")
    store.increment_counter(rep_id, "no_answers_today")
    store.remove_active_call(rep_id, CallSid)

    # Schedule retry for the lead
    service = get_service_for_call(CallSid)
    if service:
        lead = store.get_lead_for_call(rep_id, str(call_record.lead_id)) if call_record.lead_id else None
        if lead:
            from app.services.auto_dialer_service import CallOutcome
            lead.last_outcome = CallOutcome.VOICEMAIL
            lead.status = 'new'
            service._schedule_retry(lead)
            sys.stderr.write(f"[ASYNC-AMD] Scheduled retry for lead {lead.id}\n")
            sys.stderr.flush()

    # Broadcast call_ended to frontend
    try:
        from app.routes.admin_ws_api import broadcast_call_ended_to_rep
        import asyncio
        asyncio.create_task(broadcast_call_ended_to_rep(
            rep_id=rep_id,
            call_sid=CallSid,
            reason="Voicemail detected",
        ))
    except Exception as e:
        logger.warning(f"[ASYNC-AMD] Failed to broadcast call_ended: {e}")

    return {"status": "ok", "action": "ended", "answered_by": AnsweredBy}


@router.post("/webhook/status")
async def webhook_call_status(
    request: Request,
    CallSid: str = Form(...),
    CallStatus: str = Form(...),
    CallDuration: str = Form(None),
    _sig=Depends(verify_twilio_signature),
):
    """
    Twilio webhook: Call status update.

    Tracks call lifecycle: initiated, ringing, answered, completed, etc.
    """
    # Find the service that owns this call (per-rep or legacy singleton)
    service = get_service_for_call(CallSid)

    duration = int(CallDuration) if CallDuration else None

    logger.info(f"Webhook: Status update - {CallSid} -> {CallStatus}")

    # Handle case where call is not found in local memory
    if service is None:
        # Try Redis — call may be on another instance
        redis_result = get_call_from_redis(CallSid)
        if redis_result is None:
            # Redis has no record either (instance died, Redis evicted, or
            # the call is so old Redis expired it). Fall back to the DB —
            # the dialer_call_attempts row is the durable cross-instance
            # source of truth. Without this fallback a dropped webhook
            # leaves outcome=NULL forever.
            logger.warning(
                f"Webhook: Call {CallSid} not in Redis — attempting DB fallback "
                f"for status {CallStatus}"
            )
            await _finalize_status_via_db(CallSid, CallStatus, duration)
            return Response(content="", media_type="application/xml")

        # Call exists in Redis but belongs to another instance
        rep_id, call_record = redis_result
        logger.info(f"Webhook: Call {CallSid} found in Redis for rep {rep_id} (cross-instance) - status {CallStatus}")
        await _handle_status_via_redis(CallSid, CallStatus, duration, rep_id, call_record)
        return Response(content="", media_type="application/xml")

    await service.handle_call_status(
        call_sid=CallSid,
        status=CallStatus,
        duration=duration,
    )

    return Response(content="", media_type="application/xml")


@router.post("/webhook/queue-wait")
async def webhook_queue_wait(request: Request, facility: str = "", _sig=Depends(verify_twilio_signature)):
    """
    Twilio webhook: Called while caller waits in queue.

    FAST TRANSFER MODE: Quick message then silence while transferring.

    Args:
        facility: URL-encoded facility name (unused in fast mode)
    """
    from twilio.twiml.voice_response import VoiceResponse

    response = VoiceResponse()

    # Quick transfer message - keep it SHORT for speed
    response.say("Behavioral Health program connecting you now.", voice="Polly.Joanna")

    # Silence while waiting for bridge (rep to answer)
    # Using multiple pauses to keep connection alive for up to 2 minutes
    # The bridge will interrupt this as soon as rep answers
    for _ in range(24):  # 24 x 5 seconds = 2 minutes max wait
        response.pause(length=5)

    return Response(
        content=str(response),
        media_type="application/xml"
    )


@router.post("/webhook/client-voice")
async def webhook_client_voice(request: Request, _sig=Depends(verify_twilio_signature)):
    """
    TwiML App voice URL for Twilio Client (standalone dialer mode).

    Required by the TwiML Application configured in Twilio Console.
    In standalone mode, calls are bridged via <Dial><Client> from the
    outbound call leg, so this endpoint is rarely hit directly.
    """
    from twilio.twiml.voice_response import VoiceResponse

    response = VoiceResponse()
    return Response(content=str(response), media_type="application/xml")


@router.post("/webhook/rep-transfer-complete")
async def webhook_rep_transfer_complete(
    request: Request,
    call_sid: str = "",
    transfer_to: str = "",
    DialCallStatus: str = Form(None),
    DialCallDuration: str = Form(None),
    _sig=Depends(verify_twilio_signature),
):
    """
    Twilio webhook: Called when a rep-initiated external transfer completes.

    Fires after the <Dial><Number> to the external facility ends.
    Writes analytics with outcome='external_transfer'.
    """
    from twilio.twiml.voice_response import VoiceResponse
    from datetime import datetime, timedelta
    import sys

    duration = int(DialCallDuration) if DialCallDuration and DialCallDuration.isdigit() else 0

    sys.stderr.write(f"[REP-TRANSFER] call_sid={call_sid}, transfer_to={transfer_to}, "
                     f"DialCallStatus={DialCallStatus}, Duration={duration}\n")
    sys.stderr.flush()
    logger.info(f"[REP-TRANSFER] External transfer complete: {call_sid} -> {transfer_to}, status={DialCallStatus}")

    # Write analytics
    try:
        from app.services.rep_analytics_service import RepAnalyticsService
        from app.db.session import SessionLocal
        from app.services.dialer_redis_store import get_dialer_store

        store = get_dialer_store()
        redis_result = store.get_active_call(call_sid)
        org_id = None
        if redis_result:
            rep_id, call_record = redis_result
            org_id = call_record.organization_id if hasattr(call_record, 'organization_id') else None
            # Clean up Redis
            store.remove_active_call(rep_id, call_sid)

        now = datetime.utcnow()
        with SessionLocal() as analytics_db:
            # Set transferred_at for talk_time calculation
            if duration > 0:
                RepAnalyticsService.update_call_status(
                    call_sid=call_sid,
                    status='transferred',
                    timestamp=now - timedelta(seconds=duration),
                    organization_id=org_id,
                    db=analytics_db,
                )
            RepAnalyticsService.complete_call_attempt(
                call_sid=call_sid,
                outcome='external_transfer',
                ended_at=now,
                total_duration=duration,
                transfer_success=(DialCallStatus == 'completed'),
                organization_id=org_id,
                db=analytics_db,
            )
    except Exception as e:
        logger.error(f"[REP-TRANSFER] Analytics write failed for {call_sid}: {e}")

    # Return hangup TwiML — call is done
    response = VoiceResponse()
    response.hangup()
    return Response(content=str(response), media_type="application/xml")


@router.post("/webhook/conference-status")
async def webhook_conference_status(
    request: Request,
    call_sid: str = "",
    ConferenceSid: str = Form(None),
    StatusCallbackEvent: str = Form(None),
    CallSid: str = Form(None),
    _sig=Depends(verify_twilio_signature),
):
    """
    Twilio webhook: Conference participant events (join, leave, end).

    Handles three kinds of conferences (all keyed by the lead's call_sid):
    - `warm_transfer` / `three_way`: cleanup-only on conference-end.
    - `live_call` (eager Conference connect path): also runs the rep-state
      cleanup that the legacy <Dial><Client> path used to get from
      /webhook/transfer-complete, plus a watchdog that ends the rep's leg
      if the lead drops before the rep ever joined.
    """
    import sys
    sys.stderr.write(
        f"[CONFERENCE] call_sid={call_sid}, event={StatusCallbackEvent}, "
        f"participant={CallSid}\n"
    )
    sys.stderr.flush()

    from app.services.dialer_redis_store import get_dialer_store
    store = get_dialer_store()
    wt = store.get_warm_transfer(call_sid) if call_sid else None

    if not wt:
        return {"status": "ok"}

    kind = wt.get("kind", "warm_transfer")
    rep_id = wt.get("rep_id")
    rep_call_sid = wt.get("rep_call_sid")

    # Watchdog: if the LEAD leaves a live_call conference and the rep never
    # joined (or hasn't yet), end the rep's outbound dial so their browser
    # doesn't sit ringing into an empty room. We can detect "rep hasn't
    # joined" by checking whether the leaving participant is the rep
    # themselves; if the leaving call_sid is NOT the rep_call_sid, the lead
    # is the one dropping. (Twilio fires participant-leave with the
    # participant's own CallSid.)
    if (
        kind == "live_call"
        and StatusCallbackEvent == "participant-leave"
        and CallSid
        and rep_call_sid
        and CallSid != rep_call_sid
    ):
        # Lead just left; if the rep is still ringing/in-progress, end it.
        try:
            from app.core.config import settings
            from twilio.rest import Client as _Client
            _Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN).calls(
                rep_call_sid
            ).update(status="completed")
            sys.stderr.write(
                f"[CONFERENCE] Watchdog: lead left {call_sid} before rep joined — "
                f"ended rep leg {rep_call_sid}\n"
            )
            sys.stderr.flush()
        except Exception as e:
            # Common: rep call already ended naturally (e.g., rep had hung up first).
            logger.warning(
                f"[CONFERENCE] Watchdog rep-leg end failed for {call_sid} "
                f"(likely already ended): {e}"
            )

    # On conference end, clean up state. For live_call, also restore the rep
    # to available state — under the legacy <Dial><Client> bridge this was
    # done by /webhook/transfer-complete; under Conference, the conference
    # ending is the canonical "call is done" signal.
    if StatusCallbackEvent == "conference-end":
        store.delete_warm_transfer(call_sid)
        store.remove_active_call(rep_id, call_sid)
        if kind == "live_call" and rep_id:
            try:
                store.update_state_fields(rep_id, rep_available=True)
                store.set_meta(rep_id, awaiting_decision=False, pending_decision_lead_id="")
            except Exception as e:
                logger.warning(
                    f"[CONFERENCE] Failed to reset rep state for {rep_id}: {e}"
                )
        logger.info(
            f"[CONFERENCE] Cleaned up {kind} state for {call_sid}"
        )

    return {"status": "ok"}


@router.post("/webhook/destination-status")
async def webhook_destination_status(
    request: Request,
    call_sid: str = "",
    CallSid: str = Form(None),
    CallStatus: str = Form(None),
    _sig=Depends(verify_twilio_signature),
):
    """
    Twilio webhook: Status updates for the warm transfer destination call.

    Broadcasts destination state to the frontend so the rep knows when
    the destination is ringing, answered, or failed.
    """
    import sys
    sys.stderr.write(f"[DEST-STATUS] call_sid={call_sid}, dest_sid={CallSid}, status={CallStatus}\n")
    sys.stderr.flush()

    from app.services.dialer_redis_store import get_dialer_store
    store = get_dialer_store()
    wt = store.get_warm_transfer(call_sid) if call_sid else None

    if not wt:
        return {"status": "ok"}

    rep_id = wt.get("rep_id")

    # Broadcast destination status to rep's frontend via WebSocket
    try:
        from app.routes.admin_ws_api import RepWebSocketManager
        if rep_id:
            manager = RepWebSocketManager.get_instance()
            await manager.send_to_rep(rep_id, {
                "type": "warm_transfer_status",
                "call_sid": call_sid,
                "destination_status": CallStatus,
                "kind": wt.get("kind", "warm_transfer"),
            })
    except Exception as e:
        logger.debug(f"[DEST-STATUS] Broadcast failed: {e}")

    return {"status": "ok"}


@router.post("/webhook/coach-participant-status")
async def webhook_coach_participant_status(
    request: Request,
    call_sid: str = "",
    coach_id: str = "",
    CallSid: str = Form(None),
    CallStatus: str = Form(None),
    _sig=Depends(verify_twilio_signature),
):
    """
    Twilio webhook: Status updates for a coach's participant call.

    Fires `coach_joined` to the rep's WebSocket when the coach's leg becomes
    in-progress (they actually answered), and `coach_left` on completed.
    The /my/listen-in endpoint already broadcast a 'joining' indication
    optimistically; this confirms the actual join.
    """
    import sys
    sys.stderr.write(
        f"[COACH-STATUS] call_sid={call_sid}, coach_id={coach_id}, "
        f"coach_call_sid={CallSid}, status={CallStatus}\n"
    )
    sys.stderr.flush()

    from app.services.dialer_redis_store import get_dialer_store
    store = get_dialer_store()
    wt = store.get_warm_transfer(call_sid) if call_sid else None

    if not wt:
        return {"status": "ok"}

    rep_id = wt.get("rep_id")
    coach_participants = wt.get("coach_participants", [])
    coach_name = None
    for p in coach_participants:
        if str(p.get("coach_id")) == str(coach_id):
            coach_name = p.get("coach_name")
            break

    if not rep_id:
        return {"status": "ok"}

    # The /my/listen-in endpoint already fires `coach_joined` as soon as
    # the listen-in is accepted (immediate, doesn't wait for Twilio). This
    # webhook's job is the LEFT side — to clean up state when the coach's
    # leg ends (browser hangup, network drop, etc.) regardless of how it
    # ended. We use the cross-worker broadcast helper so the rep gets the
    # event even if their WebSocket isn't on this worker.
    try:
        # Twilio status_callback_event=["initiated","ringing","answered","completed"]
        # — "completed" is the canonical "this leg ended" signal. Other
        # values that mean ended (no-answer, busy, failed, canceled) can
        # also arrive depending on how the participant disconnected.
        if CallStatus in ("completed", "failed", "no-answer", "busy", "canceled"):
            try:
                from app.routes.admin_ws_api import broadcast_coach_left_to_rep
                try:
                    rep_id_int = int(rep_id)
                except (TypeError, ValueError):
                    rep_id_int = rep_id
                await broadcast_coach_left_to_rep(
                    rep_id=rep_id_int,
                    call_sid=call_sid,
                    coach_id=coach_id,
                    coach_name=coach_name,
                )
            except Exception as broadcast_err:
                logger.warning(
                    f"[COACH-STATUS] coach_left broadcast failed: {broadcast_err}"
                )

            # If the coach's leg ended for any reason, remove them from the
            # participants list so the live-calls UI reflects reality.
            try:
                new_participants = [
                    p for p in coach_participants
                    if str(p.get("coach_id")) != str(coach_id)
                ]
                if len(new_participants) != len(coach_participants):
                    wt["coach_participants"] = new_participants
                    store.set_warm_transfer(call_sid, wt)
            except Exception as redis_err:
                logger.warning(
                    f"[COACH-STATUS] Failed to update coach_participants for "
                    f"{call_sid}: {redis_err}"
                )
    except Exception as e:
        logger.debug(f"[COACH-STATUS] Broadcast failed: {e}")

    return {"status": "ok"}


@router.post("/webhook/inbound")
async def webhook_inbound_call(
    request: Request,
    CallSid: str = Form(None),
    From: str = Form(None),
    To: str = Form(None),
    _sig=Depends(verify_twilio_signature),
):
    """
    Twilio webhook: Handle inbound calls to any of our Twilio numbers.

    When a lead calls back one of our numbers, this forwards the call
    to the configured rep phone number.
    """
    from twilio.twiml.voice_response import VoiceResponse, Dial
    from app.services.auto_dialer_service import RepDialerSessionManager
    import sys

    sys.stderr.write(f"[INBOUND] Call from {From} to {To} (CallSid: {CallSid})\n")
    sys.stderr.flush()
    logger.info(f"Inbound call received: {From} -> {To} (CallSid: {CallSid})")

    # Get any active session for the rep phone number
    manager = RepDialerSessionManager.get_instance_sync()
    sessions = manager.get_all_sessions()

    rep_number = "+18447079193"  # Default
    if sessions:
        session = list(sessions.values())[0]
        rep_number = session._config.rep_phone_number or rep_number

    sys.stderr.write(f"[INBOUND] Forwarding to rep: {rep_number}\n")
    sys.stderr.flush()

    response = VoiceResponse()

    # Play a brief message
    response.say(
        "Thank you for calling back. Please hold while we connect you.",
        voice="Polly.Matthew"
    )

    # Dial the rep
    dial = Dial(
        caller_id=To,  # Use the Twilio number they called as caller ID
        timeout=30,
        action="/auto-dialer/webhook/inbound-status"
    )
    dial.number(rep_number)
    response.append(dial)

    logger.info(f"Forwarding inbound call from {From} to rep {rep_number}")

    return Response(
        content=str(response),
        media_type="application/xml"
    )


@router.post("/webhook/inbound-status")
async def webhook_inbound_status(
    request: Request,
    DialCallStatus: str = Form(None),
    CallSid: str = Form(None),
    DialCallSid: str = Form(None),
    DialCallDuration: str = Form(None),
    _sig=Depends(verify_twilio_signature),
):
    """
    Twilio webhook: Called after inbound call dial completes.

    Handles cases where rep doesn't answer.
    """
    from twilio.twiml.voice_response import VoiceResponse
    import sys

    sys.stderr.write(f"[INBOUND-STATUS] DialCallStatus={DialCallStatus}, CallSid={CallSid}, DialCallSid={DialCallSid}, Duration={DialCallDuration}\n")
    sys.stderr.flush()
    logger.info(f"Inbound call status: {DialCallStatus} (CallSid: {CallSid})")

    response = VoiceResponse()

    # Only show "not available" message for actual failures
    if DialCallStatus in ["no-answer", "busy", "failed", "canceled"]:
        response.say(
            "We're sorry, no one is available to take your call right now. "
            "Please try again later or leave a message after the beep.",
            voice="Polly.Matthew"
        )
        # Optionally record a voicemail
        response.record(
            max_length=120,
            transcribe=False,
            play_beep=True
        )

    return Response(
        content=str(response),
        media_type="application/xml"
    )


# =============================================================================
# Parallel Transfer Webhooks (Enqueue-based transfer system)
# =============================================================================

@router.post("/webhook/rep-dequeue")
async def webhook_rep_dequeue(request: Request, queue: str = "", _sig=Depends(verify_twilio_signature)):
    """
    Twilio webhook: Called when rep/CTM answers their phone.

    Connects them to the lead waiting in the specified queue.
    This is part of the parallel transfer system - the rep answers
    and is immediately connected to the queued lead.
    """
    from twilio.twiml.voice_response import VoiceResponse, Dial
    import urllib.parse
    import sys

    queue_name = urllib.parse.unquote(queue) if queue else ""

    sys.stderr.write(f"[REP-DEQUEUE] Rep answered, connecting to queue: {queue_name}\n")
    sys.stderr.flush()
    logger.info(f"Rep answered, connecting to queue: {queue_name}")

    response = VoiceResponse()

    # Connect rep to the queue - this bridges them with the waiting lead
    # The dial.queue() method connects the rep to the named queue where the lead is waiting
    dial = Dial()
    dial.queue(queue_name)
    response.append(dial)

    return Response(
        content=str(response),
        media_type="application/xml"
    )


@router.post("/webhook/rep-dial-status")
async def webhook_rep_dial_status(
    request: Request,
    original_sid: str = "",
    CallSid: str = Form(None),
    CallStatus: str = Form(None),
    CallDuration: str = Form(None),
    _sig=Depends(verify_twilio_signature),
):
    """
    Twilio webhook: Status updates for the rep dial leg.

    Tracks if rep answered, busy, no-answer, etc.
    If rep didn't answer, we may need to handle the queued lead
    (they'll eventually timeout from the queue).
    """
    import sys

    sys.stderr.write(f"[REP-DIAL-STATUS] Rep call {CallSid} -> {CallStatus} "
                     f"(original lead call: {original_sid}, duration: {CallDuration})\n")
    sys.stderr.flush()
    logger.info(f"Rep dial status: {CallStatus} for rep call {CallSid}, original call {original_sid}")

    # When the rep's softphone answers (CallStatus=in-progress fires the moment
    # the WebRTC leg accepts), stamp rep_picked_up_at on the parent call_record
    # so the watchdog can tell this is a live conversation. Without this stamp
    # the watchdog cannot distinguish "rep talking to a lead" from "voicemail
    # bleeding into a dead browser" while heartbeat is stale, and ends up
    # hanging up live calls when the rep's tab is backgrounded (e.g., switched
    # to BEN to enter insurance info).
    if CallStatus == "in-progress" and original_sid:
        try:
            from app.services.dialer_redis_store import get_dialer_store
            from datetime import datetime
            store = get_dialer_store()
            redis_result = store.get_active_call(original_sid)
            if redis_result:
                _rep_id, parent_call = redis_result
                # Idempotent: only set on first transition to in-progress.
                if getattr(parent_call, "rep_picked_up_at", None) is None:
                    parent_call.rep_picked_up_at = datetime.utcnow()
                    if not parent_call.rep_call_sid:
                        parent_call.rep_call_sid = CallSid
                    store.update_active_call(original_sid, parent_call)
                    sys.stderr.write(
                        f"[REP-DIAL-STATUS] Marked rep_picked_up_at for {original_sid} "
                        f"(rep leg {CallSid})\n"
                    )
                    sys.stderr.flush()
        except Exception as e:
            logger.warning(f"[REP-DIAL-STATUS] Failed to stamp rep_picked_up_at for {original_sid}: {e}")

    # If rep didn't answer (no-answer, busy, failed), the lead is still in queue
    # They'll hear hold music until the queue times out
    # We could optionally hang up the queued lead here, but letting queue timeout
    # is simpler and the lead can hang up if they don't want to wait
    if CallStatus in ["no-answer", "busy", "failed"]:
        logger.warning(f"Rep did not answer ({CallStatus}) for original call {original_sid}")
        # TODO: Could optionally end the queued lead's call here
        # For now, let the queue wait timeout handle it

    # === LIVE_CALL ANALYTICS PATH ===
    # When the dialer is in standalone mode with eager Conference (Feature 1),
    # the lead's TwiML no longer has a <Dial action=> URL, so the legacy
    # /webhook/transfer-complete handler does NOT fire for normal calls.
    # The rep leg's `completed` status callback is now the signal that the
    # call has ended — write the analytics row here for live_call kinds.
    # CTM mode is unchanged; it still goes through /webhook/transfer-complete.
    if CallStatus == "completed" and original_sid:
        try:
            from app.services.dialer_redis_store import get_dialer_store
            store = get_dialer_store()
            wt = store.get_warm_transfer(original_sid)
            if wt and wt.get("kind") == "live_call":
                # Guard: async-AMD voicemail auto-hangup may have already
                # written analytics for this call. Don't double-write.
                if store.is_timeout_handled(original_sid):
                    sys.stderr.write(
                        f"[REP-DIAL-STATUS] {original_sid} already handled by async AMD — "
                        f"skipping analytics\n"
                    )
                    sys.stderr.flush()
                else:
                    await _write_live_call_analytics(
                        original_sid=original_sid,
                        rep_call_sid=CallSid,
                        duration_seconds=int(CallDuration) if CallDuration and CallDuration.isdigit() else 0,
                    )
        except Exception as e:
            logger.error(
                f"[REP-DIAL-STATUS] live_call analytics write failed for {original_sid}: {e}",
                exc_info=True,
            )

    return Response(content="", media_type="application/xml")


async def _write_live_call_analytics(
    original_sid: str,
    rep_call_sid: str,
    duration_seconds: int,
) -> None:
    """
    Write the call-completion analytics row for an eager-Conference (live_call)
    rep<->lead call. Mirrors the bridged_outcome logic in
    /webhook/transfer-complete: 'voicemail' if talk time was below the
    minimum, otherwise 'completed'.

    This is the replacement analytics path for the Conference connect mode —
    the legacy <Dial action=> URL no longer fires under Conference, so the
    rep-leg completion event is the new analytics trigger.
    """
    import sys
    from datetime import datetime, timedelta

    from app.services.dialer_redis_store import get_dialer_store
    from app.services.rep_analytics_service import RepAnalyticsService
    from app.db.session import SessionLocal
    from app.constants.dialer_outcomes import MIN_TALK_SECONDS

    store = get_dialer_store()
    redis_result = store.get_active_call(original_sid)
    if not redis_result:
        sys.stderr.write(
            f"[LIVE-CALL-ANALYTICS] No active call for {original_sid} — skipping\n"
        )
        sys.stderr.flush()
        return

    rep_id, call_record = redis_result
    org_id = getattr(call_record, "organization_id", None)

    # Mirror the logic in /webhook/transfer-complete (lines 996-1036):
    # under MIN_TALK_SECONDS = the rep heard a voicemail and bailed.
    if duration_seconds > 0:
        bridged_outcome = "voicemail" if duration_seconds < MIN_TALK_SECONDS else "completed"
        now = datetime.utcnow()

        try:
            call_record.rep_connected = True
            call_record.rep_connected_at = now
            store.update_active_call(original_sid, call_record)
        except Exception as e:
            sys.stderr.write(
                f"[LIVE-CALL-ANALYTICS] Failed to stamp rep_connected_at for "
                f"{original_sid}: {e}\n"
            )
            sys.stderr.flush()

        with SessionLocal() as analytics_db:
            RepAnalyticsService.update_call_status(
                call_sid=original_sid,
                status="transferred",
                timestamp=now - timedelta(seconds=duration_seconds),
                organization_id=org_id,
                db=analytics_db,
            )
            RepAnalyticsService.complete_call_attempt(
                call_sid=original_sid,
                outcome=bridged_outcome,
                ended_at=now,
                total_duration=duration_seconds,
                transfer_success=True,
                organization_id=org_id,
                db=analytics_db,
            )

        sys.stderr.write(
            f"[LIVE-CALL-ANALYTICS] Wrote {bridged_outcome} for {original_sid} "
            f"(rep leg {rep_call_sid}, duration={duration_seconds}s)\n"
        )
        sys.stderr.flush()
    else:
        # Duration 0 = rep leg ended without ever connecting (no-answer / busy /
        # failed already covered above; this is the "completed with 0s" edge
        # case where Twilio reports completed but no media flowed). Treat as
        # screening_detected like /webhook/transfer-complete does.
        with SessionLocal() as analytics_db:
            RepAnalyticsService.complete_call_attempt(
                call_sid=original_sid,
                outcome="screening_detected",
                ended_at=datetime.utcnow(),
                total_duration=0,
                transfer_success=False,
                organization_id=org_id,
                db=analytics_db,
            )
        sys.stderr.write(
            f"[LIVE-CALL-ANALYTICS] Wrote screening_detected for {original_sid} "
            f"(rep leg ended with 0 duration)\n"
        )
        sys.stderr.flush()


@router.post("/webhook/enqueue-status")
async def webhook_enqueue_status(
    request: Request,
    call_sid: str = "",
    QueueResult: str = Form(None),
    QueueSid: str = Form(None),
    QueueTime: str = Form(None),
    _sig=Depends(verify_twilio_signature),
):
    """
    Twilio webhook: Called when the Enqueue action completes.

    QueueResult values:
    - 'bridged': Lead was connected to rep (success!)
    - 'queue-full': Queue was full
    - 'hangup': Lead hung up while waiting
    - 'leave': Lead left via <Leave> or timeout
    - 'error': System error
    """
    import sys

    sys.stderr.write(f"[ENQUEUE-STATUS] Call {call_sid} enqueue result: {QueueResult} "
                     f"(queue: {QueueSid}, wait time: {QueueTime}s)\n")
    sys.stderr.flush()
    logger.info(f"Enqueue status: call {call_sid} result={QueueResult}, wait_time={QueueTime}s")

    if QueueResult == "bridged":
        logger.info(f"Lead call {call_sid} successfully bridged to rep after {QueueTime}s wait")
    elif QueueResult == "hangup":
        logger.info(f"Lead call {call_sid} hung up while waiting in queue (waited {QueueTime}s)")
    elif QueueResult == "leave":
        logger.info(f"Lead call {call_sid} left queue (timeout or leave) after {QueueTime}s")
    else:
        logger.warning(f"Lead call {call_sid} enqueue failed: {QueueResult}")

    return Response(content="", media_type="application/xml")


# =============================================================================
# Dial Status Webhook (for detecting if rep actually answered)
# =============================================================================

@router.post("/webhook/transfer-complete")
async def webhook_transfer_complete(
    request: Request,
    call_sid: str = "",
    DialCallStatus: str = Form(None),
    DialCallSid: str = Form(None),
    DialCallDuration: str = Form(None),
    _sig=Depends(verify_twilio_signature),
):
    """
    Twilio webhook: Called when the <Dial> to CTM completes (action URL).

    This fires after the direct transfer call ends. The lead's call is still
    active at this point, so we return TwiML (hangup) to end it.

    Query params:
        call_sid: The original lead call SID (passed from the action URL)

    DialCallStatus values:
    - 'completed': CTM answered and call happened
    - 'no-answer': CTM didn't pick up
    - 'busy': CTM line busy
    - 'canceled': Lead hung up before CTM answered
    - 'failed': Technical failure
    """
    from twilio.twiml.voice_response import VoiceResponse
    from app.services.auto_dialer_service import CallOutcome
    from datetime import datetime
    import sys

    sys.stderr.write(f"[TRANSFER-COMPLETE] call_sid={call_sid}, DialCallStatus={DialCallStatus}, "
                     f"DialCallSid={DialCallSid}, Duration={DialCallDuration}\n")
    sys.stderr.flush()
    logger.info(f"Transfer complete: call_sid={call_sid}, status={DialCallStatus}, duration={DialCallDuration}")

    service = get_service_for_call(call_sid)

    # Look up call from Redis (single source of truth)
    from app.services.dialer_redis_store import get_dialer_store
    store = get_dialer_store()
    redis_result = store.get_active_call(call_sid)

    if redis_result:
        rep_id, call_record = redis_result
        duration = int(DialCallDuration) if DialCallDuration and DialCallDuration.isdigit() else 0

        # Guard: skip analytics if async AMD already handled this call (voicemail auto-hangup)
        if store.is_timeout_handled(call_sid):
            sys.stderr.write(f"[TRANSFER-COMPLETE] {call_sid} already handled by async AMD — skipping analytics\n")
            sys.stderr.flush()
            logger.info(f"[TRANSFER-COMPLETE] {call_sid} already handled by async AMD — skipping")
            response = VoiceResponse()
            response.hangup()
            return Response(content=str(response), media_type="application/xml")

        if DialCallStatus == "completed" and duration > 0:
            call_record.rep_connected = True
            call_record.rep_connected_at = datetime.utcnow()
            store.update_active_call(call_sid, call_record)
            sys.stderr.write(f"[TRANSFER-COMPLETE] Rep connected for {call_sid}, duration={duration}s\n")
            sys.stderr.flush()

            # Rep was bridged. If they talked long enough, it was a real call
            # (outcome='completed'). If they hung up within MIN_TALK_SECONDS,
            # they heard a voicemail greeting and bailed — that's 'voicemail'.
            from app.constants.dialer_outcomes import MIN_TALK_SECONDS
            bridged_outcome = 'voicemail' if duration < MIN_TALK_SECONDS else 'completed'

            try:
                from app.services.rep_analytics_service import RepAnalyticsService
                from app.db.session import SessionLocal
                from datetime import timedelta
                now = datetime.utcnow()
                org_id = call_record.organization_id if hasattr(call_record, 'organization_id') else None
                with SessionLocal() as analytics_db:
                    # Set transferred_at = now - duration (approx when rep connected)
                    # so talk_time can be computed in complete_call_attempt.
                    RepAnalyticsService.update_call_status(
                        call_sid=call_sid,
                        status='transferred',
                        timestamp=now - timedelta(seconds=duration),
                        organization_id=org_id,
                        db=analytics_db,
                    )
                    RepAnalyticsService.complete_call_attempt(
                        call_sid=call_sid,
                        outcome=bridged_outcome,
                        ended_at=now,
                        total_duration=duration,
                        transfer_success=True,
                        organization_id=org_id,
                        db=analytics_db,
                    )
            except Exception as e:
                logger.error(f"[TRANSFER-COMPLETE] Analytics write failed for {call_sid}: {e}")
                _record_analytics_write_failure("transfer_complete")

        elif DialCallStatus in ["no-answer", "busy", "canceled", "failed"]:
            call_record.rep_connected = False
            store.update_active_call(call_sid, call_record)
            sys.stderr.write(f"[TRANSFER-COMPLETE] Rep NOT connected for {call_sid}, status={DialCallStatus}\n")
            sys.stderr.flush()

            # Write analytics: call answered but rep didn't connect
            try:
                from app.services.rep_analytics_service import RepAnalyticsService
                from app.db.session import SessionLocal
                dial_outcome = 'screening_detected' if DialCallStatus == 'no-answer' else DialCallStatus
                org_id = call_record.organization_id if hasattr(call_record, 'organization_id') else None
                with SessionLocal() as analytics_db:
                    RepAnalyticsService.complete_call_attempt(
                        call_sid=call_sid,
                        outcome=dial_outcome,
                        ended_at=datetime.utcnow(),
                        total_duration=0,
                        transfer_success=False,
                        organization_id=org_id,
                        db=analytics_db,
                    )
            except Exception as e:
                logger.error(f"[TRANSFER-COMPLETE] Analytics write failed for {call_sid}: {e}")

            # Auto-end the CTM call leg if it's still active (e.g., still ringing)
            if DialCallSid:
                try:
                    from app.core.config import settings
                    from twilio.rest import Client
                    twilio_client = Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)
                    twilio_client.calls(DialCallSid).update(status="completed")
                    sys.stderr.write(f"[TRANSFER-COMPLETE] Ended CTM leg {DialCallSid} after lead disconnect\n")
                    sys.stderr.flush()
                except Exception as e:
                    # Call may already be ended — that's fine
                    logger.debug(f"[TRANSFER-COMPLETE] Could not end CTM leg {DialCallSid}: {e}")

            # Clear decision state and make rep available via Redis
            store.set_meta(rep_id, awaiting_decision=False, pending_decision_lead_id="")
            store.update_state_fields(rep_id, rep_available=True)

            # Broadcast disconnect alert to frontend
            reason_map = {
                "canceled": "Lead hung up",
                "no-answer": "CTM no answer",
                "busy": "CTM busy",
                "failed": "Transfer failed",
            }
            try:
                from app.routes.admin_ws_api import broadcast_call_ended_to_rep
                import asyncio
                asyncio.create_task(broadcast_call_ended_to_rep(
                    rep_id=rep_id,
                    call_sid=call_sid,
                    reason=reason_map.get(DialCallStatus, "Transfer ended"),
                ))
            except Exception as e:
                logger.warning(f"[TRANSFER-COMPLETE] Failed to broadcast disconnect: {e}")

            # Get lead from Redis and schedule retry via local service if available
            if service:
                lead = store.get_lead_for_call(rep_id, str(call_record.lead_id))
                if lead:
                    lead.last_outcome = CallOutcome.SCREENING
                    lead.status = 'new'
                    service._schedule_retry(lead)
                    sys.stderr.write(f"[TRANSFER-COMPLETE] Scheduled retry for lead {lead.id}\n")
                    sys.stderr.flush()
    elif not service:
        logger.warning(f"[TRANSFER-COMPLETE] Call {call_sid} not found in Redis or local")

    # Hang up the lead's call since the transfer is done
    response = VoiceResponse()
    response.hangup()
    return Response(content=str(response), media_type="application/xml")


@router.post("/webhook/ctm-call-start")
async def webhook_ctm_call_start(request: Request, _auth: str = Depends(verify_ctm_webhook)):
    """
    CTM webhook: Fired at the beginning of a call to our tracking number.

    Matches the incoming call to a pending transfer and updates the CTM
    call record with the lead's real name.
    """
    from app.core.config import settings as app_settings
    if app_settings.DIALER_MODE == "standalone":
        return {"status": "ok", "mode": "standalone", "matched": False}

    import sys
    from app.services.ctm_service import match_transfer, update_ctm_call

    try:
        content_type = request.headers.get("content-type", "")
        if "json" in content_type:
            payload = await request.json()
        else:
            form = await request.form()
            payload = dict(form)

        ctm_call_id = str(payload.get("id", ""))
        caller_number = payload.get("caller_number", "")

        sys.stderr.write(
            f"[CTM-WEBHOOK] Received: ctm_call_id={ctm_call_id}, "
            f"caller_number={caller_number}\n"
        )
        sys.stderr.flush()

        if not ctm_call_id or not caller_number:
            return {"status": "ok", "matched": False, "reason": "missing_fields"}

        # Redis idempotency: skip duplicate CTM call-start events
        from app.services.cache_service import get_redis_client
        redis_client = get_redis_client()
        dedup_key = f"ctm_webhook:{ctm_call_id}"
        if redis_client:
            try:
                if not redis_client.set(dedup_key, "1", ex=3600, nx=True):
                    logger.info(f"[CTM-WEBHOOK] Duplicate (Redis): ctm_call_id={ctm_call_id}")
                    return {"status": "ok", "matched": False, "reason": "duplicate"}
            except Exception as e:
                logger.warning(f"[CTM-WEBHOOK] Redis dedup failed: {e}")

        transfer = match_transfer(caller_number)
        if not transfer:
            return {"status": "ok", "matched": False, "reason": "no_match"}

        success = await update_ctm_call(
            ctm_call_id=ctm_call_id,
            caller_name=transfer.lead_name,
            lead_state=transfer.lead_state,
            facility=transfer.facility,
            source=transfer.source,
            rep_name=transfer.rep_name,
        )

        return {
            "status": "ok",
            "matched": True,
            "updated": success,
            "lead_name": transfer.lead_name,
        }

    except Exception as e:
        logger.error(f"[CTM-WEBHOOK] Error: {e}")
        return {"status": "error", "message": str(e)}


@router.post("/webhook/dial-status")
async def webhook_dial_status(
    request: Request,
    CallSid: str = Form(...),
    DialCallStatus: str = Form(None),
    DialCallSid: str = Form(None),
    DialCallDuration: str = Form(None),
    _sig=Depends(verify_twilio_signature),
):
    """
    Twilio webhook: Called when the Dial (transfer to rep) completes.

    This webhook tells us whether the rep actually answered the transfer call.
    This is critical for iPhone screening detection - if the lead's phone
    screening answered but the rep never got connected, we need to retry.

    DialCallStatus values:
    - 'completed': Rep answered and conversation happened
    - 'no-answer': Rep didn't pick up (30s timeout)
    - 'busy': Rep line busy
    - 'canceled': Lead hung up before rep answered (iPhone screening!)
    - 'failed': Technical failure
    """
    from twilio.twiml.voice_response import VoiceResponse
    from datetime import datetime
    from app.services.auto_dialer_service import CallOutcome
    import sys

    sys.stderr.write(f"[DIAL-STATUS] CallSid={CallSid}, DialCallStatus={DialCallStatus}, "
                     f"DialCallSid={DialCallSid}, Duration={DialCallDuration}\n")
    sys.stderr.flush()
    logger.info(f"Dial status callback: CallSid={CallSid}, DialCallStatus={DialCallStatus}, Duration={DialCallDuration}")

    # Find the service that owns this call
    service = get_service_for_call(CallSid)

    if service is None:
        # Try Redis for cross-instance webhook handling
        redis_result = get_call_from_redis(CallSid)
        if redis_result:
            rep_id, call_record = redis_result
            logger.info(f"[DIAL-STATUS] Call {CallSid} found in Redis for rep {rep_id} (cross-instance)")
            await _handle_dial_status_via_redis(CallSid, DialCallStatus, DialCallDuration, rep_id, call_record)
        else:
            # No local service, no Redis entry — fall back to the DB so we
            # don't leak this webhook. Same rationale as /webhook/status.
            logger.warning(f"[DIAL-STATUS] No service/Redis for {CallSid} — DB fallback")
            await _finalize_dial_status_via_db(CallSid, DialCallStatus, DialCallDuration)
        return Response(content="", status_code=200)

    # Get the call record from Redis (single source of truth)
    from app.services.dialer_redis_store import get_dialer_store
    store = get_dialer_store()
    redis_result = store.get_active_call(CallSid)

    if not redis_result:
        logger.warning(f"[DIAL-STATUS] Call {CallSid} not found in Redis")
        return Response(content="", status_code=200)

    rep_id, call_record = redis_result

    # Parse duration
    duration = int(DialCallDuration) if DialCallDuration and DialCallDuration.isdigit() else 0

    if DialCallStatus == "completed" and duration > 0:
        # Rep actually answered and spoke to lead!
        call_record.rep_connected = True
        call_record.rep_connected_at = datetime.utcnow()
        store.update_active_call(CallSid, call_record)
        logger.info(f"[DIAL-STATUS] Rep CONNECTED for call {CallSid} - duration={duration}s")
        sys.stderr.write(f"[DIAL-STATUS] Rep connected for {CallSid}, duration={duration}s\n")
        sys.stderr.flush()

    elif DialCallStatus in ["no-answer", "busy", "canceled", "failed"]:
        # Rep never answered - this is iPhone screening or rep unavailable
        call_record.rep_connected = False
        store.update_active_call(CallSid, call_record)
        logger.warning(f"[DIAL-STATUS] Rep NOT connected for call {CallSid} - status={DialCallStatus}")
        sys.stderr.write(f"[DIAL-STATUS] Rep NOT connected for {CallSid}, status={DialCallStatus}\n")
        sys.stderr.flush()

        # Clear awaiting_decision and make rep available via Redis
        store.set_meta(rep_id, awaiting_decision=False, pending_decision_lead_id="")
        store.update_state_fields(rep_id, rep_available=True)

        # Schedule retry via local service if available
        if service:
            lead = store.get_lead_for_call(rep_id, str(call_record.lead_id))
            if lead:
                lead.last_outcome = CallOutcome.SCREENING
                lead.status = 'new'
                service._schedule_retry(lead)
                logger.info(f"[DIAL-STATUS] Scheduled retry for lead {lead.id}")
                sys.stderr.write(f"[DIAL-STATUS] Scheduled retry for lead {lead.id}\n")
                sys.stderr.flush()
            else:
                logger.warning(f"[DIAL-STATUS] Lead not found in Redis for call {CallSid} (lead_id: {call_record.lead_id})")

    # Return empty response (Twilio doesn't expect TwiML here)
    return Response(content="", status_code=200)


# =============================================================================
# Redis-Only Webhook Handlers (Cross-Instance)
# =============================================================================
# These handle webhooks when the call belongs to a session on another instance.
# They read/write Redis directly instead of using the AutoDialerService.
# =============================================================================

async def _handle_answered_via_redis(call_sid: str, answered_by: Optional[str], rep_id: int, call_record):
    """Handle call-answered webhook using Redis data (cross-instance)."""
    from twilio.twiml.voice_response import VoiceResponse
    from app.services.dialer_redis_store import get_dialer_store
    import sys

    store = get_dialer_store()
    response = VoiceResponse()

    machine_detected = answered_by in ["machine_start", "machine_end_beep", "machine_end_silence", "fax"]

    if machine_detected:
        logger.info(f"[AMD-REDIS] Machine detected ({answered_by}) for {call_sid} rep {rep_id}")
        # Update Redis state: free the rep, clear pending decision
        store.update_state_fields(rep_id, rep_available=True)
        store.set_meta(rep_id, awaiting_decision=False, pending_decision_lead_id="")
        store.remove_active_call(rep_id, call_sid)

        # Pre-bridge AMD machine detection → outcome='no_answer' (lead didn't
        # pick up; their voicemail answered). 'voicemail' outcome is reserved
        # for rep-bridged + talk_time < MIN_TALK_SECONDS.
        try:
            from app.services.rep_analytics_service import RepAnalyticsService
            from app.db.session import SessionLocal
            from datetime import datetime

            with SessionLocal() as analytics_db:
                RepAnalyticsService.complete_call_attempt(
                    call_sid=call_sid,
                    outcome='no_answer',
                    ended_at=datetime.utcnow(),
                    total_duration=0,
                    transfer_success=False,
                    organization_id=call_record.organization_id if hasattr(call_record, 'organization_id') else None,
                    db=analytics_db,
                )
        except Exception as e:
            logger.error(f"[AMD-REDIS] Analytics tracking failed for {call_sid}: {e}")
            _record_analytics_write_failure("amd_redis")

        response.hangup()
        return Response(content=str(response), media_type="application/xml")

    # Human answered — generate transfer TwiML from Redis config
    logger.info(f"[AMD-REDIS] Human detected ({answered_by}) for {call_sid} rep {rep_id} — generating transfer TwiML")

    config = store.get_config(rep_id)
    lead = store.get_lead_for_call(rep_id, call_record.lead_id) if call_record.lead_id else None

    # Generate the same TwiML as handle_call_answered but without the service instance
    from app.core.config import settings
    base_url = settings.TWILIO_WEBHOOK_BASE_URL

    if settings.DIALER_MODE == "standalone":
        # STANDALONE MODE: Bridge to rep's browser via Twilio Client.
        # The pause gives async AMD time to classify voicemails before the
        # rep is bridged in — if AMD returns "machine" during the pause, the
        # async-amd-result webhook hangs up the call and the rep never hears
        # the voicemail greeting. Aligned with the in-process path
        # (auto_dialer_service.handle_call_answered): 2s pause + 3500ms AMD
        # budget so AMD typically resolves before the rep audio bridges.
        client_identity = f"rep_{rep_id}"
        sys.stderr.write(f"[AMD-REDIS] STANDALONE: Bridging {call_sid} to Client {client_identity} (2s AMD window)\n")
        sys.stderr.flush()

        response.pause(length=2)

        dial = response.dial(
            caller_id=call_record.from_number if call_record and call_record.from_number else None,
            timeout=30,
            action=f"{base_url}/auto-dialer/webhook/dial-status",
        )
        dial.client(client_identity)
        transfer_number = client_identity  # For broadcast below
    else:
        # CTM MODE: Transfer to CTM queue number or rep phone
        meta = store.get_meta(rep_id)
        ctm_queue_number = meta.get("ctm_queue_number", "")

        transfer_number = None
        if ctm_queue_number:
            transfer_number = ctm_queue_number
        elif lead and hasattr(lead, 'facility_transfer_number') and lead.facility_transfer_number:
            transfer_number = lead.facility_transfer_number
        elif config:
            transfer_number = config.rep_phone_number

        if not transfer_number:
            logger.error(f"[AMD-REDIS] No transfer number for rep {rep_id} call {call_sid}")
            response.say("We're sorry, we cannot connect your call at this time.", voice="Polly.Matthew")
            response.hangup()
            return Response(content=str(response), media_type="application/xml")

        sys.stderr.write(f"[AMD-REDIS] CTM: Transferring {call_sid} to {transfer_number} for rep {rep_id}\n")
        sys.stderr.flush()

        dial = response.dial(
            caller_id=call_record.from_number if call_record and call_record.from_number else None,
            timeout=30,
            action=f"{base_url}/auto-dialer/webhook/dial-status",
        )
        dial.number(transfer_number)

    # Update Redis state
    store.update_state_fields(rep_id, rep_available=False)
    from datetime import datetime
    store.set_meta(rep_id, awaiting_decision=True, pending_decision_lead_id=str(call_record.lead_id or ""), awaiting_decision_since=datetime.utcnow().isoformat())
    store.increment_counter(rep_id, "transferred_today")

    # Broadcast full call_transferred event (direct WS + Redis pub/sub)
    # This mirrors the same-instance path in handle_call_answered() so the
    # claim modal gets all lead data instantly regardless of which instance
    # handles the webhook.
    try:
        from app.routes.admin_ws_api import broadcast_call_transferred_to_rep
        import asyncio

        lead_attempts = lead.attempts if lead and hasattr(lead, 'attempts') else 0
        lead_last_outcome = None
        if lead and hasattr(lead, 'last_outcome') and lead.last_outcome:
            lead_last_outcome = lead.last_outcome.value if hasattr(lead.last_outcome, 'value') else str(lead.last_outcome)

        await broadcast_call_transferred_to_rep(
            rep_id=rep_id,
            call_sid=call_sid,
            lead_name=call_record.lead_name if hasattr(call_record, 'lead_name') else None,
            lead_phone=call_record.to_number if hasattr(call_record, 'to_number') else "",
            facility_name=call_record.account_name if hasattr(call_record, 'account_name') else None,
            lead_state=call_record.lead_state if hasattr(call_record, 'lead_state') else None,
            form_responses=call_record.form_responses if hasattr(call_record, 'form_responses') else None,
            transfer_to_number=transfer_number,
            lead_id=str(call_record.lead_id) if call_record.lead_id else None,
            campaign_name=call_record.campaign_name if hasattr(call_record, 'campaign_name') else None,
            ad_name=call_record.ad_name if hasattr(call_record, 'ad_name') else None,
            form_name=call_record.form_name if hasattr(call_record, 'form_name') else None,
            attempts=lead_attempts,
            last_outcome=lead_last_outcome,
            agent_id=call_record.agent_id if hasattr(call_record, 'agent_id') else None,
            agent_name=call_record.agent_name if hasattr(call_record, 'agent_name') else None,
            from_number=call_record.from_number if hasattr(call_record, 'from_number') else None,
        )
    except Exception as e:
        logger.error(f"[AMD-REDIS] Failed to broadcast call_transferred: {e}")

    return Response(content=str(response), media_type="application/xml")


async def _handle_status_via_redis(call_sid: str, status: str, duration: Optional[int], rep_id: int, call_record):
    """Handle call-status webhook using Redis data (cross-instance)."""
    from app.services.dialer_redis_store import get_dialer_store

    store = get_dialer_store()

    # Check if already handled by timeout
    if store.is_timeout_handled(call_sid):
        logger.info(f"[STATUS-REDIS] Call {call_sid} already handled by timeout - skipping")
        return

    logger.info(f"[STATUS-REDIS] Call {call_sid} -> {status} for rep {rep_id} (cross-instance)")

    # For terminal statuses, clean up Redis state
    terminal_statuses = ['completed', 'failed', 'busy', 'no-answer', 'canceled']
    if status in terminal_statuses:
        store.remove_active_call(rep_id, call_sid)

        # Update counters based on status
        if status == 'completed':
            store.increment_counter(rep_id, "completed_today")
        elif status in ['no-answer', 'canceled']:
            store.increment_counter(rep_id, "no_answers_today")

        # Make rep available again (the dialing loop on the owning instance will pick this up)
        store.update_state_fields(rep_id, rep_available=True)
        store.set_meta(rep_id, awaiting_decision=False, pending_decision_lead_id="")

        # Write analytics to DB so cross-instance calls appear in reports
        # Only write if the call hasn't already been finalized by the owning instance
        try:
            from app.services.rep_analytics_service import RepAnalyticsService
            from app.db.session import SessionLocal
            from app.models.sqlalchemy_models import DialerCallAttemptDB
            from datetime import datetime

            status_to_outcome = {
                'completed': 'completed',
                'failed': 'failed',
                'busy': 'busy',
                'no-answer': 'no_answer',
                'canceled': 'no_answer',
            }
            outcome = status_to_outcome.get(status, 'failed')

            with SessionLocal() as analytics_db:
                # Check if outcome is already set (owning instance may have already finalized)
                existing = analytics_db.query(DialerCallAttemptDB.outcome).filter_by(
                    call_sid=call_sid
                ).first()
                if existing and existing.outcome:
                    logger.info(f"[STATUS-REDIS] Call {call_sid} already has outcome '{existing.outcome}' — skipping cross-instance write")
                else:
                    RepAnalyticsService.complete_call_attempt(
                        call_sid=call_sid,
                        outcome=outcome,
                        ended_at=datetime.utcnow(),
                        total_duration=duration or 0,
                        transfer_success=(status == 'completed'),
                        organization_id=call_record.organization_id if hasattr(call_record, 'organization_id') else None,
                        db=analytics_db,
                    )
        except Exception as e:
            logger.error(f"[STATUS-REDIS] Analytics tracking failed for {call_sid} status {status}: {e}")

        # Broadcast call_ended for real-time UI (claim modal auto-close)
        try:
            from app.services.auto_dialer_service import broadcast_call_ended
            import asyncio
            asyncio.create_task(broadcast_call_ended(rep_id, call_sid))
        except Exception as e:
            logger.warning(f"[STATUS-REDIS] Failed to broadcast call_ended: {e}")


async def _handle_dial_status_via_redis(call_sid: str, dial_status: Optional[str], dial_duration: Optional[str], rep_id: int, call_record):
    """Handle dial-status webhook using Redis data (cross-instance)."""
    from app.services.dialer_redis_store import get_dialer_store

    store = get_dialer_store()
    duration = int(dial_duration) if dial_duration and dial_duration.isdigit() else 0

    if dial_status == "completed" and duration > 0:
        logger.info(f"[DIAL-STATUS-REDIS] Rep CONNECTED for {call_sid} rep {rep_id}, duration={duration}s")
    elif dial_status in ["no-answer", "busy", "canceled", "failed"]:
        logger.warning(f"[DIAL-STATUS-REDIS] Rep NOT connected for {call_sid} rep {rep_id} - {dial_status}")
        # Clear decision state so dialing loop can proceed
        store.set_meta(rep_id, awaiting_decision=False, pending_decision_lead_id="")
        store.update_state_fields(rep_id, rep_available=True)

        # Write analytics to DB — call was answered (AMD passed) but rep never connected
        try:
            from app.services.rep_analytics_service import RepAnalyticsService
            from app.db.session import SessionLocal
            from datetime import datetime

            with SessionLocal() as analytics_db:
                RepAnalyticsService.complete_call_attempt(
                    call_sid=call_sid,
                    outcome='screening_detected',
                    ended_at=datetime.utcnow(),
                    total_duration=duration,
                    transfer_success=False,
                    organization_id=call_record.organization_id if hasattr(call_record, 'organization_id') else None,
                    db=analytics_db,
                )
        except Exception as e:
            logger.error(f"[DIAL-STATUS-REDIS] Analytics tracking failed for {call_sid} dial_status {dial_status}: {e}")

        # Publish event
        store.publish_event("rep_available", {
            "rep_id": rep_id,
            "reason": f"dial_status_{dial_status}",
        })
