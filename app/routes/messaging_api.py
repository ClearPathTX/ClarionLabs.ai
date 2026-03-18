"""
Team Messaging API Routes
- Direct Messages (1:1)
- Shared Conversations
- Group Chat Rooms
- Unread Counts
"""
from datetime import datetime
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import desc, and_, or_, func
from sqlalchemy.orm import Session, joinedload

from app.db.session import get_db
from app.models.sqlalchemy_models import (
    User, Notification, Conversation, OrganizationMember,
    DirectMessage, ConversationShare, ChatRoom, ChatRoomMember, ChatRoomMessage
)
from app.core.security import get_current_user
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter
from app.services.audit_service import log_audit, get_client_ip, ACTION_CREATE, ACTION_UPDATE, ACTION_DELETE
from loguru import logger

router = APIRouter(prefix="/messaging", tags=["messaging"])


# =============================================================================
# PYDANTIC SCHEMAS
# =============================================================================

# User schemas
class UserBrief(BaseModel):
    id: int
    full_name: Optional[str]
    email: str

    class Config:
        from_attributes = True


# Direct Message schemas
class DirectMessageCreate(BaseModel):
    content: str = Field(..., min_length=1, max_length=10000)


class DirectMessageResponse(BaseModel):
    id: int
    sender_id: int
    sender_name: Optional[str]
    recipient_id: int
    recipient_name: Optional[str]
    content: str
    created_at: datetime
    read_at: Optional[datetime]
    is_mine: bool = False

    class Config:
        from_attributes = True


class DMConversation(BaseModel):
    other_user: UserBrief
    last_message: Optional[DirectMessageResponse]
    unread_count: int


# Shared Conversation schemas
class ShareConversationRequest(BaseModel):
    conversation_id: int
    user_ids: List[int]
    permission_level: str = 'read'  # 'read' or 'read_write'


class ConversationShareResponse(BaseModel):
    id: int
    conversation_id: int
    conversation_title: str
    shared_by_user_id: int
    shared_by_name: Optional[str]
    shared_with_user_id: int
    shared_with_name: Optional[str]
    permission_level: str
    created_at: datetime
    read_at: Optional[datetime]

    class Config:
        from_attributes = True


# Chat Room schemas
class ChatRoomCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    is_private: bool = True
    member_ids: List[int] = []


class ChatRoomUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    is_private: Optional[bool] = None


class ChatRoomMemberResponse(BaseModel):
    id: int
    user_id: int
    full_name: Optional[str]
    email: str
    role: str
    joined_at: datetime
    last_read_at: Optional[datetime]

    class Config:
        from_attributes = True


class ChatRoomResponse(BaseModel):
    id: int
    name: str
    description: Optional[str]
    created_by_user_id: Optional[int]
    is_private: bool
    created_at: datetime
    updated_at: datetime
    member_count: int = 0
    unread_count: int = 0

    class Config:
        from_attributes = True


class ChatRoomDetailResponse(ChatRoomResponse):
    members: List[ChatRoomMemberResponse] = []


class ChatRoomMessageCreate(BaseModel):
    content: str = Field(..., min_length=1, max_length=10000)


class ChatRoomMessageResponse(BaseModel):
    id: int
    room_id: int
    sender_id: Optional[int]
    sender_name: Optional[str]
    content: str
    created_at: datetime
    edited_at: Optional[datetime]
    is_deleted: bool

    class Config:
        from_attributes = True


class AddMembersRequest(BaseModel):
    user_ids: List[int]


# Unread counts
class UnreadCounts(BaseModel):
    direct_messages: int
    shared_conversations: int
    room_messages: int
    total: int


# =============================================================================
# HELPER FUNCTIONS
# =============================================================================

def create_notification(
    db: Session,
    user_id: int,
    title: str,
    message: str,
    notification_type: str,
    extra_data: Optional[dict] = None
):
    """Helper to create a notification"""
    notification = Notification(
        user_id=user_id,
        title=title,
        message=message,
        notification_type=notification_type,
        severity='info',
        extra_data=extra_data or {}
    )
    db.add(notification)
    return notification


# =============================================================================
# DIRECT MESSAGE ENDPOINTS
# =============================================================================

