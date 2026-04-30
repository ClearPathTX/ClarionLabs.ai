"""
Mac Mini Fleet Polling Tasks

Celery tasks for Mac mini iMessage fleet:
- Poll each Mac mini device for incoming messages every 30 seconds
- Health check all devices every 60 seconds
- Update fleet statistics and device status
"""

import asyncio
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import SessionLocal, get_unscoped_session, get_org_scoped_session
from app.models.sqlalchemy_models import (
    LeadMessage,
    Notification,
    PowerDialerLead,
    MacMiniDevice,
    MacMiniHealthLog,
    User,
)
from app.services.email_service import email_service
from app.services.mac_mini_fleet_service import get_mac_mini_fleet_manager
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)

# Eastern timezone for business hours calculation
EASTERN_TZ = ZoneInfo("America/New_York")

# ---------------------------------------------------------------------------
# Time-aware welcome message templates
# ---------------------------------------------------------------------------
TEMPLATE_BUSINESS_HOURS = (
    "Hey, this is {facility_name} — we saw you submitted a form. "
    "A live representative will reach out to you shortly."
)

TEMPLATE_AFTER_HOURS_WEEKDAY = (
    "Hi {first_name}, I'm with {facility_name}. I just saw your form come through "
    "and wanted to reach out.\n\n"
    "We're outside of calling hours right now, but I'll be giving you a call "
    "tomorrow to talk through your options and answer any questions.\n\n"
    "What would be the best time to call you? (Morning, Afternoon, Evening)\n\n"
    "If there's anything you want to share before then, you can text me here anytime \U0001f90d"
)

TEMPLATE_FRIDAY_WEEKEND = (
    "Hi {first_name}, I'm with {facility_name}. I just received your form "
    "and wanted to reach out right away.\n\n"
    "We're outside of office hours for the weekend, but I'll be calling you on "
    "Monday to go over your options and help you figure out next steps.\n\n"
    "What time on Monday would be best for a quick call — morning, afternoon, or evening?\n\n"
    "If there's anything you want to share before then, you can text me here anytime \U0001f90d"
)

# Map template_type values to hardcoded fallback strings
_TEMPLATE_FALLBACKS = {
    "business_hours": TEMPLATE_BUSINESS_HOURS,
    "after_hours_weekday": TEMPLATE_AFTER_HOURS_WEEKDAY,
    "friday_weekend": TEMPLATE_FRIDAY_WEEKEND,
}


def get_welcome_template_type() -> str:
    """
    Determine which welcome template to use based on current Eastern time.

    Returns one of: 'business_hours', 'after_hours_weekday', 'friday_weekend'
    """
    now = datetime.now(EASTERN_TZ)
    weekday = now.weekday()  # 0=Mon, 4=Fri, 5=Sat, 6=Sun
    hour = now.hour

    is_friday_after = (weekday == 4 and hour >= 18)
    is_saturday = (weekday == 5)
    is_sunday = (weekday == 6)

    if is_friday_after or is_saturday or is_sunday:
        return "friday_weekend"
    elif (0 <= weekday <= 4) and (10 <= hour < 18):
        return "business_hours"
    else:
        return "after_hours_weekday"


def get_welcome_message(
    facility_name: str,
    first_name: str = "",
    template_type: str = None,
    organization_id: str = None,
    db: Session = None,
) -> tuple[str, str]:
    """
    Get the welcome message content for a lead.

    Tries to load a matching template from the DB first, falls back to
    hardcoded template strings.

    Args:
        facility_name: Facility name for placeholder substitution
        first_name: Lead first name for placeholder substitution
        template_type: Override template type. If None, auto-detected from current time.
        organization_id: Organization for DB template lookup
        db: Optional DB session for template lookup

    Returns:
        Tuple of (message_content, template_type_used)
    """
    if not template_type:
        template_type = get_welcome_template_type()

    first_name = first_name or ""

    # Try DB template first
    if db and organization_id:
        try:
            from app.models.sqlalchemy_models import MessageTemplate
            db_template = (
                db.query(MessageTemplate)
                .filter(
                    MessageTemplate.template_type == template_type,
                    MessageTemplate.is_active == True,
                    MessageTemplate.organization_id == organization_id,
                )
                .order_by(
                    # Prefer facility-specific templates
                    MessageTemplate.facility_name.isnot(None).desc(),
                    MessageTemplate.priority.desc(),
                )
                .first()
            )
            if db_template:
                content = db_template.content.format(
                    facility_name=facility_name,
                    first_name=first_name,
                )
                logger.info(f"Using DB template '{db_template.name}' (type={template_type})")
                return content, template_type
        except Exception as e:
            logger.warning(f"DB template lookup failed, using fallback: {e}")

    # Fallback to hardcoded templates
    fallback = _TEMPLATE_FALLBACKS.get(template_type, TEMPLATE_BUSINESS_HOURS)
    content = fallback.format(facility_name=facility_name, first_name=first_name)
    logger.info(f"Using hardcoded template (type={template_type})")
    return content, template_type


