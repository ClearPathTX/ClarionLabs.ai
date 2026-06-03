"""
Auto-Dialer "My Session" endpoints for rep self-service.

Provides per-rep authenticated endpoints for:
- Starting/stopping/pausing the dialer
- Managing lead queue and configuration
- Viewing call history and statistics
- Blocking/unblocking numbers
- Age group selection and lead decisions
"""

import logging
from typing import List, Optional
from datetime import datetime

from fastapi import APIRouter, HTTPException, Depends, Query, Request
from sqlalchemy.orm import Session
from sqlalchemy import func, Integer, or_, and_

from app.db.session import get_db, SessionLocal
from app.models.sqlalchemy_models import (
    User,
    PowerDialerLead,
    RepDialerSessionDB,
    RepActiveCallDB,
    FacilityRepAssignmentDB,
)
from app.services.lead_duplicate_sync import sync_lead_status_to_duplicates
from app.models.auto_dialer_schemas import (
    DialerConfig,
    DialerLead,
    DialerState,
    DialerCall,
    StartDialerRequest,
    PauseDialerRequest,
    AddLeadsRequest,
    TestCallRequest,
    BlockLeadRequest,
    ResetLeadRequest,
)
from app.services.auto_dialer_service import get_rep_dialer_session_sync
from app.services import salesforce_service
from app.core.security import get_current_user, get_current_active_user
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter, apply_facility_filter
from app.core.facility_context import FacilityContext, get_facility_context
from app.services.audit_service import log_audit, get_client_ip, ACTION_CREATE, ACTION_UPDATE, ACTION_DELETE

from .schemas import RepAvailableRequest, AgeGroupSelectionRequest, LeadDecisionRequest, ClientEventPayload
from .helpers import get_dialer_service, _clear_active_calls_for_lead

logger = logging.getLogger(__name__)


async def get_dialer_facility_context(
    request: Request,
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> FacilityContext:
    """Dialer-local facility context with an Epic 12 kill switch.

    The dialer is internal-only and not yet ready for the Epic 12 tenant
    facility restructure. When ``DIALER_FACILITY_SCOPING_ENABLED`` is False
    (the default), this returns a context with ``facility_id=None`` — so
    ``apply_facility_filter(q, PowerDialerLead, fctx.facility_id)`` is a no-op,
    the RLS facility session var is never set, and the strict
    ``get_facility_context`` 400/403 paths never fire. The dialer behaves
    exactly as it did pre-Epic-12 (org-scoped), regardless of the global
    facility picker / X-Facility-Id header.

    IMPORTANT: this only neutralizes the Epic 12 TENANT facility scope. The
    dialer's own ``facility_name`` / ``FacilityRepAssignmentDB`` system (the
    ``?facility=`` query param + rep-to-facility-name assignments) is separate
    and stays fully active.

    Flip ``DIALER_FACILITY_SCOPING_ENABLED`` to re-enable real scoping — it
    then delegates to the shared ``get_facility_context``.
    """
    from app.core.config import settings
    from app.core.facility_roles import FacilityAccessRole

    if settings.DIALER_FACILITY_SCOPING_ENABLED:
        return await get_facility_context(
            request=request,
            tenant=tenant,
            db=db,
            x_facility_id=request.headers.get("x-facility-id"),
        )

    # Scoping disabled → org-level context, no facility filter, no RLS var.
    return FacilityContext(
        facility=None,
        role=FacilityAccessRole.ADMIN,
        user=tenant.user,
        facility_id=None,
        tenant=tenant,
    )

router = APIRouter(tags=["Auto-Dialer - My Session"])


# =============================================================================
# Session Control Endpoints
# =============================================================================

@router.post("/my/start", response_model=DialerState)
async def start_my_dialer(
    request: StartDialerRequest,
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Start the dialer for the current authenticated rep.

    Each rep has their own independent dialer session.
    """
    # Clear any stale Redis state from previous session (e.g., rep closed tab without stopping)
    from app.services.dialer_redis_store import get_dialer_store
    store = get_dialer_store()
    store.update_state_fields(current_user.id, rep_available=True)
    store.set_meta(current_user.id, awaiting_decision=False, pending_decision_lead_id="")
    # Remove any orphaned active calls
    active_call_list = store.get_all_active_calls(current_user.id)
    for call in active_call_list:
        store.remove_active_call(current_user.id, call.call_sid)

    session = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
        organization_id=ctx.org_id,
    )

    if request.leads:
        session.add_leads(request.leads)

    if request.config:
        session.update_config(request.config)

    try:
        state = await session.start(request.config)
        return state
    except ValueError as e:
        # Handle "no facilities assigned" error
        if "no facilities assigned" in str(e).lower():
            raise HTTPException(
                status_code=400,
                detail={
                    "error": "NO_FACILITIES_ASSIGNED",
                    "message": str(e),
                    "suggestion": "Please contact your administrator to assign facilities to your account."
                }
            )
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/my/stop", response_model=DialerState)
async def stop_my_dialer(
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Stop the current rep's dialer."""
    session = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
        organization_id=ctx.org_id,
    )
    state = await session.stop()
    return state


@router.post("/my/pause", response_model=DialerState)
async def pause_my_dialer(
    request: PauseDialerRequest,
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Pause or resume the current rep's dialer."""
    session = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
        organization_id=ctx.org_id,
    )

    if request.paused:
        state = await session.pause()
    else:
        state = await session.resume()

    return state


@router.post("/my/available", response_model=DialerState)
async def set_my_availability(
    request: RepAvailableRequest,
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Set current rep's availability status."""
    session = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
        organization_id=ctx.org_id,
    )
    await session.set_rep_available(request.available)
    return session.get_state()


@router.get("/my/status", response_model=DialerState)
async def get_my_dialer_status(
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Get current rep's dialer status.

    Doubles as the client liveness signal: every poll refreshes the rep's
    client_heartbeat in Redis. _dialing_loop auto-stops the session if this
    heartbeat ages past CLIENT_HEARTBEAT_TIMEOUT_SECONDS, so a rep who closes
    their laptop without hitting Stop won't leave the dialer running.
    """
    from app.services.dialer_redis_store import get_dialer_store
    try:
        get_dialer_store().set_client_heartbeat(current_user.id)
    except Exception:
        pass  # Best-effort; never let heartbeat write block status read

    session = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
        organization_id=ctx.org_id,
    )
    return session.get_state()


@router.post("/my/client-event")
async def post_my_client_event(
    payload: ClientEventPayload,
    current_user: User = Depends(get_current_active_user),
):
    """
    Forensic breadcrumb endpoint. Browser POSTs Twilio Voice SDK lifecycle /
    error / quality events here so we have server-side evidence the next time
    a rep reports a mid-call disconnect.

    Best-effort: never raises, always returns 200 so a misbehaving client
    can't get stuck retrying.
    """
    from loguru import logger as loguru_logger
    try:
        loguru_logger.warning(
            f"[CLIENT-EVENT] rep_id={current_user.id} event={payload.event_type} "
            f"call_sid={payload.call_sid or '-'} "
            f"error_code={payload.error_code} error_message={payload.error_message!r} "
            f"warning={payload.warning_name} "
            f"warning_threshold={payload.warning_threshold} warning_values={payload.warning_values} "
            f"network={payload.network_type} downlink_mbps={payload.network_downlink_mbps} "
            f"page_visible={payload.page_visible} call_state={payload.call_state} "
            f"call_duration={payload.call_duration_seconds} "
            f"ua={(payload.user_agent or '')[:140]!r} "
            f"extra={payload.extra}"
        )
    except Exception as e:
        # Last-resort fallback so logging never breaks the endpoint
        logger.warning(f"[CLIENT-EVENT] rep_id={current_user.id} log-format failed: {e}")
    return {"ok": True}


# =============================================================================
# Lead Management Endpoints
# =============================================================================

@router.get("/my/leads")
async def get_my_assigned_leads(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
    fctx: FacilityContext = Depends(get_dialer_facility_context),
    status: Optional[str] = None,
    facility: Optional[str] = None,
    limit: int = 100,
):
    """
    Get leads assigned to the current rep.

    Scoped by the current FacilityContext — only leads from the currently
    selected facility are returned. Org admins in "all facilities" mode
    (X-Facility-Id: all) see leads across every facility in the org.
    """
    ctx = fctx.tenant
    query = db.query(PowerDialerLead).filter(
        PowerDialerLead.assigned_rep_id == current_user.id,
        PowerDialerLead.organization_id == ctx.org_id,
    )
    # Epic 12 Phase 3.8 — restrict to current facility unless org admin
    # opted into all-facilities mode (fctx.facility_id is None).
    query = apply_facility_filter(query, PowerDialerLead, fctx.facility_id)

    if status:
        query = query.filter(PowerDialerLead.dialer_status == status)

    if facility:
        query = query.filter(PowerDialerLead.facility_name == facility)

    leads = query.limit(limit).all()

    return [
        {
            "id": lead.id,
            "phone": lead.phone_number,
            "first_name": lead.full_name,
            "last_name": None,
            "facility_name": lead.facility_name,
            "dialer_status": lead.dialer_status,
            "call_attempts": lead.attempts or 0,
            "last_call_at": lead.last_call_at,
            "salesforce_lead_id": lead.salesforce_lead_id,
            "salesforce_instance_url": lead.salesforce_instance_url,
        }
        for lead in leads
    ]


@router.get("/my/facilities")
async def get_my_facilities(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
    fctx: FacilityContext = Depends(get_dialer_facility_context),
):
    """
    Get list of facilities with leads assigned to current rep.

    In facility-scoped mode this returns at most a single row (the
    current facility); in all-facilities mode it groups across every
    facility in the org.
    """
    ctx = fctx.tenant
    base_q = db.query(
        PowerDialerLead.facility_name,
        func.count(PowerDialerLead.id).label('total'),
        func.sum(
            func.cast(PowerDialerLead.dialer_status == 'pending', Integer)
        ).label('pending'),
    ).filter(
        PowerDialerLead.assigned_rep_id == current_user.id,
        PowerDialerLead.organization_id == ctx.org_id,
    )
    base_q = apply_facility_filter(base_q, PowerDialerLead, fctx.facility_id)
    results = base_q.group_by(PowerDialerLead.facility_name).all()

    return [
        {
            "facility_name": row.facility_name or "Unknown",
            "total_leads": row.total,
            "pending_leads": row.pending or 0,
        }
        for row in results
    ]


# =============================================================================
# Call History & Configuration Endpoints
# =============================================================================

@router.get("/my/calls", response_model=List[DialerCall])
async def get_my_recent_calls(
    limit: int = Query(50, ge=1, le=500, description="Maximum calls to return"),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Get recent call history for the current rep's session with pagination."""
    session = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
        organization_id=ctx.org_id,
    )
    return session.get_recent_calls(limit)


@router.get("/my/config", response_model=DialerConfig)
async def get_my_config(
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Get dialer configuration for current rep's session."""
    session = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
        organization_id=ctx.org_id,
    )
    return session.get_config()


@router.put("/my/config", response_model=DialerConfig)
async def update_my_config(
    config: DialerConfig,
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Update dialer configuration for current rep's session."""
    session = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
        organization_id=ctx.org_id,
    )
    return session.update_config(config)


# =============================================================================
# Queue Management Endpoints
# =============================================================================

@router.get("/my/queue", response_model=List[DialerLead])
async def get_my_queue(
    limit: int = Query(100, ge=1, le=500, description="Maximum leads to return"),
    offset: int = Query(0, ge=0, description="Number of leads to skip"),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Get leads currently in the rep's dialing queue with pagination."""
    session = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
        organization_id=ctx.org_id,
    )
    queue = session.get_queue()
    return queue[offset:offset + limit]


@router.post("/my/queue", response_model=dict)
async def add_to_my_queue(
    request: AddLeadsRequest,
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Add leads to the current rep's dialing queue."""
    session = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
        organization_id=ctx.org_id,
    )
    added = session.add_leads(request.leads)
    return {"added": added, "total_queued": len(session.get_queue())}


# =============================================================================
# Hangup Endpoint
# =============================================================================

@router.post("/my/hangup")
async def hangup_active_call(
    current_user: User = Depends(get_current_active_user),
):
    """
    Force-hangup the rep's active call via Twilio API.

    Ends the parent outbound call, which also terminates the <Dial><Client>
    child leg. Always cleans up Redis state even if no active calls found
    (handles case where call was removed from Redis but Twilio call still active).
    """
    from app.services.dialer_redis_store import get_dialer_store
    from app.core.config import settings
    from twilio.rest import Client

    store = get_dialer_store()
    rep_id = current_user.id

    # Find active calls for this rep in Redis
    try:
        active_call_list = store.get_all_active_calls(rep_id) or []
    except Exception as e:
        logger.warning(f"[HANGUP] Failed to get active calls for rep {rep_id}: {e}")
        active_call_list = []

    ended_sids = []
    errors = []
    for call_record in active_call_list:
        call_sid = call_record.call_sid
        try:
            client = Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)
            client.calls(call_sid).update(status="completed")
            ended_sids.append(call_sid)
            logger.info(f"[HANGUP] Rep {rep_id} force-ended call {call_sid}")
        except Exception as e:
            # Call may already be ended — that's fine, still clean up Redis
            ended_sids.append(call_sid)
            errors.append(str(e))
            logger.warning(f"[HANGUP] Could not end call {call_sid} (may already be ended): {e}")

    # ALWAYS clean up Redis state — even if no active calls found in Redis
    # This handles the case where call was removed from Redis but state is stale
    for call_sid in ended_sids:
        store.remove_active_call(rep_id, call_sid)
    store.update_state_fields(rep_id, rep_available=True)
    store.set_meta(rep_id, awaiting_decision=False, pending_decision_lead_id="")

    # Broadcast call_ended to frontend so claim modal closes
    try:
        from app.routes.admin_ws_api import broadcast_call_ended_to_rep
        import asyncio
        for call_sid in ended_sids:
            asyncio.create_task(broadcast_call_ended_to_rep(
                rep_id=rep_id,
                call_sid=call_sid,
                reason="Hung up by rep",
            ))
    except Exception as e:
        logger.warning(f"[HANGUP] Failed to broadcast call_ended: {e}")

    return {"status": "ok", "ended": ended_sids}