@router.get("/dm/conversations", response_model=List[DMConversation])
def get_dm_conversations(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Get list of all DM conversations for the current user.
    Returns unique users they've messaged with, along with last message and unread count.
    """
    # Get all users the current user has exchanged messages with
    # Subquery to get distinct conversation partners
    sent_to = db.query(DirectMessage.recipient_id.label('other_id')).filter(
        DirectMessage.sender_id == current_user.id,
        DirectMessage.deleted_by_sender == False
    )

    received_from = db.query(DirectMessage.sender_id.label('other_id')).filter(
        DirectMessage.recipient_id == current_user.id,
        DirectMessage.deleted_by_recipient == False
    )

    # Union to get all unique conversation partners
    all_partners = sent_to.union(received_from).subquery()

    # Get the users
    partners = db.query(User).filter(User.id.in_(
        db.query(all_partners.c.other_id)
    )).all()

    conversations = []
    for partner in partners:
        # Get the last message between current user and this partner
        last_msg = db.query(DirectMessage).filter(
            or_(
                and_(
                    DirectMessage.sender_id == current_user.id,
                    DirectMessage.recipient_id == partner.id,
                    DirectMessage.deleted_by_sender == False
                ),
                and_(
                    DirectMessage.sender_id == partner.id,
                    DirectMessage.recipient_id == current_user.id,
                    DirectMessage.deleted_by_recipient == False
                )
            )
        ).order_by(desc(DirectMessage.created_at)).first()

        # Count unread messages from this partner
        unread_count = db.query(DirectMessage).filter(
            DirectMessage.sender_id == partner.id,
            DirectMessage.recipient_id == current_user.id,
            DirectMessage.read_at == None,
            DirectMessage.deleted_by_recipient == False
        ).count()

        last_message_response = None
        if last_msg:
            last_message_response = DirectMessageResponse(
                id=last_msg.id,
                sender_id=last_msg.sender_id,
                sender_name=last_msg.sender.full_name if last_msg.sender else None,
                recipient_id=last_msg.recipient_id,
                recipient_name=last_msg.recipient.full_name if last_msg.recipient else None,
                content=last_msg.content[:100] + "..." if len(last_msg.content) > 100 else last_msg.content,
                created_at=last_msg.created_at,
                read_at=last_msg.read_at,
                is_mine=last_msg.sender_id == current_user.id
            )

        conversations.append(DMConversation(
            other_user=UserBrief(
                id=partner.id,
                full_name=partner.full_name,
                email=partner.email
            ),
            last_message=last_message_response,
            unread_count=unread_count
        ))

    # Sort by last message time (most recent first)
    conversations.sort(
        key=lambda c: c.last_message.created_at if c.last_message else datetime.min,
        reverse=True
    )

    return conversations


@router.get("/dm/{user_id}", response_model=List[DirectMessageResponse])
def get_dm_thread(
    user_id: int,
    limit: int = Query(50, ge=1, le=200),
    before_id: Optional[int] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Get direct message thread with a specific user.
    Supports pagination via before_id.
    """
    # Verify the other user exists
    other_user = db.query(User).filter(User.id == user_id).first()
    if not other_user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found"
        )

    # Build query for messages between these two users
    query = db.query(DirectMessage).filter(
        or_(
            and_(
                DirectMessage.sender_id == current_user.id,
                DirectMessage.recipient_id == user_id,
                DirectMessage.deleted_by_sender == False
            ),
            and_(
                DirectMessage.sender_id == user_id,
                DirectMessage.recipient_id == current_user.id,
                DirectMessage.deleted_by_recipient == False
            )
        )
    )

    if before_id:
        query = query.filter(DirectMessage.id < before_id)

    messages = query.options(
        joinedload(DirectMessage.sender),
        joinedload(DirectMessage.recipient)
    ).order_by(desc(DirectMessage.created_at)).limit(limit).all()

    # Reverse to get chronological order for display
    messages.reverse()

    return [
        DirectMessageResponse(
            id=msg.id,
            sender_id=msg.sender_id,
            sender_name=msg.sender.full_name if msg.sender else None,
            recipient_id=msg.recipient_id,
            recipient_name=msg.recipient.full_name if msg.recipient else None,
            content=msg.content,
            created_at=msg.created_at,
            read_at=msg.read_at,
            is_mine=msg.sender_id == current_user.id
        )
        for msg in messages
    ]


