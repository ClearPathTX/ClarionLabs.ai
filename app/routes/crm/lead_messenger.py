"""
CRM Lead Internal Messenger — lead-scoped chat rooms for team collaboration.

Auto-creates a ChatRoom per lead. Team members discuss the lead in-context
on the Opportunity detail page instead of switching to a separate Messages page.
Reuses the existing ChatRoom / ChatRoomMessage / ChatRoomMember infrastructure.
"""

from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy import desc
from sqlalchemy.orm import Session

from .helpers import get_user_or_api_key, get_org_id_for_user, get_lead_or_403
from app.db.session import get_db
from app.models.sqlalchemy_models import (
    ChatRoom, ChatRoomMember, ChatRoomMessage, User, CRMLeadFollower,
)


router = APIRouter(tags=["CRM - Internal Messenger"])


# =============================================================================
# SCHEMAS
# =============================================================================

class LeadChatRoomResponse(BaseModel):
    room_id: int
    room_name: str
    lead_id: int
    member_count: int
    created_at: datetime


class MessengerMessageResponse(BaseModel):
    id: int
    room_id: int
    sender_id: Optional[int] = None
    sender_name: Optional[str] = None
    content: str
    created_at: datetime
    edited_at: Optional[datetime] = None
    is_deleted: bool = False

    class Config:
        from_attributes = True


class SendMessageRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=5000)


class AddMembersRequest(BaseModel):
    user_ids: List[int] = Field(..., min_length=1)


# =============================================================================
# ROUTES
# =============================================================================

@router.post("/leads/{lead_id}/messenger/room", response_model=LeadChatRoomResponse)
async def get_or_create_lead_chat_room(
    request: Request,
    lead_id: int = Path(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_user_or_api_key),
):
    """
    Get or create the Internal Messenger chat room for a lead.
    Auto-adds the current user, the assigned user, and all followers as members.
    All members are added as 'admin' so anyone can invite others.
    """
    if not current_user:
        raise HTTPException(status_code=401, detail="User auth required")

    org_id = get_org_id_for_user(current_user, db)
    lead = get_lead_or_403(lead_id, org_id, db)

    # Check if a room already exists for this lead
    room = db.query(ChatRoom).filter(
        ChatRoom.lead_id == lead.id,
        ChatRoom.organization_id == (org_id or lead.organization_id),
    ).first()

    if not room:
        lead_name = getattr(lead, 'contact_name', None) or getattr(lead, 'patient_name', None) or f"Lead #{lead.id}"
        room = ChatRoom(
            organization_id=org_id or lead.organization_id,
            name=f"{lead_name}",
            description=f"Internal discussion for {lead_name}",
            created_by_user_id=current_user.id,
            is_private=True,
            lead_id=lead.id,
        )
        db.add(room)
        db.flush()
        logger.info(f"Created lead chat room {room.id} for lead {lead.id}")

    # Ensure current user is a member (admin so they can add others)
    _ensure_member(db, room, current_user.id, org_id or lead.organization_id)

    # Auto-add assigned user if any
    assigned_id = getattr(lead, 'assigned_to_user_id', None)
    if assigned_id and assigned_id != current_user.id:
        _ensure_member(db, room, assigned_id, org_id or lead.organization_id)

    # Auto-add all followers
    followers = db.query(CRMLeadFollower).filter(CRMLeadFollower.lead_id == lead.id).all()
    for f in followers:
        if f.user_id != current_user.id:
            _ensure_member(db, room, f.user_id, org_id or lead.organization_id)

    db.commit()

    member_count = db.query(ChatRoomMember).filter(ChatRoomMember.room_id == room.id).count()

    return LeadChatRoomResponse(
        room_id=room.id,
        room_name=room.name,
        lead_id=lead.id,
        member_count=member_count,
        created_at=room.created_at,
    )


@router.get("/leads/{lead_id}/messenger/messages", response_model=List[MessengerMessageResponse])
async def get_lead_messages(
    request: Request,
    lead_id: int = Path(...),
    limit: int = Query(50, ge=1, le=200),
    before_id: Optional[int] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_user_or_api_key),
):
    """Get messages for a lead's Internal Messenger room."""
    if not current_user:
        raise HTTPException(status_code=401, detail="User auth required")

    org_id = get_org_id_for_user(current_user, db)
    lead = get_lead_or_403(lead_id, org_id, db)

    room = db.query(ChatRoom).filter(
        ChatRoom.lead_id == lead.id,
        ChatRoom.organization_id == (org_id or lead.organization_id),
    ).first()

    if not room:
        return []

    # Verify membership
    membership = db.query(ChatRoomMember).filter(
        ChatRoomMember.room_id == room.id,
        ChatRoomMember.user_id == current_user.id,
    ).first()
    if not membership:
        raise HTTPException(status_code=403, detail="Not a member of this conversation")

    query = db.query(ChatRoomMessage).filter(
        ChatRoomMessage.room_id == room.id,
        ChatRoomMessage.is_deleted == False,
    )
    if before_id:
        query = query.filter(ChatRoomMessage.id < before_id)

    messages = query.order_by(desc(ChatRoomMessage.created_at)).limit(limit).all()

    # Resolve sender names
    sender_ids = {m.sender_id for m in messages if m.sender_id}
    users_map = {}
    if sender_ids:
        users = db.query(User).filter(User.id.in_(sender_ids)).all()
        users_map = {u.id: f"{u.first_name or ''} {u.last_name or ''}".strip() or u.email for u in users}

    # Update last_read_at
    membership.last_read_at = datetime.utcnow()
    db.commit()

    return [
        MessengerMessageResponse(
            id=m.id,
            room_id=m.room_id,
            sender_id=m.sender_id,
            sender_name=users_map.get(m.sender_id),
            content=m.content,
            created_at=m.created_at,
            edited_at=m.edited_at,
            is_deleted=m.is_deleted,
        )
        for m in reversed(messages)  # Return chronological order
    ]