def run_async(coro):
    """
    Run async coroutine from sync Celery context.

    Args:
        coro: Coroutine to execute

    Returns:
        Result from coroutine
    """
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


def normalize_phone_number(phone: str) -> str:
    """
    Normalize phone number to E.164 format.

    Args:
        phone: Phone number in any format

    Returns:
        Normalized phone number in +1XXXXXXXXXX format
    """
    # Remove non-digit characters except +
    cleaned = re.sub(r"[^\d+]", "", phone)

    # Add country code if missing
    if not cleaned.startswith("+"):
        if len(cleaned) == 10:
            cleaned = "+1" + cleaned
        elif len(cleaned) == 11 and cleaned.startswith("1"):
            cleaned = "+" + cleaned

    return cleaned


@celery_app.task(
    name="app.workers.mac_mini_polling_tasks.poll_incoming_messages",
    time_limit=5 * 60,  # 5 minute hard limit
    soft_time_limit=4 * 60,  # 4 minute soft limit
    expires=40,  # Expire if not run within 40 seconds (polling every 30s)
)
def poll_incoming_messages():
    """
    Poll all Mac mini devices for incoming messages.

    NOTE: As of the ECS Fargate migration, inbound message polling is handled
    by the Mac Mini agent daemon (mac_mini_agent.py) running on each device.
    The agent pushes messages to POST /device/inbound-messages.
    This task is kept registered so Celery Beat doesn't error.
    """
    logger.debug("Inbound message polling handled by Mac Mini agents (POST /device/inbound-messages)")
    return {"status": "handled_by_agent", "polled_at": datetime.utcnow().isoformat()}


def _send_inbound_message_notifications(app_db, new_messages):
    """Send email notifications to @clearpathtx.com users for new inbound messages."""
    domain = settings.INBOUND_MESSAGE_NOTIFY_DOMAIN
    # Email is encrypted — fetch active users and filter by domain in Python
    all_active = app_db.query(User).filter(User.is_active == True).all()
    recipients = [u for u in all_active if u.email and u.email.endswith(f"@{domain}")]

    if not recipients:
        logger.info(f"No active @{domain} users to notify")
        return

    for msg_info in new_messages:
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
                # In-app notification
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
                app_db.add(notification)

                # Email notification
                email_service.send_email(
                    to_email=user.email,
                    subject=subject,
                    body_html=body_html,
                    body_text=f"{lead_name} ({lead_phone}) replied: {content}\n\nView: {conversation_url}",
                )
            except Exception as e:
                logger.error(f"Failed to notify user_id={user.id} about lead {lead_id}: {e}")

        # Commit all in-app notifications
        try:
            app_db.commit()
        except Exception as e:
            logger.error(f"Failed to commit notifications: {e}")
            app_db.rollback()


