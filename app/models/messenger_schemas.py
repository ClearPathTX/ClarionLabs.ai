"""
Pydantic schemas for Messenger Dialer API

Schemas for two-way messaging conversations with leads via Mac Mini iMessage fleet.
"""
from datetime import datetime
from typing import Optional, List
from loguru import logger
from pydantic import BaseModel, ConfigDict, Field, model_validator


# Message schemas
class MessageBase(BaseModel):
    content: str = Field(default="", max_length=5000)
    media_url: Optional[str] = Field(None, max_length=500)

    @model_validator(mode="after")
    def require_content_or_media(self):
        """At least one of content or media_url must be provided."""
        if not self.content.strip() and not self.media_url:
            raise ValueError("Message must have content or an image attachment")
        return self


class MessageCreate(MessageBase):
    """Request to send a new message to a lead"""
    pass


class MessageResponse(BaseModel):
    """A single message in the conversation"""
    id: int
    lead_id: int
    direction: str  # 'inbound' or 'outbound'
    content: str
    media_url: Optional[str] = None
    # Message provider tracking
    message_provider_id: Optional[str] = None  # Message ID from Mac mini
    message_provider: str = 'mac_mini'  # 'mac_mini'
    mac_mini_device_id: Optional[int] = None  # 1-4 for Mac mini device
    mac_mini_phone_number: Optional[str] = None  # Phone number used by Mac mini
    status: str  # pending, sent, delivered, failed, received
    error_message: Optional[str] = None
    from_phone: Optional[str] = None
    to_phone: Optional[str] = None
    sent_by_user_id: Optional[int] = None
    sent_by_user_name: Optional[str] = None
    is_read: bool = False
    read_at: Optional[datetime] = None
    created_at: datetime
    sent_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)

    @model_validator(mode="after")
    def resolve_s3_media_url(self):
        """Convert s3: prefixed keys to fresh presigned URLs on serialization."""
        if self.media_url and self.media_url.startswith("s3:"):
            try:
                from app.services.s3_meta_media import resolve_media_url
                resolved = resolve_media_url(self.media_url)
                if resolved:
                    self.media_url = resolved
                else:
                    logger.warning(f"S3 presigned URL generation returned None for {self.media_url}")
                    self.media_url = None
            except Exception as e:
                logger.warning(f"Failed to resolve S3 media URL {self.media_url}: {e}")
                self.media_url = None
        return self


class MessageListResponse(BaseModel):
    """List of messages for a lead conversation"""
    messages: List[MessageResponse]
    total: int


# Conversation (lead with messages) schemas
class ConversationLead(BaseModel):
    """Lead info for conversation list"""
    id: int
    full_name: Optional[str] = None
    phone_number: str
    facility_name: Optional[str] = None
    dialer_status: Optional[str] = None
    created_at: datetime
    created_time: Optional[datetime] = None  # Meta Ads submission time (more accurate than created_at)
    # Additional fields for Lead Information modal (matches Power Dialer)
    state: Optional[str] = None
    sheet_name: Optional[str] = None
    platform: Optional[str] = None
    campaign_name: Optional[str] = None
    adset_name: Optional[str] = None
    ad_name: Optional[str] = None
    form_name: Optional[str] = None
    form_responses: Optional[dict] = None
    attempts: int = 0
    max_attempts: int = 6
    last_outcome: Optional[str] = None
    last_call_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class ConversationSummary(BaseModel):
    """Summary of a conversation for the list view"""
    lead: ConversationLead
    last_message: Optional[MessageResponse] = None
    last_message_at: Optional[datetime] = None
    unread_count: int = 0
    total_messages: int = 0
    conversation_status: str = "new"  # "new" | "replied" | "no_reply"
    last_outbound_by: Optional[str] = None  # Name of rep who sent last outbound message


class ConversationListResponse(BaseModel):
    """List of all conversations"""
    conversations: List[ConversationSummary]
    total: int


# Stats schemas
class MessengerStats(BaseModel):
    """Statistics for the messenger dashboard"""
    messages_sent_today: int = 0
    replies_received_today: int = 0
    active_conversations: int = 0
    pending_replies: int = 0


# Send message response
class SendMessageResponse(BaseModel):
    """Response after sending a message"""
    success: bool
    message: Optional[MessageResponse] = None
    error: Optional[str] = None