# =============================================================================
# Call Transfer Endpoint
# =============================================================================

@router.post("/my/transfer")
async def transfer_active_call(
    request: Request,
    current_user: User = Depends(get_current_active_user),
):
    """
    Transfer the rep's active call to an external phone number.

    Redirects the live Twilio call with new TwiML that dials the transfer
    destination. The rep's browser leg disconnects and the lead is seamlessly
    connected to the new number.
    """
    from app.services.dialer_redis_store import get_dialer_store
    from app.core.config import settings
    from twilio.rest import Client

    body = await request.json()
    transfer_to = body.get("transfer_to", "").strip()
    if not transfer_to:
        raise HTTPException(status_code=400, detail="transfer_to is required")

    # Normalize phone number
    digits = "".join(c for c in transfer_to if c.isdigit())
    if len(digits) == 10:
        digits = "1" + digits
    if not digits.startswith("1") or len(digits) != 11:
        raise HTTPException(status_code=400, detail="Invalid phone number format")
    transfer_to_e164 = f"+{digits}"

    store = get_dialer_store()
    rep_id = current_user.id

    # Find active call
    active_call_list = store.get_all_active_calls(rep_id)
    if not active_call_list:
        raise HTTPException(status_code=404, detail="No active call found")

    call_record = active_call_list[0]
    call_sid = call_record.call_sid

    # Get lead phone for caller ID passthrough
    lead_phone = call_record.to_number if hasattr(call_record, 'to_number') else None
    caller_id = transfer_to_e164  # Default
    if lead_phone:
        ld = "".join(c for c in lead_phone if c.isdigit())
        if len(ld) == 10:
            ld = "1" + ld
        caller_id = f"+{ld}"

    # Build transfer TwiML — replaces current call instructions
    webhook_base = settings.TWILIO_WEBHOOK_BASE_URL
    twiml = (
        f'<Response>'
        f'<Dial callerId="{caller_id}" '
        f'action="{webhook_base}/auto-dialer/webhook/rep-transfer-complete?call_sid={call_sid}&amp;transfer_to={transfer_to_e164}" '
        f'timeout="30">'
        f'<Number>{transfer_to_e164}</Number>'
        f'</Dial>'
        f'</Response>'
    )

    try:
        client = Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)
        client.calls(call_sid).update(twiml=twiml)
        logger.info(f"[TRANSFER] Rep {rep_id} transferring call {call_sid} to {transfer_to_e164}")
    except Exception as e:
        logger.error(f"[TRANSFER] Failed to transfer call {call_sid}: {e}")
        raise HTTPException(status_code=500, detail=f"Transfer failed: {e}")

    # Update call record in Redis with transfer destination
    call_record.transfer_to_number = transfer_to_e164
    store.update_active_call(call_sid, call_record)

    # Update analytics record with transfer destination
    try:
        from app.models.sqlalchemy_models import DialerCallAttemptDB
        with SessionLocal() as analytics_db:
            attempt = analytics_db.query(DialerCallAttemptDB).filter_by(
                call_sid=call_sid
            ).first()
            if attempt:
                attempt.transfer_to_number = transfer_to_e164
                analytics_db.commit()
    except Exception as e:
        logger.error(f"[TRANSFER] Analytics update failed for {call_sid}: {e}")

    # NOTE: Do NOT clean up Redis state or broadcast call_ended here.
    # The transfer call is still in progress (ringing the destination).
    # Cleanup happens when /webhook/rep-transfer-complete fires after
    # the transfer destination answers or the call times out.

    return {"status": "ok", "call_sid": call_sid, "transferred_to": transfer_to_e164}


# =============================================================================
# Warm (Attended) Transfer Endpoints
# =============================================================================

@router.post("/my/warm-transfer")
async def warm_transfer_active_call(
    request: Request,
    current_user: User = Depends(get_current_active_user),
):
    """
    Start a warm transfer: move lead into a Conference, bring rep and destination in.
    Rep stays on the call so they can hear ringing and introduce the lead.
    """
    from app.services.dialer_redis_store import get_dialer_store
    from app.core.config import settings
    from app.core.pii_masking import mask_phone
    from twilio.rest import Client
    import uuid
    from datetime import datetime

    body = await request.json()
    transfer_to = body.get("transfer_to", "").strip()
    if not transfer_to:
        raise HTTPException(status_code=400, detail="transfer_to is required")

    # Normalize phone
    digits = "".join(c for c in transfer_to if c.isdigit())
    if len(digits) == 10:
        digits = "1" + digits
    if not digits.startswith("1") or len(digits) != 11:
        raise HTTPException(status_code=400, detail="Invalid phone number format")
    transfer_to_e164 = f"+{digits}"

    store = get_dialer_store()
    rep_id = current_user.id

    # Find active call
    active_call_list = store.get_all_active_calls(rep_id)
    if not active_call_list:
        raise HTTPException(status_code=404, detail="No active call found")

    call_record = active_call_list[0]
    call_sid = call_record.call_sid

    # Caller ID for the outbound conference legs (must be a Twilio-owned or
    # verified number — Twilio rejects spoofing arbitrary lead phone numbers).
    # Use the lead's original `from_number` (already verified on the account).
    caller_id = (
        getattr(call_record, 'from_number', None)
        or settings.TWILIO_FROM_NUMBER
        or settings.TWILIO_WEBHOOK_BASE_URL  # sentinel fallback, never reached normally
    )

    # Unique conference name
    conference_name = f"wt_{call_sid[:12]}_{uuid.uuid4().hex[:8]}"
    webhook_base = settings.TWILIO_WEBHOOK_BASE_URL
    client = Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)

    # Step 1: Redirect lead's call into the conference.
    # waitUrl plays hold music for the lead while the rep + destination are
    # being bridged in (otherwise Twilio plays silence to a solo participant).
    lead_twiml = (
        f'<Response>'
        f'<Dial>'
        f'<Conference '
        f'endConferenceOnExit="false" '
        f'startConferenceOnEnter="true" '
        f'waitUrl="http://com.twilio.sounds.music.s3.amazonaws.com/ClockworkWaltz.mp3" '
        f'statusCallback="{webhook_base}/auto-dialer/webhook/conference-status?call_sid={call_sid}" '
        f'statusCallbackMethod="POST" '
        f'statusCallbackEvent="join leave end">'
        f'{conference_name}'
        f'</Conference>'
        f'</Dial>'
        f'</Response>'
    )
    try:
        client.calls(call_sid).update(twiml=lead_twiml)
        logger.info(
            f"[WARM-TRANSFER] step=1/3 lead_redirected rep_id={rep_id} "
            f"call_sid={call_sid} conference={conference_name} "
            f"dest={mask_phone(transfer_to_e164)}"
        )
    except Exception as e:
        # Step 1 failure: the live call between lead and rep is still intact
        # because we never disrupted it (the update call to Twilio threw).
        # The rep can keep talking to the lead — nothing to roll back.
        logger.error(
            f"[WARM-TRANSFER] step=1/3 FAILED lead_redirect "
            f"rep_id={rep_id} call_sid={call_sid} conference={conference_name} "
            f"dest={mask_phone(transfer_to_e164)} caller_id={mask_phone(caller_id)} "
            f"err_type={type(e).__name__} err={e} "
            f"state=no_disruption_call_still_with_rep",
            exc_info=True,
        )
        raise HTTPException(status_code=500, detail=f"Warm transfer failed: {e}")

    # Step 2: Bring rep into the conference (call rep's browser Client)
    rep_join_twiml = (
        f'<Response>'
        f'<Dial>'
        f'<Conference endConferenceOnExit="false" startConferenceOnEnter="true">'
        f'{conference_name}'
        f'</Conference>'
        f'</Dial>'
        f'</Response>'
    )
    try:
        rep_call = client.calls.create(
            to=f"client:rep_{rep_id}",
            from_=caller_id,
            twiml=rep_join_twiml,
        )
        rep_call_sid = rep_call.sid
        logger.info(
            f"[WARM-TRANSFER] step=2/3 rep_dialed rep_id={rep_id} "
            f"call_sid={call_sid} conference={conference_name} "
            f"rep_call_sid={rep_call_sid}"
        )
    except Exception as e:
        # Step 2 failure: lead has ALREADY been moved into the conference
        # (step 1 succeeded). Lead is sitting in conference alone with hold
        # music until they hang up. Logging this state explicitly so the
        # next failure isn't a guessing game about what's recoverable.
        logger.error(
            f"[WARM-TRANSFER] step=2/3 FAILED rep_dial "
            f"rep_id={rep_id} call_sid={call_sid} conference={conference_name} "
            f"caller_id={mask_phone(caller_id)} "
            f"err_type={type(e).__name__} err={e} "
            f"state=lead_in_conference_alone_with_hold_music",
            exc_info=True,
        )
        raise HTTPException(status_code=500, detail=f"Rep join failed: {e}")

    # Step 3: Dial destination into conference
    dest_twiml = (
        f'<Response>'
        f'<Dial>'
        f'<Conference '
        f'endConferenceOnExit="false" '
        f'startConferenceOnEnter="true" '
        f'waitUrl="http://com.twilio.sounds.music.s3.amazonaws.com/ClockworkWaltz.mp3">'
        f'{conference_name}'
        f'</Conference>'
        f'</Dial>'
        f'</Response>'
    )
    try:
        dest_call = client.calls.create(
            to=transfer_to_e164,
            from_=caller_id,
            twiml=dest_twiml,
            status_callback=f"{webhook_base}/auto-dialer/webhook/destination-status?call_sid={call_sid}",
            status_callback_method="POST",
            status_callback_event=["initiated", "ringing", "answered", "completed"],
            timeout=30,
        )
        dest_call_sid = dest_call.sid
        logger.info(
            f"[WARM-TRANSFER] step=3/3 dest_dialed rep_id={rep_id} "
            f"call_sid={call_sid} conference={conference_name} "
            f"dest_call_sid={dest_call_sid} dest={mask_phone(transfer_to_e164)}"
        )
    except Exception as e:
        # Step 3 failure: lead + rep are both in the conference (steps 1+2
        # succeeded). They can keep talking; the rep can re-trigger the
        # transfer or cancel via /my/cancel-warm-transfer.
        logger.error(
            f"[WARM-TRANSFER] step=3/3 FAILED dest_dial "
            f"rep_id={rep_id} call_sid={call_sid} conference={conference_name} "
            f"rep_call_sid={rep_call_sid} dest={mask_phone(transfer_to_e164)} "
            f"caller_id={mask_phone(caller_id)} "
            f"err_type={type(e).__name__} err={e} "
            f"state=lead_and_rep_in_conference_no_destination",
            exc_info=True,
        )
        raise HTTPException(status_code=500, detail=f"Destination dial failed: {e}")

    # Store warm transfer state
    store.set_warm_transfer(call_sid, {
        "conference_name": conference_name,
        "rep_call_sid": rep_call_sid,
        "dest_call_sid": dest_call_sid,
        "transfer_to": transfer_to_e164,
        "rep_id": rep_id,
        "started_at": datetime.utcnow().isoformat(),
    })

    return {
        "status": "ok",
        "call_sid": call_sid,
        "conference_name": conference_name,
        "rep_call_sid": rep_call_sid,
        "dest_call_sid": dest_call_sid,
    }