@celery_app.task(
    name="app.workers.mac_mini_polling_tasks.health_check_fleet",
    time_limit=2 * 60,  # 2 minute hard limit
    soft_time_limit=90,  # 90 second soft limit
    expires=70,  # Expire if not run within 70 seconds (health checks every 60s)
)
def health_check_fleet():
    """
    Health check all Mac mini devices via heartbeat timestamps.

    This task runs every 60 seconds and checks each device's last heartbeat.
    A device is considered healthy if it sent a heartbeat within the last 90 seconds
    (the Mac Mini agent sends heartbeats every ~15 seconds).

    Returns:
        Dict with health check results
    """
    if not settings.MAC_MINI_ENABLED:
        logger.debug("Mac mini fleet disabled, skipping health check")
        return {"status": "disabled", "checked_at": datetime.utcnow().isoformat()}

    logger.info("Starting Mac mini fleet health check (heartbeat-based)")

    fleet = get_mac_mini_fleet_manager()
    app_db = get_unscoped_session()

    try:
        results = []
        healthy_count = 0
        heartbeat_threshold = datetime.now(timezone.utc) - timedelta(seconds=90)

        for device in fleet._devices.values():
            # Check last heartbeat from DB
            last_heartbeat = (
                app_db.query(MacMiniHealthLog)
                .filter(
                    MacMiniHealthLog.device_id == device.device_id,
                    MacMiniHealthLog.check_type == "heartbeat",
                    MacMiniHealthLog.status == "success",
                )
                .order_by(MacMiniHealthLog.checked_at.desc())
                .first()
            )

            is_healthy = (
                last_heartbeat is not None
                and last_heartbeat.checked_at is not None
                and last_heartbeat.checked_at >= heartbeat_threshold
            )

            # Update in-memory device health
            device.is_healthy = is_healthy
            device.last_health_check = datetime.now(timezone.utc)

            # Persist health status to DB
            db_device = app_db.query(MacMiniDevice).filter(MacMiniDevice.id == device.device_id).first()
            if db_device:
                db_device.is_healthy = is_healthy
                db_device.last_health_check = datetime.now(timezone.utc)

            if is_healthy:
                healthy_count += 1

            # Log the check result
            health_log = MacMiniHealthLog(
                device_id=device.device_id,
                check_type="heartbeat_check",
                status="success" if is_healthy else "failed",
                response_time_ms=0,
                error_message=None if is_healthy else "No heartbeat received within 90s",
                checked_at=datetime.now(timezone.utc),
            )
            app_db.add(health_log)

            last_seen = last_heartbeat.checked_at.isoformat() if last_heartbeat and last_heartbeat.checked_at else "never"
            results.append(
                {
                    "device_id": device.device_id,
                    "hostname": device.hostname,
                    "healthy": is_healthy,
                    "last_heartbeat": last_seen,
                }
            )

            logger.info(
                f"Device {device.device_id} ({device.hostname}): "
                f"{'OK' if is_healthy else 'NO HEARTBEAT'} (last seen: {last_seen})"
            )

        app_db.commit()

        logger.info(
            f"Fleet health check complete: {healthy_count}/{len(results)} devices healthy"
        )

        return {
            "status": "success",
            "devices": results,
            "healthy_count": healthy_count,
            "total_devices": len(results),
            "checked_at": datetime.utcnow().isoformat(),
        }

    except Exception as e:
        logger.error(f"Unexpected error in health_check_fleet: {e}", exc_info=True)
        return {
            "status": "error",
            "error": str(e),
            "checked_at": datetime.utcnow().isoformat(),
        }

    finally:
        app_db.close()


@celery_app.task(
    name="app.workers.mac_mini_polling_tasks.cleanup_old_health_logs",
    time_limit=5 * 60,  # 5 minute hard limit
)
def cleanup_old_health_logs(days_to_keep: int = 7):
    """
    Clean up old health check logs.

    This task runs daily and removes health log entries older than
    the specified number of days.

    Args:
        days_to_keep: Number of days of logs to keep (default: 7)

    Returns:
        Dict with cleanup results
    """
    logger.info(f"Cleaning up health logs older than {days_to_keep} days")

    app_db = get_unscoped_session()

    try:
        cutoff_date = datetime.now(timezone.utc) - timedelta(days=days_to_keep)

        deleted_count = (
            app_db.query(MacMiniHealthLog)
            .filter(MacMiniHealthLog.checked_at < cutoff_date)
            .delete()
        )

        app_db.commit()

        logger.info(f"Deleted {deleted_count} old health log entries")

        return {
            "status": "success",
            "deleted_count": deleted_count,
            "cleaned_at": datetime.utcnow().isoformat(),
        }

    except Exception as e:
        logger.error(f"Error cleaning up health logs: {e}", exc_info=True)
        return {
            "status": "error",
            "error": str(e),
            "cleaned_at": datetime.utcnow().isoformat(),
        }

    finally:
        app_db.close()


