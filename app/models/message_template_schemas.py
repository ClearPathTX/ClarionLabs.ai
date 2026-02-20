"""
Pydantic schemas for Message Templates API
"""
from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, ConfigDict, Field


class MessageTemplateBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    template_type: Optional[str] = Field(None, max_length=50, description="business_hours, after_hours_weekday, friday_weekend, salesforce_button")
    content: str = Field(..., min_length=1)
    facility_name: Optional[str] = Field(None, max_length=255)
    form_id: Optional[str] = Field(None, max_length=100)
    campaign_id: Optional[str] = Field(None, max_length=100)
    media_url: Optional[str] = Field(None, max_length=500)
    is_active: bool = True
    priority: int = Field(0, ge=0)


class MessageTemplateCreate(MessageTemplateBase):
    pass


class MessageTemplateUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    template_type: Optional[str] = Field(None, max_length=50)
    content: Optional[str] = Field(None, min_length=1)
    facility_name: Optional[str] = None
    form_id: Optional[str] = None
    campaign_id: Optional[str] = None
    media_url: Optional[str] = None
    is_active: Optional[bool] = None
    priority: Optional[int] = Field(None, ge=0)


class MessageTemplateResponse(MessageTemplateBase):
    id: int
    created_at: datetime
    updated_at: Optional[datetime] = None
    created_by: Optional[int] = None
    model_config = ConfigDict(from_attributes=True)


class MessageTemplateListResponse(BaseModel):
    templates: List[MessageTemplateResponse]
    total: int


class SendTestMessageRequest(BaseModel):
    template_id: int
    phone_number: str
    test_data: Optional[dict] = None


class SendTestMessageResponse(BaseModel):
    success: bool
    message_handle: Optional[str] = None
    preview_content: str
    error: Optional[str] = None
