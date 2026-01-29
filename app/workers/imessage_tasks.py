"""
iMessage Mac Mini Fleet Tasks

Celery tasks for self-hosted iMessage system:
- Process message queue (paced sending)
- Poll Mac Minis for inbound messages
- Reset daily message counts
- Health check all phones
"""

from celery import shared_task
from datetime import datetime, timedelta
from typing import Optional, Dict, Any
from loguru import logger
import asyncio

from app.workers.celery_app import celery_app
from app.db.session import AppSessionLocal
from app.models.sqlalchemy_models import (
    IMessagePhone,
    IMessageQueue,
    PowerDialerLead,
    LeadMessage,
)
from app.services.imessage_service import get_imessage_service
from app.services.imessage_exceptions import (
    IMessageError,
    IMessageRateLimitError,
    IMessageNetworkError,
    IMessagePhoneUnhealthyError,
)


def get_db():
    """Get database session for Celery tasks."""
    db = AppSessionLocal()
    try:
        return db
    except Exception:
        db.close()
        raise


def run_async(coro):
    """Run an async coroutine from sync context."""
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


# =============================================================================
# PROCESS MESSAGE QUEUE
# =============================================================================

@celery_app.task(name='app.workers.imessage_tasks.process_imessage_queue')
def process_imessage_queue(batch_size: int = 20) -> Dict[str, Any]:
    """
    Process queued messages with pacing.

    Runs every minute. Processes messages that:
    - Have status='queued'
    - Are scheduled for now or earlier (or no schedule)
    - Haven't exceeded max attempts
    - Have phone with remaining daily capacity

    Pacing: Processes batch_size messages per run.
    With 6 phones x 50 msgs/day = 300 msgs, batch_size=20 handles this in 15 runs.
    """
    logger.info("Processing iMessage queue")

    db = get_db()

    try:
        now = datetime.utcnow()

        # Get queued messages ready to send
        # Join with phones to filter by healthy phones with capacity
        queue_entries = db.query(IMessageQueue).filter(
            IMessageQueue.status == 'queued',
            IMessageQueue.attempt_count < IMessageQueue.max_attempts,
        ).filter(
            (IMessageQueue.scheduled_for <= now) | (IMessageQueue.scheduled_for.is_(None))
        ).join(
            IMessagePhone,
            IMessageQueue.phone_id == IMessagePhone.id
        ).filter(
            IMessagePhone.is_active == True,
            IMessagePhone.is_healthy == True,
            IMessagePhone.messages_today < IMessagePhone.max_messages_per_day,
        ).order_by(
            IMessageQueue.priority.desc(),  # High priority first
            IMessageQueue.created_at.asc(),  # FIFO within priority
        ).limit(batch_size).all()

        results = {
            "processed": 0,
            "sent": 0,
            "failed": 0,
            "rate_limited": 0,
            "rescheduled": 0,
            "errors": [],
        }

        if not queue_entries:
            logger.debug("No messages in queue to process")
            return results

        service = get_imessage_service(db)

        for entry in queue_entries:
            try:
                # Mark as processing
                entry.status = 'processing'
                db.commit()

                # Send the message
                run_async(service.send_message_now(entry))
                results["sent"] += 1

            except IMessageRateLimitError as e:
                # Phone at limit - reschedule for tomorrow
                entry.status = 'queued'
                entry.scheduled_for = _next_send_window()
                entry.error_message = e.user_msg
                db.commit()
                results["rate_limited"] += 1
                logger.warning(f"Rate limited: {e.technical_msg}")

            except IMessageNetworkError as e:
                # Network error - retry later
                entry.status = 'queued'
                entry.attempt_count += 1
                entry.error_message = e.user_msg
                if entry.attempt_count >= entry.max_attempts:
                    entry.status = 'failed'
                    results["failed"] += 1
                else:
                    results["rescheduled"] += 1
                db.commit()
                results["errors"].append(f"{entry.id}: {e.user_msg}")
                logger.warning(f"Network error for message {entry.id}: {e.technical_msg}")

            except IMessagePhoneUnhealthyError as e:
                # Phone offline - reschedule
                entry.status = 'queued'
                entry.error_message = e.user_msg
                db.commit()
                results["rescheduled"] += 1
                logger.warning(f"Phone unhealthy: {e.technical_msg}")

            except IMessageError as e:
                # Other error - mark failed
                entry.status = 'failed'
                entry.error_message = e.user_msg
                entry.attempt_count += 1
                entry.processed_at = datetime.utcnow()
                db.commit()
                results["failed"] += 1
                results["errors"].append(f"{entry.id}: {e.user_msg}")
                logger.error(f"Message {entry.id} failed: {e.technical_msg}")

            except Exception as e:
                # Unexpected error - reschedule
                logger.exception(f"Unexpected error processing queue entry {entry.id}")
                entry.status = 'queued'
                entry.attempt_count += 1
                entry.error_message = str(e)
                if entry.attempt_count >= entry.max_attempts:
                    entry.status = 'failed'
                    results["failed"] += 1
                db.commit()
                results["errors"].append(f"{entry.id}: {str(e)}")

            results["processed"] += 1

        logger.info(f"Queue processing complete: {results}")
        return results

    finally:
        db.close()


# =============================================================================
# POLL INBOUND MESSAGES
# =============================================================================