@celery_app.task(
    name="app.workers.mac_mini_polling_tasks.send_welcome_message",
    time_limit=60,  # 60 second hard limit
    soft_time_limit=45,  # 45 second soft limit
)
def send_welcome_message(
    lead_id: int,
    phone_number: str = None,
    full_name: str = None,
    facility_name: str = None,
    organization_id: str = None,
):
    """
    Celery task to send welcome message to new lead via Mac Mini fleet.

    This task is queued when a new lead is created via Zapier webhook.
    It runs asynchronously in a Celery worker and:
    1. Checks if it's business hours (10 AM - 6 PM)
    2. Builds personalized welcome message
    3. Sends via Mac Mini fleet (geographic routing)
    4. Records message in lead_messages table
    5. Updates lead's welcome_message_sent_at field

    Args:
        lead_id: ID of the lead to message
        phone_number: DEPRECATED — fetched from DB to avoid PII in Redis task queue
        full_name: DEPRECATED — fetched from DB to avoid PII in Redis task queue
        facility_name: DEPRECATED — fetched from DB to avoid PII in Redis task queue
        organization_id: Organization ID for tenant isolation
    """
    if settings.SMS_SENDING_PAUSED:
        logger.info(f"SMS sending paused — skipping welcome message for lead {lead_id}")
        return {"status": "paused", "lead_id": lead_id}

    db = get_unscoped_session()

    try:
        logger.info(f"Processing welcome message for lead {lead_id}")

        # Fetch lead from DB to avoid PII leaking through Redis task serialization
        lead_record = db.query(PowerDialerLead).filter(PowerDialerLead.id == lead_id).first()
        if not lead_record:
            logger.error(f"Lead {lead_id} not found for welcome message")
            return {"status": "error", "lead_id": lead_id, "error": "Lead not found"}

        # Use DB values (decrypted via TypeDecorator) instead of task parameters
        phone_number = lead_record.phone_number
        full_name = lead_record.full_name
        facility_name = lead_record.facility_name or facility_name
        organization_id = organization_id or lead_record.organization_id

        # Detect lead location from phone number for geographic routing
        from app.services.location_service import LocationService, LeadLocation

        state = LocationService.extract_state_from_phone(phone_number)
        lead_location = None
        if state:
            # Get state center coordinates for distance calculation
            coords = LocationService.STATE_COORDINATES.get(state)
            if coords:
                lead_location = LeadLocation(
                    state=state,
                    latitude=coords[0],
                    longitude=coords[1],
                    confidence=0.8,
                    source="phone_number",
                )
                from app.core.pii_masking import mask_phone
                logger.info(f"Detected lead location: {state} from phone {mask_phone(phone_number)}")

        # Extract first name from full name
        first_name = (full_name or "").split()[0] if full_name else ""

        # Select time-aware welcome message
        now_eastern = datetime.now(EASTERN_TZ)
        message, template_type_used = get_welcome_message(
            facility_name=facility_name or "our facility",
            first_name=first_name,
            organization_id=organization_id,
            db=db,
        )

        logger.info(
            f"Sending welcome message to lead {lead_id}: "
            f"Time={now_eastern.strftime('%I:%M %p %Z')}, "
            f"Template={template_type_used}, Message='{message[:80]}...'"
        )

        # Check for conversation pinning (in case welcome message is resent)
        prior_msg = db.query(LeadMessage).filter(
            LeadMessage.lead_id == lead_id,
            LeadMessage.direction == 'outbound',
            LeadMessage.status == 'sent',
            LeadMessage.mac_mini_device_id.isnot(None),
        ).order_by(LeadMessage.created_at.desc()).first()
        pinned_device_id = prior_msg.mac_mini_device_id if prior_msg else None

        # Select device and queue message for Mac Mini agent to pick up
        fleet_manager = get_mac_mini_fleet_manager()
        selected = fleet_manager.select_device(
            lead_location=lead_location,
            pinned_device_id=pinned_device_id,
        )

        # Record queued message in database
        db_message = LeadMessage(
            lead_id=lead_id,
            organization_id=organization_id,
            direction='outbound',
            content=message,
            message_provider='mac_mini',
            mac_mini_device_id=selected['device_id'],
            mac_mini_phone_number=selected['from_phone'],
            to_phone=lead_record.phone_number,
            status='queued',
            routing_type=selected.get('routing_type'),
            routing_state=selected.get('device_state'),
        )
        db.add(db_message)
        db.commit()

        # Update lead's welcome message tracking
        lead = db.query(PowerDialerLead).filter(
            PowerDialerLead.id == lead_id
        ).first()

        if lead:
            lead.welcome_message_sent_at = datetime.utcnow()
            lead.welcome_message_status = 'queued'
            db.commit()

        logger.info(
            f"✅ Welcome message queued for lead {lead_id} ({full_name}) "
            f"→ Device {selected['device_id']}"
        )

        return {
            "status": "queued",
            "lead_id": lead_id,
            "device_id": selected['device_id'],
            "queued_at": datetime.utcnow().isoformat(),
        }

    except Exception as e:
        logger.error(f"❌ Error sending welcome message for lead {lead_id}: {e}", exc_info=True)
        return {
            "status": "error",
            "lead_id": lead_id,
            "error": str(e),
            "failed_at": datetime.utcnow().isoformat(),
        }

    finally:
        db.close()


