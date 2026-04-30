"""
Device API - Mac Mini Agent Communication Endpoints

These endpoints are called by the Mac Mini agent daemon (mac_mini_agent.py)
running on each Mac Mini device. The agent polls for outbound messages,
pushes inbound messages, reports send results, and sends heartbeats.

Authentication: X-Device-Key header with shared secret.
"""

import logging
import os
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, UploadFile, File
from pydantic import BaseModel
from sqlalchemy import func, or_, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import get_unscoped_session
from app.models.sqlalchemy_models import (
    LeadMessage,
    MacMiniCommand,
    MacMiniDevice as MacMiniDeviceModel,
    MacMiniHealthLog,
    Notification,
    PowerDialerLead,
    User,
)
from app.services.email_service import email_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/device", tags=["Device"])

# --- Authentication ---

DEVICE_API_KEY = os.environ.get("MAC_MINI_DEVICE_API_KEY", settings.SECRET_KEY)


def verify_device_key(x_device_key: str = Header(...)):
    """Verify the shared device API key."""
    if x_device_key != DEVICE_API_KEY:
        raise HTTPException(status_code=401, detail="Invalid device key")
    return x_device_key


# --- Request/Response Models ---

class InboundMessage(BaseModel):
    phone_number: str
    text: str = ""  # Empty for image-only messages
    apple_timestamp: int  # nanoseconds since 2001-01-01
    rowid: int
    media_url: Optional[str] = None  # S3 presigned URL for image attachment


class InboundMessagesRequest(BaseModel):
    device_id: int
    messages: List[InboundMessage]


class InboundMessagesResponse(BaseModel):
    received: int
    duplicates: int


class OutboundMessage(BaseModel):
    message_id: int
    phone_number: str
    content: str
    media_url: Optional[str] = None


class SendResultRequest(BaseModel):
    message_id: int
    success: bool
    provider_id: Optional[str] = None
    error: Optional[str] = None


class HeartbeatRequest(BaseModel):
    device_id: int
    messages_app_running: bool = True
    disk_free_gb: Optional[float] = None


# --- Helper Functions ---

def _normalize_phone(phone: str) -> str:
    """Normalize phone number to E.164 format."""
    cleaned = re.sub(r"[^\d+]", "", phone)
    if not cleaned.startswith("+"):
        if len(cleaned) == 10:
            cleaned = "+1" + cleaned
        elif len(cleaned) == 11 and cleaned.startswith("1"):
            cleaned = "+" + cleaned
    return cleaned


