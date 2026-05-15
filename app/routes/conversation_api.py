"""
API routes for conversation history management
"""
from datetime import datetime, timezone
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy import desc, or_, func

from app.db.session import get_db
from app.models.sqlalchemy_models import Conversation, Message, User
from app.core.security import get_current_active_user
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter
from app.services.audit_service import log_audit, get_client_ip, ACTION_CREATE, ACTION_DELETE
from app.services.conversation_search import search_messages_fts
from loguru import logger

router = APIRouter(prefix="/conversations", tags=["conversations"])


# Pydantic models for request/response
class MessageCreate(BaseModel):
    role: str
    content: str
    data_summary: Optional[dict] = None
    # Phase 1 Track B — list of fired methodology callouts. Frontend posts
    # whatever it accumulated from the SSE stream so they survive refresh.
    methodology_callouts: Optional[list] = None
    # Phase 1 Track C — resolved date range echoed by the analyst this
    # turn ({"start": "YYYY-MM-DD", "end": "YYYY-MM-DD"}). Persisted to
    # Message.time_window so the chip survives a page refresh.
    time_window: Optional[dict] = None
    # Phase 1 Track C — per-block confidence reasoning strings keyed by
    # block_id. Mirrors Message.confidence_reasoning JSONB.
    confidence_reasoning: Optional[dict] = None
    error: bool = False


class MessageResponse(BaseModel):
    id: int
    role: str
    content: str
    data_summary: Optional[dict] = None
    methodology_callouts: Optional[list] = None
    time_window: Optional[dict] = None
    confidence_reasoning: Optional[dict] = None
    error: bool
    created_at: datetime

    class Config:
        from_attributes = True


class ConversationCreate(BaseModel):
    title: str
    project_id: Optional[int] = None
    messages: Optional[List[MessageCreate]] = []


class ConversationUpdate(BaseModel):
    title: Optional[str] = None
    is_pinned: Optional[bool] = None
    is_archived: Optional[bool] = None
    tags: Optional[List[str]] = None
    project_id: Optional[int] = None


class ConversationResponse(BaseModel):
    id: int
    title: str
    user_id: Optional[int] = None
    project_id: Optional[int] = None
    is_pinned: bool
    is_archived: bool
    tags: List[str]
    created_at: datetime
    updated_at: datetime
    message_count: int

    class Config:
        from_attributes = True


class ConversationDetailResponse(ConversationResponse):
    messages: List[MessageResponse]


# Helper function to generate conversation title from first message
def generate_title(content: str, max_length: int = 60) -> str:
    """Generate a title from the first user message"""
    # Remove extra whitespace
    title = " ".join(content.split())

    # Truncate if too long
    if len(title) > max_length:
        title = title[:max_length].rsplit(' ', 1)[0] + "..."

    return title or "New Conversation"


@router.get("/", response_model=List[ConversationResponse])
async def get_conversations(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
    include_archived: bool = False,
    search: Optional[str] = None,
    project_id: Optional[int] = Query(None, description="Filter to one project. Pass 0 for 'uncategorized' (NULL project_id)."),
    limit: int = Query(50, le=500),
    offset: int = 0
):
    """
    Get list of conversations for the current authenticated user with optional filtering
    """
    try:
        query = db.query(
            Conversation,
            func.count(Message.id).label('message_count')
        ).outerjoin(Message).group_by(Conversation.id)

        # Filter by current user's ID (enforce user isolation)
        query = query.filter(Conversation.user_id == current_user.id)
        query = apply_org_filter(query, Conversation, ctx.org_id)

        # Filter archived conversations
        if not include_archived:
            query = query.filter(Conversation.is_archived == False)

        # Optional project filter. 0 is a sentinel for "uncategorized" (NULL project_id).
        if project_id is not None:
            if project_id == 0:
                query = query.filter(Conversation.project_id.is_(None))
            else:
                query = query.filter(Conversation.project_id == project_id)

        # Search in title
        if search:
            query = query.filter(Conversation.title.ilike(f"%{search}%"))

        # Order by pinned first, then by updated_at
        query = query.order_by(
            desc(Conversation.is_pinned),
            desc(Conversation.updated_at)
        )

        # Apply pagination
        conversations = query.limit(limit).offset(offset).all()

        # Format response
        result = []
        for conv, msg_count in conversations:
            conv_dict = {
                "id": conv.id,
                "title": conv.title,
                "user_id": conv.user_id,
                "project_id": conv.project_id,
                "is_pinned": conv.is_pinned,
                "is_archived": conv.is_archived,
                "tags": conv.tags or [],
                "created_at": conv.created_at,
                "updated_at": conv.updated_at,
                "message_count": msg_count
            }
            result.append(ConversationResponse(**conv_dict))

        return result

    except Exception as e:
        logger.exception("Error fetching conversations")
        raise HTTPException(status_code=500, detail="Error fetching conversations")