@celery_app.task(
    name="app.workers.mac_mini_polling_tasks.send_messenger_welcome",
    time_limit=60,
    soft_time_limit=45,
)
def send_messenger_welcome(
    lead_id: int,
    phone_number: str,
    full_name: str = None,
    facility_name: str = None,
    organization_id: str = None,
):
    """
    Celery task to send welcome message to new lead via Facebook Messenger.

    Uses Customer Matching (phone + name) if no PSID is stored on the lead.
    Records message in lead_messages with message_provider='messenger'.
    Stores the returned PSID on the lead for future messaging.

    Args:
        lead_id: ID of the lead to message
        phone_number: Lead phone number (for Customer Matching)
        full_name: Lead name for personalization and Customer Matching
        facility_name: Facility name for personalization
        organization_id: Organization ID for tenant isolation
    """
    from app.services.fb_messenger_service import get_fb_messenger_service

    service = get_fb_messenger_service()
    if not service.is_configured:
        logger.info(f"FB Messenger not configured, skipping welcome for lead {lead_id}")
        return {"status": "skipped", "reason": "not_configured"}

    db = get_unscoped_session()
    try:
        # Resolve organization_id from lead if not provided
        lead = db.query(PowerDialerLead).filter(PowerDialerLead.id == lead_id).first()
        if not lead:
            logger.warning(f"Lead {lead_id} not found for Messenger welcome")
            return {"status": "error", "error": "lead_not_found"}

        if not organization_id and lead:
            organization_id = lead.organization_id

        # Build welcome message using shared template system
        first_name = (full_name or "").split()[0] if full_name else ""
        last_name = " ".join((full_name or "").split()[1:]) if full_name else ""

        message_content, template_type_used = get_welcome_message(
            facility_name=facility_name or "our facility",
            first_name=first_name,
            organization_id=organization_id,
            db=db,
        )

        logger.info(
            f"Sending Messenger welcome to lead {lead_id}: "
            f"Template={template_type_used}, Message='{message_content[:80]}...'"
        )

        # Send via Messenger API
        psid = lead.meta_psid if lead else None

        if psid:
            result = run_async(service.send_message_by_psid(
                psid=psid,
                text=message_content,
                messaging_type="RESPONSE",
                facility_name=facility_name,
            ))
        else:
            result = run_async(service.send_message_by_phone(
                phone_number=phone_number,
                first_name=first_name,
                last_name=last_name or first_name,
                text=message_content,
                facility_name=facility_name,
            ))

        # Record in lead_messages
        db_message = LeadMessage(
            lead_id=lead_id,
            organization_id=organization_id,
            direction='outbound',
            content=message_content,
            message_provider='messenger',
            message_provider_id=result.get('message_id'),
            status='sent' if result.get('success') else 'failed',
            created_at=datetime.utcnow(),
        )
        db.add(db_message)

        # Update lead tracking
        if lead:
            lead.messenger_welcome_sent_at = datetime.utcnow()
            lead.messenger_welcome_status = 'sent' if result.get('success') else 'failed'
            if result.get('recipient_id'):
                lead.meta_psid = result['recipient_id']

        db.commit()

        status = "sent" if result.get("success") else "failed"
        logger.info(f"Messenger welcome {status} for lead {lead_id}")

        return {
            "status": status,
            "lead_id": lead_id,
            "message_id": result.get("message_id"),
            "psid": result.get("recipient_id"),
            "error": result.get("error"),
        }

    except Exception as e:
        logger.error(f"Error sending Messenger welcome for lead {lead_id}: {e}", exc_info=True)
        return {"status": "error", "lead_id": lead_id, "error": str(e)}

    finally:
        db.close()


