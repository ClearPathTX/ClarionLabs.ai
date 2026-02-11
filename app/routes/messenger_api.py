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

from app.db.session import get_db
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
from app.core.config import settings
from app.services.message_provider_exceptions import (
    MacMiniAllDevicesFailedError,
)
from app.services.mac_mini_fleet_service import get_mac_mini_fleet_manager
from app.core.security import get_current_user
from app.models.sqlalchemy_models import User
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/messenger", tags=["Messenger Dialer"])


@router.get("/conversations", response_model=ConversationListResponse)
async def list_conversations(
    facility_name: Optional[str] = Query(None, description="Filter by facility"),
    search: Optional[str] = Query(None, description="Search by name or phone"),
    has_unread: Optional[bool] = Query(None, description="Filter by unread messages"),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """List all conversations (leads with message history)"""

    org_id = ctx.org_id

    # Subquery to get the latest message for each lead
    latest_message_subq = (
        db.query(
            LeadMessage.lead_id,
            func.max(LeadMessage.created_at).label('latest_at')
        )
        .filter(LeadMessage.organization_id == org_id)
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
            LeadMessage.organization_id == org_id,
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
        .filter(LeadMessage.organization_id == org_id)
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
        .filter(PowerDialerLead.organization_id == org_id)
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
async def get_stats(ctx: TenantContext = Depends(get_tenant_context), db: Session = Depends(get_db)):
    """Get messenger statistics"""
    org_id = ctx.org_id

    # Total messages sent (outbound)
    total_sent = db.query(func.count(LeadMessage.id)).filter(
        LeadMessage.organization_id == org_id,
        LeadMessage.direction == 'outbound'
    ).scalar() or 0

    # Total messages received (inbound)
    total_received = db.query(func.count(LeadMessage.id)).filter(
        LeadMessage.organization_id == org_id,
        LeadMessage.direction == 'inbound'
    ).scalar() or 0

    # Total conversations (leads with at least one message)
    total_conversations = db.query(func.count(func.distinct(LeadMessage.lead_id))).filter(
        LeadMessage.organization_id == org_id
    ).scalar() or 0

    # Unread conversations
    unread_conversations = (
        db.query(func.count(func.distinct(LeadMessage.lead_id)))
        .filter(
            LeadMessage.organization_id == org_id,
            LeadMessage.direction == 'inbound',
            LeadMessage.is_read == False
        )
        .scalar() or 0
    )

    # Pending messages
    pending = db.query(func.count(LeadMessage.id)).filter(
        LeadMessage.organization_id == org_id,
        LeadMessage.status == 'pending'
    ).scalar() or 0

    # Failed messages
    failed = db.query(func.count(LeadMessage.id)).filter(
        LeadMessage.organization_id == org_id,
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
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Get all messages for a specific lead conversation"""

    # Verify lead exists and belongs to org
    lead = db.query(PowerDialerLead).filter(
        PowerDialerLead.id == lead_id,
        PowerDialerLead.organization_id == ctx.org_id,
    ).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    # Get messages
    query = db.query(LeadMessage).filter(LeadMessage.lead_id == lead_id)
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
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Send a message to a lead via Mac mini iMessage fleet"""

    # Verify lead exists and belongs to org
    lead = db.query(PowerDialerLead).filter(
        PowerDialerLead.id == lead_id,
        PowerDialerLead.organization_id == ctx.org_id,
    ).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    if not lead.phone_number:
        raise HTTPException(status_code=400, detail="Lead has no phone number")

    # Create message record
    db_message = LeadMessage(
        lead_id=lead_id,
        organization_id=ctx.org_id,
        direction='outbound',
        content=message.content,
        media_url=message.media_url,
        status='pending',
        to_phone=lead.phone_number,
        created_at=datetime.utcnow(),
    )
    db.add(db_message)
    db.commit()
    db.refresh(db_message)

    try:
        # === CONVERSATION PINNING: Check if lead already has a prior conversation ===
        prior_message = db.query(LeadMessage).filter(
            LeadMessage.lead_id == lead_id,
            LeadMessage.direction == 'outbound',
            LeadMessage.status == 'sent',
            LeadMessage.mac_mini_device_id.isnot(None),
        ).order_by(LeadMessage.created_at.desc()).first()

        pinned_device_id = prior_message.mac_mini_device_id if prior_message else None
        if pinned_device_id:
            logger.info(f"Lead {lead_id}: pinning to device {pinned_device_id} from prior conversation")

        # === MAC MINI FLEET (with geographic routing) ===
        # Detect lead location for geographic routing
        from app.services.location_service import LocationService

        lead_location = LocationService.detect_lead_location(
            lead_phone=lead.phone_number,
            lead_address=getattr(lead, 'address', None),
            form_responses=getattr(lead, 'form_responses', None),
            lead_city=getattr(lead, 'city', None),
        )

        logger.info(
            f"Sending to lead {lead_id} via Mac mini fleet "
            f"(detected location: {lead_location.state if lead_location else 'unknown'})"
        )

        fleet = get_mac_mini_fleet_manager()
        result = await fleet.send_message(
            to_phone=lead.phone_number,
            content=message.content,
            media_url=message.media_url,
            lead_location=lead_location,
            use_geographic_routing=True,
            pinned_device_id=pinned_device_id,
        )

        # Update message with Mac mini response
        db_message.message_provider = 'mac_mini'
        db_message.message_provider_id = result.get('message_id')
        db_message.mac_mini_device_id = result.get('device_id')
        db_message.mac_mini_phone_number = result.get('from_phone')
        db_message.status = 'sent'
        db_message.sent_at = datetime.utcnow()

        # Store routing information
        db_message.routing_type = result.get('routing_type')
        db_message.routing_state = result.get('device_state')
        if lead_location:
            db_message.routing_source = lead_location.source
            db_message.routing_distance_miles = result.get('distance_miles')

        db.commit()
        db.refresh(db_message)

        logger.info(
            f"Message sent to lead {lead_id} via Device {result.get('device_id')} "
            f"({result.get('routing_type')})"
        )

        return SendMessageResponse(
            success=True,
            message=MessageResponse.model_validate(db_message),
        )

    except MacMiniAllDevicesFailedError as e:
        db_message.status = 'failed'
        db_message.error_message = str(e)
        db.commit()
        db.refresh(db_message)

        logger.error(f"Failed to send message to lead {lead_id}: {e.technical_msg}")

        return SendMessageResponse(
            success=False,
            message=MessageResponse.model_validate(db_message),
            error="All Mac mini devices failed. Please try again."
        )
    except Exception as e:
        db_message.status = 'failed'
        db_message.error_message = str(e)
        db.commit()
        db.refresh(db_message)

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
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Mark all inbound messages from a lead as read"""

    # Verify lead exists and belongs to org
    lead = db.query(PowerDialerLead).filter(
        PowerDialerLead.id == lead_id,
        PowerDialerLead.organization_id == ctx.org_id,
    ).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    # Update all unread inbound messages
    now = datetime.utcnow()
    updated = (
        db.query(LeadMessage)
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
    db.commit()

    return {"marked_read": updated}



@router.get("/leads", response_model=ConversationListResponse)
async def list_leads_for_messaging(
    facility_name: Optional[str] = Query(None, description="Filter by facility"),
    search: Optional[str] = Query(None, description="Search by name or phone"),
    filter_type: Optional[str] = Query(None, description="Filter: replied, new, no_reply"),
    skip: int = Query(0, ge=0),
    limit: int = Query(200, ge=1, le=1000),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """
    List all leads that can receive messages (including those without message history).
    Uses raw SQL to avoid ORM model/schema mismatches.

    Filter types:
    - new: Leads we haven't messaged yet (no messages)
    - replied: Leads that have replied (has inbound messages)
    - no_reply: Leads we messaged but haven't replied (has outbound only)
    """
    from sqlalchemy import text

    org_id = ctx.org_id

    # Build base WHERE clause
    where_clauses = ["phone_number IS NOT NULL", "is_duplicate = false", "organization_id = :org_id"]
    params = {"org_id": org_id}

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
        # Get all message stats
        all_msg_stats = (
            db.query(
                LeadMessage.lead_id,
                func.count(LeadMessage.id).label('total'),
                func.sum(cast(LeadMessage.direction == 'inbound', Integer)).label('inbound_count'),
            )
            .filter(LeadMessage.organization_id == org_id)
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
    total = db.execute(text(count_sql), params).scalar() or 0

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
    leads_result = db.execute(text(leads_sql), params).fetchall()

    # Get all lead IDs for batch message query
    lead_ids = [row[0] for row in leads_result]

    # Batch query for message stats
    msg_stats_map = {}
    if lead_ids:
        msg_stats_query = (
            db.query(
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
            db.query(
                LeadMessage.lead_id,
                func.max(LeadMessage.id).label('max_id')
            )
            .filter(LeadMessage.lead_id.in_(leads_with_msgs))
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
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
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
            db.query(PowerDialerLead)
            .filter(
                PowerDialerLead.phone_number == phone_clean,
                PowerDialerLead.organization_id == ctx.org_id,
            )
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
                organization_id=ctx.org_id,
                created_at=datetime.utcnow(),
            )
            db.add(lead)
            db.commit()
            db.refresh(lead)
            logger.info(f"Created test lead for phone {phone_clean} at facility {facility_name}")

        # Create message record in app database
        db_message = LeadMessage(
            lead_id=lead.id,
            organization_id=ctx.org_id,
            direction='outbound',
            content=content,
            media_url=media_url,
            status='pending',
            to_phone=phone_clean,
            created_at=datetime.utcnow(),
        )
        db.add(db_message)
        db.commit()
        db.refresh(db_message)

        try:
            # Check for conversation pinning
            prior_msg = db.query(LeadMessage).filter(
                LeadMessage.lead_id == lead.id,
                LeadMessage.direction == 'outbound',
                LeadMessage.status == 'sent',
                LeadMessage.mac_mini_device_id.isnot(None),
            ).order_by(LeadMessage.created_at.desc()).first()

            pinned_id = prior_msg.mac_mini_device_id if prior_msg else None

            # Use Mac Mini fleet for sending
            fleet_manager = get_mac_mini_fleet_manager()
            result = await fleet_manager.send_message(
                to_phone=phone_clean,
                content=content,
                pinned_device_id=pinned_id,
            )

            db_message.message_provider = 'mac_mini'
            db_message.mac_mini_device_id = result.get('device_id')
            db_message.mac_mini_phone_number = result.get('from_phone')
            db_message.status = 'sent'
            db_message.sent_at = datetime.utcnow()
            db.commit()

            return {
                "success": True,
                "message_provider": "mac_mini",
                "device_id": result.get('device_id'),
                "lead_id": lead.id,
                "phone": phone_clean,
            }

        except MacMiniAllDevicesFailedError as e:
            db_message.status = 'failed'
            db_message.error_message = str(e)
            db.commit()

            return {
                "success": False,
                "error": "Failed to send message via Mac mini fleet. Please try again.",
                "lead_id": lead.id,
            }

    except Exception as e:
        error_trace = traceback.format_exc()
        logger.error(f"send-direct error: {e}\n{error_trace}")
        raise HTTPException(status_code=500, detail=f"Error: {str(e)}")