@router.post("/dm/{user_id}", response_model=DirectMessageResponse, status_code=status.HTTP_201_CREATED)
def send_direct_message(
    user_id: int,
    message_data: DirectMessageCreate,
    request: Request,
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db)
):
    """Send a direct message to another user"""
    # Can't message yourself
    if user_id == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot send message to yourself"
        )

    # Verify recipient exists
    recipient = db.query(User).filter(User.id == user_id).first()
    if not recipient:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Recipient user not found"
        )

    # Create the message
    message = DirectMessage(
        sender_id=current_user.id,
        recipient_id=user_id,
        content=message_data.content
    )
    db.add(message)

    # Create notification for recipient
    preview = message_data.content[:50] + "..." if len(message_data.content) > 50 else message_data.content
    create_notification(
        db=db,
        user_id=user_id,
        title=f"New message from {current_user.full_name or current_user.email}",
        message=preview,
        notification_type='direct_message',
        extra_data={
            'sender_id': current_user.id,
            'sender_name': current_user.full_name or current_user.email,
            'preview': preview,
            'thread_user_id': current_user.id
        }
    )

    log_audit(db, ctx.org_id, current_user.id, ACTION_CREATE, "DirectMessage",
              ip_address=get_client_ip(request),
              changes={"recipient_id": user_id})
    db.commit()
    db.refresh(message)

    logger.info(f"User user_id={current_user.id} sent DM to user_id={recipient.id}")

    return DirectMessageResponse(
        id=message.id,
        sender_id=message.sender_id,
        sender_name=current_user.full_name,
        recipient_id=message.recipient_id,
        recipient_name=recipient.full_name,
        content=message.content,
        created_at=message.created_at,
        read_at=message.read_at,
        is_mine=True
    )


@router.patch("/dm/{message_id}/read", response_model=DirectMessageResponse)
def mark_dm_read(
    message_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Mark a direct message as read"""
    message = db.query(DirectMessage).filter(
        DirectMessage.id == message_id,
        DirectMessage.recipient_id == current_user.id
    ).first()

    if not message:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Message not found"
        )

    if not message.read_at:
        message.read_at = datetime.utcnow()
        db.commit()
        db.refresh(message)

    return DirectMessageResponse(
        id=message.id,
        sender_id=message.sender_id,
        sender_name=message.sender.full_name if message.sender else None,
        recipient_id=message.recipient_id,
        recipient_name=message.recipient.full_name if message.recipient else None,
        content=message.content,
        created_at=message.created_at,
        read_at=message.read_at,
        is_mine=False
    )


@router.post("/dm/{user_id}/read-all")
def mark_all_dm_read(
    user_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Mark all messages from a specific user as read"""
    updated = db.query(DirectMessage).filter(
        DirectMessage.sender_id == user_id,
        DirectMessage.recipient_id == current_user.id,
        DirectMessage.read_at == None
    ).update({
        "read_at": datetime.utcnow()
    })

    db.commit()

    return {"count": updated}


@router.delete("/dm/{message_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_dm(
    message_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db)
):
    """Soft delete a direct message (for current user only)"""
    message = db.query(DirectMessage).filter(DirectMessage.id == message_id).first()

    if not message:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Message not found"
        )

    # Determine which flag to set based on user's role in the message
    if message.sender_id == current_user.id:
        message.deleted_by_sender = True
    elif message.recipient_id == current_user.id:
        message.deleted_by_recipient = True
    else:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot delete this message"
        )

    log_audit(db, ctx.org_id, current_user.id, ACTION_DELETE, "DirectMessage",
              resource_id=str(message_id), ip_address=get_client_ip(request))
    db.commit()
    return None


# =============================================================================
# SHARED CONVERSATION ENDPOINTS
# =============================================================================