@celery_app.task(
    name="app.workers.mac_mini_polling_tasks.catchup_welcome_messages",
    time_limit=300,
    soft_time_limit=270,
)
def catchup_welcome_messages(hours_back: int = 48):
    """
    Periodic beat task: queue send_welcome_message for any lead created in the
    last `hours_back` hours that still has welcome_message_sent_at IS NULL.

    Also resets leads whose welcome message has been stuck in 'queued' status for
    more than 10 minutes without being picked up (e.g. device was offline when the
    message was assigned). Resetting welcome_message_sent_at to NULL lets this task
    re-queue the welcome via whichever device is healthy at next run.

    Runs every 15 minutes so that leads from ANY source (Meta, Salesforce, CTM,
    manual import, etc.) are automatically welcomed without needing source-specific
    trigger hooks. Idempotent — send_welcome_message sets welcome_message_sent_at
    on first success so the same lead is never re-queued.

    Skipped entirely when SMS_SENDING_PAUSED=true (same guard as the task itself).
    """
    if settings.SMS_SENDING_PAUSED:
        logger.info("SMS sending paused — skipping catchup_welcome_messages")
        return {"status": "paused", "queued": 0}

    db = get_unscoped_session()
    try:
        # --- Sweep 1: Reset leads stuck in 'queued' state for >10 minutes ---
        # This happens when a device was assigned the message but the Mac Mini
        # agent never called /device/send-result (e.g. agent offline, crash).
        # welcome_message_sent_at is set immediately by send_welcome_message, so
        # these leads are invisible to the normal sweep below. Reset them so the
        # next run re-queues them to a healthy device.
        stuck_cutoff = datetime.utcnow() - timedelta(minutes=10)
        stuck_messages = (
            db.query(LeadMessage)
            .join(PowerDialerLead, LeadMessage.lead_id == PowerDialerLead.id)
            .filter(
                LeadMessage.status == 'queued',
                LeadMessage.direction == 'outbound',
                LeadMessage.created_at <= stuck_cutoff,
                PowerDialerLead.welcome_message_status == 'queued',
            )
            .all()
        )

        reset_count = 0
        for msg in stuck_messages:
            try:
                msg.status = 'failed'
                msg.error_message = 'Stuck in queued state — reset by catchup task for retry'
                lead = db.query(PowerDialerLead).filter(PowerDialerLead.id == msg.lead_id).first()
                if lead:
                    lead.welcome_message_sent_at = None
                    lead.welcome_message_status = None
                    reset_count += 1
            except Exception as e:
                logger.warning(f"catchup_welcome_messages: failed to reset stuck message {msg.id}: {e}")

        if reset_count:
            db.commit()
            logger.info(f"catchup_welcome_messages: reset {reset_count} stuck welcome message(s) for retry")

        # --- Sweep 2: Queue welcomes for leads that never got one ---
        cutoff = datetime.utcnow() - timedelta(hours=hours_back)
        leads = (
            db.query(PowerDialerLead)
            .filter(
                PowerDialerLead.created_at >= cutoff,
                PowerDialerLead.welcome_message_sent_at.is_(None),
            )
            .all()
        )

        if not leads:
            return {"status": "ok", "queued": 0, "reset": reset_count}

        queued = 0
        for lead in leads:
            try:
                send_welcome_message.delay(
                    lead_id=lead.id,
                    organization_id=str(lead.organization_id),
                )
                queued += 1
            except Exception as e:
                logger.warning(f"catchup_welcome_messages: failed to queue lead {lead.id}: {e}")

        logger.info(f"catchup_welcome_messages: queued {queued} welcome message(s), reset {reset_count} stuck (cutoff={cutoff.date()})")
        return {"status": "ok", "queued": queued, "reset": reset_count}

    except Exception as e:
        logger.error(f"catchup_welcome_messages failed: {e}", exc_info=True)
        return {"status": "error", "error": str(e)}

    finally:
        db.close()