def _send_inbound_notifications(db: Session, messages_info: list):
    """Send email + in-app notifications for new inbound messages."""
    if settings.SMS_SENDING_PAUSED:
        logger.info(f"SMS sending paused — skipping inbound notifications for {len(messages_info)} message(s)")
        return

    domain = getattr(settings, "INBOUND_MESSAGE_NOTIFY_DOMAIN", "clearpathtx.com")
    excluded_emails = {"kyleg@clearpathtx.com", "kevin@clearpathtx.com"}
    # Email is encrypted — fetch active users and filter by domain in Python
    all_active = db.query(User).filter(User.is_active == True).all()
    recipients = [u for u in all_active if u.email and u.email.endswith(f"@{domain}") and u.email.lower() not in excluded_emails]
    if not recipients:
        return

    for msg_info in messages_info:
        lead_name = msg_info["lead_name"]
        lead_phone = msg_info["lead_phone"]
        content = msg_info["content"]
        lead_id = msg_info["lead_id"]
        device_phone = msg_info["device_phone"]

        subject = f"New reply from {lead_name} ({lead_phone})"
        conversation_url = f"{settings.FRONTEND_URL}/messenger/{lead_id}"

        body_html = f"""
        <html>
        <head>
            <style>
                body {{ font-family: Arial, sans-serif; line-height: 1.6; color: #333; }}
                .container {{ max-width: 600px; margin: 0 auto; padding: 20px; }}
                .header {{ background: linear-gradient(135deg, #667eea 0%, #06b6d4 100%);
                          color: white; padding: 20px; border-radius: 8px 8px 0 0; }}
                .content {{ background: #f9fafb; padding: 20px; border-radius: 0 0 8px 8px;
                           border: 1px solid #e5e7eb; }}
                .message-box {{ background: #fff; border-left: 4px solid #06b6d4; padding: 15px;
                               margin: 15px 0; border-radius: 4px; }}
                .btn {{ display: inline-block; background: #667eea; color: white; padding: 12px 24px;
                       text-decoration: none; border-radius: 6px; margin-top: 15px; }}
                .footer {{ margin-top: 20px; font-size: 12px; color: #666; }}
            </style>
        </head>
        <body>
            <div class="container">
                <div class="header">
                    <h2 style="margin: 0;">New Lead Reply</h2>
                </div>
                <div class="content">
                    <p><strong>{lead_name}</strong> ({lead_phone}) replied to {device_phone}:</p>
                    <div class="message-box">
                        <p style="margin: 0;">{content}</p>
                    </div>
                    <a href="{conversation_url}" class="btn">View Conversation</a>
                    <div class="footer">
                        <p>ClarionLabs.AI Messaging</p>
                    </div>
                </div>
            </div>
        </body>
        </html>
        """

        for user in recipients:
            try:
                notification = Notification(
                    user_id=user.id,
                    title=f"New reply from {lead_name}",
                    message=f"{lead_name} ({lead_phone}): {content[:100]}",
                    notification_type="lead_reply",
                    severity="info",
                    extra_data={
                        "lead_id": lead_id,
                        "lead_phone": lead_phone,
                        "device_phone": device_phone,
                        "conversation_url": f"/messenger/{lead_id}",
                    },
                )
                db.add(notification)

                email_service.send_email(
                    to_email=user.email,
                    subject=subject,
                    body_html=body_html,
                    body_text=f"{lead_name} ({lead_phone}) replied: {content}\n\nView: {conversation_url}",
                )
            except Exception as e:
                logger.error(f"Failed to notify user_id={user.id} about lead {lead_id}: {e}")

        try:
            db.commit()
        except Exception as e:
            logger.error(f"Failed to commit notifications: {e}")
            db.rollback()


# --- Endpoints ---