@router.get("/shared", response_model=List[ConversationShareResponse])
def get_shared_with_me(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get conversations shared with current user"""
    shares = db.query(ConversationShare).options(
        joinedload(ConversationShare.conversation),
        joinedload(ConversationShare.shared_by)
    ).filter(
        ConversationShare.shared_with_user_id == current_user.id
    ).order_by(desc(ConversationShare.created_at)).all()

    return [
        ConversationShareResponse(
            id=share.id,
            conversation_id=share.conversation_id,
            conversation_title=share.conversation.title if share.conversation else "Deleted Conversation",
            shared_by_user_id=share.shared_by_user_id,
            shared_by_name=share.shared_by.full_name if share.shared_by else None,
            shared_with_user_id=share.shared_with_user_id,
            shared_with_name=current_user.full_name,
            permission_level=share.permission_level,
            created_at=share.created_at,
            read_at=share.read_at
        )
        for share in shares
    ]


@router.get("/shared/by-me", response_model=List[ConversationShareResponse])
def get_shared_by_me(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get conversations I've shared with others"""
    shares = db.query(ConversationShare).options(
        joinedload(ConversationShare.conversation),
        joinedload(ConversationShare.shared_with)
    ).filter(
        ConversationShare.shared_by_user_id == current_user.id
    ).order_by(desc(ConversationShare.created_at)).all()

    return [
        ConversationShareResponse(
            id=share.id,
            conversation_id=share.conversation_id,
            conversation_title=share.conversation.title if share.conversation else "Deleted Conversation",
            shared_by_user_id=share.shared_by_user_id,
            shared_by_name=current_user.full_name,
            shared_with_user_id=share.shared_with_user_id,
            shared_with_name=share.shared_with.full_name if share.shared_with else None,
            permission_level=share.permission_level,
            created_at=share.created_at,
            read_at=share.read_at
        )
        for share in shares
    ]


@router.post("/share", response_model=List[ConversationShareResponse], status_code=status.HTTP_201_CREATED)
def share_conversation(
    share_data: ShareConversationRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db)
):
    """Share an AI conversation with other users"""
    # Verify conversation exists and belongs to current user
    conversation = db.query(Conversation).filter(
        Conversation.id == share_data.conversation_id,
        Conversation.user_id == current_user.id
    ).first()

    if not conversation:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found or you don't own it"
        )

    # Validate permission level
    if share_data.permission_level not in ['read', 'read_write']:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Permission level must be 'read' or 'read_write'"
        )

    # Can't share with yourself
    if current_user.id in share_data.user_ids:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot share conversation with yourself"
        )

    # Verify all users exist
    users = db.query(User).filter(User.id.in_(share_data.user_ids)).all()
    if len(users) != len(share_data.user_ids):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="One or more users not found"
        )

    shares = []
    for user in users:
        # Check if already shared
        existing = db.query(ConversationShare).filter(
            ConversationShare.conversation_id == share_data.conversation_id,
            ConversationShare.shared_with_user_id == user.id
        ).first()

        if existing:
            # Update permission if needed
            existing.permission_level = share_data.permission_level
            shares.append(existing)
        else:
            # Create new share
            share = ConversationShare(
                conversation_id=share_data.conversation_id,
                shared_by_user_id=current_user.id,
                shared_with_user_id=user.id,
                permission_level=share_data.permission_level
            )
            db.add(share)
            shares.append(share)

            # Create notification
            create_notification(
                db=db,
                user_id=user.id,
                title=f"{current_user.full_name or current_user.email} shared a conversation",
                message=f"Shared: {conversation.title}",
                notification_type='conversation_shared',
                extra_data={
                    'conversation_id': conversation.id,
                    'conversation_title': conversation.title,
                    'shared_by_name': current_user.full_name or current_user.email,
                    'permission_level': share_data.permission_level
                }
            )

    log_audit(db, ctx.org_id, current_user.id, ACTION_CREATE, "ConversationShare",
              resource_id=str(share_data.conversation_id), ip_address=get_client_ip(request),
              changes={"shared_with_user_ids": share_data.user_ids, "permission": share_data.permission_level})
    db.commit()

    # Refresh and return
    for share in shares:
        db.refresh(share)

    logger.info(f"User user_id={current_user.id} shared conversation {conversation.id} with {len(users)} users")

    return [
        ConversationShareResponse(
            id=share.id,
            conversation_id=share.conversation_id,
            conversation_title=conversation.title,
            shared_by_user_id=share.shared_by_user_id,
            shared_by_name=current_user.full_name,
            shared_with_user_id=share.shared_with_user_id,
            shared_with_name=next((u.full_name for u in users if u.id == share.shared_with_user_id), None),
            permission_level=share.permission_level,
            created_at=share.created_at,
            read_at=share.read_at
        )
        for share in shares
    ]


@router.delete("/share/{share_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_share(
    share_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db)
):
    """Revoke a conversation share (only owner can do this)"""
    share = db.query(ConversationShare).filter(
        ConversationShare.id == share_id,
        ConversationShare.shared_by_user_id == current_user.id
    ).first()

    if not share:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Share not found or you don't own it"
        )

    log_audit(db, ctx.org_id, current_user.id, ACTION_DELETE, "ConversationShare",
              resource_id=str(share_id), ip_address=get_client_ip(request))
    db.delete(share)
    db.commit()

    return None


