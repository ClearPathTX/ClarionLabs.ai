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
from datetime import datetime, timedelta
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

    This task runs every 30 seconds and:
    1. Gets all active Mac mini devices
    2. Polls each device's Messages database for new messages
    3. Creates LeadMessage records for inbound messages
    4. Deduplicates messages by phone + timestamp
    5. Marks messages as received

    Returns:
        Dict with polling results summary
    """
    if not settings.MAC_MINI_ENABLED:
        logger.debug("Mac mini fleet disabled, skipping message polling")
        return {"status": "disabled", "polled_at": datetime.utcnow().isoformat()}

    logger.info("Starting Mac mini message polling task")

    fleet = get_mac_mini_fleet_manager()
    app_db = get_unscoped_session()
    marketing_db = get_unscoped_session()

    try:
        # Get lookback window (only check messages from last N seconds)
        lookback = timedelta(seconds=settings.MAC_MINI_POLL_LOOKBACK)
        since = datetime.utcnow() - lookback

        total_messages = 0
        total_errors = 0
        devices_polled = 0
        new_inbound_messages = []

        # Poll each device
        for device in fleet._devices.values():
            if not device.is_healthy:
                logger.warning(
                    f"Skipping unhealthy device {device.device_id} ({device.hostname})"
                )
                continue

            try:
                # Read messages from device via SSH
                messages = run_async(fleet.read_messages_db(device, since))
                devices_polled += 1

                logger.info(
                    f"Device {device.device_id}: Found {len(messages)} messages in lookback window"
                )

                for msg in messages:
                    # Only process inbound messages (is_from_me = 0)
                    if msg.get("is_from_me", 0) == 1:
                        logger.debug(f"Skipping outbound message from device {device.device_id}")
                        continue

                    phone_number = msg.get("phone_number")
                    content = msg.get("text", "")
                    message_date_ts = msg.get("date")

                    if not phone_number or not content:
                        logger.warning(
                            f"Message missing phone or content: {msg}"
                        )
                        continue

                    # Normalize phone number
                    phone_clean = normalize_phone_number(phone_number)

                    # Convert Apple timestamp to Python datetime
                    # macOS 10.13+ stores message.date in nanoseconds since 2001-01-01
                    apple_epoch = datetime(2001, 1, 1)
                    message_date = apple_epoch + timedelta(
                        seconds=message_date_ts / 1_000_000_000
                    )

                    # Find lead by phone number (try both formats)
                    lead = (
                        marketing_db.query(PowerDialerLead)
                        .filter(
                            or_(
                                PowerDialerLead.phone_number == phone_clean,
                                PowerDialerLead.phone_raw == phone_number,
                            )
                        )
                        .order_by(PowerDialerLead.created_at.desc())
                        .first()
                    )

                    if not lead:
                        logger.warning(
                            f"No lead found for phone {phone_number} (cleaned: {phone_clean})"
                        )
                        continue

                    # Check if message already exists (deduplication)
                    # Allow 5-second window for timestamp variations
                    existing = (
                        app_db.query(LeadMessage)
                        .filter(
                            LeadMessage.lead_id == lead.id,
                            LeadMessage.from_phone == phone_clean,
                            LeadMessage.direction == "inbound",
                            LeadMessage.created_at
                            >= message_date - timedelta(seconds=5),
                            LeadMessage.created_at
                            <= message_date + timedelta(seconds=5),
                        )
                        .first()
                    )

                    if existing:
                        logger.debug(
                            f"Message already exists for lead {lead.id}: "
                            f"{message_date.isoformat()}"
                        )
                        continue

                    # Create new inbound message record
                    new_message = LeadMessage(
                        lead_id=lead.id,
                        organization_id=lead.organization_id,
                        direction="inbound",
                        content=content,
                        message_provider="mac_mini",
                        message_provider_id=f"mac_mini_{device.device_id}_{msg.get('rowid')}",
                        mac_mini_device_id=device.device_id,
                        mac_mini_phone_number=device.phone_number,
                        status="received",
                        from_phone=phone_clean,
                        to_phone=device.phone_number,
                        created_at=message_date,
                        is_read=False,
                    )
                    app_db.add(new_message)
                    total_messages += 1

                    # Collect for email notification
                    new_inbound_messages.append({
                        "lead_id": lead.id,
                        "lead_name": getattr(lead, 'full_name', None) or "Unknown",
                        "lead_phone": phone_clean,
                        "content": content,
                        "device_phone": device.phone_number,
                        "device_id": device.device_id,
                    })

                    logger.info(
                        f"Saved inbound message for lead {lead.id} "
                        f"from {phone_clean} via device {device.device_id}"
                    )

                # Commit messages in batches
                app_db.commit()

            except Exception as e:
                logger.error(
                    f"Error polling device {device.device_id} ({device.hostname}): {e}",
                    exc_info=True,
                )
                total_errors += 1
                continue

        # Send email notifications for new inbound messages
        if new_inbound_messages:
            try:
                _send_inbound_message_notifications(app_db, new_inbound_messages)
            except Exception as e:
                logger.error(f"Failed to send inbound message notifications: {e}", exc_info=True)

        return {
            "status": "success",
            "total_messages": total_messages,
            "devices_polled": devices_polled,
            "total_errors": total_errors,
            "polled_at": datetime.utcnow().isoformat(),
        }

    except Exception as e:
        logger.error(f"Unexpected error in poll_incoming_messages: {e}", exc_info=True)
        return {
            "status": "error",
            "error": str(e),
            "polled_at": datetime.utcnow().isoformat(),
        }

    finally:
        app_db.close()
        marketing_db.close()


def _send_inbound_message_notifications(app_db, new_messages):
    """Send email notifications to @clearpathtx.com users for new inbound messages."""
    domain = settings.INBOUND_MESSAGE_NOTIFY_DOMAIN
    recipients = (
        app_db.query(User)
        .filter(User.is_active == True, User.email.like(f"%@{domain}"))
        .all()
    )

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
                logger.error(f"Failed to notify {user.email} about lead {lead_id}: {e}")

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
    Health check all Mac mini devices.

    This task runs every 60 seconds and:
    1. Tests SSH connectivity to each device
    2. Verifies device availability
    3. Updates device health status
    4. Logs health check results to database
    5. Returns fleet health summary

    Returns:
        Dict with health check results
    """
    if not settings.MAC_MINI_ENABLED:
        logger.debug("Mac mini fleet disabled, skipping health check")
        return {"status": "disabled", "checked_at": datetime.utcnow().isoformat()}

    logger.info("Starting Mac mini fleet health check")

    fleet = get_mac_mini_fleet_manager()
    app_db = get_unscoped_session()

    try:
        results = []
        healthy_count = 0

        for device in fleet._devices.values():
            start_time = datetime.utcnow()

            # SSH connectivity test
            is_healthy = run_async(fleet.check_device_health(device.device_id))

            elapsed_ms = int((datetime.utcnow() - start_time).total_seconds() * 1000)

            if is_healthy:
                healthy_count += 1

            # Log health check result
            health_log = MacMiniHealthLog(
                device_id=device.device_id,
                check_type="ssh",
                status="success" if is_healthy else "failed",
                response_time_ms=elapsed_ms,
                checked_at=datetime.utcnow(),
            )
            app_db.add(health_log)

            results.append(
                {
                    "device_id": device.device_id,
                    "hostname": device.hostname,
                    "healthy": is_healthy,
                    "response_time_ms": elapsed_ms,
                }
            )

            logger.info(
                f"Device {device.device_id} ({device.hostname}): "
                f"{'OK' if is_healthy else 'FAILED'} ({elapsed_ms}ms)"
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
        cutoff_date = datetime.utcnow() - timedelta(days=days_to_keep)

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
    phone_number: str,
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
        phone_number: Lead phone number
        full_name: Lead name for personalization
        facility_name: Facility name for personalization
        organization_id: Organization ID for tenant isolation
    """
    db = get_unscoped_session()

    try:
        logger.info(f"Processing welcome message for lead {lead_id}")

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
                logger.info(f"Detected lead location: {state} from phone {phone_number}")

        # Check business hours (10 AM - 6 PM Eastern time)
        now_utc = datetime.now(ZoneInfo("UTC"))
        now_eastern = now_utc.astimezone(EASTERN_TZ)
        hour = now_eastern.hour
        in_business_hours = 10 <= hour < 18

        # Build personalized welcome message
        message = (
            f"Hey this is James, thank you for reaching out to {facility_name} "
            f"and taking the first step toward your recovery. That takes real courage, "
            f"and we're honored you contacted us.\n\n"
            f"Our team is available Monday\u2013Friday, 10 AM\u20136 PM EST. One of our admissions "
            f"specialists will try calling soon. Is there a best time to reach you?\n\n"
            f"You can reply to this message anytime, and someone will follow up shortly. "
            f"We're here to help."
        )

        logger.info(
            f"Sending welcome message to lead {lead_id}: "
            f"Time={now_eastern.strftime('%I:%M %p %Z')}, "
            f"Business hours={in_business_hours}, Message='{message}'"
        )

        # Resolve organization_id from lead if not provided
        if not organization_id:
            lead_record = db.query(PowerDialerLead).filter(PowerDialerLead.id == lead_id).first()
            if lead_record:
                organization_id = lead_record.organization_id

        # Check for conversation pinning (in case welcome message is resent)
        prior_msg = db.query(LeadMessage).filter(
            LeadMessage.lead_id == lead_id,
            LeadMessage.direction == 'outbound',
            LeadMessage.status == 'sent',
            LeadMessage.mac_mini_device_id.isnot(None),
        ).order_by(LeadMessage.created_at.desc()).first()
        pinned_device_id = prior_msg.mac_mini_device_id if prior_msg else None

        # Send message via Mac Mini fleet with geographic routing
        fleet_manager = get_mac_mini_fleet_manager()
        result = run_async(
            fleet_manager.send_message(
                to_phone=phone_number,
                content=message,
                lead_location=lead_location,
                use_geographic_routing=True,
                pinned_device_id=pinned_device_id,
            )
        )

        if result:
            # Record message in database
            db_message = LeadMessage(
                lead_id=lead_id,
                organization_id=organization_id,
                direction='outbound',
                content=message,
                message_provider='mac_mini',
                mac_mini_device_id=result.get('device_id'),
                mac_mini_phone_number=result.get('from_phone'),
                status='sent',
                sent_at=datetime.utcnow(),
            )
            db.add(db_message)
            db.commit()

            # Update lead's welcome message tracking
            lead = db.query(PowerDialerLead).filter(
                PowerDialerLead.id == lead_id
            ).first()

            if lead:
                lead.welcome_message_sent_at = datetime.utcnow()
                lead.welcome_message_id = result.get('message_id')
                lead.welcome_message_status = 'sent'
                db.commit()

            logger.info(
                f"✅ Welcome message sent to lead {lead_id} ({full_name}) "
                f"via {result.get('device_id', 'unknown device')}"
            )

            return {
                "status": "success",
                "lead_id": lead_id,
                "device_id": result.get('device_id'),
                "sent_at": datetime.utcnow().isoformat(),
            }
        else:
            logger.error(f"❌ Failed to send welcome message to lead {lead_id}")
            return {
                "status": "failed",
                "lead_id": lead_id,
                "error": "Fleet returned no result",
                "failed_at": datetime.utcnow().isoformat(),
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