@router.post("/inbound-messages", response_model=InboundMessagesResponse)
def receive_inbound_messages(
    payload: InboundMessagesRequest,
    _key: str = Depends(verify_device_key),
):
    """
    Receive inbound messages pushed by a Mac Mini agent.

    The agent reads chat.db on the Mac Mini and posts new inbound
    messages here. Deduplication is done by (phone + timestamp within 5s).
    """
    db = get_unscoped_session()
    try:
        device_id = payload.device_id
        received = 0
        duplicates = 0
        new_inbound_info = []

        # Look up device phone number from fleet config
        fleet_manager = None
        device_phone = None
        try:
            from app.services.mac_mini_fleet_service import get_mac_mini_fleet_manager
            fleet_manager = get_mac_mini_fleet_manager()
            device = fleet_manager._devices.get(device_id)
            if device:
                device_phone = device.phone_number
        except Exception:
            logger.warning(f"Could not load fleet manager for device {device_id}")

        apple_epoch = datetime(2001, 1, 1)

        # Deduplicate within the batch itself (same phone + timestamp within 5s)
        # This prevents duplicates when the agent sends the same message in consecutive cycles
        seen_in_batch: set[tuple] = set()

        for msg in payload.messages:
            phone_clean = _normalize_phone(msg.phone_number)
            content = msg.text or ""
            if not phone_clean or (not content and not msg.media_url):
                continue

            # Convert Apple timestamp to datetime
            message_date = apple_epoch + timedelta(
                seconds=msg.apple_timestamp / 1_000_000_000
            )

            # Deduplicate within this batch (catches same message sent in consecutive agent cycles)
            batch_key = (phone_clean, round(msg.apple_timestamp / 1_000_000_000))
            if batch_key in seen_in_batch:
                duplicates += 1
                continue
            seen_in_batch.add(batch_key)

            # Find lead by phone hash
            from app.core.pii_encryption import compute_pii_hash
            phone_hash = compute_pii_hash(phone_clean, "phone")
            raw_hash = compute_pii_hash(msg.phone_number, "phone")
            lead = (
                db.query(PowerDialerLead)
                .filter(
                    or_(
                        PowerDialerLead.phone_number_hash == phone_hash,
                        PowerDialerLead.phone_raw_hash == raw_hash,
                    )
                )
                .order_by(PowerDialerLead.created_at.desc())
                .first()
            )

            if not lead:
                from app.core.pii_masking import mask_phone
                logger.warning(f"No lead found for phone {mask_phone(msg.phone_number)}")
                continue

            # Deduplication: check for existing message within 5s window
            existing = (
                db.query(LeadMessage)
                .filter(
                    LeadMessage.lead_id == lead.id,
                    LeadMessage.from_phone == phone_clean,
                    LeadMessage.direction == "inbound",
                    LeadMessage.created_at >= message_date - timedelta(seconds=5),
                    LeadMessage.created_at <= message_date + timedelta(seconds=5),
                )
                .first()
            )

            if existing:
                duplicates += 1
                continue

            new_message = LeadMessage(
                lead_id=lead.id,
                organization_id=lead.organization_id,
                direction="inbound",
                content=content,
                media_url=msg.media_url if msg.media_url else None,
                message_provider="mac_mini",
                message_provider_id=f"mac_mini_{device_id}_{msg.rowid}",
                mac_mini_device_id=device_id,
                mac_mini_phone_number=device_phone,
                status="received",
                from_phone=phone_clean,
                to_phone=device_phone,
                created_at=message_date,
                is_read=False,
            )
            db.add(new_message)
            received += 1

            display_content = content if content else "[Image attachment]"
            new_inbound_info.append({
                "lead_id": lead.id,
                "lead_name": getattr(lead, "full_name", None) or "Unknown",
                "lead_phone": phone_clean,
                "content": display_content,
                "device_phone": device_phone or f"device-{device_id}",
                "device_id": device_id,
            })

        if received > 0:
            db.commit()

        # Send notifications for new messages
        if new_inbound_info:
            try:
                _send_inbound_notifications(db, new_inbound_info)
            except Exception as e:
                logger.error(f"Failed to send inbound notifications: {e}", exc_info=True)

        if received > 0:
            logger.info(f"Device {device_id}: received {received} new inbound messages, {duplicates} duplicates")

        return InboundMessagesResponse(received=received, duplicates=duplicates)

    except Exception as e:
        logger.error(f"Error processing inbound messages from device {payload.device_id}: {e}", exc_info=True)
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        db.close()


