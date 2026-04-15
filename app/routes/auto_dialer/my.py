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
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter
from app.services.audit_service import log_audit, get_client_ip, ACTION_CREATE, ACTION_UPDATE, ACTION_DELETE

from .schemas import RepAvailableRequest, AgeGroupSelectionRequest, LeadDecisionRequest
from .helpers import get_dialer_service, _clear_active_calls_for_lead

logger = logging.getLogger(__name__)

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
    """Get current rep's dialer status."""
    session = get_rep_dialer_session_sync(
        rep_id=current_user.id,
        rep_name=current_user.full_name or current_user.email,
        organization_id=ctx.org_id,
    )
    return session.get_state()


# =============================================================================
# Lead Management Endpoints
# =============================================================================

@router.get("/my/leads")
async def get_my_assigned_leads(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
    status: Optional[str] = None,
    facility: Optional[str] = None,
    limit: int = 100,
):
    """
    Get leads assigned to the current rep.

    Shows combined view of all assigned facilities.
    """
    query = db.query(PowerDialerLead).filter(
        PowerDialerLead.assigned_rep_id == current_user.id,
        PowerDialerLead.organization_id == ctx.org_id,
    )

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
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get list of facilities with leads assigned to current rep.
    """
    results = db.query(
        PowerDialerLead.facility_name,
        func.count(PowerDialerLead.id).label('total'),
        func.sum(
            func.cast(PowerDialerLead.dialer_status == 'pending', Integer)
        ).label('pending'),
    ).filter(
        PowerDialerLead.assigned_rep_id == current_user.id,
        PowerDialerLead.organization_id == ctx.org_id,
    ).group_by(
        PowerDialerLead.facility_name
    ).all()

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

    # Clean up rep state — rep is done with this call
    store.update_state_fields(rep_id, rep_available=True)
    store.set_meta(rep_id, awaiting_decision=False, pending_decision_lead_id="")

    # Broadcast call_ended to frontend so claim modal closes
    try:
        from app.routes.admin_ws_api import broadcast_call_ended_to_rep
        import asyncio
        asyncio.create_task(broadcast_call_ended_to_rep(
            rep_id=rep_id,
            call_sid=call_sid,
            reason="Transferred",
        ))
    except Exception as e:
        logger.warning(f"[TRANSFER] Failed to broadcast call_ended: {e}")

    return {"status": "ok", "call_sid": call_sid, "transferred_to": transfer_to_e164}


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
    ctx: TenantContext = Depends(get_tenant_context),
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
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Get lead counts per age group for the rep's assigned facilities."""
    from app.config.agent_cadences import AGE_GROUP_CONFIGS
    from datetime import timedelta

    # Get rep's assigned facilities from FacilityRepAssignmentDB
    # NOTE: FacilityRepAssignmentDB is in the marketing database, not app database
    assignments = marketing_db.query(FacilityRepAssignmentDB).filter(
        FacilityRepAssignmentDB.rep_id == current_user.id,
        FacilityRepAssignmentDB.is_active == True,
        FacilityRepAssignmentDB.organization_id == ctx.org_id,
    ).all()
    facility_names = [a.facility_name for a in assignments]

    if not facility_names:
        stats = {group: 0 for group in AGE_GROUP_CONFIGS.keys()}
        stats["all"] = 0
        return {"stats": stats, "total": 0}

    now = datetime.utcnow()
    stats = {}
    callable_total = 0
    grand_total = 0

    # Use created_time if available, otherwise treat as current time (0 hours old = new)
    # This matches frontend logic: if (!lead.created_time) return { hours: 0, display: '—' }
    effective_created = func.coalesce(PowerDialerLead.created_time, now)
    callable_statuses = ['new', 'retry', 'scheduled']

    # Base filters shared by all queries
    base_filter = and_(
        PowerDialerLead.facility_name.in_(facility_names),
        PowerDialerLead.organization_id == ctx.org_id,
        PowerDialerLead.is_duplicate == False,
    )

    # Query leads by facility assignment (consistent with frontend age calculation)
    for group_id, config in AGE_GROUP_CONFIGS.items():
        min_age = timedelta(hours=config["age_min_hours"])
        max_age = timedelta(hours=config["age_max_hours"]) if config["age_max_hours"] != float('inf') else timedelta(days=365*10)

        min_created = now - max_age
        max_created = now - min_age

        age_filter = and_(effective_created >= min_created, effective_created < max_created)

        # Total leads in this age group (all non-duplicate leads)
        total_count = marketing_db.query(func.count(PowerDialerLead.id)).filter(
            base_filter, age_filter
        ).scalar() or 0

        # Callable leads in this age group (in queue with actionable status)
        callable_count = marketing_db.query(func.count(PowerDialerLead.id)).filter(
            base_filter, age_filter,
            PowerDialerLead.keep_in_dialer == True,
            PowerDialerLead.dialer_status.in_(callable_statuses),
        ).scalar() or 0

        stats[group_id] = {"callable": callable_count, "total": total_count}
        callable_total += callable_count
        grand_total += total_count

    # Calculate "all" counts
    all_total = marketing_db.query(func.count(PowerDialerLead.id)).filter(
        base_filter
    ).scalar() or 0
    all_callable = marketing_db.query(func.count(PowerDialerLead.id)).filter(
        base_filter,
        PowerDialerLead.keep_in_dialer == True,
        PowerDialerLead.dialer_status.in_(callable_statuses),
    ).scalar() or 0
    stats["all"] = {"callable": all_callable, "total": all_total}

    return {"stats": stats, "total": all_total, "callable_total": all_callable}