@router.patch("/shared/{share_id}/read", response_model=ConversationShareResponse)
def mark_shared_read(
    share_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Mark a shared conversation as read"""
    share = db.query(ConversationShare).options(
        joinedload(ConversationShare.conversation),
        joinedload(ConversationShare.shared_by)
    ).filter(
        ConversationShare.id == share_id,
        ConversationShare.shared_with_user_id == current_user.id
    ).first()

    if not share:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Shared conversation not found"
        )

    if not share.read_at:
        share.read_at = datetime.utcnow()
        db.commit()
        db.refresh(share)

    return ConversationShareResponse(
        id=share.id,
        conversation_id=share.conversation_id,
        conversation_title=share.conversation.title if share.conversation else "Deleted",
        shared_by_user_id=share.shared_by_user_id,
        shared_by_name=share.shared_by.full_name if share.shared_by else None,
        shared_with_user_id=share.shared_with_user_id,
        shared_with_name=current_user.full_name,
        permission_level=share.permission_level,
        created_at=share.created_at,
        read_at=share.read_at
    )


# =============================================================================
# CHAT ROOM ENDPOINTS
# =============================================================================

@router.get("/rooms", response_model=List[ChatRoomResponse])
def get_rooms(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get all rooms the current user is a member of"""
    # Get room IDs user is a member of
    member_rooms = db.query(ChatRoomMember.room_id, ChatRoomMember.last_read_at).filter(
        ChatRoomMember.user_id == current_user.id
    ).all()

    room_ids = [m.room_id for m in member_rooms]
    last_read_map = {m.room_id: m.last_read_at for m in member_rooms}

    if not room_ids:
        return []

    rooms = db.query(ChatRoom).filter(ChatRoom.id.in_(room_ids)).all()

    result = []
    for room in rooms:
        # Count members
        member_count = db.query(ChatRoomMember).filter(
            ChatRoomMember.room_id == room.id
        ).count()

        # Count unread messages (messages after user's last_read_at)
        last_read = last_read_map.get(room.id)
        if last_read:
            unread_count = db.query(ChatRoomMessage).filter(
                ChatRoomMessage.room_id == room.id,
                ChatRoomMessage.created_at > last_read,
                ChatRoomMessage.sender_id != current_user.id,
                ChatRoomMessage.is_deleted == False
            ).count()
        else:
            # Never read - count all messages not from user
            unread_count = db.query(ChatRoomMessage).filter(
                ChatRoomMessage.room_id == room.id,
                ChatRoomMessage.sender_id != current_user.id,
                ChatRoomMessage.is_deleted == False
            ).count()

        result.append(ChatRoomResponse(
            id=room.id,
            name=room.name,
            description=room.description,
            created_by_user_id=room.created_by_user_id,
            is_private=room.is_private,
            created_at=room.created_at,
            updated_at=room.updated_at,
            member_count=member_count,
            unread_count=unread_count
        ))

    # Sort by updated_at (most recent activity first)
    result.sort(key=lambda r: r.updated_at, reverse=True)

    return result


@router.post("/rooms", response_model=ChatRoomDetailResponse, status_code=status.HTTP_201_CREATED)
def create_room(
    room_data: ChatRoomCreate,
    request: Request,
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db)
):
    """Create a new chat room"""
    # Create the room
    room = ChatRoom(
        name=room_data.name,
        description=room_data.description,
        created_by_user_id=current_user.id,
        is_private=room_data.is_private
    )
    db.add(room)
    db.flush()  # Get the room ID

    # Add creator as admin
    creator_member = ChatRoomMember(
        room_id=room.id,
        user_id=current_user.id,
        role='admin',
        last_read_at=datetime.utcnow()
    )
    db.add(creator_member)

    # Add other members
    members = [ChatRoomMemberResponse(
        id=0,  # Placeholder
        user_id=current_user.id,
        full_name=current_user.full_name,
        email=current_user.email,
        role='admin',
        joined_at=datetime.utcnow(),
        last_read_at=datetime.utcnow()
    )]

    if room_data.member_ids:
        # Verify users exist
        users = db.query(User).filter(User.id.in_(room_data.member_ids)).all()

        for user in users:
            if user.id != current_user.id:
                member = ChatRoomMember(
                    room_id=room.id,
                    user_id=user.id,
                    role='member'
                )
                db.add(member)

                # Create notification
                create_notification(
                    db=db,
                    user_id=user.id,
                    title=f"You've been added to {room_data.name}",
                    message=f"{current_user.full_name or current_user.email} added you to a chat room",
                    notification_type='room_invite',
                    extra_data={
                        'room_id': room.id,
                        'room_name': room_data.name,
                        'invited_by': current_user.full_name or current_user.email
                    }
                )

                members.append(ChatRoomMemberResponse(
                    id=0,
                    user_id=user.id,
                    full_name=user.full_name,
                    email=user.email,
                    role='member',
                    joined_at=datetime.utcnow(),
                    last_read_at=None
                ))

    log_audit(db, ctx.org_id, current_user.id, ACTION_CREATE, "ChatRoom",
              resource_id=str(room.id), ip_address=get_client_ip(request),
              changes={"name": room_data.name, "member_count": len(members)})
    db.commit()
    db.refresh(room)

    logger.info(f"User user_id={current_user.id} created chat room: {room.name}")

    return ChatRoomDetailResponse(
        id=room.id,
        name=room.name,
        description=room.description,
        created_by_user_id=room.created_by_user_id,
        is_private=room.is_private,
        created_at=room.created_at,
        updated_at=room.updated_at,
        member_count=len(members),
        unread_count=0,
        members=members
    )