@router.post("/my/complete-warm-transfer")
async def complete_warm_transfer(
    request: Request,
    current_user: User = Depends(get_current_active_user),
):
    """
    Complete the warm transfer: remove rep from conference.
    Lead and destination stay connected.
    """
    from app.services.dialer_redis_store import get_dialer_store
    from app.core.config import settings
    from twilio.rest import Client
    from datetime import datetime, timedelta

    body = await request.json()
    call_sid = body.get("call_sid", "").strip()
    if not call_sid:
        raise HTTPException(status_code=400, detail="call_sid is required")

    store = get_dialer_store()
    rep_id = current_user.id

    wt = store.get_warm_transfer(call_sid)
    if not wt:
        raise HTTPException(status_code=404, detail="No warm transfer in progress")

    rep_call_sid = wt.get("rep_call_sid")
    transfer_to = wt.get("transfer_to")

    # End rep's leg — lead + destination remain
    try:
        client = Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)
        client.calls(rep_call_sid).update(status="completed")
        logger.info(
            f"[WARM-TRANSFER] complete rep_dropped rep_id={rep_id} "
            f"call_sid={call_sid} conference={wt['conference_name']} "
            f"rep_call_sid={rep_call_sid}"
        )
    except Exception as e:
        # Most common reason this is a non-error: rep call already ended
        # (rep clicked Complete after the lead/destination conversation
        # already ended). Logged at warning so it doesn't page, but with
        # full context for the rare cases where Twilio is genuinely down.
        logger.warning(
            f"[WARM-TRANSFER] complete rep_drop_failed (likely already ended) "
            f"rep_id={rep_id} call_sid={call_sid} conference={wt['conference_name']} "
            f"rep_call_sid={rep_call_sid} err_type={type(e).__name__} err={e}"
        )

    # Write analytics: successful external transfer
    try:
        from app.services.rep_analytics_service import RepAnalyticsService
        from app.models.sqlalchemy_models import DialerCallAttemptDB
        org_id = None
        active_calls = store.get_all_active_calls(rep_id)
        for c in active_calls:
            if c.call_sid == call_sid and hasattr(c, 'organization_id'):
                org_id = c.organization_id
                break

        # Calculate duration since warm transfer started
        started_at = datetime.fromisoformat(wt.get("started_at"))
        duration = int((datetime.utcnow() - started_at).total_seconds())

        with SessionLocal() as analytics_db:
            # Set transferred_at for talk_time calculation if needed
            attempt = analytics_db.query(DialerCallAttemptDB).filter_by(call_sid=call_sid).first()
            if attempt:
                attempt.transfer_to_number = transfer_to
                analytics_db.commit()
            RepAnalyticsService.complete_call_attempt(
                call_sid=call_sid,
                outcome='external_transfer',
                ended_at=datetime.utcnow(),
                total_duration=duration,
                transfer_success=True,
                organization_id=org_id,
                db=analytics_db,
            )
    except Exception as e:
        logger.error(f"[WARM-TRANSFER] Analytics write failed: {e}")

    # Clean up
    store.delete_warm_transfer(call_sid)
    store.remove_active_call(rep_id, call_sid)
    store.update_state_fields(rep_id, rep_available=True)
    store.set_meta(rep_id, awaiting_decision=False, pending_decision_lead_id="")

    # Broadcast call_ended
    try:
        from app.routes.admin_ws_api import broadcast_call_ended_to_rep
        import asyncio
        asyncio.create_task(broadcast_call_ended_to_rep(
            rep_id=rep_id,
            call_sid=call_sid,
            reason="Warm transfer completed",
        ))
    except Exception as e:
        logger.warning(f"[WARM-TRANSFER] Failed to broadcast call_ended: {e}")

    return {"status": "ok", "transferred_to": transfer_to}


@router.post("/my/cancel-warm-transfer")
async def cancel_warm_transfer(
    request: Request,
    current_user: User = Depends(get_current_active_user),
):
    """
    Cancel the warm transfer: remove destination from conference.
    Rep + lead remain in conference — rep can continue talking to lead.
    """
    from app.services.dialer_redis_store import get_dialer_store
    from app.core.config import settings
    from twilio.rest import Client

    body = await request.json()
    call_sid = body.get("call_sid", "").strip()
    if not call_sid:
        raise HTTPException(status_code=400, detail="call_sid is required")

    store = get_dialer_store()

    wt = store.get_warm_transfer(call_sid)
    if not wt:
        raise HTTPException(status_code=404, detail="No warm transfer in progress")

    dest_call_sid = wt.get("dest_call_sid")
    rep_id_from_wt = wt.get("rep_id")

    # End destination's leg — rep + lead remain
    try:
        client = Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)
        client.calls(dest_call_sid).update(status="completed")
        logger.info(
            f"[WARM-TRANSFER] cancel dest_dropped rep_id={rep_id_from_wt} "
            f"call_sid={call_sid} conference={wt['conference_name']} "
            f"dest_call_sid={dest_call_sid}"
        )
    except Exception as e:
        # Most common reason: destination never answered or already hung up.
        logger.warning(
            f"[WARM-TRANSFER] cancel dest_drop_failed (likely already ended) "
            f"rep_id={rep_id_from_wt} call_sid={call_sid} conference={wt['conference_name']} "
            f"dest_call_sid={dest_call_sid} err_type={type(e).__name__} err={e}"
        )

    # Clear warm transfer state (rep + lead still in conference)
    store.delete_warm_transfer(call_sid)

    return {"status": "ok", "cancelled": True}


# =============================================================================
# 3-Way Conference Endpoints
# =============================================================================
#
# Same Twilio Conference primitive as warm transfer, but the rep STAYS on the
# call after the third party joins (instead of dropping like a true transfer).
# Reuses the warm-transfer Redis key with a `kind="three_way"` field so the
# existing /webhook/conference-status cleanup applies unchanged. Guards prevent
# stacking a conference on top of a warm transfer (and vice versa).

@router.post("/my/conference-add")
async def conference_add_third_party(
    request: Request,
    current_user: User = Depends(get_current_active_user),
):
    """
    Start a 3-way conference: move lead into a Conference, bring rep in, dial
    a third party in. Unlike warm transfer, the rep stays on the call after
    the third party joins; the conference is ended explicitly via
    /my/conference-end (hang up everyone) or /my/conference-hangup-third-party
    (drop only the third party, keep rep+lead).
    """
    from app.services.dialer_redis_store import get_dialer_store
    from app.core.config import settings
    from app.core.pii_masking import mask_phone
    from twilio.rest import Client
    import uuid
    from datetime import datetime

    body = await request.json()
    transfer_to = body.get("transfer_to", "").strip()
    if not transfer_to:
        raise HTTPException(status_code=400, detail="transfer_to is required")

    # Normalize phone
    digits = "".join(c for c in transfer_to if c.isdigit())
    if len(digits) == 10:
        digits = "1" + digits
    if not digits.startswith("1") or len(digits) != 11:
        raise HTTPException(status_code=400, detail="Invalid phone number format")
    transfer_to_e164 = f"+{digits}"

    store = get_dialer_store()
    rep_id = current_user.id

    # Find active call
    active_call_list = store.get_all_active_calls(rep_id)
    if not active_call_list:
        raise HTTPException(status_code=404, detail="No active call found")

    call_record = active_call_list[0]
    call_sid = call_record.call_sid

    # Under eager Conference (Feature 1), every active call already has a
    # `kind="live_call"` record — the lead and rep are already in a Conference.
    # Adding a third party means dialing them into the EXISTING conference,
    # not building a new one. Branch behavior based on what's in Redis.
    existing = store.get_warm_transfer(call_sid)
    existing_kind = existing.get("kind") if existing else None

    if existing_kind in ("warm_transfer", "three_way"):
        # Another transfer/conference is already running for this call — the
        # rep needs to finish/cancel it before starting a new conference flow.
        raise HTTPException(
            status_code=409,
            detail=f"Cannot start conference: {existing_kind} already in progress for this call",
        )

    # Caller ID for the outbound conference legs (must be a Twilio-owned or
    # verified number — Twilio rejects spoofing arbitrary lead phone numbers).
    caller_id = (
        getattr(call_record, 'from_number', None)
        or settings.TWILIO_FROM_NUMBER
        or settings.TWILIO_WEBHOOK_BASE_URL  # sentinel fallback, never reached normally
    )

    webhook_base = settings.TWILIO_WEBHOOK_BASE_URL
    client = Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)

    # FAST PATH: eager-Conference mode (existing live_call). Lead + rep are
    # already in a Conference; we only need to dial the third party in.
    if existing_kind == "live_call":
        conference_name = existing.get("conference_name")
        if not conference_name:
            raise HTTPException(
                status_code=500,
                detail="live_call record missing conference_name",
            )

        try:
            dest_call = client.calls.create(
                to=transfer_to_e164,
                from_=caller_id,
                twiml=(
                    f'<Response>'
                    f'<Dial>'
                    f'<Conference '
                    f'endConferenceOnExit="false" '
                    f'startConferenceOnEnter="true" '
                    f'waitUrl="http://com.twilio.sounds.music.s3.amazonaws.com/ClockworkWaltz.mp3">'
                    f'{conference_name}'
                    f'</Conference>'
                    f'</Dial>'
                    f'</Response>'
                ),
                status_callback=f"{webhook_base}/auto-dialer/webhook/destination-status?call_sid={call_sid}",
                status_callback_method="POST",
                status_callback_event=["initiated", "ringing", "answered", "completed"],
                timeout=30,
            )
            dest_call_sid = dest_call.sid
            logger.info(
                f"[CONF-3WAY] (eager) dest_dialed rep_id={rep_id} "
                f"call_sid={call_sid} conference={conference_name} "
                f"dest_call_sid={dest_call_sid} dest={mask_phone(transfer_to_e164)}"
            )
        except Exception as e:
            logger.error(
                f"[CONF-3WAY] (eager) FAILED dest_dial rep_id={rep_id} "
                f"call_sid={call_sid} conference={conference_name} "
                f"dest={mask_phone(transfer_to_e164)} err={e}",
                exc_info=True,
            )
            raise HTTPException(status_code=500, detail=f"Third party dial failed: {e}")

        # Upgrade the live_call record to a three_way so the hangup-third-party
        # and conference-end endpoints recognize it. Preserve coach_participants
        # so anyone listening in stays listening through the conference-in.
        existing["kind"] = "three_way"
        existing["dest_call_sid"] = dest_call_sid
        existing["transfer_to"] = transfer_to_e164
        store.set_warm_transfer(call_sid, existing)

        return {
            "status": "ok",
            "call_sid": call_sid,
            "conference_name": conference_name,
            "rep_call_sid": existing.get("rep_call_sid"),
            "dest_call_sid": dest_call_sid,
        }

    # LEGACY PATH (no Redis record): the call was bridged via <Dial><Client>
    # and never went through eager Conference promotion. Run the full 3-step
    # build that warm transfer / Feature 2 used. This path is still useful
    # if eager-Conference is ever disabled.
    # `cf_` prefix distinguishes 3-way conferences from `wt_` warm transfers in logs.
    conference_name = f"cf_{call_sid[:12]}_{uuid.uuid4().hex[:8]}"

    # Step 1: Redirect lead's call into the conference.
    lead_twiml = (
        f'<Response>'
        f'<Dial>'
        f'<Conference '
        f'endConferenceOnExit="false" '
        f'startConferenceOnEnter="true" '
        f'waitUrl="http://com.twilio.sounds.music.s3.amazonaws.com/ClockworkWaltz.mp3" '
        f'statusCallback="{webhook_base}/auto-dialer/webhook/conference-status?call_sid={call_sid}" '
        f'statusCallbackMethod="POST" '
        f'statusCallbackEvent="join leave end">'
        f'{conference_name}'
        f'</Conference>'
        f'</Dial>'
        f'</Response>'
    )
    try:
        client.calls(call_sid).update(twiml=lead_twiml)
        logger.info(
            f"[CONF-3WAY] step=1/3 lead_redirected rep_id={rep_id} "
            f"call_sid={call_sid} conference={conference_name} "
            f"dest={mask_phone(transfer_to_e164)}"
        )
    except Exception as e:
        logger.error(
            f"[CONF-3WAY] step=1/3 FAILED lead_redirect "
            f"rep_id={rep_id} call_sid={call_sid} conference={conference_name} "
            f"dest={mask_phone(transfer_to_e164)} caller_id={mask_phone(caller_id)} "
            f"err_type={type(e).__name__} err={e} "
            f"state=no_disruption_call_still_with_rep",
            exc_info=True,
        )
        raise HTTPException(status_code=500, detail=f"Conference start failed: {e}")

    # Step 2: Bring rep into the conference (call rep's browser Client)
    rep_join_twiml = (
        f'<Response>'
        f'<Dial>'
        f'<Conference endConferenceOnExit="false" startConferenceOnEnter="true">'
        f'{conference_name}'
        f'</Conference>'
        f'</Dial>'
        f'</Response>'
    )
    try:
        rep_call = client.calls.create(
            to=f"client:rep_{rep_id}",
            from_=caller_id,
            twiml=rep_join_twiml,
        )
        rep_call_sid = rep_call.sid
        logger.info(
            f"[CONF-3WAY] step=2/3 rep_dialed rep_id={rep_id} "
            f"call_sid={call_sid} conference={conference_name} "
            f"rep_call_sid={rep_call_sid}"
        )
    except Exception as e:
        logger.error(
            f"[CONF-3WAY] step=2/3 FAILED rep_dial "
            f"rep_id={rep_id} call_sid={call_sid} conference={conference_name} "
            f"caller_id={mask_phone(caller_id)} "
            f"err_type={type(e).__name__} err={e} "
            f"state=lead_in_conference_alone_with_hold_music",
            exc_info=True,
        )
        raise HTTPException(status_code=500, detail=f"Rep join failed: {e}")

    # Step 3: Dial third party into conference
    dest_twiml = (
        f'<Response>'
        f'<Dial>'
        f'<Conference '
        f'endConferenceOnExit="false" '
        f'startConferenceOnEnter="true" '
        f'waitUrl="http://com.twilio.sounds.music.s3.amazonaws.com/ClockworkWaltz.mp3">'
        f'{conference_name}'
        f'</Conference>'
        f'</Dial>'
        f'</Response>'
    )
    try:
        dest_call = client.calls.create(
            to=transfer_to_e164,
            from_=caller_id,
            twiml=dest_twiml,
            status_callback=f"{webhook_base}/auto-dialer/webhook/destination-status?call_sid={call_sid}",
            status_callback_method="POST",
            status_callback_event=["initiated", "ringing", "answered", "completed"],
            timeout=30,
        )
        dest_call_sid = dest_call.sid
        logger.info(
            f"[CONF-3WAY] step=3/3 dest_dialed rep_id={rep_id} "
            f"call_sid={call_sid} conference={conference_name} "
            f"dest_call_sid={dest_call_sid} dest={mask_phone(transfer_to_e164)}"
        )
    except Exception as e:
        logger.error(
            f"[CONF-3WAY] step=3/3 FAILED dest_dial "
            f"rep_id={rep_id} call_sid={call_sid} conference={conference_name} "
            f"rep_call_sid={rep_call_sid} dest={mask_phone(transfer_to_e164)} "
            f"caller_id={mask_phone(caller_id)} "
            f"err_type={type(e).__name__} err={e} "
            f"state=lead_and_rep_in_conference_no_destination",
            exc_info=True,
        )
        raise HTTPException(status_code=500, detail=f"Third party dial failed: {e}")

    # Store conference state (same Redis key as warm transfer, distinguished by `kind`).
    store.set_warm_transfer(call_sid, {
        "conference_name": conference_name,
        "rep_call_sid": rep_call_sid,
        "dest_call_sid": dest_call_sid,
        "transfer_to": transfer_to_e164,
        "rep_id": rep_id,
        "started_at": datetime.utcnow().isoformat(),
        "kind": "three_way",
    })

    return {
        "status": "ok",
        "call_sid": call_sid,
        "conference_name": conference_name,
        "rep_call_sid": rep_call_sid,
        "dest_call_sid": dest_call_sid,
    }


