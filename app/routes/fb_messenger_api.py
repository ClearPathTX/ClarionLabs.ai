"""
Facebook Messenger API

Two parts:
1. Webhook endpoints for receiving inbound Messenger messages from Facebook (public)
2. Conversation endpoints for the Messenger Inbox frontend (authenticated)

All conversation queries filter to message_provider='messenger' to keep
this inbox separate from the existing iMessage/SMS inbox.
"""

import hashlib
import hmac
import logging
import os
from datetime import datetime, date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import func, desc, and_, or_, Integer, text
from sqlalchemy.sql.expression import cast
from sqlalchemy.orm import Session

from app.core.pii_encryption import decrypt_pii
from app.db.session import get_db, get_unscoped_session
from app.models.sqlalchemy_models import LeadMessage, PowerDialerLead
from app.models.messenger_schemas import (
    MessageCreate,
    MessageResponse,
    MessageListResponse,
    ConversationLead,
    ConversationSummary,
    ConversationListResponse,
    MessengerStats,
    SendMessageResponse,
)
from app.core.tenant import TenantContext, get_tenant_context
from app.services.rate_limit_service import rate_limit
from app.services.webhook_security import (
    webhook_payload_limit,
    webhook_ip_allowlist,
    validate_webhook_timestamps,
    log_webhook_failure,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/fb-messenger", tags=["Facebook Messenger"])

META_APP_SECRET = os.getenv("META_APP_SECRET") or None
META_MESSENGER_VERIFY_TOKEN = (
    os.getenv("META_MESSENGER_VERIFY_TOKEN")
    or os.getenv("META_WEBHOOK_VERIFY_TOKEN")
    or None
)

MESSENGER_PROVIDER = "messenger"


def _messenger_ip_key(request: Request) -> str:
    """Rate-limit key: source IP."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return f"ip:{forwarded.split(',')[0].strip()}"
    return f"ip:{request.client.host if request.client else 'unknown'}"


# =============================================================================
# Webhook Endpoints (Public — no auth)
# =============================================================================


@router.get("/webhook")
async def verify_messenger_webhook(request: Request):
    """Facebook Messenger webhook verification (GET).

    Facebook sends hub.mode=subscribe, hub.verify_token, and hub.challenge.
    We return the challenge if the token matches.
    """
    if not META_MESSENGER_VERIFY_TOKEN:
        logger.error("Messenger webhook verify token not configured")
        raise HTTPException(status_code=503, detail="Webhook not configured")

    params = request.query_params
    mode = params.get("hub.mode")
    token = params.get("hub.verify_token")
    challenge = params.get("hub.challenge")

    if mode == "subscribe" and token == META_MESSENGER_VERIFY_TOKEN:
        logger.info("Messenger webhook verified successfully")
        return Response(content=challenge, media_type="text/plain")

    logger.warning(f"Messenger webhook verification failed: mode={mode}")
    raise HTTPException(status_code=403, detail="Verification failed")


@router.post("/webhook")
async def receive_messenger_webhook(
    request: Request,
    _rate_limit: None = Depends(rate_limit(100, 60, key_func=_messenger_ip_key)),
    _size: None = Depends(webhook_payload_limit(1_048_576)),
    _ip: None = Depends(webhook_ip_allowlist("META_WEBHOOK_IP_ALLOWLIST")),
):
    """Receive inbound Messenger messages from Facebook.

    Payload structure:
    {
        "object": "page",
        "entry": [{
            "id": "<PAGE_ID>",
            "time": 1234567890,
            "messaging": [{
                "sender": {"id": "<PSID>"},
                "recipient": {"id": "<PAGE_ID>"},
                "timestamp": 1234567890,
                "message": {"mid": "<MESSAGE_ID>", "text": "Hello"}
            }]
        }]
    }
    """
    # Verify webhook signature
    if not META_APP_SECRET:
        logger.error("Messenger webhook app secret not configured")
        raise HTTPException(status_code=503, detail="Webhook not configured")

    body = await request.body()
    signature = request.headers.get("X-Hub-Signature-256")
    if not signature:
        log_webhook_failure("messenger", "missing_signature", request)
        raise HTTPException(status_code=403, detail="Missing signature")
    expected = "sha256=" + hmac.new(
        META_APP_SECRET.encode(), body, hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(signature, expected):
        log_webhook_failure("messenger", "invalid_signature", request)
        raise HTTPException(status_code=403, detail="Invalid signature")

    payload = await request.json()

    if payload.get("object") != "page":
        return {"status": "ignored"}

    # Timestamp / replay validation (matches Meta Lead Ads pattern)
    validate_webhook_timestamps(
        payload.get("entry", []),
        source_label="messenger",
        request=request,
    )

    db = get_unscoped_session()
    try:
        received = 0
        for entry in payload.get("entry", []):
            for messaging_event in entry.get("messaging", []):
                sender_psid = messaging_event.get("sender", {}).get("id")
                message_data = messaging_event.get("message", {})
                text_content = message_data.get("text")
                mid = message_data.get("mid")

                if not sender_psid or not text_content:
                    continue

                # Find lead by PSID (most recently created if multiple)
                lead = (
                    db.query(PowerDialerLead)
                    .filter(PowerDialerLead.meta_psid == sender_psid)
                    .order_by(PowerDialerLead.created_at.desc())
                    .first()
                )

                if not lead:
                    logger.warning(f"No lead found for Messenger PSID {sender_psid}")
                    continue

                # De-duplicate by message provider ID
                if mid:
                    existing = (
                        db.query(LeadMessage)
                        .filter(LeadMessage.message_provider_id == mid)
                        .first()
                    )
                    if existing:
                        continue

                # Store inbound message
                new_msg = LeadMessage(
                    lead_id=lead.id,
                    organization_id=lead.organization_id,
                    direction="inbound",
                    content=text_content,
                    message_provider=MESSENGER_PROVIDER,
                    message_provider_id=mid,
                    status="received",
                    from_phone=sender_psid,
                    is_read=False,
                    created_at=datetime.utcnow(),
                )
                db.add(new_msg)

                # Ensure PSID is stored and opted-in flag is set
                if not lead.meta_psid:
                    lead.meta_psid = sender_psid
                lead.messenger_opted_in = True

                received += 1
                logger.info("Received Messenger message from PSID %s for lead %s (%s)", sender_psid, lead.id, lead.full_name)

        if received > 0:
            db.commit()

        return {"status": "ok", "received": received}

    except Exception as e:
        logger.error(f"Messenger webhook error: {e}", exc_info=True)
        db.rollback()
        # Always return 200 to Facebook to avoid webhook deactivation
        return {"status": "ok"}
    finally:
        db.close()


# =============================================================================
# Conversation Endpoints (Authenticated)
# =============================================================================


@router.get("/conversations", response_model=ConversationListResponse)
async def list_messenger_conversations(
    facility_name: Optional[str] = Query(None, description="Filter by facility"),
    search: Optional[str] = Query(None, description="Search by name or phone"),
    has_unread: Optional[bool] = Query(None, description="Filter by unread messages"),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """List conversations filtered to message_provider='messenger'"""
    org_id = ctx.org_id

    # Subquery: latest messenger message per lead
    latest_message_subq = (
        db.query(
            LeadMessage.lead_id,
            func.max(LeadMessage.created_at).label("latest_at"),
        )
        .filter(
            LeadMessage.organization_id == org_id,
            LeadMessage.message_provider == MESSENGER_PROVIDER,
        )
        .group_by(LeadMessage.lead_id)
        .subquery()
    )

    # Subquery: unread inbound count per lead (messenger only)
    unread_count_subq = (
        db.query(
            LeadMessage.lead_id,
            func.count(LeadMessage.id).label("unread_count"),
        )
        .filter(
            LeadMessage.organization_id == org_id,
            LeadMessage.message_provider == MESSENGER_PROVIDER,
            LeadMessage.direction == "inbound",
            LeadMessage.is_read == False,
        )
        .group_by(LeadMessage.lead_id)
        .subquery()
    )

    # Subquery: total messenger message count per lead
    total_count_subq = (
        db.query(
            LeadMessage.lead_id,
            func.count(LeadMessage.id).label("total_count"),
        )
        .filter(
            LeadMessage.organization_id == org_id,
            LeadMessage.message_provider == MESSENGER_PROVIDER,
        )
        .group_by(LeadMessage.lead_id)
        .subquery()
    )

    # Main query: leads with messenger messages
    query = (
        db.query(
            PowerDialerLead,
            latest_message_subq.c.latest_at,
            func.coalesce(unread_count_subq.c.unread_count, 0).label("unread_count"),
            func.coalesce(total_count_subq.c.total_count, 0).label("total_count"),
        )
        .filter(PowerDialerLead.organization_id == org_id)
        .join(latest_message_subq, PowerDialerLead.id == latest_message_subq.c.lead_id)
        .outerjoin(unread_count_subq, PowerDialerLead.id == unread_count_subq.c.lead_id)
        .outerjoin(total_count_subq, PowerDialerLead.id == total_count_subq.c.lead_id)
    )

    if facility_name:
        query = query.filter(PowerDialerLead.facility_name == facility_name)

    if search:
        from app.core.pii_encryption import compute_pii_hash
        digits_only = ''.join(filter(str.isdigit, search))
        phone_hash = compute_pii_hash(digits_only, "phone") if len(digits_only) >= 7 else None
        if phone_hash:
            query = query.filter(PowerDialerLead.phone_number_hash == phone_hash)
        else:
            # Name search: load org leads, decrypt-and-filter, constrain by IDs
            org_leads = db.query(PowerDialerLead).filter(
                PowerDialerLead.organization_id == org_id
            ).all()
            search_lower = search.strip().lower()
            matching_ids = [
                l.id for l in org_leads
                if l.full_name and search_lower in l.full_name.lower()
            ]
            query = query.filter(PowerDialerLead.id.in_(matching_ids) if matching_ids else PowerDialerLead.id == -1)

    if has_unread:
        query = query.filter(unread_count_subq.c.unread_count > 0)

    total = query.count()

    results = (
        query.order_by(desc(latest_message_subq.c.latest_at))
        .offset(skip)
        .limit(limit)
        .all()
    )

    conversations = []
    for lead, latest_at, unread_count, total_count in results:
        latest_msg = (
            db.query(LeadMessage)
            .filter(
                LeadMessage.lead_id == lead.id,
                LeadMessage.message_provider == MESSENGER_PROVIDER,
            )
            .order_by(desc(LeadMessage.created_at))
            .first()
        )

        conv = ConversationSummary(
            lead=ConversationLead(
                id=lead.id,
                full_name=lead.full_name,
                phone_number=lead.phone_number,
                facility_name=lead.facility_name,
                dialer_status=lead.dialer_status,
                created_at=lead.created_at,
            ),
            last_message=MessageResponse.model_validate(latest_msg) if latest_msg else None,
            last_message_at=latest_at,
            unread_count=unread_count or 0,
            total_messages=total_count or 0,
        )
        conversations.append(conv)

    return ConversationListResponse(conversations=conversations, total=total)


@router.get("/stats", response_model=MessengerStats)
async def get_messenger_stats(
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Get Facebook Messenger statistics (filtered to provider='messenger')"""
    org_id = ctx.org_id
    today_start = datetime.combine(date.today(), datetime.min.time())

    provider_filter = LeadMessage.message_provider == MESSENGER_PROVIDER

    messages_sent_today = (
        db.query(func.count(LeadMessage.id))
        .filter(
            LeadMessage.organization_id == org_id,
            provider_filter,
            LeadMessage.direction == "outbound",
            LeadMessage.created_at >= today_start,
        )
        .scalar()
        or 0
    )

    replies_received_today = (
        db.query(func.count(LeadMessage.id))
        .filter(
            LeadMessage.organization_id == org_id,
            provider_filter,
            LeadMessage.direction == "inbound",
            LeadMessage.created_at >= today_start,
        )
        .scalar()
        or 0
    )

    active_conversations = (
        db.query(func.count(func.distinct(LeadMessage.lead_id)))
        .filter(
            LeadMessage.organization_id == org_id,
            provider_filter,
        )
        .scalar()
        or 0
    )

    pending_replies = (
        db.query(func.count(func.distinct(LeadMessage.lead_id)))
        .filter(
            LeadMessage.organization_id == org_id,
            provider_filter,
            LeadMessage.direction == "inbound",
            LeadMessage.is_read == False,
        )
        .scalar()
        or 0
    )

    return MessengerStats(
        messages_sent_today=messages_sent_today,
        replies_received_today=replies_received_today,
        active_conversations=active_conversations,
        pending_replies=pending_replies,
    )


@router.get("/conversations/{lead_id}/messages", response_model=MessageListResponse)
async def get_messenger_messages(
    lead_id: int,
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Get Messenger messages for a specific lead (filtered to provider='messenger')"""
    lead = (
        db.query(PowerDialerLead)
        .filter(
            PowerDialerLead.id == lead_id,
            PowerDialerLead.organization_id == ctx.org_id,
        )
        .first()
    )
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    query = db.query(LeadMessage).filter(
        LeadMessage.lead_id == lead_id,
        LeadMessage.message_provider == MESSENGER_PROVIDER,
    )
    total = query.count()

    messages = (
        query.order_by(LeadMessage.created_at.asc())
        .offset(skip)
        .limit(limit)
        .all()
    )

    return MessageListResponse(
        messages=[MessageResponse.model_validate(m) for m in messages],
        total=total,
    )


@router.post("/conversations/{lead_id}/send", response_model=SendMessageResponse)
async def send_messenger_message(
    lead_id: int,
    message: MessageCreate,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Send a message to a lead via Facebook Messenger.

    Requires the lead to have a meta_psid (they must have replied on Messenger first).
    """
    lead = (
        db.query(PowerDialerLead)
        .filter(
            PowerDialerLead.id == lead_id,
            PowerDialerLead.organization_id == ctx.org_id,
        )
        .first()
    )
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    if not lead.meta_psid:
        raise HTTPException(
            status_code=400,
            detail="Lead has no Messenger PSID. They must reply on Messenger first.",
        )

    # Create message record
    db_message = LeadMessage(
        lead_id=lead_id,
        organization_id=ctx.org_id,
        direction="outbound",
        content=message.content,
        media_url=message.media_url,
        message_provider=MESSENGER_PROVIDER,
        status="pending",
        to_phone=lead.meta_psid,
        created_at=datetime.utcnow(),
    )
    db.add(db_message)
    db.commit()
    db.refresh(db_message)

    # Send via Messenger API
    from app.services.fb_messenger_service import get_fb_messenger_service

    service = get_fb_messenger_service()
    try:
        result = await service.send_message_by_psid(
            psid=lead.meta_psid,
            text=message.content,
            messaging_type="RESPONSE",
            facility_name=lead.facility_name,
        )
        db_message.status = "sent" if result.get("success") else "failed"
        db_message.message_provider_id = result.get("message_id")
        db_message.error_message = result.get("error")
        db.commit()
        db.refresh(db_message)

        return SendMessageResponse(
            success=result.get("success", False),
            message=MessageResponse.model_validate(db_message),
            error=result.get("error"),
        )

    except Exception as e:
        db_message.status = "failed"
        db_message.error_message = str(e)
        db.commit()
        db.refresh(db_message)

        logger.error(f"Error sending Messenger message to lead {lead_id}: {e}", exc_info=True)
        return SendMessageResponse(
            success=False,
            message=MessageResponse.model_validate(db_message),
            error=str(e),
        )


@router.post("/conversations/{lead_id}/read")
async def mark_messenger_messages_read(
    lead_id: int,
    user_id: Optional[int] = Query(None, description="User marking as read"),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Mark all inbound Messenger messages from a lead as read"""
    lead = (
        db.query(PowerDialerLead)
        .filter(
            PowerDialerLead.id == lead_id,
            PowerDialerLead.organization_id == ctx.org_id,
        )
        .first()
    )
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    now = datetime.utcnow()
    updated = (
        db.query(LeadMessage)
        .filter(
            LeadMessage.lead_id == lead_id,
            LeadMessage.message_provider == MESSENGER_PROVIDER,
            LeadMessage.direction == "inbound",
            LeadMessage.is_read == False,
        )
        .update(
            {
                LeadMessage.is_read: True,
                LeadMessage.read_at: now,
                LeadMessage.read_by_user_id: user_id,
            }
        )
    )
    db.commit()

    return {"marked_read": updated}


@router.get("/leads", response_model=ConversationListResponse)
async def list_messenger_leads(
    facility_name: Optional[str] = Query(None, description="Filter by facility"),
    search: Optional[str] = Query(None, description="Search by name or phone"),
    filter_type: Optional[str] = Query(None, description="Filter: replied, no_reply, all"),
    skip: int = Query(0, ge=0),
    limit: int = Query(200, ge=1, le=1000),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """List leads with Messenger activity (those with meta_psid or messenger messages).

    Filter types:
    - replied: Leads that have replied on Messenger (has inbound messenger messages)
    - no_reply: Leads we messaged on Messenger but haven't replied
    - all (default): All leads with any Messenger activity
    """
    org_id = ctx.org_id

    # Base conditions
    where_clauses = [
        "p.phone_number IS NOT NULL",
        "p.is_duplicate = false",
        "p.organization_id = :org_id",
    ]
    params: dict = {"org_id": org_id}

    if facility_name:
        where_clauses.append("p.facility_name = :facility_name")
        params["facility_name"] = facility_name

    if search:
        from app.core.pii_encryption import compute_pii_hash
        digits_only = ''.join(filter(str.isdigit, search))
        phone_hash = compute_pii_hash(digits_only, "phone") if len(digits_only) >= 7 else None
        if phone_hash:
            where_clauses.append("p.phone_number_hash = :phone_hash")
            params["phone_hash"] = phone_hash
        else:
            # For raw SQL name search, we must fall back to loading and filtering
            # Get matching lead IDs from app-level decrypt
            _org_leads = db.query(PowerDialerLead).filter(
                PowerDialerLead.organization_id == org_id
            ).all()
            _search_lower = search.strip().lower()
            _matching_ids = [
                l.id for l in _org_leads
                if l.full_name and _search_lower in l.full_name.lower()
            ]
            if _matching_ids:
                id_list = ",".join(str(i) for i in _matching_ids)
                where_clauses.append(f"p.id IN ({id_list})")
            else:
                where_clauses.append("1=0")  # No matches

    # Only show leads that have messenger messages OR a PSID
    where_clauses.append(
        "(p.meta_psid IS NOT NULL OR p.id IN ("
        "  SELECT DISTINCT lead_id FROM lead_messages WHERE message_provider = 'messenger'"
        "))"
    )

    # Apply filter_type
    if filter_type in ("replied", "no_reply"):
        messenger_stats = (
            db.query(
                LeadMessage.lead_id,
                func.count(LeadMessage.id).label("total"),
                func.sum(
                    cast(LeadMessage.direction == "inbound", Integer)
                ).label("inbound_count"),
            )
            .filter(
                LeadMessage.organization_id == org_id,
                LeadMessage.message_provider == MESSENGER_PROVIDER,
            )
            .group_by(LeadMessage.lead_id)
            .all()
        )

        if filter_type == "replied":
            ids = [s.lead_id for s in messenger_stats if s.inbound_count and s.inbound_count > 0]
        else:  # no_reply
            ids = [s.lead_id for s in messenger_stats if not s.inbound_count or s.inbound_count == 0]

        if not ids:
            return ConversationListResponse(conversations=[], total=0)
        where_clauses.append("p.id = ANY(:filter_ids)")
        params["filter_ids"] = ids

    where_sql = " AND ".join(where_clauses)

    # Total count
    count_sql = "SELECT COUNT(*) FROM power_dialer_leads p WHERE " + where_sql
    total = db.execute(text(count_sql), params).scalar() or 0

    # Get leads with pagination
    params["skip"] = skip
    params["limit"] = limit
    leads_sql = (
        "SELECT p.id, p.full_name, p.phone_number, p.facility_name, p.dialer_status, p.created_at,"
        " p.state, p.sheet_name, p.platform, p.campaign_name, p.adset_name, p.ad_name,"
        " p.form_name, p.form_responses, p.attempts, p.max_attempts, p.last_outcome, p.last_call_at"
        " FROM power_dialer_leads p"
        " LEFT JOIN ("
        "   SELECT lead_id,"
        "          MAX(created_at) AS last_msg_at,"
        "          SUM(CASE WHEN direction = 'inbound' AND is_read = false THEN 1 ELSE 0 END) AS unread"
        "   FROM lead_messages"
        "   WHERE message_provider = 'messenger'"
        "   GROUP BY lead_id"
        " ) m ON m.lead_id = p.id"
        " WHERE " + where_sql +
        " ORDER BY COALESCE(m.unread, 0) DESC, COALESCE(m.last_msg_at, p.created_at) DESC"
        " OFFSET :skip LIMIT :limit"
    )
    leads_result = db.execute(text(leads_sql), params).fetchall()

    lead_ids = [row[0] for row in leads_result]

    # Batch message stats (messenger only)
    msg_stats_map: dict = {}
    if lead_ids:
        msg_stats_query = (
            db.query(
                LeadMessage.lead_id,
                func.count(LeadMessage.id).label("total"),
                func.sum(
                    cast(
                        and_(LeadMessage.direction == "inbound", LeadMessage.is_read == False),
                        Integer,
                    )
                ).label("unread"),
                func.max(LeadMessage.created_at).label("last_msg_at"),
            )
            .filter(
                LeadMessage.lead_id.in_(lead_ids),
                LeadMessage.message_provider == MESSENGER_PROVIDER,
            )
            .group_by(LeadMessage.lead_id)
            .all()
        )
        msg_stats_map = {
            stat.lead_id: {
                "total": stat.total or 0,
                "unread": stat.unread or 0,
                "last_msg_at": stat.last_msg_at,
            }
            for stat in msg_stats_query
        }

    # Batch fetch last messenger messages
    last_messages_map: dict = {}
    leads_with_msgs = [lid for lid in lead_ids if msg_stats_map.get(lid, {}).get("total", 0) > 0]
    if leads_with_msgs:
        from sqlalchemy import tuple_

        latest_msg_subq = (
            db.query(
                LeadMessage.lead_id,
                func.max(LeadMessage.id).label("max_id"),
            )
            .filter(
                LeadMessage.lead_id.in_(leads_with_msgs),
                LeadMessage.message_provider == MESSENGER_PROVIDER,
            )
            .group_by(LeadMessage.lead_id)
            .subquery()
        )
        latest_messages = (
            db.query(LeadMessage)
            .join(latest_msg_subq, LeadMessage.id == latest_msg_subq.c.max_id)
            .all()
        )
        last_messages_map = {msg.lead_id: msg for msg in latest_messages}

    # Build response
    conversations = []
    for row in leads_result:
        lead_id = row[0]
        stats = msg_stats_map.get(lead_id, {"total": 0, "unread": 0, "last_msg_at": None})
        last_msg = last_messages_map.get(lead_id)

        conv = ConversationSummary(
            lead=ConversationLead(
                id=row[0],
                full_name=decrypt_pii(row[1]) if row[1] else None,
                phone_number=decrypt_pii(row[2]) if row[2] else None,
                facility_name=row[3],
                dialer_status=row[4],
                created_at=row[5],
                state=row[6],
                sheet_name=row[7],
                platform=row[8],
                campaign_name=row[9],
                adset_name=row[10],
                ad_name=row[11],
                form_name=row[12],
                form_responses=row[13],
                attempts=row[14] or 0,
                max_attempts=row[15] or 6,
                last_outcome=row[16],
                last_call_at=row[17],
            ),
            last_message=MessageResponse.model_validate(last_msg) if last_msg else None,
            last_message_at=stats["last_msg_at"],
            unread_count=stats["unread"],
            total_messages=stats["total"],
        )
        conversations.append(conv)

    return ConversationListResponse(conversations=conversations, total=total)
