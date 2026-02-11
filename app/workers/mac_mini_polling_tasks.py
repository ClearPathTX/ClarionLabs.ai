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

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import SessionLocal, get_unscoped_session, get_org_scoped_session
from app.models.sqlalchemy_models import (
    LeadMessage,
    PowerDialerLead,
    MacMiniDevice,
    MacMiniHealthLog,
)
from app.services.mac_mini_fleet_service import get_mac_mini_fleet_manager
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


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
                    # Apple uses seconds since 2001-01-01
                    apple_epoch = datetime(2001, 1, 1)
                    message_date = apple_epoch + timedelta(
                        seconds=message_date_ts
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