@router.get("/outbound-queue/{device_id}", response_model=List[OutboundMessage])
def get_outbound_queue(
    device_id: int,
    _key: str = Depends(verify_device_key),
):
    """
    Return queued outbound messages for a specific device.

    The Mac Mini agent polls this endpoint to pick up messages
    that need to be sent via AppleScript.
    """
    if settings.SMS_SENDING_PAUSED:
        return []

    db = get_unscoped_session()
    try:
        # Check how many NEW leads this device has contacted in the last 24 hours.
        # A "new lead" = a lead receiving their very first sent outbound message.
        # Old leads and leads that have replied back are always unlimited.
        NEW_LEAD_DAILY_LIMIT = 50
        cutoff_24h = datetime.now(timezone.utc) - timedelta(hours=24)

        new_leads_today = db.execute(text("""
            SELECT COUNT(DISTINCT lm.lead_id)
            FROM lead_messages lm
            WHERE lm.mac_mini_device_id = :device_id
            AND lm.direction = 'outbound'
            AND lm.status = 'sent'
            AND lm.sent_at >= :cutoff
            AND NOT EXISTS (
                SELECT 1 FROM lead_messages lm2
                WHERE lm2.lead_id = lm.lead_id
                AND lm2.direction = 'outbound'
                AND lm2.status = 'sent'
                AND lm2.id < lm.id
            )
        """), {"device_id": device_id, "cutoff": cutoff_24h}).scalar() or 0

        device_at_new_lead_limit = new_leads_today >= NEW_LEAD_DAILY_LIMIT

        if device_at_new_lead_limit:
            logger.info(f"Device {device_id} has reached {NEW_LEAD_DAILY_LIMIT} new lead contacts in 24h — skipping first-contact messages")

        queued = (
            db.query(LeadMessage)
            .filter(
                LeadMessage.status == "queued",
                LeadMessage.mac_mini_device_id == device_id,
                LeadMessage.direction == "outbound",
            )
            .order_by(LeadMessage.created_at.asc())
            .limit(10)
            .all()
        )

        results = []
        for msg in queued:
            # If device hit the daily new-lead limit, skip first-contact messages.
            # A message is "first contact" if the lead has no prior sent outbound messages.
            if device_at_new_lead_limit:
                prior_sent = db.query(func.count(LeadMessage.id)).filter(
                    LeadMessage.lead_id == msg.lead_id,
                    LeadMessage.direction == "outbound",
                    LeadMessage.status == "sent",
                ).scalar() or 0
                if prior_sent == 0:
                    continue  # New lead — hold until 24h window resets

            phone = msg.to_phone
            if not phone:
                # Try to get phone from lead
                lead = db.query(PowerDialerLead).filter(
                    PowerDialerLead.id == msg.lead_id
                ).first()
                phone = lead.phone_number if lead else None

            if phone:
                # Resolve s3: keys to presigned URLs for the agent to download
                resolved_url = None
                if msg.media_url:
                    from app.services.s3_meta_media import resolve_media_url
                    resolved_url = resolve_media_url(msg.media_url)
                    if not resolved_url:
                        logger.warning(f"Failed to resolve media_url for message {msg.id}: {msg.media_url}")

                results.append(OutboundMessage(
                    message_id=msg.id,
                    phone_number=phone,
                    content=msg.content or "",
                    media_url=resolved_url,
                ))

        return results

    except Exception as e:
        logger.error(f"Error fetching outbound queue for device {device_id}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        db.close()


@router.post("/send-result")
def report_send_result(
    payload: SendResultRequest,
    _key: str = Depends(verify_device_key),
):
    """
    Report the result of sending a message via AppleScript.

    The Mac Mini agent calls this after attempting to send each
    queued message, reporting success or failure.
    """
    db = get_unscoped_session()
    try:
        msg = db.query(LeadMessage).filter(LeadMessage.id == payload.message_id).first()
        if not msg:
            raise HTTPException(status_code=404, detail="Message not found")

        if payload.success:
            msg.status = "sent"
            msg.sent_at = datetime.now(timezone.utc)
            if payload.provider_id:
                msg.message_provider_id = payload.provider_id
            logger.info(f"Message {payload.message_id} sent successfully by device {msg.mac_mini_device_id}")
        else:
            msg.status = "failed"
            msg.error_message = payload.error or "AppleScript execution failed"
            logger.warning(f"Message {payload.message_id} failed on device {msg.mac_mini_device_id}: {payload.error}")

            # Reset welcome_message_sent_at on the lead so the catchup beat task
            # will re-queue the welcome via a different (healthy) device.
            if msg.lead_id:
                lead = db.query(PowerDialerLead).filter(
                    PowerDialerLead.id == msg.lead_id
                ).first()
                if lead and lead.welcome_message_status in ("queued", "failed", None):
                    lead.welcome_message_sent_at = None
                    lead.welcome_message_status = None
                    logger.info(
                        f"Reset welcome_message_sent_at for lead {msg.lead_id} "
                        f"after device {msg.mac_mini_device_id} failure — will retry via catchup"
                    )

        db.commit()
        return {"status": "ok"}

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error reporting send result for message {payload.message_id}: {e}", exc_info=True)
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        db.close()


@router.post("/heartbeat")
def device_heartbeat(
    payload: HeartbeatRequest,
    _key: str = Depends(verify_device_key),
):
    """
    Receive heartbeat from a Mac Mini agent.

    Updates device health status. The health_check_fleet Celery task
    checks last_health_check timestamps to determine if a device is healthy.
    """
    db = get_unscoped_session()
    try:
        # Update MacMiniDevice record
        device = (
            db.query(MacMiniDeviceModel)
            .filter(MacMiniDeviceModel.id == payload.device_id)
            .first()
        )

        if device:
            device.is_healthy = payload.messages_app_running
            device.last_health_check = datetime.now(timezone.utc)
            device.updated_at = datetime.now(timezone.utc)

        # Log heartbeat
        health_log = MacMiniHealthLog(
            device_id=payload.device_id,
            check_type="heartbeat",
            status="success" if payload.messages_app_running else "degraded",
            response_time_ms=0,
            checked_at=datetime.now(timezone.utc),
        )
        db.add(health_log)
        db.commit()

        # Also update in-memory fleet manager device health
        try:
            from app.services.mac_mini_fleet_service import get_mac_mini_fleet_manager
            fleet = get_mac_mini_fleet_manager()
            mem_device = fleet._devices.get(payload.device_id)
            if mem_device:
                mem_device.is_healthy = payload.messages_app_running
                mem_device.last_health_check = datetime.now(timezone.utc)
        except Exception:
            pass  # Fleet manager may not be initialized in all contexts

        return {"status": "ok", "device_id": payload.device_id}

    except Exception as e:
        logger.error(f"Error processing heartbeat from device {payload.device_id}: {e}", exc_info=True)
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        db.close()


# --- Admin: Debug lead welcome status ---

@router.get("/admin/lead-debug")
def admin_lead_debug(
    hours: int = 48,
    trigger: bool = False,
    _key: str = Depends(verify_device_key),
):
    """
    Return counts of PowerDialerLeads by welcome_message_status for the last N hours.
    Pass trigger=true to immediately queue send_welcome_message for all NULL leads.
    """
    from sqlalchemy import func as sqlfunc
    db = get_unscoped_session()
    try:
        cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=hours)

        total = db.query(sqlfunc.count(PowerDialerLead.id)).filter(
            PowerDialerLead.created_at >= cutoff,
        ).scalar() or 0

        null_leads = db.query(PowerDialerLead).filter(
            PowerDialerLead.created_at >= cutoff,
            PowerDialerLead.welcome_message_sent_at.is_(None),
        ).all()

        by_status = db.execute(
            text("""
                SELECT welcome_message_status, COUNT(*) as cnt
                FROM power_dialer_leads
                WHERE created_at >= :cutoff
                GROUP BY welcome_message_status
                ORDER BY cnt DESC
            """),
            {"cutoff": cutoff},
        ).fetchall()

        triggered = 0
        sample_lead = None
        if trigger and null_leads:
            from app.workers.mac_mini_polling_tasks import send_welcome_message, get_welcome_message
            from app.services.mac_mini_fleet_service import get_mac_mini_fleet_manager
            sample_lead = null_leads[0]
            # First attempt: directly create the LeadMessage in this process to
            # bypass the Celery worker and confirm the DB/fleet path works.
            try:
                from app.services.location_service import LocationService
                phone = sample_lead.phone_number
                state = LocationService.extract_state_from_phone(phone) if phone else None
                lead_location = None
                if state:
                    coords = LocationService.STATE_COORDINATES.get(state)
                    if coords:
                        from app.services.location_service import LeadLocation
                        lead_location = LeadLocation(state=state, latitude=coords[0], longitude=coords[1], confidence=0.8, source="phone_number")
                first_name = (sample_lead.full_name or "").split()[0] if sample_lead.full_name else ""
                message, _ = get_welcome_message(
                    facility_name=sample_lead.facility_name or "our facility",
                    first_name=first_name,
                    organization_id=str(sample_lead.organization_id),
                    db=db,
                )
                fleet = get_mac_mini_fleet_manager()
                selected = fleet.select_device(lead_location=lead_location)
                test_msg = LeadMessage(
                    lead_id=sample_lead.id,
                    organization_id=str(sample_lead.organization_id),
                    direction='outbound',
                    content=message,
                    message_provider='mac_mini',
                    mac_mini_device_id=selected['device_id'],
                    mac_mini_phone_number=selected['from_phone'],
                    status='queued',
                    routing_type=selected.get('routing_type'),
                    routing_state=selected.get('device_state'),
                )
                db.add(test_msg)
                sample_lead.welcome_message_sent_at = datetime.now(timezone.utc).replace(tzinfo=None)
                sample_lead.welcome_message_status = 'queued'
                db.commit()
                triggered = 1
            except Exception as e:
                logger.error(f"Direct LeadMessage creation failed for lead {sample_lead.id}: {e}", exc_info=True)
                return {
                    "error": str(e),
                    "lead_id": sample_lead.id,
                    "hours_back": hours,
                    "total_leads": total,
                    "null_welcome_timestamp": len(null_leads),
                }

        return {
            "hours_back": hours,
            "cutoff_utc": cutoff.isoformat(),
            "total_leads": total,
            "null_welcome_timestamp": len(null_leads),
            "by_status": [{"status": r[0], "count": r[1]} for r in by_status],
            "triggered": triggered,
        }
    finally:
        db.close()