@router.get("/rooms/{room_id}", response_model=ChatRoomDetailResponse)
def get_room(
    room_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get room details including members"""
    # Check user is a member
    membership = db.query(ChatRoomMember).filter(
        ChatRoomMember.room_id == room_id,
        ChatRoomMember.user_id == current_user.id
    ).first()

    if not membership:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a member of this room"
        )

    room = db.query(ChatRoom).filter(ChatRoom.id == room_id).first()
    if not room:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Room not found"
        )

    # Get members with user info
    members_query = db.query(ChatRoomMember, User).join(
        User, ChatRoomMember.user_id == User.id
    ).filter(ChatRoomMember.room_id == room_id).all()

    members = [
        ChatRoomMemberResponse(
            id=member.id,
            user_id=member.user_id,
            full_name=user.full_name,
            email=user.email,
            role=member.role,
            joined_at=member.joined_at,
            last_read_at=member.last_read_at
        )
        for member, user in members_query
    ]

    # Count unread
    if membership.last_read_at:
        unread_count = db.query(ChatRoomMessage).filter(
            ChatRoomMessage.room_id == room_id,
            ChatRoomMessage.created_at > membership.last_read_at,
            ChatRoomMessage.sender_id != current_user.id,
            ChatRoomMessage.is_deleted == False
        ).count()
    else:
        unread_count = db.query(ChatRoomMessage).filter(
            ChatRoomMessage.room_id == room_id,
            ChatRoomMessage.sender_id != current_user.id,
            ChatRoomMessage.is_deleted == False
        ).count()

    return ChatRoomDetailResponse(
        id=room.id,
        name=room.name,
        description=room.description,
        created_by_user_id=room.created_by_user_id,
        is_private=room.is_private,
        created_at=room.created_at,
        updated_at=room.updated_at,
        member_count=len(members),
        unread_count=unread_count,
        members=members
    )


@router.patch("/rooms/{room_id}", response_model=ChatRoomResponse)
def update_room(
    room_id: int,
    update_data: ChatRoomUpdate,
    request: Request,
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db)
):
    """Update room (admin only)"""
    # Check user is admin
    membership = db.query(ChatRoomMember).filter(
        ChatRoomMember.room_id == room_id,
        ChatRoomMember.user_id == current_user.id,
        ChatRoomMember.role == 'admin'
    ).first()

    if not membership:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only room admins can update the room"
        )

    room = db.query(ChatRoom).filter(ChatRoom.id == room_id).first()
    if not room:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Room not found"
        )

    changes = update_data.model_dump(exclude_unset=True)
    for field, value in changes.items():
        setattr(room, field, value)

    log_audit(db, ctx.org_id, current_user.id, ACTION_UPDATE, "ChatRoom",
              resource_id=str(room_id), ip_address=get_client_ip(request),
              changes=changes)
    db.commit()
    db.refresh(room)

    member_count = db.query(ChatRoomMember).filter(
        ChatRoomMember.room_id == room_id
    ).count()

    return ChatRoomResponse(
        id=room.id,
        name=room.name,
        description=room.description,
        created_by_user_id=room.created_by_user_id,
        is_private=room.is_private,
        created_at=room.created_at,
        updated_at=room.updated_at,
        member_count=member_count,
        unread_count=0
    )


@router.delete("/rooms/{room_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_room(
    room_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db)
):
    """Delete room (admin only)"""
    membership = db.query(ChatRoomMember).filter(
        ChatRoomMember.room_id == room_id,
        ChatRoomMember.user_id == current_user.id,
        ChatRoomMember.role == 'admin'
    ).first()

    if not membership:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only room admins can delete the room"
        )

    room = db.query(ChatRoom).filter(ChatRoom.id == room_id).first()
    if not room:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Room not found"
        )

    log_audit(db, ctx.org_id, current_user.id, ACTION_DELETE, "ChatRoom",
              resource_id=str(room_id), ip_address=get_client_ip(request))
    db.delete(room)  # Cascade will delete members and messages
    db.commit()

    return None


@router.post("/rooms/{room_id}/members", response_model=List[ChatRoomMemberResponse])
def add_room_members(
    room_id: int,
    members_data: AddMembersRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db)
):
    """Add members to room (admin only)"""
    # Check user is admin
    membership = db.query(ChatRoomMember).filter(
        ChatRoomMember.room_id == room_id,
        ChatRoomMember.user_id == current_user.id,
        ChatRoomMember.role == 'admin'
    ).first()

    if not membership:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only room admins can add members"
        )

    room = db.query(ChatRoom).filter(ChatRoom.id == room_id).first()
    if not room:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Room not found"
        )

    # Get users
    users = db.query(User).filter(User.id.in_(members_data.user_ids)).all()

    new_members = []
    for user in users:
        # Check not already member
        existing = db.query(ChatRoomMember).filter(
            ChatRoomMember.room_id == room_id,
            ChatRoomMember.user_id == user.id
        ).first()

        if not existing:
            member = ChatRoomMember(
                room_id=room_id,
                user_id=user.id,
                role='member'
            )
            db.add(member)

            # Notification
            create_notification(
                db=db,
                user_id=user.id,
                title=f"You've been added to {room.name}",
                message=f"{current_user.full_name or current_user.email} added you to a chat room",
                notification_type='room_invite',
                extra_data={
                    'room_id': room.id,
                    'room_name': room.name
                }
            )

            new_members.append(ChatRoomMemberResponse(
                id=0,
                user_id=user.id,
                full_name=user.full_name,
                email=user.email,
                role='member',
                joined_at=datetime.utcnow(),
                last_read_at=None
            ))

    if new_members:
        log_audit(db, ctx.org_id, current_user.id, ACTION_UPDATE, "ChatRoom",
                  resource_id=str(room_id), ip_address=get_client_ip(request),
                  changes={"action": "add_members", "user_ids": members_data.user_ids})
    db.commit()

    return new_members


@router.delete("/rooms/{room_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_room_member(
    room_id: int,
    user_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db)
):
    """Remove member from room (admin only, or self)"""
    # Check permissions
    my_membership = db.query(ChatRoomMember).filter(
        ChatRoomMember.room_id == room_id,
        ChatRoomMember.user_id == current_user.id
    ).first()

    if not my_membership:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a member of this room"
        )

    # Can remove self, or admin can remove others
    if user_id != current_user.id and my_membership.role != 'admin':
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only admins can remove other members"
        )

    target_membership = db.query(ChatRoomMember).filter(
        ChatRoomMember.room_id == room_id,
        ChatRoomMember.user_id == user_id
    ).first()

    if not target_membership:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Member not found"
        )

    log_audit(db, ctx.org_id, current_user.id, ACTION_UPDATE, "ChatRoom",
              resource_id=str(room_id), ip_address=get_client_ip(request),
              changes={"action": "remove_member", "removed_user_id": user_id})
    db.delete(target_membership)
    db.commit()

    return None


@router.get("/rooms/{room_id}/messages", response_model=List[ChatRoomMessageResponse])
def get_room_messages(
    room_id: int,
    limit: int = Query(50, ge=1, le=200),
    before_id: Optional[int] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get messages in a room"""
    # Check membership
    membership = db.query(ChatRoomMember).filter(
        ChatRoomMember.room_id == room_id,
        ChatRoomMember.user_id == current_user.id
    ).first()

    if not membership:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a member of this room"
        )

    query = db.query(ChatRoomMessage).filter(
        ChatRoomMessage.room_id == room_id,
        ChatRoomMessage.is_deleted == False
    )

    if before_id:
        query = query.filter(ChatRoomMessage.id < before_id)

    messages = query.order_by(desc(ChatRoomMessage.created_at)).limit(limit).all()

    # Reverse for chronological order
    messages.reverse()

    return [
        ChatRoomMessageResponse(
            id=msg.id,
            room_id=msg.room_id,
            sender_id=msg.sender_id,
            sender_name=msg.sender.full_name if msg.sender else "Deleted User",
            content=msg.content,
            created_at=msg.created_at,
            edited_at=msg.edited_at,
            is_deleted=msg.is_deleted
        )
        for msg in messages
    ]


