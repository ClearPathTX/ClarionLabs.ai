"""
Data factories for tenant isolation tests.

Each factory creates a model instance stamped with the given organization_id,
making it easy to set up cross-org scenarios.
"""
from datetime import datetime
from sqlalchemy.orm import Session

from app.models.sqlalchemy_models import (
    Conversation,
    Message,
    Notification,
    MessageTemplate,
    LLMTokenUsage,
)
from app.models.activity_models import SecurityEvent


def make_conversation(
    db: Session,
    *,
    organization_id: str,
    user_id: int,
    title: str = "Test Conversation",
) -> Conversation:
    conv = Conversation(
        organization_id=organization_id,
        user_id=user_id,
        title=title,
    )
    db.add(conv)
    db.flush()
    return conv


def make_message(
    db: Session,
    *,
    organization_id: str,
    conversation_id: int,
    role: str = "user",
    content: str = "hello",
) -> Message:
    msg = Message(
        organization_id=organization_id,
        conversation_id=conversation_id,
        role=role,
        content=content,
    )
    db.add(msg)
    db.flush()
    return msg


def make_notification(
    db: Session,
    *,
    organization_id: str,
    user_id: int,
    title: str = "Test Alert",
    message: str = "Something happened",
    notification_type: str = "system",
) -> Notification:
    notif = Notification(
        organization_id=organization_id,
        user_id=user_id,
        title=title,
        message=message,
        notification_type=notification_type,
    )
    db.add(notif)
    db.flush()
    return notif


def make_message_template(
    db: Session,
    *,
    organization_id: str,
    name: str = "Welcome Template",
    content: str = "Hi {{first_name}}",
) -> MessageTemplate:
    tmpl = MessageTemplate(
        organization_id=organization_id,
        name=name,
        content=content,
        is_active=True,
        priority=0,
    )
    db.add(tmpl)
    db.flush()
    return tmpl


def make_token_usage(
    db: Session,
    *,
    organization_id: str,
    user_id: int,
    endpoint: str = "/test/endpoint",
    model: str = "claude-sonnet-4-5-20250929",
    input_tokens: int = 100,
    output_tokens: int = 50,
) -> LLMTokenUsage:
    usage = LLMTokenUsage(
        organization_id=organization_id,
        user_id=user_id,
        endpoint=endpoint,
        model=model,
        call_type="non_streaming",
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=input_tokens + output_tokens,
        input_cost_cents=1,
        output_cost_cents=1,
        total_cost_cents=2,
        input_price_per_mtok_cents=300,
        output_price_per_mtok_cents=1500,
        error=False,
    )
    db.add(usage)
    db.flush()
    return usage


def make_security_event(
    db: Session,
    *,
    organization_id: str,
    event_type: str = "suspicious_activity",
    severity: str = "medium",
    ip_address: str = "10.0.0.1",
    user_id: int | None = None,
    description: str = "Test security event",
) -> SecurityEvent:
    evt = SecurityEvent(
        organization_id=organization_id,
        user_id=user_id,
        event_type=event_type,
        severity=severity,
        ip_address=ip_address,
        description=description,
    )
    db.add(evt)
    db.flush()
    return evt