@router.post("/leads/{lead_id}/messenger/messages", response_model=MessengerMessageResponse, status_code=201)
async def send_lead_message(
    request: Request,
    lead_id: int = Path(...),
    data: SendMessageRequest = ...,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_user_or_api_key),
):
    """Send a message in a lead's Internal Messenger room."""
    if not current_user:
        raise HTTPException(status_code=401, detail="User auth required")

    org_id = get_org_id_for_user(current_user, db)
    lead = get_lead_or_403(lead_id, org_id, db)

    room = db.query(ChatRoom).filter(
        ChatRoom.lead_id == lead.id,
        ChatRoom.organization_id == (org_id or lead.organization_id),
    ).first()

    if not room:
        raise HTTPException(status_code=404, detail="Chat room not found. Open the messenger tab first.")

    # Verify membership
    membership = db.query(ChatRoomMember).filter(
        ChatRoomMember.room_id == room.id,
        ChatRoomMember.user_id == current_user.id,
    ).first()
    if not membership:
        raise HTTPException(status_code=403, detail="Not a member of this conversation")

    msg = ChatRoomMessage(
        organization_id=room.organization_id,
        room_id=room.id,
        sender_id=current_user.id,
        content=data.content.strip(),
    )
    db.add(msg)

    # Update room timestamp
    room.updated_at = datetime.utcnow()
    membership.last_read_at = datetime.utcnow()

    db.commit()
    db.refresh(msg)

    sender_name = f"{current_user.first_name or ''} {current_user.last_name or ''}".strip() or current_user.email

    # Notify other room members + handle @mentions
    try:
        from app.services.crm_notification_service import notify_crm_event
        lead_name = getattr(lead, 'contact_name', None) or f"Lead #{lead.id}"
        members = db.query(ChatRoomMember).filter(
            ChatRoomMember.room_id == room.id,
            ChatRoomMember.user_id != current_user.id,
        ).all()

        # Parse @mentions — mentioned users get "mention" event (with email),
        # other room members get "messenger_message" event (in-app only).
        mentioned_user_ids = set()
        if "@" in data.content and org_id:
            try:
                from app.services.mention_service import parse_and_notify_mentions
                mentions = parse_and_notify_mentions(
                    db, org_id, data.content, sender_name,
                    extra_data={"lead_id": lead.id, "room_id": room.id},
                )
                for m in mentions:
                    if m["type"] == "user":
                        mentioned_user_ids.add(m["user_id"])
                    else:
                        mentioned_user_ids.update(m.get("user_ids", []))
            except Exception as e:
                logger.warning(f"Mention parsing in messenger failed: {e}")

        # Notify non-mentioned room members with the standard messenger event
        for member in members:
            if member.user_id in mentioned_user_ids:
                continue  # already notified via mention_service
            notify_crm_event(
                db, room.organization_id, "messenger_message",
                target_user_id=member.user_id,
                title=f"New message on {lead_name}",
                message=f"{sender_name}: {data.content[:100]}",
                extra_data={"lead_id": lead.id, "room_id": room.id},
            )
        db.commit()
    except Exception as e:
        logger.warning(f"Failed to notify messenger members: {e}")

    return MessengerMessageResponse(
        id=msg.id,
        room_id=msg.room_id,
        sender_id=msg.sender_id,
        sender_name=sender_name,
        content=msg.content,
        created_at=msg.created_at,
        edited_at=msg.edited_at,
        is_deleted=msg.is_deleted,
    )


@router.post("/leads/{lead_id}/messenger/room/members", status_code=201)
async def add_lead_messenger_members(
    request: Request,
    lead_id: int = Path(...),
    data: AddMembersRequest = ...,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_user_or_api_key),
):
    """Add members to a lead's Internal Messenger room (CRM-scoped auth)."""
    if not current_user:
        raise HTTPException(status_code=401, detail="User auth required")

    org_id = get_org_id_for_user(current_user, db)
    lead = get_lead_or_403(lead_id, org_id, db)

    room = db.query(ChatRoom).filter(
        ChatRoom.lead_id == lead.id,
        ChatRoom.organization_id == (org_id or lead.organization_id),
    ).first()
    if not room:
        raise HTTPException(status_code=404, detail="Chat room not found. Open the messenger tab first.")

    # Verify the requester is already a member
    membership = db.query(ChatRoomMember).filter(
        ChatRoomMember.room_id == room.id,
        ChatRoomMember.user_id == current_user.id,
    ).first()
    if not membership:
        raise HTTPException(status_code=403, detail="Not a member of this conversation")

    added = 0
    for uid in data.user_ids:
        _ensure_member(db, room, uid, org_id or lead.organization_id)
        added += 1

    db.commit()

    member_count = db.query(ChatRoomMember).filter(ChatRoomMember.room_id == room.id).count()
    return {"added": added, "member_count": member_count}


# =============================================================================
# HELPERS
# =============================================================================

def _ensure_member(db: Session, room: ChatRoom, user_id: int, org_id: str):
    """Add a user as an admin room member if not already present.
    All lead messenger members are admin so anyone can invite others."""
    existing = db.query(ChatRoomMember).filter(
        ChatRoomMember.room_id == room.id,
        ChatRoomMember.user_id == user_id,
    ).first()
    if not existing:
        db.add(ChatRoomMember(
            organization_id=org_id,
            room_id=room.id,
            user_id=user_id,
            role='admin',
        ))