@router.post("/rooms/{room_id}/messages", response_model=ChatRoomMessageResponse, status_code=status.HTTP_201_CREATED)
def send_room_message(
    room_id: int,
    message_data: ChatRoomMessageCreate,
    request: Request,
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db)
):
    """Send a message to a room"""
    # Check membership
    membership = db.query(ChatRoomMember).filter(
        ChatRoomMember.room_id == room_id,
        ChatRoomMember.user_id == current_user.id
    ).first()

    if not membership:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a member of this room"
        )

    room = db.query(ChatRoom).filter(ChatRoom.id == room_id).first()
    if not room:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Room not found"
        )

    # Create message
    message = ChatRoomMessage(
        room_id=room_id,
        sender_id=current_user.id,
        content=message_data.content
    )
    db.add(message)

    # Update room's updated_at
    room.updated_at = datetime.utcnow()

    # Update sender's last_read_at
    membership.last_read_at = datetime.utcnow()

    log_audit(db, ctx.org_id, current_user.id, ACTION_CREATE, "ChatRoomMessage",
              resource_id=str(room_id), ip_address=get_client_ip(request))
    db.commit()
    db.refresh(message)

    return ChatRoomMessageResponse(
        id=message.id,
        room_id=message.room_id,
        sender_id=message.sender_id,
        sender_name=current_user.full_name,
        content=message.content,
        created_at=message.created_at,
        edited_at=message.edited_at,
        is_deleted=message.is_deleted
    )