# --- Admin: Deactivate a device and reassign its queued messages ---

@router.post("/admin/deactivate/{device_id}")
def admin_deactivate_device(
    device_id: int,
    _key: str = Depends(verify_device_key),
):
    """
    Permanently deactivate a device (is_active=False, is_healthy=False) and
    re-assign any queued messages destined for it to other active devices.

    Uses the same X-Device-Key auth as other device endpoints.
    """
    db = get_unscoped_session()
    try:
        device = db.query(MacMiniDeviceModel).filter(MacMiniDeviceModel.id == device_id).first()
        if not device:
            raise HTTPException(status_code=404, detail=f"Device {device_id} not found")

        device.is_active = False
        device.is_healthy = False
        device.updated_at = datetime.now(timezone.utc)

        # Reset welcome_message_sent_at for leads with queued OR recently failed
        # messages on this device so catchup_welcome_messages re-queues via a
        # healthy device.
        stuck_messages = (
            db.query(LeadMessage)
            .filter(
                LeadMessage.mac_mini_device_id == device_id,
                LeadMessage.status.in_(["queued", "failed"]),
            )
            .all()
        )
        reassigned = 0
        for msg in stuck_messages:
            msg.status = "failed"
            msg.error_message = f"Device {device_id} deactivated"
            if msg.lead_id:
                lead = db.query(PowerDialerLead).filter(
                    PowerDialerLead.id == msg.lead_id
                ).first()
                if lead and lead.welcome_message_status in ("queued", "failed", None):
                    lead.welcome_message_sent_at = None
                    lead.welcome_message_status = None
                    reassigned += 1

        db.commit()

        # Update in-memory fleet manager
        try:
            from app.services.mac_mini_fleet_service import get_mac_mini_fleet_manager
            fleet = get_mac_mini_fleet_manager()
            mem_device = fleet._devices.get(device_id)
            if mem_device:
                mem_device.is_healthy = False
        except Exception:
            pass

        logger.info(
            f"Device {device_id} deactivated. {len(stuck_messages)} stuck messages reset; "
            f"{reassigned} lead welcome timestamps cleared for retry."
        )
        return {
            "status": "ok",
            "device_id": device_id,
            "stuck_messages_reset": len(stuck_messages),
            "leads_reset_for_retry": reassigned,
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deactivating device {device_id}: {e}", exc_info=True)
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        db.close()


# --- Remote Command System ---

ALLOWED_COMMAND_TYPES = {"restart_messages_app", "reboot", "run_diagnostic"}


class CreateCommandRequest(BaseModel):
    device_id: int
    command_type: str
    payload: Optional[dict] = None


class CommandOut(BaseModel):
    id: int
    command_type: str
    payload: Optional[dict] = None


class CommandResultRequest(BaseModel):
    command_id: int
    success: bool
    result: Optional[dict] = None
    error: Optional[str] = None


@router.post("/commands")
def create_command(
    payload: CreateCommandRequest,
    _key: str = Depends(verify_device_key),
):
    """
    Create a remote command for a Mac Mini device.

    Supported command_type values: restart_messages_app, reboot, run_diagnostic.
    The target device's agent will pick this up on its next poll cycle (~15s).
    """
    if payload.command_type not in ALLOWED_COMMAND_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid command_type. Allowed: {', '.join(sorted(ALLOWED_COMMAND_TYPES))}",
        )

    db = get_unscoped_session()
    try:
        cmd = MacMiniCommand(
            device_id=payload.device_id,
            command_type=payload.command_type,
            payload=payload.payload,
            status="pending",
        )
        db.add(cmd)
        db.commit()
        db.refresh(cmd)

        logger.info(f"Created command {cmd.id}: {payload.command_type} for device {payload.device_id}")
        return {"status": "ok", "command_id": cmd.id, "device_id": payload.device_id, "command_type": payload.command_type}

    except Exception as e:
        logger.error(f"Error creating command for device {payload.device_id}: {e}", exc_info=True)
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        db.close()