@router.get("/{conversation_id}", response_model=ConversationDetailResponse)
async def get_conversation(
    conversation_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Get a specific conversation with all its messages (only if owned by current user)
    """
    try:
        get_conv_q = db.query(Conversation).filter(
            Conversation.id == conversation_id,
            Conversation.user_id == current_user.id  # Enforce user isolation
        )
        get_conv_q = apply_org_filter(get_conv_q, Conversation, ctx.org_id)
        conversation = get_conv_q.first()

        if not conversation:
            raise HTTPException(status_code=404, detail="Conversation not found")

        # Get messages ordered by creation time
        messages = db.query(Message).filter(
            Message.conversation_id == conversation_id
        ).order_by(Message.created_at).all()

        # Format response
        conv_dict = {
            "id": conversation.id,
            "title": conversation.title,
            "user_id": conversation.user_id,
            "project_id": conversation.project_id,
            "is_pinned": conversation.is_pinned,
            "is_archived": conversation.is_archived,
            "tags": conversation.tags or [],
            "created_at": conversation.created_at,
            "updated_at": conversation.updated_at,
            "message_count": len(messages),
            "messages": [MessageResponse.from_orm(msg) for msg in messages]
        }

        return ConversationDetailResponse(**conv_dict)

    except HTTPException:
        raise
    except Exception as e:
        logger.exception(f"Error fetching conversation {conversation_id}")
        raise HTTPException(status_code=500, detail="Error fetching conversation")


@router.post("/", response_model=ConversationDetailResponse)
async def create_conversation(
    conversation_data: ConversationCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Create a new conversation with optional initial messages for the current user
    """
    try:
        # Auto-generate title if it's "New Conversation" and we have messages
        title = conversation_data.title
        if title == "New Conversation" and conversation_data.messages:
            # Find first user message
            first_user_msg = next(
                (msg for msg in conversation_data.messages if msg.role == "user"),
                None
            )
            if first_user_msg:
                title = generate_title(first_user_msg.content)

        # Validate project ownership if a project_id was supplied.
        if conversation_data.project_id is not None:
            from app.models.sqlalchemy_models import Project
            project_q = db.query(Project).filter(
                Project.id == conversation_data.project_id,
                Project.user_id == current_user.id,
            )
            project_q = apply_org_filter(project_q, Project, ctx.org_id)
            if not project_q.first():
                raise HTTPException(status_code=404, detail="Project not found")

        # Create conversation for current user
        conversation = Conversation(
            title=title,
            user_id=current_user.id,  # Use authenticated user's ID
            organization_id=ctx.org_id,
            project_id=conversation_data.project_id,
            tags=[]
        )
        db.add(conversation)
        db.flush()  # Get the ID without committing

        # Add messages if provided
        messages = []
        for msg_data in conversation_data.messages:
            message = Message(
                conversation_id=conversation.id,
                organization_id=ctx.org_id,
                role=msg_data.role,
                content=msg_data.content,
                data_summary=msg_data.data_summary,
                error=msg_data.error
            )
            # Phase 1 trust metadata — written defensively so we don't break
            # in environments where the columns haven't been added yet (CPTS
            # shares the schema and can lag this codebase's migrations).
            if msg_data.methodology_callouts is not None and hasattr(
                message, "methodology_callouts"
            ):
                message.methodology_callouts = msg_data.methodology_callouts
            if msg_data.time_window is not None and hasattr(message, "time_window"):
                message.time_window = msg_data.time_window
            if (
                msg_data.confidence_reasoning is not None
                and hasattr(message, "confidence_reasoning")
            ):
                message.confidence_reasoning = msg_data.confidence_reasoning
            db.add(message)
            messages.append(message)

        # Flush messages so DB assigns id/created_at before we read them
        if messages:
            db.flush()
            # db.refresh while still in the transaction reliably loads DB-assigned
            # values (id via RETURNING, created_at via Python-side default).
            # Must happen BEFORE commit — db.refresh fails with RLS after commit.
            for msg in messages:
                db.refresh(msg)

        log_audit(db, ctx.org_id, current_user.id, ACTION_CREATE, "Conversation",
                  resource_id=str(conversation.id), ip_address=get_client_ip(request))

        # Capture values before commit (db.refresh fails with RLS after commit)
        conv_dict = {
            "id": conversation.id,
            "title": conversation.title,
            "user_id": conversation.user_id,
            "project_id": conversation.project_id,
            "is_pinned": conversation.is_pinned,
            "is_archived": conversation.is_archived,
            "tags": conversation.tags or [],
            "created_at": conversation.created_at,
            "updated_at": conversation.updated_at,
            "message_count": len(messages),
            "messages": [MessageResponse.from_orm(msg) for msg in messages]
        }
        db.commit()

        return ConversationDetailResponse(**conv_dict)

    except Exception as e:
        db.rollback()
        logger.exception("Error creating conversation")
        raise HTTPException(status_code=500, detail="Error creating conversation")


@router.patch("/{conversation_id}", response_model=ConversationResponse)
async def update_conversation(
    conversation_id: int,
    update_data: ConversationUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Update conversation metadata (title, pinned status, archived status, tags) for current user
    """
    try:
        update_conv_q = db.query(Conversation).filter(
            Conversation.id == conversation_id,
            Conversation.user_id == current_user.id  # Enforce user isolation
        )
        update_conv_q = apply_org_filter(update_conv_q, Conversation, ctx.org_id)
        conversation = update_conv_q.first()

        if not conversation:
            raise HTTPException(status_code=404, detail="Conversation not found")

        # Update fields if provided
        if update_data.title is not None:
            conversation.title = update_data.title
        if update_data.is_pinned is not None:
            conversation.is_pinned = update_data.is_pinned
        if update_data.is_archived is not None:
            conversation.is_archived = update_data.is_archived
        if update_data.tags is not None:
            conversation.tags = update_data.tags
        if update_data.project_id is not None:
            # project_id == 0 means "move to uncategorized" (set to NULL)
            if update_data.project_id == 0:
                conversation.project_id = None
            else:
                from app.models.sqlalchemy_models import Project
                project_q = db.query(Project).filter(
                    Project.id == update_data.project_id,
                    Project.user_id == current_user.id,
                )
                project_q = apply_org_filter(project_q, Project, ctx.org_id)
                if not project_q.first():
                    raise HTTPException(status_code=404, detail="Project not found")
                conversation.project_id = update_data.project_id

        conversation.updated_at = datetime.now(timezone.utc)

        # Capture values before commit (db.refresh fails with RLS after commit)
        conv_snapshot = {
            "id": conversation.id,
            "title": conversation.title,
            "user_id": conversation.user_id,
            "project_id": conversation.project_id,
            "is_pinned": conversation.is_pinned,
            "is_archived": conversation.is_archived,
            "tags": conversation.tags or [],
            "updated_at": conversation.updated_at,
            "created_at": conversation.created_at,
        }
        db.commit()

        # Get message count
        message_count = db.query(func.count(Message.id)).filter(
            Message.conversation_id == conversation_id
        ).scalar()

        conv_dict = {
            **conv_snapshot,
            "message_count": message_count or 0
        }

        return ConversationResponse(**conv_dict)

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.exception(f"Error updating conversation {conversation_id}")
        raise HTTPException(status_code=500, detail="Error updating conversation")


@router.delete("/{conversation_id}")
async def delete_conversation(
    conversation_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Delete a conversation and all its messages (only if owned by current user)
    """
    try:
        del_conv_q = db.query(Conversation).filter(
            Conversation.id == conversation_id,
            Conversation.user_id == current_user.id  # Enforce user isolation
        )
        del_conv_q = apply_org_filter(del_conv_q, Conversation, ctx.org_id)
        conversation = del_conv_q.first()

        if not conversation:
            raise HTTPException(status_code=404, detail="Conversation not found")

        # Delete conversation (messages will be cascade deleted)
        db.delete(conversation)
        log_audit(db, ctx.org_id, current_user.id, ACTION_DELETE, "Conversation",
                  resource_id=str(conversation_id), ip_address=get_client_ip(request))
        db.commit()

        return {"message": "Conversation deleted successfully"}

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.exception(f"Error deleting conversation {conversation_id}")
        raise HTTPException(status_code=500, detail="Error deleting conversation")


@router.post("/{conversation_id}/messages", response_model=MessageResponse)
async def add_message(
    conversation_id: int,
    message_data: MessageCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Add a new message to an existing conversation (only if owned by current user)
    """
    try:
        # Check if conversation exists and belongs to current user
        msg_conv_q = db.query(Conversation).filter(
            Conversation.id == conversation_id,
            Conversation.user_id == current_user.id  # Enforce user isolation
        )
        msg_conv_q = apply_org_filter(msg_conv_q, Conversation, ctx.org_id)
        conversation = msg_conv_q.first()

        if not conversation:
            raise HTTPException(status_code=404, detail="Conversation not found")

        # Create message
        message = Message(
            conversation_id=conversation_id,
            organization_id=ctx.org_id,
            role=message_data.role,
            content=message_data.content,
            data_summary=message_data.data_summary,
            error=message_data.error
        )
        # Phase 1 trust metadata — written defensively so we don't break in
        # environments where the columns haven't been added yet (CPTS shares
        # the schema and can lag this codebase's migrations).
        if message_data.methodology_callouts is not None and hasattr(
            message, "methodology_callouts"
        ):
            message.methodology_callouts = message_data.methodology_callouts
        if message_data.time_window is not None and hasattr(message, "time_window"):
            message.time_window = message_data.time_window
        if (
            message_data.confidence_reasoning is not None
            and hasattr(message, "confidence_reasoning")
        ):
            message.confidence_reasoning = message_data.confidence_reasoning
        db.add(message)
        db.flush()  # Get the ID without committing

        # Update conversation timestamp
        conversation.updated_at = datetime.now(timezone.utc)

        # Capture values before commit (db.refresh fails with RLS after commit)
        msg_response = MessageResponse.from_orm(message)
        db.commit()

        return msg_response

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.exception(f"Error adding message to conversation {conversation_id}")
        raise HTTPException(status_code=500, detail="Error adding message to conversation")


@router.get("/search/messages")
async def search_messages(
    query: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
    limit: int = Query(20, le=100),
    offset: int = 0,
):
    """
    Search for messages across the current user's non-archived conversations
    using Postgres full-text search.

    Returns results ordered by ts_rank_cd, with `<mark>`-highlighted snippets.
    Empty/whitespace queries return [].
    """
    try:
        # Empty query short-circuit (service also handles this, but avoid the round-trip)
        if not query or not query.strip():
            return []

        rows = search_messages_fts(
            db,
            user_id=current_user.id,
            org_id=ctx.org_id,
            query=query,
            limit=limit,
            offset=offset,
        )

        formatted_results = []
        for row in rows:
            msg_response = MessageResponse(
                id=row["message_id"],
                role=row["role"],
                content=row["content"],
                # FTS service doesn't carry data_summary/error — those aren't
                # part of the search payload and the UI shows the snippet anyway.
                data_summary=None,
                error=False,
                created_at=row["created_at"],
            )
            formatted_results.append({
                "message": msg_response,
                "conversation": {
                    "id": row["conversation_id"],
                    "title": row["conversation_title"],
                },
                "rank": row["rank"],
                "snippet": row["snippet"],
            })

        return formatted_results

    except Exception as e:
        logger.exception("Error searching messages")
        raise HTTPException(status_code=500, detail="Error searching messages")
