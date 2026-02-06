"""
Messenger Dialer API for Two-Way SMS/iMessage Conversations

Provides endpoints for:
- Viewing conversations with leads
- Getting message history
- Sending messages to leads
- Receiving inbound messages via webhook
"""
import logging
from datetime import datetime
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, BackgroundTasks
from sqlalchemy.orm import Session
from sqlalchemy import func, desc, and_, or_, Integer
from sqlalchemy.sql.expression import cast

from app.db.session import get_app_db, get_marketing_db, MarketingSessionLocal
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
    SendBlueWebhookPayload,
)
from app.core.config import settings
from app.services.sendblue_service import get_sendblue_service
from app.services.message_provider_exceptions import (
    SendBlueError,
    MacMiniAllDevicesFailedError,
)
from app.services.mac_mini_fleet_service import get_mac_mini_fleet_manager
from app.core.security import get_current_user
from app.models.sqlalchemy_models import User

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/messenger", tags=["Messenger Dialer"])


@router.get("/conversations", response_model=ConversationListResponse)
async def list_conversations(
    facility_name: Optional[str] = Query(None, description="Filter by facility"),
    search: Optional[str] = Query(None, description="Search by name or phone"),
    has_unread: Optional[bool] = Query(None, description="Filter by unread messages"),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db),
):
    """List all conversations (leads with message history)"""

    # Subquery to get the latest message for each lead
    latest_message_subq = (
        db.query(
            LeadMessage.lead_id,
            func.max(LeadMessage.created_at).label('latest_at')
        )
        .group_by(LeadMessage.lead_id)
        .subquery()
    )

    # Subquery to get unread count per lead
    unread_count_subq = (
        db.query(
            LeadMessage.lead_id,
            func.count(LeadMessage.id).label('unread_count')
        )
        .filter(
            LeadMessage.direction == 'inbound',
            LeadMessage.is_read == False
        )
        .group_by(LeadMessage.lead_id)
        .subquery()
    )

    # Subquery to get total message count per lead
    total_count_subq = (
        db.query(
            LeadMessage.lead_id,
            func.count(LeadMessage.id).label('total_count')
        )
        .group_by(LeadMessage.lead_id)
        .subquery()
    )

    # Main query: leads with messages
    query = (
        db.query(
            PowerDialerLead,
            latest_message_subq.c.latest_at,
            func.coalesce(unread_count_subq.c.unread_count, 0).label('unread_count'),
            func.coalesce(total_count_subq.c.total_count, 0).label('total_count')
        )
        .join(latest_message_subq, PowerDialerLead.id == latest_message_subq.c.lead_id)
        .outerjoin(unread_count_subq, PowerDialerLead.id == unread_count_subq.c.lead_id)
        .outerjoin(total_count_subq, PowerDialerLead.id == total_count_subq.c.lead_id)
    )

    # Apply filters
    if facility_name:
        query = query.filter(PowerDialerLead.facility_name == facility_name)

    if search:
        search_term = f"%{search}%"
        query = query.filter(
            or_(
                PowerDialerLead.full_name.ilike(search_term),
                PowerDialerLead.phone_number.ilike(search_term)
            )
        )

    if has_unread:
        query = query.filter(unread_count_subq.c.unread_count > 0)

    # Get total count
    total = query.count()

    # Order by latest message (most recent first) and paginate
    results = (
        query
        .order_by(desc(latest_message_subq.c.latest_at))
        .offset(skip)
        .limit(limit)
        .all()
    )

    # Build response
    conversations = []
    for lead, latest_at, unread_count, total_count in results:
        # Get the latest message
        latest_msg = (
            db.query(LeadMessage)
            .filter(LeadMessage.lead_id == lead.id)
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
async def get_stats(current_user: User = Depends(get_current_user), db: Session = Depends(get_app_db)):
    """Get messenger statistics"""

    # Total messages sent (outbound)
    total_sent = db.query(func.count(LeadMessage.id)).filter(
        LeadMessage.direction == 'outbound'
    ).scalar() or 0

    # Total messages received (inbound)
    total_received = db.query(func.count(LeadMessage.id)).filter(
        LeadMessage.direction == 'inbound'
    ).scalar() or 0

    # Total conversations (leads with at least one message)
    total_conversations = db.query(func.count(func.distinct(LeadMessage.lead_id))).scalar() or 0

    # Unread conversations
    unread_conversations = (
        db.query(func.count(func.distinct(LeadMessage.lead_id)))
        .filter(
            LeadMessage.direction == 'inbound',
            LeadMessage.is_read == False
        )
        .scalar() or 0
    )

    # Pending messages
    pending = db.query(func.count(LeadMessage.id)).filter(
        LeadMessage.status == 'pending'
    ).scalar() or 0

    # Failed messages
    failed = db.query(func.count(LeadMessage.id)).filter(
        LeadMessage.status == 'failed'
    ).scalar() or 0

    return MessengerStats(
        total_messages_sent=total_sent,
        total_messages_received=total_received,
        total_conversations=total_conversations,
        unread_conversations=unread_conversations,
        pending_messages=pending,
        failed_messages=failed,
    )


@router.get("/conversations/{lead_id}/messages", response_model=MessageListResponse)
async def get_messages(
    lead_id: int,
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    current_user: User = Depends(get_current_user),
    marketing_db: Session = Depends(get_marketing_db),
    app_db: Session = Depends(get_app_db),
):
    """Get all messages for a specific lead conversation"""

    # Verify lead exists (in marketing database)
    lead = marketing_db.query(PowerDialerLead).filter(PowerDialerLead.id == lead_id).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    # Get messages (from app database)
    query = app_db.query(LeadMessage).filter(LeadMessage.lead_id == lead_id)
    total = query.count()

    messages = (
        query
        .order_by(LeadMessage.created_at.asc())  # Oldest first for chat view
        .offset(skip)
        .limit(limit)
        .all()
    )

    return MessageListResponse(
        messages=[MessageResponse.model_validate(m) for m in messages],
        total=total,
    )


@router.post("/conversations/{lead_id}/send", response_model=SendMessageResponse)
async def send_message(
    lead_id: int,
    message: MessageCreate,
    current_user: User = Depends(get_current_user),
    marketing_db: Session = Depends(get_marketing_db),
    app_db: Session = Depends(get_app_db),
):
    """Send a message to a lead via Mac mini or SendBlue"""

    # Verify lead exists (in marketing database)
    lead = marketing_db.query(PowerDialerLead).filter(PowerDialerLead.id == lead_id).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    if not lead.phone_number:
        raise HTTPException(status_code=400, detail="Lead has no phone number")

    # Create message record (in app database)
    db_message = LeadMessage(
        lead_id=lead_id,
        direction='outbound',
        content=message.content,
        media_url=message.media_url,
        status='pending',
        to_phone=lead.phone_number,
        created_at=datetime.utcnow(),
    )
    app_db.add(db_message)
    app_db.commit()
    app_db.refresh(db_message)

    try:
        # Try Mac mini fleet first if enabled
        if settings.MAC_MINI_ENABLED:
            try:
                logger.info(f"Attempting to send via Mac mini fleet to lead {lead_id}")
                fleet = get_mac_mini_fleet_manager()
                result = await fleet.send_message(
                    to_phone=lead.phone_number,
                    content=message.content,
                    media_url=message.media_url,
                )

                # Update message with Mac mini response
                db_message.message_provider = 'mac_mini'
                db_message.message_provider_id = result.get('message_id')
                db_message.mac_mini_device_id = result.get('device_id')
                db_message.mac_mini_phone_number = result.get('from_phone')
                db_message.status = 'sent'
                db_message.sent_at = datetime.utcnow()
                app_db.commit()
                app_db.refresh(db_message)

                logger.info(
                    f"Message sent to lead {lead_id} via Mac mini device {result.get('device_id')}"
                )

                return SendMessageResponse(
                    success=True,
                    message=MessageResponse.model_validate(db_message),
                )

            except MacMiniAllDevicesFailedError as e:
                # All Mac minis failed, fall through to SendBlue
                logger.warning(
                    f"All Mac mini devices failed for lead {lead_id}, falling back to SendBlue: {e}"
                )

        # SendBlue fallback (or primary if Mac mini disabled)
        logger.info(f"Sending via SendBlue to lead {lead_id}")
        service = get_sendblue_service()
        result = await service.send_message(
            to_phone=lead.phone_number,
            content=message.content,
            media_url=message.media_url,
        )

        # Update message with SendBlue response
        db_message.message_provider = 'sendblue'
        db_message.message_provider_id = result.get('message_handle')
        db_message.status = result.get('status', 'sent')
        db_message.sent_at = datetime.utcnow()
        app_db.commit()
        app_db.refresh(db_message)

        logger.info(f"Message sent to lead {lead_id} via SendBlue: {result.get('message_handle')}")

        return SendMessageResponse(
            success=True,
            message=MessageResponse.model_validate(db_message),
        )

    except SendBlueError as e:
        db_message.status = 'failed'
        db_message.error_message = e.user_msg
        app_db.commit()
        app_db.refresh(db_message)

        logger.error(f"Failed to send message to lead {lead_id}: {e.technical_msg}")

        return SendMessageResponse(
            success=False,
            message=MessageResponse.model_validate(db_message),
            error=e.user_msg,
        )
    except Exception as e:
        db_message.status = 'failed'
        db_message.error_message = str(e)
        app_db.commit()
        app_db.refresh(db_message)

        logger.error(f"Unexpected error sending message to lead {lead_id}: {e}", exc_info=True)

        return SendMessageResponse(
            success=False,
            message=MessageResponse.model_validate(db_message),
            error=str(e),
        )


@router.post("/conversations/{lead_id}/read")
async def mark_messages_read(
    lead_id: int,
    user_id: Optional[int] = Query(None, description="User marking as read"),
    current_user: User = Depends(get_current_user),
    marketing_db: Session = Depends(get_marketing_db),
    app_db: Session = Depends(get_app_db),
):
    """Mark all inbound messages from a lead as read"""

    # Verify lead exists (in marketing database)
    lead = marketing_db.query(PowerDialerLead).filter(PowerDialerLead.id == lead_id).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    # Update all unread inbound messages (in app database)
    now = datetime.utcnow()
    updated = (
        app_db.query(LeadMessage)
        .filter(
            LeadMessage.lead_id == lead_id,
            LeadMessage.direction == 'inbound',
            LeadMessage.is_read == False
        )
        .update({
            LeadMessage.is_read: True,
            LeadMessage.read_at: now,
            LeadMessage.read_by_user_id: user_id,
        })
    )
    app_db.commit()

    return {"marked_read": updated}


@router.post("/webhook", include_in_schema=False)
async def sendblue_webhook(
    payload: SendBlueWebhookPayload,
    background_tasks: BackgroundTasks,
    marketing_db: Session = Depends(get_marketing_db),
    app_db: Session = Depends(get_app_db),
):
    """
    [DEPRECATED] Receive inbound messages from SendBlue webhook.

    This endpoint is deprecated and maintained for backward compatibility only.
    New message handling uses Mac mini fleet polling via Celery tasks.

    SendBlue sends webhooks when:
    - A message is received (inbound)
    - A message status changes (delivery receipts)
    """
    logger.warning("SendBlue webhook endpoint called - this endpoint is deprecated, use Mac mini polling instead")
    logger.info(f"SendBlue webhook received: {payload.number}, status: {payload.status}")

    # Normalize the phone number for lookup
    phone = payload.number
    if phone:
        # Remove non-digit characters except +
        import re
        phone_clean = re.sub(r'[^\d+]', '', phone)
        if not phone_clean.startswith('+'):
            if len(phone_clean) == 10:
                phone_clean = '+1' + phone_clean
            elif len(phone_clean) == 11 and phone_clean.startswith('1'):
                phone_clean = '+' + phone_clean
    else:
        logger.warning("Webhook received without phone number")
        return {"status": "ignored", "reason": "no phone number"}

    # Find the lead by phone number (in marketing database)
    lead = (
        marketing_db.query(PowerDialerLead)
        .filter(
            or_(
                PowerDialerLead.phone_number == phone_clean,
                PowerDialerLead.phone_number == payload.number,
                PowerDialerLead.phone_raw == payload.number,
            )
        )
        .order_by(PowerDialerLead.created_at.desc())
        .first()
    )

    if not lead:
        logger.warning(f"No lead found for phone {payload.number}")
        return {"status": "ignored", "reason": "lead not found"}

    # Check if this is a status update for an existing message (in app database)
    if payload.message_handle:
        existing_msg = (
            app_db.query(LeadMessage)
            .filter(
                LeadMessage.message_provider_id == payload.message_handle,
                LeadMessage.message_provider == 'sendblue'
            )
            .first()
        )

        if existing_msg and payload.status:
            # Update the status
            existing_msg.status = payload.status.lower()
            if payload.error_message:
                existing_msg.error_message = payload.error_message
            app_db.commit()
            logger.info(f"Updated message {payload.message_handle} status to {payload.status}")
            return {"status": "updated"}

    # This is a new inbound message (save to app database)
    if payload.content or payload.media_url:
        new_message = LeadMessage(
            lead_id=lead.id,
            direction='inbound',
            content=payload.content or '',
            media_url=payload.media_url,
            message_provider='sendblue',
            message_provider_id=payload.message_handle,
            status='received',
            from_phone=payload.number,
            created_at=datetime.utcnow(),
            is_read=False,
        )
        app_db.add(new_message)
        app_db.commit()

        logger.info(f"Saved inbound message from {payload.number} to lead {lead.id}")
        return {"status": "saved", "lead_id": lead.id}

    return {"status": "ignored", "reason": "no content"}


@router.get("/leads", response_model=ConversationListResponse)
async def list_leads_for_messaging(
    facility_name: Optional[str] = Query(None, description="Filter by facility"),
    search: Optional[str] = Query(None, description="Search by name or phone"),
    filter_type: Optional[str] = Query(None, description="Filter: replied, new, no_reply"),
    skip: int = Query(0, ge=0),
    limit: int = Query(200, ge=1, le=1000),
    current_user: User = Depends(get_current_user),
    marketing_db: Session = Depends(get_marketing_db),
    app_db: Session = Depends(get_app_db),
):
    """
    List all leads that can receive messages (including those without message history).
    Leads come from marketing DB, messages from app DB.
    Uses raw SQL to avoid ORM model/schema mismatches.

    Filter types:
    - new: Leads we haven't messaged yet (no messages)
    - replied: Leads that have replied (has inbound messages)
    - no_reply: Leads we messaged but haven't replied (has outbound only)
    """
    from sqlalchemy import text

    # Build base WHERE clause
    where_clauses = ["phone_number IS NOT NULL", "is_duplicate = false"]
    params = {}

    if facility_name:
        where_clauses.append("facility_name = :facility_name")
        params["facility_name"] = facility_name

    if search:
        where_clauses.append("(full_name ILIKE :search OR phone_number ILIKE :search)")
        params["search"] = f"%{search}%"

    where_sql = " AND ".join(where_clauses)

    # For filter_type, we need to first get lead IDs from message stats
    # since leads and messages are in different databases
    lead_ids_to_include = None
    lead_ids_to_exclude = None

    if filter_type in ("replied", "no_reply", "new"):
        # Get all message stats from app_db
        all_msg_stats = (
            app_db.query(
                LeadMessage.lead_id,
                func.count(LeadMessage.id).label('total'),
                func.sum(cast(LeadMessage.direction == 'inbound', Integer)).label('inbound_count'),
            )
            .group_by(LeadMessage.lead_id)
            .all()
        )

        # Build sets based on filter type
        leads_with_messages = set()
        leads_with_replies = set()
        leads_with_no_reply = set()

        for stat in all_msg_stats:
            leads_with_messages.add(stat.lead_id)
            if stat.inbound_count and stat.inbound_count > 0:
                leads_with_replies.add(stat.lead_id)
            else:
                leads_with_no_reply.add(stat.lead_id)

        if filter_type == "new":
            # New = leads NOT in leads_with_messages
            lead_ids_to_exclude = leads_with_messages
        elif filter_type == "replied":
            # Replied = leads with inbound messages
            lead_ids_to_include = leads_with_replies
        elif filter_type == "no_reply":
            # No reply = leads we messaged but no inbound
            lead_ids_to_include = leads_with_no_reply

    # Build the final query with ID filtering
    # Using parameterized queries to prevent SQL injection
    if lead_ids_to_include is not None:
        if not lead_ids_to_include:
            # No leads match the filter
            return ConversationListResponse(conversations=[], total=0)
        # Add IN clause for included IDs using parameterized query
        where_clauses.append("id = ANY(:include_ids)")
        params["include_ids"] = list(lead_ids_to_include)

    if lead_ids_to_exclude is not None and lead_ids_to_exclude:
        # Add NOT IN clause for excluded IDs using parameterized query
        where_clauses.append("NOT (id = ANY(:exclude_ids))")
        params["exclude_ids"] = list(lead_ids_to_exclude)

    where_sql = " AND ".join(where_clauses)

    # Get total count (with filter applied)
    count_sql = f"SELECT COUNT(*) FROM power_dialer_leads WHERE {where_sql}"
    total = marketing_db.execute(text(count_sql), params).scalar() or 0

    # Get leads with pagination
    params["skip"] = skip
    params["limit"] = limit
    leads_sql = f"""
        SELECT id, full_name, phone_number, facility_name, dialer_status, created_at,
               state, sheet_name, platform, campaign_name, adset_name, ad_name,
               form_name, form_responses, attempts, max_attempts, last_outcome, last_call_at
        FROM power_dialer_leads
        WHERE {where_sql}
        ORDER BY created_at DESC
        OFFSET :skip LIMIT :limit
    """
    leads_result = marketing_db.execute(text(leads_sql), params).fetchall()

    # Get all lead IDs for batch message query
    lead_ids = [row[0] for row in leads_result]

    # Batch query for message stats
    msg_stats_map = {}
    if lead_ids:
        msg_stats_query = (
            app_db.query(
                LeadMessage.lead_id,
                func.count(LeadMessage.id).label('total'),
                func.sum(cast(and_(LeadMessage.direction == 'inbound', LeadMessage.is_read == False), Integer)).label('unread'),
                func.sum(cast(LeadMessage.direction == 'inbound', Integer)).label('inbound_count'),
                func.max(LeadMessage.created_at).label('last_msg_at')
            )
            .filter(LeadMessage.lead_id.in_(lead_ids))
            .group_by(LeadMessage.lead_id)
            .all()
        )
        msg_stats_map = {
            stat.lead_id: {
                'total': stat.total or 0,
                'unread': stat.unread or 0,
                'inbound_count': stat.inbound_count or 0,
                'last_msg_at': stat.last_msg_at
            }
            for stat in msg_stats_query
        }

    # Batch fetch last messages for leads that have messages
    last_messages_map = {}
    leads_with_msgs = [lid for lid in lead_ids if msg_stats_map.get(lid, {}).get('total', 0) > 0]
    if leads_with_msgs:
        # Get latest message for each lead using a subquery
        from sqlalchemy import tuple_
        latest_msg_subq = (
            app_db.query(
                LeadMessage.lead_id,
                func.max(LeadMessage.id).label('max_id')
            )
            .filter(LeadMessage.lead_id.in_(leads_with_msgs))
            .group_by(LeadMessage.lead_id)
            .subquery()
        )
        latest_messages = (
            app_db.query(LeadMessage)
            .join(latest_msg_subq, LeadMessage.id == latest_msg_subq.c.max_id)
            .all()
        )
        last_messages_map = {msg.lead_id: msg for msg in latest_messages}

    # Build response
    conversations = []
    for row in leads_result:
        lead_id = row[0]
        stats = msg_stats_map.get(lead_id, {'total': 0, 'unread': 0, 'inbound_count': 0, 'last_msg_at': None})
        last_msg = last_messages_map.get(lead_id)

        conv = ConversationSummary(
            lead=ConversationLead(
                id=row[0],
                full_name=row[1],
                phone_number=row[2],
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
            last_message_at=stats['last_msg_at'],
            unread_count=stats['unread'],
            total_messages=stats['total'],
        )
        conversations.append(conv)

    return ConversationListResponse(conversations=conversations, total=total)


@router.post("/send-direct")
async def send_direct_message(
    phone_number: str = Query(..., description="Phone number to send to"),
    content: str = Query(..., description="Message content"),
    media_url: Optional[str] = Query(None, description="Optional media URL"),
    facility_name: Optional[str] = Query("Test", description="Facility name for the lead"),
    full_name: Optional[str] = Query("Test Contact", description="Full name for the lead"),
    current_user: User = Depends(get_current_user),
    marketing_db: Session = Depends(get_marketing_db),
    app_db: Session = Depends(get_app_db),
):
    """
    Send a direct message to a phone number (creates or finds lead).
    Used for testing and ad-hoc messaging.
    """
    import re
    import traceback

    try:
        # Normalize phone
        phone_clean = re.sub(r'[^\d+]', '', phone_number)
        if not phone_clean.startswith('+'):
            if len(phone_clean) == 10:
                phone_clean = '+1' + phone_clean
            elif len(phone_clean) == 11 and phone_clean.startswith('1'):
                phone_clean = '+' + phone_clean

        # Find or create lead in marketing database
        lead = (
            marketing_db.query(PowerDialerLead)
            .filter(PowerDialerLead.phone_number == phone_clean)
            .first()
        )

        if not lead:
            # Create a test lead
            lead = PowerDialerLead(
                phone_number=phone_clean,
                phone_raw=phone_number,
                full_name=full_name,
                facility_name=facility_name,
                sheet_name=f"Test - {facility_name}",  # Required field
                dialer_status="pending",
                max_attempts=5,
                created_at=datetime.utcnow(),
            )
            marketing_db.add(lead)
            marketing_db.commit()
            marketing_db.refresh(lead)
            logger.info(f"Created test lead for phone {phone_clean} at facility {facility_name}")

        # Create message record in app database
        db_message = LeadMessage(
            lead_id=lead.id,
            direction='outbound',
            content=content,
            media_url=media_url,
            status='pending',
            to_phone=phone_clean,
            created_at=datetime.utcnow(),
        )
        app_db.add(db_message)
        app_db.commit()
        app_db.refresh(db_message)

        try:
            service = get_sendblue_service()
            result = await service.send_message(
                to_phone=phone_clean,
                content=content,
                media_url=media_url,
            )

            db_message.sendblue_message_id = result.get('message_handle')
            db_message.status = result.get('status', 'sent')
            db_message.sent_at = datetime.utcnow()
            app_db.commit()

            return {
                "success": True,
                "message_handle": result.get('message_handle'),
                "lead_id": lead.id,
                "phone": phone_clean,
            }

        except SendBlueError as e:
            db_message.status = 'failed'
            db_message.error_message = e.user_msg
            app_db.commit()

            return {
                "success": False,
                "error": e.user_msg,
                "lead_id": lead.id,
            }

    except Exception as e:
        error_trace = traceback.format_exc()
        logger.error(f"send-direct error: {e}\n{error_trace}")
        raise HTTPException(status_code=500, detail=f"Error: {str(e)}")