@router.get("/commands/{device_id}", response_model=List[CommandOut])
def poll_commands(
    device_id: int,
    _key: str = Depends(verify_device_key),
):
    """
    Poll for pending commands for a specific device.

    The Mac Mini agent calls this each cycle. Returned commands are
    marked as 'executing' so they aren't picked up again.
    """
    db = get_unscoped_session()
    try:
        pending = (
            db.query(MacMiniCommand)
            .filter(
                MacMiniCommand.device_id == device_id,
                MacMiniCommand.status == "pending",
            )
            .order_by(MacMiniCommand.created_at.asc())
            .limit(5)
            .all()
        )

        results = []
        for cmd in pending:
            cmd.status = "executing"
            cmd.started_at = datetime.now(timezone.utc)
            results.append(CommandOut(
                id=cmd.id,
                command_type=cmd.command_type,
                payload=cmd.payload,
            ))

        if pending:
            db.commit()
            logger.info(f"Device {device_id} picked up {len(results)} commands")

        return results

    except Exception as e:
        logger.error(f"Error polling commands for device {device_id}: {e}", exc_info=True)
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        db.close()


@router.post("/command-result")
def report_command_result(
    payload: CommandResultRequest,
    _key: str = Depends(verify_device_key),
):
    """
    Report the result of executing a remote command.

    If a restart_messages_app command succeeds, the device is
    automatically re-enabled (is_healthy=True, is_active=True).
    """
    db = get_unscoped_session()
    try:
        cmd = db.query(MacMiniCommand).filter(MacMiniCommand.id == payload.command_id).first()
        if not cmd:
            raise HTTPException(status_code=404, detail="Command not found")

        now = datetime.now(timezone.utc)
        if payload.success:
            cmd.status = "completed"
            cmd.result = payload.result
            logger.info(f"Command {cmd.id} ({cmd.command_type}) completed on device {cmd.device_id}")

            # Auto re-enable device after successful restart
            if cmd.command_type == "restart_messages_app":
                device = db.query(MacMiniDeviceModel).filter(MacMiniDeviceModel.id == cmd.device_id).first()
                if device:
                    device.is_healthy = True
                    device.is_active = True
                    device.updated_at = now
                    logger.info(f"Device {cmd.device_id} re-enabled after successful Messages.app restart")
        else:
            cmd.status = "failed"
            cmd.error_message = payload.error
            logger.warning(f"Command {cmd.id} ({cmd.command_type}) failed on device {cmd.device_id}: {payload.error}")

        cmd.completed_at = now
        db.commit()
        return {"status": "ok", "command_id": cmd.id}

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error reporting command result for {payload.command_id}: {e}", exc_info=True)
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        db.close()


