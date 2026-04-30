"""
SES bounce/complaint webhook.

Receives SNS HTTP notifications from a topic that SES publishes Bounce and
Complaint events to. Each notification is verified for authenticity, recorded
in `email_delivery_events`, and (for permanent bounces and any complaint) the
recipient is added to `email_suppressions` so future sends short-circuit.

AWS-side wiring (one-time setup, handled outside the codebase):
  1. Create an SNS topic in the same region as SES (us-east-2).
  2. Subscribe an HTTPS endpoint pointing at /webhooks/ses on this service.
     SES will POST a SubscriptionConfirmation; this route auto-confirms by
     GETing the SubscribeURL.
  3. Configure a SES Configuration Set with event destinations of type
     `Bounce` and `Complaint` pointing at the topic.
  4. Tag outbound mail with the configuration set via the
     `X-SES-CONFIGURATION-SET` SMTP header (see EmailService.send_email).

Security: every incoming POST has its signature verified against the AWS
SNS signing certificate (RSA over the canonical message string). Without
this, anyone reaching the endpoint could fake bounce events and add real
addresses to the suppression list.
"""
from __future__ import annotations

import json
from typing import List, Optional
from uuid import uuid4

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from loguru import logger
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import get_db
from app.models.sqlalchemy_models import EmailDeliveryEvent
from app.services.email_suppression import add_suppression
from app.services.sns_signature import (
    SignatureError,
    _require_aws_sns_host,
    verify_sns_message,
)

router = APIRouter(prefix="/webhooks/ses", tags=["Webhooks - SES"])


@router.post("")
async def ses_webhook(request: Request, db: Session = Depends(get_db)):
    """Receive an SNS notification from the SES bounce/complaint topic."""
    raw = await request.body()
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as e:
        logger.warning(f"SES webhook: rejected non-JSON body ({e})")
        raise HTTPException(status_code=400, detail="Invalid JSON body")

    # 1. Verify SNS signature. Bypassed only when the operator explicitly
    #    sets AWS_SES_SIGNATURE_VERIFY_ENABLED=false (tests / local).
    if settings.AWS_SES_SIGNATURE_VERIFY_ENABLED:
        try:
            verify_sns_message(payload)
        except SignatureError as e:
            logger.warning(f"SES webhook: rejected unsigned/invalid message ({e})")
            raise HTTPException(status_code=403, detail="Invalid SNS signature")

    msg_type = payload.get("Type")

    # 2. Handle subscription handshake. SNS POSTs this once when the topic is
    #    first subscribed; the URL stays valid for ~3 days.
    if msg_type == "SubscriptionConfirmation":
        subscribe_url = payload.get("SubscribeURL")
        if not subscribe_url:
            raise HTTPException(status_code=400, detail="Missing SubscribeURL")
        try:
            _require_aws_sns_host(subscribe_url)
        except SignatureError as e:
            raise HTTPException(status_code=403, detail=str(e))
        try:
            httpx.get(subscribe_url, timeout=10).raise_for_status()
        except httpx.HTTPError as e:
            logger.error(f"SES webhook: failed to confirm SNS subscription: {e}")
            raise HTTPException(status_code=502, detail="SNS subscribe call failed")
        logger.info(f"SES webhook: confirmed SNS subscription {payload.get('TopicArn')}")
        return {"confirmed": True}

    if msg_type == "UnsubscribeConfirmation":
        # Don't auto-resubscribe — surface the event in logs and accept it.
        logger.warning(f"SES webhook: received UnsubscribeConfirmation from {payload.get('TopicArn')}")
        return {"acknowledged": True}

    if msg_type != "Notification":
        raise HTTPException(status_code=400, detail=f"Unsupported Type: {msg_type}")

    # 3. Idempotency: SNS retries on non-2xx responses. Dedupe on MessageId.
    sns_message_id = payload.get("MessageId")
    if not sns_message_id:
        raise HTTPException(status_code=400, detail="Missing MessageId")
    existing = db.query(EmailDeliveryEvent).filter_by(sns_message_id=sns_message_id).first()
    if existing:
        return {"deduped": True}

    # 4. The SES event is wrapped as a JSON string inside payload["Message"].
    try:
        inner = json.loads(payload.get("Message") or "{}")
    except json.JSONDecodeError as e:
        logger.warning(f"SES webhook: inner Message is not valid JSON ({e})")
        raise HTTPException(status_code=400, detail="Invalid SES event payload")

    notification_type = inner.get("notificationType")  # "Bounce" | "Complaint" | "Delivery"
    recipients = _extract_recipients(inner, notification_type)

    bounce = inner.get("bounce") or {}
    complaint = inner.get("complaint") or {}
    mail = inner.get("mail") or {}
    bounce_type = bounce.get("bounceType")
    bounce_subtype = bounce.get("bounceSubType")
    complaint_feedback_type = complaint.get("complaintFeedbackType")
    original_message_id = mail.get("messageId")

    suppress = _should_suppress(notification_type, bounce_type)
    suppression_reason = "hard_bounce" if notification_type == "Bounce" else "complaint"

    suppressed_count = 0
    for recipient_email in recipients:
        event = EmailDeliveryEvent(
            id=str(uuid4()),
            sns_message_id=sns_message_id,
            event_type=notification_type or "Unknown",
            bounce_type=bounce_type,
            bounce_subtype=bounce_subtype,
            complaint_feedback_type=complaint_feedback_type,
            recipient_email=recipient_email.lower(),
            original_message_id=original_message_id,
            payload=inner,
        )
        db.add(event)
        db.flush()
        if suppress:
            add_suppression(db, recipient_email, suppression_reason, source_event_id=event.id)
            suppressed_count += 1

    db.commit()
    logger.info(
        f"SES webhook: processed {notification_type} for {len(recipients)} recipient(s); "
        f"suppressed {suppressed_count}"
    )
    return {
        "processed": len(recipients),
        "suppressed": suppressed_count,
        "notification_type": notification_type,
    }


def _extract_recipients(inner: dict, notification_type: Optional[str]) -> List[str]:
    """Pull the affected recipient addresses out of an SES event."""
    if notification_type == "Bounce":
        return [r.get("emailAddress") for r in (inner.get("bounce") or {}).get("bouncedRecipients", []) if r.get("emailAddress")]
    if notification_type == "Complaint":
        return [r.get("emailAddress") for r in (inner.get("complaint") or {}).get("complainedRecipients", []) if r.get("emailAddress")]
    # Delivery and other types: fall back to the original mail recipients.
    return [addr for addr in (inner.get("mail") or {}).get("destination", []) if addr]


def _should_suppress(notification_type: Optional[str], bounce_type: Optional[str]) -> bool:
    """Suppression policy: permanent bounces + all complaints. Transient bounces
    are recorded but not suppressed (they're often greylisting / mailbox-full)."""
    if notification_type == "Complaint":
        return True
    if notification_type == "Bounce" and bounce_type == "Permanent":
        return True
    return False