@router.post("/my/conference-hangup-third-party")
async def conference_hangup_third_party(
    request: Request,
    current_user: User = Depends(get_current_active_user),
):
    """
    Drop only the third party from the conference. Rep + lead remain on the
    call. Cleans up the conference Redis state — the conference itself stays
    alive (rep + lead are still participants); the rep can hang up normally
    or add another third party.
    """
    from app.services.dialer_redis_store import get_dialer_store
    from app.core.config import settings
    from twilio.rest import Client

    body = await request.json()
    call_sid = body.get("call_sid", "").strip()
    if not call_sid:
        raise HTTPException(status_code=400, detail="call_sid is required")

    store = get_dialer_store()

    wt = store.get_warm_transfer(call_sid)
    if not wt:
        raise HTTPException(status_code=404, detail="No conference in progress")

    if wt.get("kind") != "three_way":
        raise HTTPException(
            status_code=409,
            detail="Active record is a warm transfer, not a 3-way conference — use /my/cancel-warm-transfer",
        )

    dest_call_sid = wt.get("dest_call_sid")
    rep_id_from_wt = wt.get("rep_id")

    # End third party's leg — rep + lead remain in the conference
    try:
        client = Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)
        client.calls(dest_call_sid).update(status="completed")
        logger.info(
            f"[CONF-3WAY] hangup_third_party dest_dropped rep_id={rep_id_from_wt} "
            f"call_sid={call_sid} conference={wt['conference_name']} "
            f"dest_call_sid={dest_call_sid}"
        )
    except Exception as e:
        # Most common reason: destination already hung up or never answered.
        logger.warning(
            f"[CONF-3WAY] hangup_third_party dest_drop_failed (likely already ended) "
            f"rep_id={rep_id_from_wt} call_sid={call_sid} conference={wt['conference_name']} "
            f"dest_call_sid={dest_call_sid} err_type={type(e).__name__} err={e}"
        )

    # Clear conference state — rep + lead remain on the call via the conference.
    store.delete_warm_transfer(call_sid)

    return {"status": "ok", "third_party_dropped": True}


@router.post("/my/conference-end")
async def conference_end(
    request: Request,
    current_user: User = Depends(get_current_active_user),
):
    """
    End the entire 3-way conference: hang up everyone (rep, lead, third party).
    The original lead-call CallSid is ended via Twilio REST; the existing
    /webhook/status flow then writes call analytics as normal.
    """
    from app.services.dialer_redis_store import get_dialer_store
    from app.core.config import settings
    from twilio.rest import Client

    body = await request.json()
    call_sid = body.get("call_sid", "").strip()
    if not call_sid:
        raise HTTPException(status_code=400, detail="call_sid is required")

    store = get_dialer_store()
    rep_id = current_user.id

    wt = store.get_warm_transfer(call_sid)
    if not wt:
        raise HTTPException(status_code=404, detail="No conference in progress")

    if wt.get("kind") != "three_way":
        raise HTTPException(
            status_code=409,
            detail="Active record is a warm transfer, not a 3-way conference",
        )

    rep_call_sid = wt.get("rep_call_sid")
    dest_call_sid = wt.get("dest_call_sid")
    conference_name = wt.get("conference_name")

    client = Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)

    # End all three legs explicitly. endConferenceOnExit="false" on each leg
    # means we can't rely on one drop to end the conference — kill them all.
    # Each is wrapped individually so one failure doesn't skip the others.
    for sid_label, sid in [("lead", call_sid), ("rep", rep_call_sid), ("dest", dest_call_sid)]:
        if not sid:
            continue
        try:
            client.calls(sid).update(status="completed")
            logger.info(
                f"[CONF-3WAY] end {sid_label}_leg_ended rep_id={rep_id} "
                f"call_sid={call_sid} conference={conference_name} sid={sid}"
            )
        except Exception as e:
            logger.warning(
                f"[CONF-3WAY] end {sid_label}_leg_end_failed (likely already ended) "
                f"rep_id={rep_id} call_sid={call_sid} conference={conference_name} "
                f"sid={sid} err_type={type(e).__name__} err={e}"
            )

    # Clean up Redis state. The /webhook/status flow will fire when Twilio
    # confirms the lead call ended and run the usual analytics path —
    # we don't write a separate outcome here (per plan: normal call outcome).
    store.delete_warm_transfer(call_sid)
    store.remove_active_call(rep_id, call_sid)
    store.update_state_fields(rep_id, rep_available=True)
    store.set_meta(rep_id, awaiting_decision=False, pending_decision_lead_id="")

    # Broadcast call_ended to the rep's frontend so the UI clears.
    try:
        from app.routes.admin_ws_api import broadcast_call_ended_to_rep
        import asyncio
        asyncio.create_task(broadcast_call_ended_to_rep(
            rep_id=rep_id,
            call_sid=call_sid,
            reason="Conference ended",
        ))
    except Exception as e:
        logger.warning(f"[CONF-3WAY] Failed to broadcast call_ended: {e}")

    return {"status": "ok", "conference_ended": True}


# =============================================================================
# Listen-In / Whisper Coaching Endpoints (Feature 1)
# =============================================================================
#
# Eager-Conference connect path means every rep<->lead call has a Conference
# room any org member can join. Coaches join muted=True coaching=True so they
# hear both sides but only the rep hears them. The same Redis record used by
# warm-transfer / 3-way carries a coach_participants list so multiple coaches
# can co-coach the same call.