@router.patch("/rooms/{room_id}/read")
def mark_room_read(
    room_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Update last_read_at for current user in room"""
    membership = db.query(ChatRoomMember).filter(
        ChatRoomMember.room_id == room_id,
        ChatRoomMember.user_id == current_user.id
    ).first()

    if not membership:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a member of this room"
        )

    membership.last_read_at = datetime.utcnow()
    db.commit()

    return {"success": True}


# =============================================================================
# UNREAD COUNTS ENDPOINT
# =============================================================================

@router.get("/unread", response_model=UnreadCounts)
def get_unread_counts(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get all unread counts in one call (for badge display)"""
    # Unread DMs
    dm_unread = db.query(DirectMessage).filter(
        DirectMessage.recipient_id == current_user.id,
        DirectMessage.read_at == None,
        DirectMessage.deleted_by_recipient == False
    ).count()

    # Unread shared conversations
    shared_unread = db.query(ConversationShare).filter(
        ConversationShare.shared_with_user_id == current_user.id,
        ConversationShare.read_at == None
    ).count()

    # Unread room messages
    memberships = db.query(ChatRoomMember).filter(
        ChatRoomMember.user_id == current_user.id
    ).all()

    room_unread = 0
    for membership in memberships:
        if membership.last_read_at:
            count = db.query(ChatRoomMessage).filter(
                ChatRoomMessage.room_id == membership.room_id,
                ChatRoomMessage.created_at > membership.last_read_at,
                ChatRoomMessage.sender_id != current_user.id,
                ChatRoomMessage.is_deleted == False
            ).count()
        else:
            count = db.query(ChatRoomMessage).filter(
                ChatRoomMessage.room_id == membership.room_id,
                ChatRoomMessage.sender_id != current_user.id,
                ChatRoomMessage.is_deleted == False
            ).count()
        room_unread += count

    total = dm_unread + shared_unread + room_unread

    return UnreadCounts(
        direct_messages=dm_unread,
        shared_conversations=shared_unread,
        room_messages=room_unread,
        total=total
    )


# =============================================================================
# USER SEARCH ENDPOINT
# =============================================================================

@router.get("/users/search", response_model=List[UserBrief])
def search_users(
    q: str = Query(..., min_length=1),
    limit: int = Query(10, ge=1, le=50),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db)
):
    """Search users by name or email for recipient selection (same organization only)"""
    org_user_ids = db.query(OrganizationMember.user_id).filter(
        OrganizationMember.organization_id == ctx.org_id,
        OrganizationMember.status == 'active',
    )
    # PII is encrypted — fetch org users, decrypt via ORM, filter in Python
    candidates = db.query(User).filter(
        User.id != current_user.id,
        User.is_active == True,
        User.id.in_(org_user_ids),
    ).all()

    q_lower = q.lower()
    matched = []
    for user in candidates:
        name_match = user.full_name and q_lower in user.full_name.lower()
        email_match = user.email and q_lower in user.email.lower()
        if name_match or email_match:
            matched.append(user)
            if len(matched) >= limit:
                break

    return [
        UserBrief(
            id=user.id,
            full_name=user.full_name,
            email=user.email
        )
        for user in matched
    ]
