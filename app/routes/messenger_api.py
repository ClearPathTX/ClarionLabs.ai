"""
Messenger Dialer API for Two-Way SMS/iMessage Conversations

Provides endpoints for:
- Viewing conversations with leads
- Getting message history
- Sending messages to leads
- Receiving inbound messages via webhook
- Uploading image attachments (S3)
"""
import logging
import uuid
from datetime import datetime
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, BackgroundTasks, UploadFile, File
from sqlalchemy.orm import Session
from sqlalchemy import func, desc, and_, or_, Integer
from sqlalchemy.sql.expression import cast

from app.core.pii_encryption import decrypt_pii
from app.core.pii_masking import mask_phone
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
        from app.core.pii_encryption import compute_pii_hash
        digits_only = ''.join(filter(str.isdigit, search))
        phone_hash = compute_pii_hash(digits_only, "phone") if len(digits_only) >= 7 else None
        if phone_hash:
            # Exact phone match via hash
            query = query.filter(PowerDialerLead.phone_number_hash == phone_hash)
        else:
            # Name search: load org leads, decrypt-and-filter, then constrain by IDs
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
    from datetime import date, timezone as tz

    org_id = ctx.org_id
    today_start = datetime.combine(date.today(), datetime.min.time())

    # Messages sent today (outbound)
    messages_sent_today = db.query(func.count(LeadMessage.id)).filter(
        LeadMessage.organization_id == org_id,
        LeadMessage.direction == 'outbound',
        LeadMessage.created_at >= today_start,
    ).scalar() or 0

    # Replies received today (inbound)
    replies_received_today = db.query(func.count(LeadMessage.id)).filter(
        LeadMessage.organization_id == org_id,
        LeadMessage.direction == 'inbound',
        LeadMessage.created_at >= today_start,
    ).scalar() or 0

    # Active conversations (leads with at least one message)
    active_conversations = db.query(func.count(func.distinct(LeadMessage.lead_id))).filter(
        LeadMessage.organization_id == org_id,
    ).scalar() or 0

    # Pending replies (leads with unread inbound messages)
    pending_replies = (
        db.query(func.count(func.distinct(LeadMessage.lead_id)))
        .filter(
            LeadMessage.organization_id == org_id,
            LeadMessage.direction == 'inbound',
            LeadMessage.is_read == False
        )
        .scalar() or 0
    )

    return MessengerStats(
        messages_sent_today=messages_sent_today,
        replies_received_today=replies_received_today,
        active_conversations=active_conversations,
        pending_replies=pending_replies,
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

    # Resolve sender names for outbound messages
    sender_ids = {m.sent_by_user_id for m in messages if m.sent_by_user_id}
    sender_names = {}
    if sender_ids:
        users = db.query(User.id, User.full_name).filter(User.id.in_(sender_ids)).all()
        sender_names = {u.id: u.full_name or f"Rep #{u.id}" for u in users}

    msg_responses = []
    for m in messages:
        resp = MessageResponse.model_validate(m)
        if m.sent_by_user_id and m.sent_by_user_id in sender_names:
            resp.sent_by_user_name = sender_names[m.sent_by_user_id]
        msg_responses.append(resp)

    return MessageListResponse(
        messages=msg_responses,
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

    if settings.SMS_SENDING_PAUSED:
        raise HTTPException(status_code=503, detail="SMS sending is temporarily paused")

    # Verify lead exists and belongs to org
    lead = db.query(PowerDialerLead).filter(
        PowerDialerLead.id == lead_id,
        PowerDialerLead.organization_id == ctx.org_id,
    ).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    if not lead.phone_number:
        raise HTTPException(status_code=400, detail="Lead has no phone number")

    if settings.SMS_EXCLUDED_FACILITIES and (lead.facility_name or "").lower() in settings.SMS_EXCLUDED_FACILITIES:
        raise HTTPException(status_code=403, detail="SMS contact is not enabled for this facility")

    # Create message record
    db_message = LeadMessage(
        lead_id=lead_id,
        organization_id=ctx.org_id,
        direction='outbound',
        content=message.content.strip(),
        media_url=message.media_url,
        status='pending',
        to_phone=lead.phone_number,
        sent_by_user_id=ctx.user.id,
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
            LeadMessage.status.in_(['sent', 'queued']),
            LeadMessage.mac_mini_device_id.isnot(None),
        ).order_by(LeadMessage.created_at.desc()).first()

        pinned_device_id = prior_message.mac_mini_device_id if prior_message else None
        if pinned_device_id:
            logger.info(f"Lead {lead_id}: pinning to device {pinned_device_id} from prior conversation")

        # === SELECT DEVICE (geographic routing + conversation pinning) ===
        from app.services.location_service import LocationService

        lead_location = LocationService.detect_lead_location(
            lead_phone=lead.phone_number,
            lead_address=getattr(lead, 'address', None),
            form_responses=getattr(lead, 'form_responses', None),
            lead_city=getattr(lead, 'city', None),
        )

        fleet = get_mac_mini_fleet_manager()
        selected = fleet.select_device(
            lead_location=lead_location,
            pinned_device_id=pinned_device_id,
        )

        # Queue message for Mac Mini agent to pick up
        db_message.message_provider = 'mac_mini'
        db_message.mac_mini_device_id = selected['device_id']
        db_message.mac_mini_phone_number = selected['from_phone']
        db_message.status = 'queued'

        # Store routing information
        db_message.routing_type = selected.get('routing_type')
        db_message.routing_state = selected.get('device_state')
        if lead_location:
            db_message.routing_source = lead_location.source
            db_message.routing_distance_miles = selected.get('distance_miles')

        db.commit()
        db.refresh(db_message)

        logger.info("Message queued for lead %s → Device %s (%s)", lead_id, selected['device_id'], selected.get('routing_type'))

        return SendMessageResponse(
            success=True,
            message=MessageResponse.model_validate(db_message),
        )

    except Exception as e:
        db_message.status = 'failed'
        db_message.error_message = str(e)
        db.commit()
        db.refresh(db_message)

        logger.error(f"Error queuing message for lead {lead_id}: {e}", exc_info=True)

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
    filter_type: Optional[str] = Query(None, description="Filter: replied, new, no_reply, mine"),
    sort_stable: bool = Query(False, description="Use stable sort (no reshuffle on read)"),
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
    - mine: Leads where the current user has sent messages
    """
    from sqlalchemy import text

    org_id = ctx.org_id

    # Build base WHERE clauses (plain for COUNT, p.-prefixed for JOIN query)
    where_clauses = ["phone_number IS NOT NULL", "is_duplicate = false", "organization_id = :org_id"]
    where_clauses_p = ["p.phone_number IS NOT NULL", "p.is_duplicate = false", "p.organization_id = :org_id"]
    params = {"org_id": org_id}

    # Exclude facilities that should never be contacted via SMS inbox
    if settings.SMS_EXCLUDED_FACILITIES:
        where_clauses.append("LOWER(COALESCE(facility_name, '')) NOT IN :sms_excluded_facilities")
        where_clauses_p.append("LOWER(COALESCE(p.facility_name, '')) NOT IN :sms_excluded_facilities")
        params["sms_excluded_facilities"] = tuple(settings.SMS_EXCLUDED_FACILITIES)

    if facility_name:
        where_clauses.append("facility_name = :facility_name")
        where_clauses_p.append("p.facility_name = :facility_name")
        params["facility_name"] = facility_name

    if search:
        from app.core.pii_encryption import compute_pii_hash
        digits_only = ''.join(filter(str.isdigit, search))
        if len(digits_only) >= 7:
            # Phone search: use hash for exact matching on encrypted column
            phone_formats = [digits_only]
            if len(digits_only) == 10:
                phone_formats.append('+1' + digits_only)
            elif len(digits_only) == 11 and digits_only.startswith('1'):
                phone_formats.append('+' + digits_only)
            hash_conditions = []
            for i, fmt in enumerate(phone_formats):
                param_key = f"phone_hash_{i}"
                hash_conditions.append(f"phone_number_hash = :{param_key}")
                params[param_key] = compute_pii_hash(fmt, "phone")
            hash_sql = "(" + " OR ".join(hash_conditions) + ")"
            where_clauses.append(hash_sql)
            where_clauses_p.append(hash_sql.replace("phone_number_hash", "p.phone_number_hash"))
        else:
            # Name search: decrypt-and-filter (PII is encrypted in DB)
            org_leads = db.query(PowerDialerLead).filter(
                PowerDialerLead.organization_id == org_id
            ).all()
            search_lower = search.strip().lower()
            matching_ids = [
                l.id for l in org_leads
                if l.full_name and search_lower in l.full_name.lower()
            ]
            if matching_ids:
                where_clauses.append("id = ANY(:search_ids)")
                where_clauses_p.append("p.id = ANY(:search_ids)")
                params["search_ids"] = matching_ids
            else:
                return ConversationListResponse(conversations=[], total=0)

    # For filter_type, we need to first get lead IDs from message stats
    lead_ids_to_include = None
    lead_ids_to_exclude = None

    if filter_type in ("replied", "no_reply", "new", "mine"):
        # Get last message direction per lead (single source of truth for status)
        last_msg_stats = db.execute(text("""
            SELECT lm.lead_id, lm.direction AS last_direction
            FROM lead_messages lm
            INNER JOIN (
                SELECT lead_id, MAX(id) AS max_id
                FROM lead_messages
                WHERE organization_id = :filter_org_id
                GROUP BY lead_id
            ) latest ON lm.id = latest.max_id
        """), {"filter_org_id": org_id}).fetchall()

        leads_with_messages = set()
        leads_last_inbound = set()   # last msg is inbound = "replied"
        leads_last_outbound = set()  # last msg is outbound = "no_reply"

        for row in last_msg_stats:
            leads_with_messages.add(row.lead_id)
            if row.last_direction == "inbound":
                leads_last_inbound.add(row.lead_id)
            else:
                leads_last_outbound.add(row.lead_id)

        if filter_type == "new":
            lead_ids_to_exclude = leads_with_messages
        elif filter_type == "replied":
            lead_ids_to_include = leads_last_inbound
        elif filter_type == "no_reply":
            lead_ids_to_include = leads_last_outbound
        elif filter_type == "mine":
            # Leads where the current user has sent at least one message
            my_leads = db.execute(text("""
                SELECT DISTINCT lead_id FROM lead_messages
                WHERE organization_id = :filter_org_id
                AND sent_by_user_id = :current_user_id
            """), {"filter_org_id": org_id, "current_user_id": ctx.user.id}).fetchall()
            lead_ids_to_include = {row.lead_id for row in my_leads}

    # Build the final query with ID filtering
    if lead_ids_to_include is not None:
        if not lead_ids_to_include:
            return ConversationListResponse(conversations=[], total=0)
        where_clauses.append("id = ANY(:include_ids)")
        where_clauses_p.append("p.id = ANY(:include_ids)")
        params["include_ids"] = list(lead_ids_to_include)

    if lead_ids_to_exclude is not None and lead_ids_to_exclude:
        where_clauses.append("NOT (id = ANY(:exclude_ids))")
        where_clauses_p.append("NOT (p.id = ANY(:exclude_ids))")
        params["exclude_ids"] = list(lead_ids_to_exclude)

    where_sql = " AND ".join(where_clauses)
    where_sql_p = " AND ".join(where_clauses_p)

    # Get total count (with filter applied)
    count_sql = "SELECT COUNT(*) FROM power_dialer_leads WHERE " + where_sql
    total = db.execute(text(count_sql), params).scalar() or 0

    # Get leads with pagination — sort by unread replies first, then latest activity
    params["skip"] = skip
    params["limit"] = limit
    # Sort contextually based on active filter
    if filter_type == "replied":
        # Most recent inbound reply on top, always
        order_sql = "ORDER BY COALESCE(m.last_inbound_at, m.last_msg_at) DESC"
    elif filter_type == "no_reply":
        # Leads we're waiting on: most recently messaged first
        order_sql = "ORDER BY COALESCE(m.last_msg_at, p.created_time, p.created_at) DESC"
    elif filter_type == "new":
        # Uncontacted leads: newest first
        order_sql = "ORDER BY COALESCE(p.created_time, p.created_at) DESC"
    elif filter_type == "mine":
        # My conversations: most recently active first
        order_sql = "ORDER BY COALESCE(m.last_msg_at, p.created_time, p.created_at) DESC"
    elif sort_stable:
        # Stable sort for polling: no reshuffle when messages are read
        order_sql = "ORDER BY COALESCE(m.last_msg_at, p.created_time, p.created_at) DESC"
    else:
        # "all": unread replies first, then most recent activity
        order_sql = "ORDER BY COALESCE(m.unread, 0) DESC, COALESCE(m.last_msg_at, p.created_time, p.created_at) DESC"

    leads_sql = (
        "SELECT p.id, p.full_name, p.phone_number, p.facility_name, p.dialer_status, p.created_at,"
        " p.state, p.sheet_name, p.platform, p.campaign_name, p.adset_name, p.ad_name,"
        " p.form_name, p.form_responses, p.attempts, p.max_attempts, p.last_outcome, p.last_call_at,"
        " p.created_time"
        " FROM power_dialer_leads p"
        " LEFT JOIN ("
        "   SELECT lead_id,"
        "          MAX(created_at) AS last_msg_at,"
        "          MAX(CASE WHEN direction = 'inbound' THEN created_at END) AS last_inbound_at,"
        "          SUM(CASE WHEN direction = 'inbound' AND is_read = false THEN 1 ELSE 0 END) AS unread"
        "   FROM lead_messages"
        "   WHERE organization_id = :org_id"
        "   GROUP BY lead_id"
        " ) m ON m.lead_id = p.id"
        " WHERE " + where_sql_p +
        " " + order_sql +
        " OFFSET :skip LIMIT :limit"
    )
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

    # Resolve sender names for last messages
    sender_ids = {msg.sent_by_user_id for msg in last_messages_map.values() if msg.sent_by_user_id}
    sender_names = {}
    if sender_ids:
        users = db.query(User.id, User.full_name).filter(User.id.in_(sender_ids)).all()
        sender_names = {u.id: u.full_name or f"Rep #{u.id}" for u in users}

    # Build response
    conversations = []
    for row in leads_result:
        lead_id = row[0]
        stats = msg_stats_map.get(lead_id, {'total': 0, 'unread': 0, 'inbound_count': 0, 'last_msg_at': None})
        last_msg = last_messages_map.get(lead_id)

        # Compute conversation status (single source of truth)
        if stats['total'] == 0:
            conv_status = "new"
        elif last_msg and last_msg.direction == "inbound":
            conv_status = "replied"
        else:
            conv_status = "no_reply"

        # Resolve who sent the last outbound message
        last_outbound_by = None
        if last_msg and last_msg.direction == 'outbound' and last_msg.sent_by_user_id:
            last_outbound_by = sender_names.get(last_msg.sent_by_user_id)

        # Build last message response with sender name
        last_msg_resp = None
        if last_msg:
            last_msg_resp = MessageResponse.model_validate(last_msg)
            if last_msg.sent_by_user_id and last_msg.sent_by_user_id in sender_names:
                last_msg_resp.sent_by_user_name = sender_names[last_msg.sent_by_user_id]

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
                created_time=row[18],
            ),
            last_message=last_msg_resp,
            last_message_at=stats['last_msg_at'],
            unread_count=stats['unread'],
            total_messages=stats['total'],
            conversation_status=conv_status,
            last_outbound_by=last_outbound_by,
        )
        conversations.append(conv)

    return ConversationListResponse(conversations=conversations, total=total)


@router.post("/send-direct")
async def send_direct_message(
    phone_number: str = Query(..., description="Phone number to send to"),
    content: Optional[str] = Query("", description="Message content"),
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

    if settings.SMS_SENDING_PAUSED:
        raise HTTPException(status_code=503, detail="SMS sending is temporarily paused")

    content_clean = (content or "").strip()
    if not content_clean and not media_url:
        raise HTTPException(status_code=400, detail="Message must have content or a media attachment")

    try:
        # Normalize phone
        phone_clean = re.sub(r'[^\d+]', '', phone_number)
        if not phone_clean.startswith('+'):
            if len(phone_clean) == 10:
                phone_clean = '+1' + phone_clean
            elif len(phone_clean) == 11 and phone_clean.startswith('1'):
                phone_clean = '+' + phone_clean

        # Find or create lead in marketing database
        from app.core.pii_encryption import compute_pii_hash
        phone_hash = compute_pii_hash(phone_clean, "phone")
        lead = (
            db.query(PowerDialerLead)
            .filter(
                PowerDialerLead.phone_number_hash == phone_hash,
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
                phone_number_hash=phone_hash,
                phone_raw_hash=compute_pii_hash(phone_number, "phone"),
            )
            db.add(lead)
            db.commit()
            db.refresh(lead)
            logger.info(f"Created test lead for phone {mask_phone(phone_clean)} at facility {facility_name}")

        # Create message record in app database
        db_message = LeadMessage(
            lead_id=lead.id,
            organization_id=ctx.org_id,
            direction='outbound',
            content=content_clean,
            media_url=media_url,
            status='pending',
            to_phone=phone_clean,
            sent_by_user_id=ctx.user.id,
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
                LeadMessage.status.in_(['sent', 'queued']),
                LeadMessage.mac_mini_device_id.isnot(None),
            ).order_by(LeadMessage.created_at.desc()).first()

            pinned_id = prior_msg.mac_mini_device_id if prior_msg else None

            # Select device and queue message for Mac Mini agent
            fleet_manager = get_mac_mini_fleet_manager()
            selected = fleet_manager.select_device(pinned_device_id=pinned_id)

            db_message.message_provider = 'mac_mini'
            db_message.mac_mini_device_id = selected['device_id']
            db_message.mac_mini_phone_number = selected['from_phone']
            db_message.status = 'queued'
            db_message.routing_type = selected.get('routing_type')
            db_message.routing_state = selected.get('device_state')
            db.commit()

            return {
                "success": True,
                "message_provider": "mac_mini",
                "device_id": selected['device_id'],
                "lead_id": lead.id,
                "phone": phone_clean,
                "status": "queued",
            }

        except Exception as e:
            db_message.status = 'failed'
            db_message.error_message = str(e)
            db.commit()

            return {
                "success": False,
                "error": f"Failed to queue message: {str(e)}",
                "lead_id": lead.id,
            }

    except Exception as e:
        error_trace = traceback.format_exc()
        logger.error(f"send-direct error: {e}\n{error_trace}")
        raise HTTPException(status_code=500, detail=f"Error: {str(e)}")


ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/gif", "image/webp", "image/heic"}
MAX_IMAGE_SIZE = 10 * 1024 * 1024  # 10 MB

S3_SMS_MEDIA_PREFIX = "sms-media"


@router.post("/upload-image")
async def upload_image(
    file: UploadFile = File(...),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Upload an image for SMS/iMessage attachment.

    Stores to S3 (clarion-meta-ads-media bucket) under sms-media/{org_id}/{uuid}.{ext}.
    Returns a presigned URL the agent can download from.
    """
    if file.content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type: {file.content_type}. Allowed: {', '.join(ALLOWED_IMAGE_TYPES)}",
        )

    contents = await file.read()
    if len(contents) > MAX_IMAGE_SIZE:
        raise HTTPException(status_code=400, detail="Image exceeds 10 MB limit")

    ext = file.filename.rsplit(".", 1)[-1].lower() if file.filename and "." in file.filename else "jpg"
    if ext not in ("jpg", "jpeg", "png", "gif", "webp", "heic"):
        ext = "jpg"
    content_type = file.content_type

    # Convert HEIC/HEIF to JPEG — browsers cannot display HEIC
    if ext in ("heic", "heif") or content_type in ("image/heic", "image/heif"):
        try:
            from pillow_heif import register_heif_opener
            register_heif_opener()
            from PIL import Image
            import io
            img = Image.open(io.BytesIO(contents))
            buf = io.BytesIO()
            img.convert("RGB").save(buf, format="JPEG", quality=90)
            contents = buf.getvalue()
            ext = "jpg"
            content_type = "image/jpeg"
            logger.info(f"Converted HEIC to JPEG ({len(contents)} bytes)")
        except Exception as e:
            logger.warning(f"HEIC conversion failed, storing as-is: {e}")

    file_key = f"{S3_SMS_MEDIA_PREFIX}/{ctx.org_id}/{uuid.uuid4().hex}.{ext}"

    try:
        from app.services.s3_meta_media import get_s3_client, S3_META_ADS_BUCKET

        s3 = get_s3_client()
        s3.put_object(
            Bucket=S3_META_ADS_BUCKET,
            Key=file_key,
            Body=contents,
            ContentType=content_type,
        )

        logger.info(f"Uploaded SMS image: {file_key} ({len(contents)} bytes)")

        # Return s3: prefixed key for DB storage (never expires)
        # The API will generate fresh presigned URLs on read
        return {
            "success": True,
            "media_url": f"s3:{file_key}",
            "s3_key": file_key,
            "size_bytes": len(contents),
            "content_type": content_type,
        }

    except Exception as e:
        logger.error(f"Failed to upload image to S3: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Upload failed: {str(e)}")