@router.post("/my/listen-in")
async def listen_in_on_call(
    request: Request,
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Join an active call as a whisper-coach: hear both sides, audible only to
    the rep. Open to any authenticated org member (per product decision); the
    org-scope check below enforces tenant isolation.
    """
    from app.services.dialer_redis_store import get_dialer_store
    from app.core.config import settings
    from twilio.rest import Client

    body = await request.json()
    call_sid = (body.get("call_sid") or "").strip()
    if not call_sid:
        raise HTTPException(status_code=400, detail="call_sid is required")

    store = get_dialer_store()

    wt = store.get_warm_transfer(call_sid)
    if not wt:
        raise HTTPException(status_code=404, detail="No active conference for this call")
    if wt.get("kind") not in ("live_call", "three_way"):
        # Listen-in is fine on normal calls and on 3-way conferences; coach
        # joins muted+coaching=true so they only whisper to the rep regardless
        # of who else is in the conference. Warm transfers are excluded
        # because the rep is about to drop off — coaching them is moot.
        raise HTTPException(
            status_code=409,
            detail=f"Conference is a {wt.get('kind')}, not eligible for listen-in",
        )

    # Tenant guard: the call must belong to the coach's org.
    redis_result = store.get_active_call(call_sid)
    if not redis_result:
        raise HTTPException(status_code=404, detail="Active call record not found")
    _rep_id_for_call, call_record = redis_result
    call_org_id = getattr(call_record, "organization_id", None)
    if call_org_id and ctx.org_id and str(call_org_id) != str(ctx.org_id):
        raise HTTPException(
            status_code=403,
            detail="Call belongs to a different organization",
        )

    # Idempotency: if this user is already a coach participant, return the
    # existing participant info rather than creating a duplicate leg.
    coach_participants = wt.get("coach_participants", []) or []
    coach_id = str(current_user.id)
    for p in coach_participants:
        if str(p.get("coach_id")) == coach_id:
            return {
                "status": "ok",
                "already_coaching": True,
                "coach_participant_sid": p.get("coach_call_sid"),
            }

    rep_call_sid = wt.get("rep_call_sid")
    conference_name = wt.get("conference_name")
    if not rep_call_sid or not conference_name:
        raise HTTPException(
            status_code=500,
            detail="Conference record is incomplete (missing rep_call_sid or conference_name)",
        )

    caller_id = (
        getattr(call_record, "from_number", None)
        or settings.TWILIO_FROM_NUMBER
    )
    webhook_base = settings.TWILIO_WEBHOOK_BASE_URL
    coach_name = current_user.full_name or current_user.email or f"User {current_user.id}"

    client = Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)

    # Dial the coach's browser into the conference as a whisper coach.
    #
    # Twilio whisper semantics: `coaching=True` + `call_sid_to_coach=<rep>`
    # already means "this participant's audio is sent ONLY to the named
    # rep, not to other participants" — the lead will not hear the coach.
    # The coach hears the full mix (lead + rep).
    #
    # Earlier versions of this code also set `muted=True`, which is the
    # wrong primitive — muted=True silences the participant for EVERY
    # listener, so the rep heard nothing either. Coaching mode alone is
    # the correct flag.
    try:
        coach_participant = client.conferences(conference_name).participants.create(
            to=f"client:coach_{coach_id}",
            from_=caller_id,
            coaching=True,
            call_sid_to_coach=rep_call_sid,
            status_callback=(
                f"{webhook_base}/auto-dialer/webhook/coach-participant-status"
                f"?call_sid={call_sid}&coach_id={coach_id}"
            ),
            status_callback_method="POST",
            status_callback_event=["initiated", "ringing", "answered", "completed"],
        )
        coach_call_sid = coach_participant.call_sid
        logger.info(
            f"[LISTEN-IN] coach_joined coach_id={coach_id} call_sid={call_sid} "
            f"conference={conference_name} coach_call_sid={coach_call_sid}"
        )
    except Exception as e:
        logger.error(
            f"[LISTEN-IN] Failed to add coach participant for call_sid={call_sid} "
            f"coach_id={coach_id} conference={conference_name}: {e}",
            exc_info=True,
        )
        raise HTTPException(status_code=500, detail=f"Failed to join conference: {e}")

    # Update Redis with the new coach participant.
    coach_participants.append({
        "coach_id": coach_id,
        "coach_name": coach_name,
        "coach_call_sid": coach_call_sid,
    })
    wt["coach_participants"] = coach_participants
    store.set_warm_transfer(call_sid, wt)

    # Broadcast `coach_joined` to the rep's WebSocket immediately so their
    # ClaimModal shows the "Coaching: <name>" banner as soon as we've
    # accepted the join. We DON'T wait for Twilio's participant in-progress
    # event because (a) the coach-participant-status webhook subscribes to
    # `answered`, not `in-progress`, so it wouldn't fire for the join itself,
    # and (b) using the broadcast helper here goes through Redis pub/sub so
    # the rep gets the event even if their WebSocket is bound to a different
    # uvicorn worker than the one handling this request.
    rep_id_for_broadcast = wt.get("rep_id")
    if rep_id_for_broadcast is not None:
        try:
            from app.routes.admin_ws_api import broadcast_coach_joined_to_rep
            try:
                rep_id_int = int(rep_id_for_broadcast)
            except (TypeError, ValueError):
                rep_id_int = rep_id_for_broadcast  # let the broadcaster decide
            await broadcast_coach_joined_to_rep(
                rep_id=rep_id_int,
                call_sid=call_sid,
                coach_id=coach_id,
                coach_name=coach_name,
            )
        except Exception as broadcast_err:
            logger.warning(
                f"[LISTEN-IN] coach_joined broadcast failed for "
                f"rep_id={rep_id_for_broadcast} call_sid={call_sid}: {broadcast_err}"
            )

    # Audit trail — every listen-in is recorded with the coach's identity.
    try:
        with SessionLocal() as audit_db:
            log_audit(
                db=audit_db,
                org_id=str(ctx.org_id) if ctx.org_id else "",
                user_id=current_user.id,
                action=ACTION_CREATE,
                resource_type="dialer_listen_in",
                resource_id=call_sid,
                changes={
                    "rep_id": wt.get("rep_id"),
                    "conference_name": conference_name,
                    "coach_call_sid": coach_call_sid,
                },
            )
            audit_db.commit()
    except Exception as audit_err:
        # Audit failure should never block the coach from joining.
        logger.warning(f"[LISTEN-IN] Audit log failed: {audit_err}")

    return {
        "status": "ok",
        "coach_participant_sid": coach_call_sid,
        "conference_name": conference_name,
    }


@router.post("/my/listen-out")
async def listen_out_of_call(
    request: Request,
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Stop coaching: end the coach's participant leg. Rep + lead remain on the call.
    """
    from app.services.dialer_redis_store import get_dialer_store
    from app.core.config import settings
    from twilio.rest import Client

    body = await request.json()
    call_sid = (body.get("call_sid") or "").strip()
    if not call_sid:
        raise HTTPException(status_code=400, detail="call_sid is required")

    store = get_dialer_store()
    wt = store.get_warm_transfer(call_sid)
    if not wt:
        raise HTTPException(status_code=404, detail="No active conference for this call")

    coach_id = str(current_user.id)
    coach_participants = wt.get("coach_participants", []) or []
    target = None
    for p in coach_participants:
        if str(p.get("coach_id")) == coach_id:
            target = p
            break
    if not target:
        raise HTTPException(status_code=404, detail="You are not currently coaching this call")

    coach_call_sid = target.get("coach_call_sid")

    try:
        client = Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)
        client.calls(coach_call_sid).update(status="completed")
        logger.info(
            f"[LISTEN-IN] coach_left coach_id={coach_id} call_sid={call_sid} "
            f"coach_call_sid={coach_call_sid}"
        )
    except Exception as e:
        # Common: coach's leg already ended (user hung up via browser).
        logger.warning(
            f"[LISTEN-IN] coach_leg_end_failed (likely already ended) "
            f"coach_id={coach_id} coach_call_sid={coach_call_sid}: {e}"
        )

    # Remove from participants list immediately; the coach-participant-status
    # webhook will also fire and clean up, but doing it here is faster for
    # the live-calls UI to reflect.
    wt["coach_participants"] = [
        p for p in coach_participants if str(p.get("coach_id")) != coach_id
    ]
    store.set_warm_transfer(call_sid, wt)

    # Broadcast `coach_left` to the rep so their ClaimModal banner clears.
    # Same rationale as the join broadcast in /my/listen-in — goes through
    # Redis pub/sub for cross-worker delivery.
    rep_id_for_broadcast = wt.get("rep_id")
    if rep_id_for_broadcast is not None:
        try:
            from app.routes.admin_ws_api import broadcast_coach_left_to_rep
            try:
                rep_id_int = int(rep_id_for_broadcast)
            except (TypeError, ValueError):
                rep_id_int = rep_id_for_broadcast
            await broadcast_coach_left_to_rep(
                rep_id=rep_id_int,
                call_sid=call_sid,
                coach_id=coach_id,
                coach_name=target.get("coach_name"),
            )
        except Exception as broadcast_err:
            logger.warning(
                f"[LISTEN-IN] coach_left broadcast failed for "
                f"rep_id={rep_id_for_broadcast} call_sid={call_sid}: {broadcast_err}"
            )

    try:
        with SessionLocal() as audit_db:
            log_audit(
                db=audit_db,
                org_id=str(ctx.org_id) if ctx.org_id else "",
                user_id=current_user.id,
                action=ACTION_DELETE,
                resource_type="dialer_listen_in",
                resource_id=call_sid,
                changes={"coach_call_sid": coach_call_sid},
            )
            audit_db.commit()
    except Exception as audit_err:
        logger.warning(f"[LISTEN-IN] Audit log failed: {audit_err}")

    return {"status": "ok", "stopped_coaching": True}