@celery_app.task(name='app.workers.imessage_tasks.poll_inbound_messages')
def poll_inbound_messages() -> Dict[str, Any]:
    """
    Poll all Mac Minis for inbound messages.

    Runs every 2 minutes. Checks each healthy phone for new
    inbound messages and creates LeadMessage records.
    """
    logger.info("Polling Mac Minis for inbound messages")

    db = get_db()

    try:
        # Get all active phones (even unhealthy ones to try recovery)
        phones = db.query(IMessagePhone).filter(
            IMessagePhone.is_active == True,
        ).all()

        results = {
            "phones_polled": 0,
            "messages_received": 0,
            "phones_recovered": 0,
            "errors": [],
        }

        service = get_imessage_service(db)

        for phone in phones:
            was_healthy = phone.is_healthy

            try:
                messages = run_async(service.poll_inbound_messages(phone))

                for msg in messages:
                    lead_message = service.process_inbound_message(
                        from_phone=msg.get('from'),
                        content=msg.get('content', ''),
                        phone=phone,
                        message_id=msg.get('id'),
                        media_url=msg.get('media_url'),
                        received_at=_parse_datetime(msg.get('received_at')),
                    )
                    if lead_message:
                        results["messages_received"] += 1

                results["phones_polled"] += 1

                # Check if phone recovered
                if not was_healthy and phone.is_healthy:
                    results["phones_recovered"] += 1
                    logger.info(f"Phone {phone.hostname} recovered")

            except Exception as e:
                logger.error(f"Error polling {phone.hostname}: {e}")
                results["errors"].append(f"{phone.hostname}: {str(e)}")

        logger.info(f"Inbound polling complete: {results}")
        return results

    finally:
        db.close()


# =============================================================================
# RESET DAILY COUNTS (MIDNIGHT)
# =============================================================================

@celery_app.task(name='app.workers.imessage_tasks.reset_daily_message_counts')
def reset_daily_message_counts() -> Dict[str, Any]:
    """
    Reset daily message counts for all phones.

    Runs at midnight Eastern (5 AM UTC).
    """
    logger.info("Resetting daily iMessage counts")

    db = get_db()

    try:
        # Get current counts for logging
        phones = db.query(IMessagePhone).all()
        before_counts = {p.hostname: p.messages_today for p in phones}

        # Reset all counts
        updated = db.query(IMessagePhone).update({
            IMessagePhone.messages_today: 0,
            IMessagePhone.last_reset_at: datetime.utcnow(),
        })

        db.commit()

        logger.info(f"Reset message counts for {updated} phones. Previous counts: {before_counts}")

        return {
            "reset_count": updated,
            "previous_counts": before_counts,
        }

    finally:
        db.close()


# =============================================================================
# HEALTH CHECK
# =============================================================================

@celery_app.task(name='app.workers.imessage_tasks.health_check_phones')
def health_check_phones() -> Dict[str, Any]:
    """
    Check health of all Mac Minis.

    Runs every 5 minutes. Pings each phone's health endpoint
    and updates status. Auto-recovers phones that come back online.
    """
    logger.info("Running iMessage phone health checks")

    db = get_db()

    try:
        phones = db.query(IMessagePhone).filter(
            IMessagePhone.is_active == True,
        ).all()

        results = {
            "checked": 0,
            "healthy": 0,
            "unhealthy": 0,
            "recovered": 0,
            "details": {},
        }

        service = get_imessage_service(db)

        for phone in phones:
            was_healthy = phone.is_healthy

            try:
                is_healthy = run_async(service.health_check(phone))

                if is_healthy:
                    results["healthy"] += 1
                    if not was_healthy:
                        results["recovered"] += 1
                        logger.info(f"Phone {phone.hostname} recovered")
                else:
                    results["unhealthy"] += 1

                results["details"][phone.hostname] = {
                    "healthy": is_healthy,
                    "messages_today": phone.messages_today,
                    "leads_assigned": phone.leads_assigned,
                    "consecutive_failures": phone.consecutive_failures,
                }

            except Exception as e:
                results["unhealthy"] += 1
                results["details"][phone.hostname] = {
                    "healthy": False,
                    "error": str(e),
                }
                logger.error(f"Health check failed for {phone.hostname}: {e}")

            results["checked"] += 1

        logger.info(f"Health check complete: {results['healthy']}/{results['checked']} healthy")
        return results

    finally:
        db.close()


# =============================================================================
# HELPER FUNCTIONS
# =============================================================================

def _next_send_window() -> datetime:
    """
    Get next available send window (9 AM Eastern tomorrow).
    Messages rate-limited today will be rescheduled here.
    """
    import pytz
    from datetime import timezone

    eastern = pytz.timezone('America/New_York')
    now_eastern = datetime.now(eastern)

    # Next 9 AM Eastern
    tomorrow = now_eastern.date() + timedelta(days=1)
    next_window = eastern.localize(
        datetime.combine(tomorrow, datetime.strptime("09:00", "%H:%M").time())
    )

    return next_window.astimezone(timezone.utc).replace(tzinfo=None)


def _parse_datetime(value: Optional[str]) -> Optional[datetime]:
    """Parse ISO datetime string"""
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace('Z', '+00:00'))
    except (ValueError, AttributeError):
        return None