# =============================================================================
# Salesforce Integration Endpoints
# =============================================================================

# In-memory cache for Salesforce lead statuses (rarely changes, expensive to fetch)
_sf_statuses_cache: dict = {"statuses": None, "connected": None, "expires": 0}

@router.get("/my/salesforce-lead-statuses")
async def get_salesforce_lead_statuses(
    current_user: User = Depends(get_current_user)
):
    """
    Fetch available Lead Status picklist values from Salesforce.

    Returns empty list if Salesforce is not configured or if fetch fails.
    Cached in-memory for 5 minutes to prevent request storms from exhausting
    the DB connection pool (the auth dependency uses a DB session).
    """
    import time
    now = time.time()
    if _sf_statuses_cache["statuses"] is not None and now < _sf_statuses_cache["expires"]:
        return {"statuses": _sf_statuses_cache["statuses"], "connected": _sf_statuses_cache["connected"]}

    try:
        if not salesforce_service.is_salesforce_configured():
            return {"statuses": [], "connected": False}

        try:
            access_token, instance_url = await salesforce_service.get_salesforce_access_token()
        except salesforce_service.SalesforceAPIError as e:
            logger.warning(f"Failed to get Salesforce token: {e}")
            return {"statuses": [], "connected": False}

        statuses = await salesforce_service.get_lead_status_picklist(
            access_token, instance_url
        )

        _sf_statuses_cache["statuses"] = statuses
        _sf_statuses_cache["connected"] = True
        _sf_statuses_cache["expires"] = now + 300  # 5 minutes

        return {"statuses": statuses, "connected": True}

    except Exception as e:
        logger.error(f"Error fetching Salesforce lead statuses: {e}")
        return {"statuses": [], "connected": False}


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

    lead = marketing_db.query(PowerDialerLead).filter(
        PowerDialerLead.id == int(request.lead_id),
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
    # Find the most recent call attempt for this lead and update its outcome
    try:
        from app.models.sqlalchemy_models import DialerCallAttemptDB
        with SessionLocal() as analytics_db:
            recent_attempt = analytics_db.query(DialerCallAttemptDB).filter(
                DialerCallAttemptDB.lead_id == int(request.lead_id),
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
                    if success:
                        sync_tasks.append("keep_in_dialer")
                        logger.info(f"Updated Salesforce Lead {sf_lead_id} Keep_In_Dialer_Clarion__c to: {keep_in_dialer_value}")

                    if request.salesforce_status:
                        success = await salesforce_service.update_lead_status(
                            sf_lead_id, request.salesforce_status, access_token, instance_url
                        )
                        if success:
                            sync_tasks.append("status")
                            logger.info(f"Updated Salesforce Lead {sf_lead_id} status to: {request.salesforce_status}")

                    if request.call_notes:
                        success = await salesforce_service.append_to_lead_description(
                            sf_lead_id, request.call_notes, access_token, instance_url
                        )
                        if success:
                            sync_tasks.append("notes")
                            logger.info(f"Appended call notes to Salesforce Lead {sf_lead_id}")

                    if request.call_log_notes:
                        success = await salesforce_service.create_task_with_notes(
                            sf_lead_id, request.call_log_notes, access_token, instance_url
                        )
                        if success:
                            sync_tasks.append("task")
                            logger.info(f"Created Salesforce Task for Lead {sf_lead_id}")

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