# --- Inbound Image Upload ---

ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/gif", "image/webp", "image/heic"}
MAX_IMAGE_SIZE = 10 * 1024 * 1024  # 10 MB


@router.post("/upload-inbound-image")
async def upload_inbound_image(
    file: UploadFile = File(...),
    _key: str = Depends(verify_device_key),
):
    """
    Upload an inbound image attachment from a Mac Mini agent.

    The agent reads image attachments from chat.db and uploads them here
    so they can be stored in S3 and displayed in the SMS inbox.
    HEIC/HEIF images are converted to JPEG server-side since browsers can't display them.
    """
    if file.content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type: {file.content_type}",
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

    file_key = f"sms-media/inbound/{uuid.uuid4().hex}.{ext}"

    try:
        from app.services.s3_meta_media import get_s3_client, S3_META_ADS_BUCKET

        s3 = get_s3_client()
        s3.put_object(
            Bucket=S3_META_ADS_BUCKET,
            Key=file_key,
            Body=contents,
            ContentType=content_type,
        )

        logger.info(f"Uploaded inbound image: {file_key} ({len(contents)} bytes)")

        # Return s3: prefixed key for DB storage (never expires)
        return {
            "success": True,
            "media_url": f"s3:{file_key}",
            "s3_key": file_key,
        }

    except Exception as e:
        logger.error(f"Failed to upload inbound image to S3: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Upload failed: {str(e)}")