@router.get("/my/live-calls")
async def list_live_calls(
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """
    Return every currently active dialer call in the org, with full lead
    context (phone, facility, form responses, campaign/ad/form, attempts)
    plus conference + coach state so the live-calls page can render a rich
    card and decide what action button to show per row.
    """
    from app.services.dialer_redis_store import get_dialer_store

    if not ctx.org_id:
        return {"calls": []}

    store = get_dialer_store()
    active = store.get_all_active_calls_for_org(str(ctx.org_id))

    # Pull the rep's real name from the User table once per unique rep_id —
    # call_record.transfer_to_name often holds the age-group label ("Age
    # Group: Stale"), not the rep's human name. Defensive: only int IDs go
    # into the IN-query (User.id is integer; mocked tests can pass strings),
    # and the whole lookup is best-effort so a DB hiccup doesn't 500 the
    # live-calls page.
    rep_names: dict[int, str] = {}
    try:
        unique_rep_ids = {rid for rid, _ in active if isinstance(rid, int)}
        if unique_rep_ids:
            for u in db.query(User).filter(User.id.in_(unique_rep_ids)).all():
                rep_names[u.id] = u.full_name or u.email or f"Rep {u.id}"
    except Exception as e:
        logger.warning(f"[LIVE-CALLS] User-name lookup failed; falling back to IDs: {e}")

    out = []
    coach_id = str(current_user.id)
    for rep_id, call in active:
        wt = store.get_warm_transfer(call.call_sid) or {}
        coach_participants = wt.get("coach_participants", []) or []
        kind = wt.get("kind", "")
        # Show live calls and 3-way conferences (which started as live calls
        # then had a third party added). Warm transfers are filtered out
        # because the rep is about to drop off.
        if kind not in ("live_call", "three_way", ""):
            continue

        # `transfer_to_name` is frequently overloaded with the age-group
        # label ("Age Group: Stale"). Surface it as `age_group` and prefer
        # the User-table name for `rep_name`.
        raw_transfer_to_name = getattr(call, "transfer_to_name", None)
        age_group = None
        if raw_transfer_to_name and raw_transfer_to_name.lower().startswith("age group"):
            age_group = raw_transfer_to_name.split(":", 1)[-1].strip() or raw_transfer_to_name

        rep_name = rep_names.get(rep_id) or (
            raw_transfer_to_name
            if raw_transfer_to_name and not raw_transfer_to_name.lower().startswith("age group")
            else None
        ) or getattr(call, "agent_name", None) or f"Rep {rep_id}"

        out.append({
            "call_sid": call.call_sid,
            "rep_id": rep_id,
            "rep_name": rep_name,
            # Lead identity
            "lead_id": getattr(call, "lead_id", None),
            "lead_name": getattr(call, "lead_name", None),
            "lead_phone": getattr(call, "to_number", None),
            "lead_state": getattr(call, "lead_state", None),
            # Facility / source
            "facility_name": getattr(call, "account_name", None),
            "campaign_name": getattr(call, "campaign_name", None),
            "ad_name": getattr(call, "ad_name", None),
            "form_name": getattr(call, "form_name", None),
            "form_responses": getattr(call, "form_responses", None),
            # Cadence / context
            "age_group": age_group,
            "agent_id": getattr(call, "agent_id", None),
            "agent_name": getattr(call, "agent_name", None),
            "attempt_number": getattr(call, "attempt_number", None),
            "retry_step": getattr(call, "retry_step", None),
            # Salesforce link
            "salesforce_lead_id": getattr(call, "salesforce_lead_id", None),
            "salesforce_instance_url": getattr(call, "salesforce_instance_url", None),
            # Call lifecycle
            "status": getattr(call, "status", None),
            "started_at": getattr(call, "started_at", None),
            "answered_at": getattr(call, "answered_at", None),
            "rep_picked_up_at": getattr(call, "rep_picked_up_at", None),
            # Coach state
            "is_conference_ready": bool(wt.get("conference_name")),
            "kind": kind,
            "active_coaches": [
                {"coach_id": p.get("coach_id"), "coach_name": p.get("coach_name")}
                for p in coach_participants
            ],
            "i_am_coaching": any(
                str(p.get("coach_id")) == coach_id for p in coach_participants
            ),
        })
    return {"calls": out}


# =============================================================================
# Test Call & Blocking Endpoints
# =============================================================================

@router.post("/my/test-call", response_model=DialerCall)
async def make_my_test_call(
    request: TestCallRequest,
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Make a single test call from current rep's session."""
    session = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
        organization_id=ctx.org_id,
    )

    call = await session.make_test_call(
        to_phone=request.to_phone,
        from_phone=request.from_phone,
        message=request.message,
        transfer_to=request.transfer_to,
    )

    if not call:
        raise HTTPException(status_code=500, detail="Failed to place test call")

    return call


@router.post("/my/redial-lead", response_model=DialerCall)
async def redial_my_lead(
    request: Request,
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Ad-hoc redial of a specific lead from Recent Calls.

    Unlike /my/test-call, this:
      - Uses the real lead row (shows real name + facility in the claim modal).
      - Increments lifetime `attempts` + `attempts_today` + `last_attempt_date`.
      - Does NOT add the lead back to the queue or change `next_retry_at`.
    """
    body = await request.json()
    lead_id_raw = body.get("lead_id")
    try:
        lead_id = int(lead_id_raw)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="lead_id (integer) is required")

    session = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
        organization_id=ctx.org_id,
    )

    call = await session.redial_lead(lead_id)
    if not call:
        raise HTTPException(status_code=404, detail="Lead not found or call failed")

    return call


@router.post("/my/block")
async def block_my_lead(
    request: BlockLeadRequest,
    http_request: Request,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Block a lead from current rep's session - add to DNC list."""
    session = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
        organization_id=ctx.org_id,
    )
    success = session.block_lead(request.lead_id, request.reason)

    if not success:
        raise HTTPException(status_code=404, detail="Lead not found")

    log_audit(db, ctx.org_id, current_user.id, ACTION_UPDATE, "PowerDialerLead",
              resource_id=request.lead_id, ip_address=get_client_ip(http_request),
              changes={"action": "block", "reason": request.reason})
    db.commit()

    return {"success": True, "message": f"Lead blocked (reason: {request.reason})"}


@router.delete("/my/block/{phone_number}")
async def unblock_my_lead(
    phone_number: str,
    http_request: Request,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Remove a phone number from the current rep's block/DNC list."""
    session = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
        organization_id=ctx.org_id,
    )

    # Format phone number
    if not phone_number.startswith("+"):
        digits = ''.join(filter(str.isdigit, phone_number))
        if len(digits) == 10:
            phone_number = f"+1{digits}"
        elif len(digits) == 11 and digits.startswith("1"):
            phone_number = f"+{digits}"

    success = session.unblock_lead(phone_number)

    if not success:
        raise HTTPException(status_code=404, detail="Phone number not in block list")

    log_audit(db, ctx.org_id, current_user.id, ACTION_UPDATE, "PowerDialerLead",
              ip_address=get_client_ip(http_request),
              changes={"action": "unblock", "phone_number": phone_number})
    db.commit()

    return {"success": True, "message": f"Phone {phone_number} unblocked"}


@router.post("/my/reset-lead")
async def reset_my_lead(
    request: ResetLeadRequest,
    http_request: Request,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Reset a lead's attempts to 0 and clear retry scheduling.

    This allows a lead to be called again immediately, bypassing any
    scheduled retry time. Useful for:
    - Testing specific leads
    - Giving leads a fresh start after manual review
    - Retrying leads that had temporary issues

    The reset will:
    - Set attempts = 0
    - Set dialer_status = 'new'
    - Clear next_retry_at
    - Clear last_outcome
    """
    session = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
        organization_id=ctx.org_id,
    )

    success = session.reset_lead(request.lead_id)

    if not success:
        raise HTTPException(status_code=404, detail="Lead not found")

    log_audit(db, ctx.org_id, current_user.id, ACTION_UPDATE, "PowerDialerLead",
              resource_id=request.lead_id, ip_address=get_client_ip(http_request),
              changes={"action": "reset_lead"})
    db.commit()

    return {"success": True, "message": f"Lead {request.lead_id} reset successfully"}


@router.post("/my/force-reset")
async def force_reset_my_dialer(
    http_request: Request,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Force-reset the dialer session by clearing ALL Redis state.

    Use when the dialer is stuck in a calling/dialing state that won't
    clear through normal stop. This removes all active call records,
    session state, and ownership from Redis.
    """
    from app.services.dialer_redis_store import get_dialer_store

    rep_id = current_user.id
    store = get_dialer_store()

    # First try normal stop
    session = get_rep_dialer_session_sync(
        rep_id=rep_id,
        rep_name=current_user.full_name or current_user.email,
        organization_id=ctx.org_id,
    )
    try:
        await session.stop()
    except Exception:
        pass

    # Nuclear option: wipe all Redis keys for this rep's session
    store.cleanup_session(rep_id)

    # Also clear any DB active call records
    db.query(RepActiveCallDB).filter(RepActiveCallDB.rep_id == rep_id).delete()
    db.commit()

    log_audit(db, ctx.org_id, current_user.id, ACTION_UPDATE, "DialerSession",
              resource_id=str(rep_id), ip_address=get_client_ip(http_request),
              changes={"action": "force_reset"})
    db.commit()

    logger.info(f"Force-reset dialer session for rep {rep_id}")
    return {"success": True, "message": "Dialer session force-reset. All active calls cleared."}


@router.get("/my/blocked")
async def get_my_blocked_numbers(
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Get all blocked/DNC phone numbers for current rep's session."""
    session = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
        organization_id=ctx.org_id,
    )
    blocked = session.get_blocked_numbers()
    return {
        "count": len(blocked),
        "blocked_numbers": [
            {"phone": phone, "reason": reason}
            for phone, reason in blocked.items()
        ]
    }


# =============================================================================
# Statistics & History Endpoints
# =============================================================================

@router.get("/my/stats")
async def get_my_dialer_stats(
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Get dialer statistics for current rep's session."""
    session = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
        organization_id=ctx.org_id,
    )
    return session.get_stats()


@router.get("/my/history")
async def get_my_call_history(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
    fctx: FacilityContext = Depends(get_dialer_facility_context),
    limit: int = Query(200, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    outcome: Optional[str] = Query(None, description="Filter by last_outcome"),
):
    """
    Get call history for the current rep — leads assigned to them
    that have been dialed (attempts > 0), ordered by most recently called.
    """
    from app.config.agent_cadences import get_age_group_for_lead, get_max_attempts_for_age_group
    from app.models.power_dialer_schemas import PowerDialerLeadResponse

    ctx = fctx.tenant
    # Primary filter: leads this rep actually dialed (last_connected_rep_id is
    # stamped at call time).  For historical leads dialed before this field was
    # populated, fall back to the rep's assigned facilities.
    assignments = db.query(FacilityRepAssignmentDB.facility_name).filter(
        FacilityRepAssignmentDB.rep_id == current_user.id,
        FacilityRepAssignmentDB.is_active == True,
        FacilityRepAssignmentDB.organization_id == ctx.org_id,
    ).all()
    assigned_facilities = [a.facility_name for a in assignments]

    rep_filter = PowerDialerLead.last_connected_rep_id == current_user.id
    if assigned_facilities:
        rep_filter = or_(
            rep_filter,
            and_(
                PowerDialerLead.last_connected_rep_id.is_(None),
                PowerDialerLead.facility_name.in_(assigned_facilities),
            )
        )

    query = db.query(PowerDialerLead).filter(
        PowerDialerLead.attempts > 0,
        PowerDialerLead.is_duplicate == False,
        PowerDialerLead.organization_id == ctx.org_id,
        rep_filter,
    )
    # Epic 12 Phase 3.8 — facility-scope the history. In all-facilities
    # mode (fctx.facility_id is None) the filter is a no-op.
    query = apply_facility_filter(query, PowerDialerLead, fctx.facility_id)

    # Optional filters
    if outcome:
        query = query.filter(PowerDialerLead.last_outcome == outcome)

    # Get total count
    total = query.count()

    # Get paginated results, most recently called first
    leads = query.order_by(
        PowerDialerLead.last_call_at.desc().nullslast()
    ).offset(offset).limit(limit).all()

    # Build response with dynamic max_attempts
    now = datetime.utcnow()
    results = []
    for lead in leads:
        response = PowerDialerLeadResponse.model_validate(lead)
        # Compute dynamic max_attempts based on lead age
        effective_created = lead.created_time or lead.created_at
        if effective_created is None:
            age_hours = 9999.0
        else:
            if hasattr(effective_created, 'tzinfo') and effective_created.tzinfo is not None:
                effective_created = effective_created.replace(tzinfo=None)
            age_hours = (now - effective_created).total_seconds() / 3600
        age_group = get_age_group_for_lead(age_hours)
        response.max_attempts = get_max_attempts_for_age_group(age_group)
        results.append(response)

    return {
        "leads": results,
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/my/debug")
async def get_my_dialer_debug(
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Get debug info about current rep's dialing task."""
    session = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
        organization_id=ctx.org_id,
    )
    task_running = session._dialing_task is not None and not session._dialing_task.done()
    task_cancelled = session._dialing_task.cancelled() if session._dialing_task else False
    task_exception = None
    if session._dialing_task and session._dialing_task.done():
        try:
            session._dialing_task.exception()
        except Exception as e:
            task_exception = str(e)

    return {
        "rep_id": current_user.id,
        "status": session._state.status.value,
        "is_paused": session._state.is_paused,
        "rep_available": session._state.rep_available,
        "task_exists": session._dialing_task is not None,
        "task_running": task_running,
        "task_cancelled": task_cancelled,
        "task_exception": task_exception,
        "active_calls_count": len(session._active_calls),
        "current_call_sid": session._current_call_sid
    }


# =============================================================================
# Age Group Selection Endpoints
# =============================================================================

@router.post("/my/age-group")
async def set_age_group_selection(
    request: AgeGroupSelectionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Set the rep's selected age group(s) for dialing. Supports multi-select."""
    from app.config.agent_cadences import VALID_AGE_GROUPS

    # Normalize: accept either age_groups (list) or age_group (single, backward compat)
    age_groups = request.age_groups or ([request.age_group] if request.age_group else ["all"])

    for ag in age_groups:
        if ag not in VALID_AGE_GROUPS:
            raise HTTPException(status_code=400, detail=f"Invalid age group '{ag}'. Must be one of: {VALID_AGE_GROUPS}")

    # If "all" is in the list, simplify to just ["all"]
    if "all" in age_groups:
        age_groups = ["all"]

    service = get_dialer_service(current_user.id)
    if service:
        service.set_age_group_selection(age_groups)

    # Persist to database as comma-separated string
    stored_value = ",".join(age_groups)
    session = db.query(RepDialerSessionDB).filter(
        RepDialerSessionDB.rep_id == current_user.id,
        RepDialerSessionDB.organization_id == ctx.org_id,
    ).first()
    if session:
        session.selected_age_group = stored_value
        db.commit()

    return {"status": "ok", "age_groups": age_groups}


@router.get("/my/age-group")
async def get_age_group_selection(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Get the rep's current age group selection (supports multi-select)."""
    session = db.query(RepDialerSessionDB).filter(
        RepDialerSessionDB.rep_id == current_user.id,
        RepDialerSessionDB.organization_id == ctx.org_id,
    ).first()
    stored = session.selected_age_group if session else "all"
    age_groups = stored.split(",") if stored else ["all"]
    return {"age_groups": age_groups}


@router.get("/my/age-group-stats")
async def get_age_group_stats(
    current_user: User = Depends(get_current_user),
    marketing_db: Session = Depends(get_db),
    fctx: FacilityContext = Depends(get_dialer_facility_context),
):
    """Get lead counts per age group for the rep's assigned facilities.

    Returns for each age group:
      - callable: leads in actionable status (new/retry/scheduled)
      - total: all leads in the age group
      - callable_today: leads still needing calls today (attempts_today < daily_target)
      - daily_target: per-day call target for this age group

    Scoped to the current FacilityContext. In all-facilities mode (org
    admin) every assigned facility is aggregated.
    """
    from app.config.agent_cadences import AGE_GROUP_CONFIGS
    from datetime import timedelta, date as date_cls

    ctx = fctx.tenant
    # Get rep's assigned facilities from FacilityRepAssignmentDB
    assignments = marketing_db.query(FacilityRepAssignmentDB).filter(
        FacilityRepAssignmentDB.rep_id == current_user.id,
        FacilityRepAssignmentDB.is_active == True,
        FacilityRepAssignmentDB.organization_id == ctx.org_id,
    ).all()
    facility_names = [a.facility_name for a in assignments]

    if not facility_names:
        stats = {group: {"callable": 0, "total": 0, "callable_today": 0, "daily_target": cfg.get("daily_target", 1)} for group, cfg in AGE_GROUP_CONFIGS.items()}
        stats["all"] = {"callable": 0, "total": 0, "callable_today": 0, "daily_target": 0}
        return {"stats": stats, "total": 0, "callable_total": 0}

    now = datetime.utcnow()
    today = now.date()
    stats = {}
    callable_total = 0
    grand_total = 0
    callable_today_total = 0

    effective_created = func.coalesce(PowerDialerLead.created_time, now)
    callable_statuses = ['new', 'retry', 'scheduled']

    # Epic 12 Phase 3.8 — when a single facility is selected, additionally
    # restrict by PowerDialerLead.facility_id so the rep's stats reflect
    # only that facility. In all-facilities mode (fctx.facility_id is None)
    # we keep the legacy behavior of aggregating across every assigned
    # facility_name.
    base_clauses = [
        PowerDialerLead.facility_name.in_(facility_names),
        PowerDialerLead.organization_id == ctx.org_id,
        PowerDialerLead.is_duplicate == False,
    ]
    if fctx.facility_id is not None:
        base_clauses.append(PowerDialerLead.facility_id == fctx.facility_id)
    base_filter = and_(*base_clauses)

    # "Callable today" filter: lead hasn't hit its daily target yet
    # Either last_attempt_date != today (fresh day) OR attempts_today < daily_target
    for group_id, config in AGE_GROUP_CONFIGS.items():
        min_age = timedelta(hours=config["age_min_hours"])
        max_age = timedelta(hours=config["age_max_hours"]) if config["age_max_hours"] != float('inf') else timedelta(days=365*10)
        daily_target = config.get("daily_target", 1)

        min_created = now - max_age
        max_created = now - min_age
        age_filter = and_(effective_created >= min_created, effective_created < max_created)

        total_count = marketing_db.query(func.count(PowerDialerLead.id)).filter(
            base_filter, age_filter
        ).scalar() or 0

        callable_count = marketing_db.query(func.count(PowerDialerLead.id)).filter(
            base_filter, age_filter,
            PowerDialerLead.keep_in_dialer == True,
            PowerDialerLead.dialer_status.in_(callable_statuses),
        ).scalar() or 0

        # Callable today: callable AND (fresh day OR attempts_today < daily_target)
        callable_today_count = marketing_db.query(func.count(PowerDialerLead.id)).filter(
            base_filter, age_filter,
            PowerDialerLead.keep_in_dialer == True,
            PowerDialerLead.dialer_status.in_(callable_statuses),
            or_(
                PowerDialerLead.last_attempt_date.is_(None),
                PowerDialerLead.last_attempt_date != today,
                func.coalesce(PowerDialerLead.attempts_today, 0) < daily_target,
            ),
        ).scalar() or 0

        stats[group_id] = {
            "callable": callable_count,
            "total": total_count,
            "callable_today": callable_today_count,
            "daily_target": daily_target,
        }
        callable_total += callable_count
        grand_total += total_count
        callable_today_total += callable_today_count

    # Calculate "all" counts
    all_total = marketing_db.query(func.count(PowerDialerLead.id)).filter(
        base_filter
    ).scalar() or 0
    all_callable = marketing_db.query(func.count(PowerDialerLead.id)).filter(
        base_filter,
        PowerDialerLead.keep_in_dialer == True,
        PowerDialerLead.dialer_status.in_(callable_statuses),
    ).scalar() or 0
    stats["all"] = {
        "callable": all_callable,
        "total": all_total,
        "callable_today": callable_today_total,
        "daily_target": 0,  # mixed across groups
    }

    return {"stats": stats, "total": all_total, "callable_total": all_callable}


# =============================================================================
# Salesforce Integration Endpoints
# =============================================================================

# Redis-backed cache (5 min TTL). Shared across ECS tasks so a single
# misbehaving frontend can't hammer Salesforce or the DB pool. Replaced the
# original in-memory cache in Phase 1 — in-memory fragmented across tasks
# and each task's first request still hit SF + the pool.
_SF_STATUSES_CACHE_KEY = "sf:lead_statuses"
_SF_STATUSES_TTL = 300
_SF_DISPOSITIONS_CACHE_KEY = "sf:lead_dispositions"
_SF_DISPOSITIONS_TTL = 300

from app.middleware.rate_limiting import limiter as _limiter

@router.get("/my/salesforce-lead-statuses")
@_limiter.limit("30/minute")
async def get_salesforce_lead_statuses(
    request: Request,
    current_user: User = Depends(get_current_user),
):
    """
    Fetch available Lead Status picklist values from Salesforce.

    Returns empty list if Salesforce is not configured or if fetch fails.
    Cached in Redis for 5 minutes so request storms (e.g., a frontend
    infinite-loop bug) don't exhaust the DB pool or hit Salesforce rate
    limits. Falls through to the live call on cache miss.
    """
    from app.services.cache_service import cache_get, cache_set

    cached = cache_get(_SF_STATUSES_CACHE_KEY)
    if cached is not None:
        return cached

    try:
        if not salesforce_service.is_salesforce_configured():
            response = {"statuses": [], "connected": False}
            cache_set(_SF_STATUSES_CACHE_KEY, response, _SF_STATUSES_TTL)
            return response

        try:
            access_token, instance_url = await salesforce_service.get_salesforce_access_token()
        except salesforce_service.SalesforceAPIError as e:
            logger.warning(f"Failed to get Salesforce token: {e}")
            return {"statuses": [], "connected": False}

        statuses = await salesforce_service.get_lead_status_picklist(
            access_token, instance_url
        )

        response = {"statuses": statuses, "connected": True}
        cache_set(_SF_STATUSES_CACHE_KEY, response, _SF_STATUSES_TTL)
        return response

    except Exception as e:
        logger.error(f"Error fetching Salesforce lead statuses: {e}")
        return {"statuses": [], "connected": False}


@router.get("/my/salesforce-dispositions")
@_limiter.limit("30/minute")
async def get_salesforce_dispositions(
    request: Request,
    current_user: User = Depends(get_current_user),
):
    """
    Fetch active picklist values for the custom Lead.Disposition__c field.

    Same caching + rate-limit treatment as /my/salesforce-lead-statuses:
    Redis-backed 5-min cache shared across ECS tasks so a misbehaving
    frontend (or bored rep spamming the dropdown) can't hammer Salesforce
    or the DB pool. Falls through to a live describe on cache miss.
    """
    from app.services.cache_service import cache_get, cache_set

    cached = cache_get(_SF_DISPOSITIONS_CACHE_KEY)
    if cached is not None:
        return cached

    try:
        if not salesforce_service.is_salesforce_configured():
            response = {"dispositions": [], "connected": False}
            cache_set(_SF_DISPOSITIONS_CACHE_KEY, response, _SF_DISPOSITIONS_TTL)
            return response

        try:
            access_token, instance_url = await salesforce_service.get_salesforce_access_token()
        except salesforce_service.SalesforceAPIError as e:
            logger.warning(f"Failed to get Salesforce token: {e}")
            return {"dispositions": [], "connected": False}

        dispositions = await salesforce_service.get_lead_disposition_picklist(
            access_token, instance_url
        )

        response = {"dispositions": dispositions, "connected": True}
        cache_set(_SF_DISPOSITIONS_CACHE_KEY, response, _SF_DISPOSITIONS_TTL)
        return response

    except Exception as e:
        logger.error(f"Error fetching Salesforce lead dispositions: {e}")
        return {"dispositions": [], "connected": False}


# =============================================================================
# Lead Decision Endpoints
# =============================================================================

@router.post("/my/lead-decision")
async def submit_lead_decision(
    request: LeadDecisionRequest,
    http_request: Request,
    current_user: User = Depends(get_current_user),
    marketing_db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Submit decision to claim or keep lead in dialer after connected call."""
    if request.decision not in ['claim', 'keep_in_dialer']:
        raise HTTPException(status_code=400, detail="Decision must be 'claim' or 'keep_in_dialer'")

    # lead_id may arrive as the integer PK (normal path) or, occasionally,
    # a non-numeric string like a meta_lead_id / UUID when the claim modal
    # was populated from a non-integer source. Resolve either way instead
    # of `int(...)` crashing the request with an unhandled ValueError —
    # an uncaught exception here bypasses CORSMiddleware and the browser
    # reports a misleading "No Access-Control-Allow-Origin" error.
    raw_lead_id = (request.lead_id or "").strip()
    lead = None
    if raw_lead_id.isdigit():
        lead = marketing_db.query(PowerDialerLead).filter(
            PowerDialerLead.id == int(raw_lead_id),
            PowerDialerLead.organization_id == ctx.org_id,
        ).first()
    if lead is None and raw_lead_id:
        logger.warning(
            f"lead-decision: non-numeric lead_id={raw_lead_id!r} from "
            f"user_id={current_user.id}; falling back to meta_lead_id lookup"
        )
        lead = marketing_db.query(PowerDialerLead).filter(
            PowerDialerLead.meta_lead_id == raw_lead_id,
            PowerDialerLead.organization_id == ctx.org_id,
        ).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    service = get_dialer_service(current_user.id)

    if request.decision == 'claim':
        lead.claimed_at = datetime.utcnow()
        lead.claimed_by_rep_id = current_user.id
        lead.claim_reason = 'connected'
        lead.keep_in_dialer = False
        lead.dialer_status = 'claimed'
        lead.blocked_at = datetime.utcnow()
        lead.blocked_reason = 'claimed'
        # Sync to all duplicates across facilities
        sync_lead_status_to_duplicates(
            db=marketing_db, lead_id=lead.id, phone_number=lead.phone_number,
            new_status='claimed', reason='claimed', source_facility=lead.facility_name,
        )
        # Auto-resume dialer: clear pending decision and make rep available
        # so the dialer immediately starts dialing the next lead
        if service:
            service.clear_pending_decision()
            service._state.rep_available = True
            await _clear_active_calls_for_lead(service, request.lead_id)
    else:  # keep_in_dialer
        lead.keep_in_dialer = True
        lead.last_connected_rep_id = current_user.id
        lead.dialer_status = 'scheduled'  # Changed from 'retry' to 'scheduled'
        # Note: Don't increment attempts here - the attempt was already counted when the call was placed

        if service:
            service.clear_pending_decision()
            # CRITICAL: Also set rep available and clear active calls
            service._state.rep_available = True
            await _clear_active_calls_for_lead(service, request.lead_id)

            # NEW: Schedule retry for this lead
            # Convert DB model to DialerLead for retry scheduling
            dialer_lead = DialerLead(
                id=str(lead.id),
                phone_number=lead.phone_number,
                name=lead.full_name or '',
                attempts=lead.attempts or 0,
                last_outcome=lead.last_outcome or 'no_answer',
                account_name=lead.facility_name,
                facility_transfer_number=lead.facility_transfer_number,
            )
            service._schedule_retry(dialer_lead)
            logger.info(
                f"Rep clicked 'Keep in Dialer' for lead {lead.id} ({lead.phone_number}) - "
                f"scheduled for retry"
            )

    log_audit(marketing_db, ctx.org_id, current_user.id, ACTION_UPDATE, "PowerDialerLead",
              resource_id=request.lead_id, ip_address=get_client_ip(http_request),
              changes={"decision": request.decision})
    marketing_db.commit()

    # Track claim/keep decision in analytics DB (dialer_call_attempts)
    # Find the most recent call attempt for this lead and update its outcome.
    # Use the resolved integer PK from the lead we just loaded — request.lead_id
    # may be a meta_lead_id string and dialer_call_attempts.lead_id is Integer.
    try:
        from app.models.sqlalchemy_models import DialerCallAttemptDB
        with SessionLocal() as analytics_db:
            recent_attempt = analytics_db.query(DialerCallAttemptDB).filter(
                DialerCallAttemptDB.lead_id == lead.id,
                DialerCallAttemptDB.rep_id == current_user.id,
            ).order_by(DialerCallAttemptDB.started_at.desc()).first()
            if recent_attempt:
                # Only update transfer_success flag — do NOT overwrite outcome
                # The outcome ('completed', 'voicemail', etc.) was already set correctly
                # by the transfer-complete or async-amd-result webhook.
                recent_attempt.transfer_success = (request.decision == 'claim')
                # If outcome is still NULL (webhook hasn't fired yet), set it
                if not recent_attempt.outcome:
                    recent_attempt.outcome = 'completed'
                analytics_db.commit()
                logger.info(f"Updated call attempt {recent_attempt.call_sid} with decision={request.decision}")
    except Exception as e:
        logger.error(f"Failed to update call attempt analytics for lead {request.lead_id}: {e}")

    # ==========================================================================
    # Extract lead data needed for Salesforce, then RELEASE the DB connection.
    # SF HTTP calls are slow (10s+ each) and we must not hold a pool connection.
    # ==========================================================================
    lead_id = lead.id
    lead_meta_lead_id = lead.meta_lead_id
    lead_salesforce_lead_id = lead.salesforce_lead_id
    lead_phone_number = lead.phone_number
    lead_facility_name = lead.facility_name

    # Expunge the lead from the session so we don't need the connection anymore
    marketing_db.expunge(lead)

    # ==========================================================================
    # Salesforce Integration: Always sync keep_in_dialer + optional fields
    # Uses a short-lived DB session only for the small SF-linked updates.
    # ==========================================================================
    salesforce_synced = False
    # Per-field sync results are returned in the response so the frontend
    # can surface partial failures.
    # Default state: every field skipped — overwritten as we sync.
    sync_results: dict = {
        "keep_in_dialer": "skipped",
        "status": "skipped",
        "disposition": "skipped",
        "task": "skipped",
        "owner": "skipped",
    }
    notes_detail: dict = {}

    try:
        if salesforce_service.is_salesforce_configured():
            try:
                access_token, instance_url = await salesforce_service.get_salesforce_access_token()

                # Find Salesforce Lead ID: try meta_lead_id first, then phone+facility
                sf_lead_id = None
                if lead_meta_lead_id:
                    sf_lead_id = await salesforce_service.find_salesforce_lead_by_meta_id(
                        lead_meta_lead_id, access_token, instance_url
                    )
                    if sf_lead_id and not lead_salesforce_lead_id:
                        # Use a short-lived session for this small update
                        sf_db = SessionLocal()
                        try:
                            sf_db.query(PowerDialerLead).filter(
                                PowerDialerLead.id == lead_id
                            ).update({
                                PowerDialerLead.salesforce_lead_id: sf_lead_id,
                                PowerDialerLead.salesforce_instance_url: instance_url,
                                PowerDialerLead.salesforce_link_source: "meta_lead_id",
                            })
                            sf_db.commit()
                        finally:
                            sf_db.close()

                if not sf_lead_id:
                    # No DB session needed — function only reads lead attributes
                    sf_lead_id = await salesforce_service.find_or_query_salesforce_lead_id(
                        lead, access_token, instance_url
                    )
                    if sf_lead_id:
                        # Cache the SF lead ID with a short-lived session
                        sf_db = SessionLocal()
                        try:
                            sf_db.query(PowerDialerLead).filter(
                                PowerDialerLead.id == lead_id
                            ).update({
                                PowerDialerLead.salesforce_lead_id: sf_lead_id,
                                PowerDialerLead.salesforce_instance_url: instance_url,
                                PowerDialerLead.salesforce_link_source: "api",
                            })
                            sf_db.commit()
                        finally:
                            sf_db.close()

                if sf_lead_id:
                    sync_tasks = []

                    # Always sync keep_in_dialer to SF custom checkbox field
                    keep_in_dialer_value = request.decision == 'keep_in_dialer'
                    success = await salesforce_service.update_lead_keep_in_dialer(
                        sf_lead_id, keep_in_dialer_value, access_token, instance_url
                    )
                    sync_results["keep_in_dialer"] = "ok" if success else "failed"
                    if success:
                        sync_tasks.append("keep_in_dialer")
                        logger.info(f"Updated Salesforce Lead {sf_lead_id} Keep_In_Dialer_Clarion__c to: {keep_in_dialer_value}")

                    if request.salesforce_status:
                        success = await salesforce_service.update_lead_status(
                            sf_lead_id, request.salesforce_status, access_token, instance_url
                        )
                        sync_results["status"] = "ok" if success else "failed"
                        if success:
                            sync_tasks.append("status")
                            logger.info(f"Updated Salesforce Lead {sf_lead_id} status to: {request.salesforce_status}")

                    if request.salesforce_disposition:
                        success = await salesforce_service.update_lead_disposition(
                            sf_lead_id, request.salesforce_disposition, access_token, instance_url
                        )
                        sync_results["disposition"] = "ok" if success else "failed"
                        if success:
                            sync_tasks.append("disposition")
                            logger.info(f"Updated Salesforce Lead {sf_lead_id} disposition to: {request.salesforce_disposition}")

                    if request.call_log_notes:
                        success = await salesforce_service.create_task_with_notes(
                            sf_lead_id, request.call_log_notes, access_token, instance_url
                        )
                        sync_results["task"] = "ok" if success else "failed"
                        if success:
                            sync_tasks.append("task")
                            logger.info(f"Created Salesforce Task for Lead {sf_lead_id}")

                    # Reassign Lead.OwnerId only when the rep explicitly opted
                    # in via the modal checkbox. Previously we inferred intent
                    # from whether they filled any field; that surprised reps
                    # who just wanted to log a status without taking ownership.
                    if request.assign_owner:
                        rep_email = (current_user.email or "").strip()
                        sf_user_id = await salesforce_service.resolve_sf_user_id_by_email(
                            rep_email, access_token, instance_url
                        )
                        if sf_user_id:
                            owner_ok = await salesforce_service.update_lead_owner(
                                sf_lead_id, sf_user_id, access_token, instance_url
                            )
                            sync_results["owner"] = "ok" if owner_ok else "failed"
                            if owner_ok:
                                sync_tasks.append("owner")
                        else:
                            # No SF user for this rep email — skip silently
                            # rather than treating it as a failure. Reps
                            # without a SF login shouldn't see an error.
                            logger.info(
                                f"Skipping owner reassignment for lead {lead_id}: "
                                f"no active SF User found for rep email {rep_email}"
                            )

                    if sync_tasks:
                        salesforce_synced = True
                        # Short-lived session for the final timestamp update
                        sf_db = SessionLocal()
                        try:
                            sf_db.query(PowerDialerLead).filter(
                                PowerDialerLead.id == lead_id
                            ).update({
                                PowerDialerLead.salesforce_last_sync_at: datetime.utcnow(),
                            })
                            sf_db.commit()
                        finally:
                            sf_db.close()
                        logger.info(f"SF-CLAIM: Synced {sync_tasks} for lead {lead_id}")

                else:
                    logger.info(f"Lead {lead_id} not found in Salesforce, skipping sync")

            except salesforce_service.SalesforceAPIError as e:
                logger.warning(f"Failed to get Salesforce token: {e}")

    except Exception as e:
        logger.error(f"Error syncing to Salesforce: {e}")

    return {
        "status": "ok",
        "decision": request.decision,
        "lead_id": request.lead_id,
        "salesforce_synced": salesforce_synced,
        # Per-field results: each is "ok", "failed", or "skipped" (field
        # wasn't requested or no SF lead found / SF not configured).
        "sync_results": sync_results,
        # Reserved for future per-field detail (kept in the response shape
        # for backward compatibility with frontends that still read it).
        "notes_detail": notes_detail,
    }


@router.get("/my/pending-decision")
async def get_pending_decision(
    current_user: User = Depends(get_current_user)
):
    """Check if there's a pending lead decision needed."""
    service = get_dialer_service(current_user.id)
    if service and service.is_awaiting_decision():
        return {
            "pending": True,
            "lead_id": service.get_pending_decision_lead_id()
        }
    return {"pending": False}


@router.get("/my/claim-state")
async def get_claim_state(
    current_user: User = Depends(get_current_user),
    marketing_db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Recovery endpoint: return the full claim-modal payload for any call that
    is currently bridged to this rep and awaiting a claim/keep decision.

    Why this exists: the `call_transferred` WebSocket event that normally pops
    the claim modal can be missed (WS zombie, cross-instance pub/sub drop,
    silent delivery failure). The frontend calls this on every WS reconnect
    (and on page load) to self-heal — if the server thinks the rep has a
    bridged call, the browser can open the modal from this payload even if
    the original WS event never arrived.

    Reads Redis (not the DB) because that's the cross-instance source of
    truth for active dialer state.
    """
    from app.services.dialer_redis_store import get_dialer_store

    rep_id = current_user.id
    store = get_dialer_store()

    # Determine pendency. Two signals have to align:
    #   1. Redis meta says the rep is awaiting_decision (set when a bridge
    #      completes and the rep's modal should be up).
    #   2. There's at least one active call whose record shows rep_connected
    #      (the bridge actually happened). If awaiting_decision is stuck but
    #      no bridged call exists, we'd otherwise pop an empty modal.
    meta = store.get_meta(rep_id) or {}
    awaiting = meta.get("awaiting_decision") in ("1", "True", "true")

    active_calls = store.get_all_active_calls(rep_id) or []
    # Prefer the call that triggered the pending decision, fallback to any
    # bridged call. rep_connected is set in the transfer-complete / async-amd
    # webhook paths, so it indicates "rep actually got the bridge."
    pending_lead_id = str(meta.get("pending_decision_lead_id") or "")
    candidate = None
    for call in active_calls:
        if pending_lead_id and str(getattr(call, 'lead_id', '')) == pending_lead_id:
            candidate = call
            break
    if candidate is None:
        for call in active_calls:
            if getattr(call, 'rep_connected', False):
                candidate = call
                break

    if not awaiting or candidate is None:
        return {"pending": False}

    # Enrich with lead fields from Redis (same source the WS payload uses).
    lead = None
    if getattr(candidate, 'lead_id', None):
        lead = store.get_lead_for_call(rep_id, str(candidate.lead_id))

    lead_attempts = lead.attempts if lead and hasattr(lead, 'attempts') else 0
    lead_last_outcome = None
    if lead and hasattr(lead, 'last_outcome') and lead.last_outcome:
        lead_last_outcome = (
            lead.last_outcome.value
            if hasattr(lead.last_outcome, 'value')
            else str(lead.last_outcome)
        )

    # Match the shape of broadcast_call_transferred_to_rep's payload so the
    # frontend can hydrate claimModalData with the same field set it uses
    # when receiving a live call_transferred event.
    claim_modal_data = {
        'type': 'call_transferred',
        'rep_id': rep_id,
        'call_sid': candidate.call_sid,
        'lead_id': str(candidate.lead_id) if candidate.lead_id else None,
        'lead_name': getattr(candidate, 'lead_name', None),
        'lead_phone': getattr(candidate, 'to_number', ''),
        'facility_name': getattr(candidate, 'account_name', None),
        'lead_state': getattr(candidate, 'lead_state', None),
        'form_responses': getattr(candidate, 'form_responses', None),
        'transfer_to_number': getattr(candidate, 'transfer_to_number', None),
        'campaign_name': getattr(candidate, 'campaign_name', None),
        'ad_name': getattr(candidate, 'ad_name', None),
        'form_name': getattr(candidate, 'form_name', None),
        'attempts': lead_attempts,
        'last_outcome': lead_last_outcome,
        'agent_id': getattr(candidate, 'agent_id', None),
        'agent_name': getattr(candidate, 'agent_name', None),
        'salesforce_lead_id': getattr(lead, 'salesforce_lead_id', None) if lead else None,
        'salesforce_instance_url': getattr(lead, 'salesforce_instance_url', None) if lead else None,
        'from_number': getattr(candidate, 'from_number', None),
        'recovered': True,  # Tells frontend this came from state recovery, not live event
    }

    return {
        "pending": True,
        "claim_modal_data": claim_modal_data,
    }
