"""
AI Outbound Calling Tasks

Celery tasks for automated outbound calling:
- Poll Google Sheets for new leads
- Process pending calls
- Handle Twilio webhooks
- Update call statistics

HIPAA Compliant:
- Twilio with HIPAA features enabled and BAA signed
- All PHI stored locally in ClearPath database
- Recordings stored in HIPAA-compliant S3
"""

from celery import shared_task
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
from loguru import logger
import uuid
import asyncio

from app.workers.celery_app import celery_app
from app.db.session import SessionLocal, get_unscoped_session, get_org_scoped_session
from app.models.sqlalchemy_models import (
    OutboundFacility,
    OutboundPhoneNumber,
    VapiAssistant,
    OutboundCallConfig,
    OutboundCall,
    OutboundCallAttempt,
    OutboundCallback,
    OutboundDailyStat,
)
from app.models.outbound_call_schemas import (
    GoogleSheetLead,
    GoogleSheetUpdateRow,
    ColumnMapping,
    VapiWebhookPayload,
)
from app.services.google_sheets_service import get_sheets_service
from app.services.twilio_openai_service import get_twilio_openai_service
from app.core.config import settings


def get_db():
    """Get database session for Celery tasks."""
    db = get_unscoped_session()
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
# GOOGLE SHEETS POLLING TASK
# =============================================================================

@celery_app.task(name='app.workers.outbound_calling_tasks.poll_google_sheets')
def poll_google_sheets(config_id: Optional[str] = None):
    """
    Poll Google Sheets for new leads and create call records.

    This task runs every 3 minutes (configurable) and:
    1. Gets all active call configs
    2. Polls each configured Google Sheet for pending leads
    3. Creates OutboundCall records for new leads
    4. Staggers calls to avoid overwhelming the system

    Args:
        config_id: Optional specific config to poll. If None, polls all active configs.

    Returns:
        Dict with polling results summary
    """
    logger.info("Starting Google Sheets polling task")

    db = get_db()
    sheets_service = get_sheets_service()

    try:
        # Get configs to process
        query = db.query(OutboundCallConfig).filter(
            OutboundCallConfig.is_active == True
        )

        if config_id:
            query = query.filter(OutboundCallConfig.id == config_id)

        configs = query.all()

        results = {
            "configs_processed": 0,
            "leads_found": 0,
            "calls_created": 0,
            "errors": [],
        }

        for config in configs:
            if not config.google_sheet_id:
                continue

            try:
                # Get column mapping
                mapping = None
                if config.column_mapping:
                    mapping = ColumnMapping(**config.column_mapping)

                # Poll for pending leads
                leads = sheets_service.get_pending_leads(
                    sheet_id=config.google_sheet_id,
                    sheet_name=config.google_sheet_name,
                    column_mapping=mapping,
                    status_filter=['', 'pending', 'new', 'retry', 'Retry Scheduled'],
                )

                results["configs_processed"] += 1
                results["leads_found"] += len(leads)

                # Create call records for new leads
                stagger_offset = 0
                for lead in leads:
                    # Check if we already have a call for this lead
                    existing = db.query(OutboundCall).filter(
                        OutboundCall.google_sheet_id == config.google_sheet_id,
                        OutboundCall.sheet_row_number == lead.row_number,
                        OutboundCall.status.notin_(['completed', 'max_attempts', 'do_not_call']),
                    ).first()

                    if existing:
                        continue

                    # Calculate staggered call time
                    next_call_at = datetime.utcnow() + timedelta(seconds=stagger_offset)

                    # Create new call record
                    call = OutboundCall(
                        id=str(uuid.uuid4()),
                        google_sheet_id=config.google_sheet_id,
                        sheet_row_number=lead.row_number,
                        lead_phone=lead.phone,
                        lead_name=lead.name,
                        lead_email=lead.email,
                        lead_metadata=lead.raw_data,
                        campaign_name=lead.campaign,
                        facility_id=config.facility_id,
                        status='pending',
                        max_attempts=config.max_attempts,
                        next_call_at=next_call_at,
                    )

                    db.add(call)
                    results["calls_created"] += 1

                    # Stagger next call
                    stagger_offset += config.stagger_seconds

                db.commit()

            except Exception as e:
                logger.error(f"Error polling sheet {config.google_sheet_id}: {e}")
                results["errors"].append({
                    "config_id": config.id,
                    "error": str(e),
                })
                db.rollback()

        logger.info(f"Polling complete: {results}")
        return results

    finally:
        db.close()


# =============================================================================
# PROCESS PENDING CALLS TASK
# =============================================================================

@celery_app.task(name='app.workers.outbound_calling_tasks.process_pending_calls')
def process_pending_calls(batch_size: int = 10):
    """
    Process pending calls that are due.

    This task runs every minute and:
    1. Finds calls with next_call_at <= now and status in (pending, no_answer, etc.)
    2. Checks calling hours
    3. Initiates calls via Twilio + OpenAI
    4. Updates call status

    Args:
        batch_size: Maximum calls to process per run

    Returns:
        Dict with processing results
    """
    logger.info("Starting process pending calls task")

    db = get_db()
    twilio_service = get_twilio_openai_service()
    sheets_service = get_sheets_service()

    try:
        now = datetime.utcnow()

        # Get calls that are due
        pending_calls = db.query(OutboundCall).filter(
            OutboundCall.status.in_(['pending', 'no_answer', 'voicemail', 'callback_scheduled']),
            OutboundCall.next_call_at <= now,
            OutboundCall.attempt_count < OutboundCall.max_attempts,
        ).order_by(
            OutboundCall.priority.desc(),  # high priority first
            OutboundCall.next_call_at,
        ).limit(batch_size).all()

        results = {
            "calls_processed": 0,
            "calls_initiated": 0,
            "calls_skipped_hours": 0,
            "calls_failed": 0,
            "errors": [],
        }

        for call in pending_calls:
            try:
                # Get config for this call's sheet
                config = db.query(OutboundCallConfig).filter(
                    OutboundCallConfig.google_sheet_id == call.google_sheet_id,
                    OutboundCallConfig.is_active == True,
                ).first()

                if not config:
                    logger.warning(f"No config found for call {call.id}")
                    continue

                # Check calling hours
                if not twilio_service.is_within_calling_hours(
                    config.calling_hours_start,
                    config.calling_hours_end,
                    config.calling_timezone,
                ):
                    results["calls_skipped_hours"] += 1
                    continue

                # Get assistant configuration
                assistant = None
                if config.vapi_assistant_id:
                    assistant = db.query(VapiAssistant).filter(
                        VapiAssistant.id == config.vapi_assistant_id,
                        VapiAssistant.is_active == True,
                    ).first()

                if not assistant:
                    logger.warning(f"No AI assistant configured for call {call.id}")
                    continue

                # Select phone number (round-robin with area code matching)
                lead_area_code = call.lead_phone[:3] if len(call.lead_phone) >= 3 else None

                # Try to find matching area code, then fallback to any available
                phone_number = db.query(OutboundPhoneNumber).filter(
                    OutboundPhoneNumber.is_active == True,
                    OutboundPhoneNumber.flagged_as_spam == False,
                    OutboundPhoneNumber.calls_today < OutboundPhoneNumber.max_calls_per_day,
                ).order_by(
                    # Prefer matching area code
                    (OutboundPhoneNumber.area_code == lead_area_code).desc(),
                    # Then least used today
                    OutboundPhoneNumber.calls_today,
                ).first()

                if not phone_number:
                    logger.warning(f"No available phone numbers for call {call.id}")
                    continue

                # Update call status
                call.status = 'calling'
                call.attempt_count += 1
                call.last_call_at = datetime.utcnow()
                call.outbound_phone_id = phone_number.id
                call.vapi_assistant_id = assistant.id  # Store our internal assistant ID

                # Create attempt record
                attempt = OutboundCallAttempt(
                    id=str(uuid.uuid4()),
                    call_id=call.id,
                    attempt_number=call.attempt_count,
                    outbound_phone_id=phone_number.id,
                    phone_number_used=phone_number.phone_number,
                    vapi_assistant_id=assistant.id,  # Store our internal assistant ID
                    status='initiated',
                    initiated_at=datetime.utcnow(),
                )
                db.add(attempt)

                # Update phone number usage
                phone_number.calls_today += 1
                phone_number.calls_total += 1
                phone_number.last_used_at = datetime.utcnow()

                db.commit()

                # Get webhook URL from settings
                webhook_url = getattr(settings, 'TWILIO_WEBHOOK_URL', 'https://www.clarionlabs.ai')

                # Build assistant configuration for OpenAI
                assistant_config = {
                    "system_prompt": assistant.system_prompt,
                    "first_message": assistant.first_message,
                    "voice": assistant.voice_id or "alloy",
                    "transfer_phone": assistant.transfer_phone,
                    "model": "gpt-4o-realtime-preview-2024-12-17",
                }

                # Initiate call via Twilio + OpenAI
                try:
                    twilio_response = run_async(twilio_service.initiate_call(
                        to_phone=call.lead_phone,
                        from_phone=phone_number.phone_number,
                        webhook_url=webhook_url,
                        assistant_config=assistant_config,
                        customer_name=call.lead_name,
                        metadata={
                            "call_id": call.id,
                            "attempt_id": attempt.id,
                            "facility_id": call.facility_id,
                        },
                    ))

                    # Update with Twilio call SID
                    call.vapi_call_id = twilio_response["call_sid"]  # Reusing field for Twilio SID
                    attempt.vapi_call_id = twilio_response["call_sid"]
                    db.commit()

                    results["calls_initiated"] += 1

                    # Update Google Sheet
                    if config.column_mapping:
                        mapping = ColumnMapping(**config.column_mapping)
                    else:
                        mapping = None

                    sheets_service.mark_lead_calling(
                        sheet_id=call.google_sheet_id,
                        sheet_name=config.google_sheet_name,
                        row_number=call.sheet_row_number,
                        attempt_count=call.attempt_count,
                        column_mapping=mapping,
                    )

                except Exception as twilio_error:
                    logger.error(f"Twilio call initiation failed for {call.id}: {twilio_error}")
                    call.status = 'pending'  # Reset to pending for retry
                    attempt.status = 'failed'
                    attempt.error_message = str(twilio_error)
                    db.commit()
                    results["calls_failed"] += 1

                results["calls_processed"] += 1

            except Exception as e:
                logger.error(f"Error processing call {call.id}: {e}")
                results["errors"].append({
                    "call_id": call.id,
                    "error": str(e),
                })
                db.rollback()

        logger.info(f"Processing complete: {results}")
        return results

    finally:
        db.close()


# =============================================================================
# HANDLE CALL COMPLETED TASK
# =============================================================================

@celery_app.task(name='app.workers.outbound_calling_tasks.handle_call_completed')
def handle_call_completed(call_id: str, webhook_payload: Dict[str, Any]):
    """
    Handle a completed call from Twilio webhook.

    This task:
    1. Updates the call record with results
    2. Updates the call attempt
    3. Determines disposition (qualified, not qualified, etc.)
    4. Schedules retry if needed
    5. Updates Google Sheet

    HIPAA: All PHI stored locally, recordings downloaded to HIPAA-compliant S3.

    Args:
        call_id: Our internal call ID
        webhook_payload: Twilio webhook payload with transcript data

    Returns:
        Dict with handling results
    """
    logger.info(f"Handling completed call {call_id}")

    db = get_db()
    twilio_service = get_twilio_openai_service()
    sheets_service = get_sheets_service()

    try:
        # Get call record
        call = db.query(OutboundCall).filter(OutboundCall.id == call_id).first()

        if not call:
            logger.error(f"Call not found: {call_id}")
            return {"error": f"Call not found: {call_id}"}

        # Get latest attempt
        attempt = db.query(OutboundCallAttempt).filter(
            OutboundCallAttempt.call_id == call_id,
        ).order_by(OutboundCallAttempt.attempt_number.desc()).first()

        # Parse Twilio webhook data
        call_status = webhook_payload.get("CallStatus", "")
        call_duration = webhook_payload.get("CallDuration")
        transcript = webhook_payload.get("transcript", "")
        recording_url = webhook_payload.get("recording_url", "")
        analysis_data = webhook_payload.get("analysis", {})
        was_transferred = webhook_payload.get("transferred", False)

        # Update attempt with results
        if attempt:
            attempt.ended_at = datetime.utcnow()
            if call_duration:
                attempt.duration_seconds = int(call_duration)
            attempt.transcript = transcript
            attempt.recording_url = recording_url
            attempt.vapi_webhook_payload = webhook_payload  # Store full payload

            # Determine status based on Twilio call status
            if call_status in ["no-answer", "busy"]:
                attempt.status = "no_answer"
            elif call_status == "failed":
                attempt.status = "failed"
                attempt.error_message = webhook_payload.get("error_message")
            elif was_transferred:
                attempt.status = "transferred"
                attempt.transferred = True
            elif call_status == "completed":
                attempt.status = "completed"
            else:
                attempt.status = "completed"

            # Store analysis results
            if analysis_data:
                attempt.analysis_results = analysis_data

        # Update call record
        call.call_duration_seconds = int(call_duration) if call_duration else None
        call.call_transcript = transcript
        call.call_recording_url = recording_url

        # Extract qualification from analysis
        if analysis_data:
            call.qualified = analysis_data.get("qualified")
            call.qualification_reason = analysis_data.get("qualification_reason")
            call.analysis_results = analysis_data
            call.call_summary = analysis_data.get("summary")

        # Handle transfer
        if was_transferred:
            call.transferred = True
            call.transfer_status = "success"
            call.transfer_timestamp = datetime.utcnow()

        # Determine final disposition and status
        if call.transferred:
            call.status = "transferred"
            call.disposition = "transfer_success"
        elif call.qualified:
            call.status = "completed"
            call.disposition = "qualified"
        elif attempt and attempt.status == "no_answer":
            call.status = "no_answer"
            call.disposition = "no_answer"
        elif attempt and attempt.status == "failed":
            call.status = "failed"
            call.disposition = "failed"
        else:
            call.status = "completed"
            call.disposition = "not_qualified" if call.qualified == False else "completed"

        # Schedule retry if needed
        config = db.query(OutboundCallConfig).filter(
            OutboundCallConfig.google_sheet_id == call.google_sheet_id,
        ).first()

        if call.status in ["no_answer", "failed"] and call.attempt_count < call.max_attempts:
            retry_intervals = config.retry_intervals if config else [0, 15, 45, 60, 120, 240, 480]
            next_call = twilio_service.calculate_next_retry_time(
                attempt_count=call.attempt_count,
                retry_intervals=retry_intervals,
                calling_hours_start=config.calling_hours_start if config else "10:00",
                calling_hours_end=config.calling_hours_end if config else "20:00",
                tz=config.calling_timezone if config else "America/New_York",
            )

            if next_call:
                call.next_call_at = next_call
            else:
                call.status = "max_attempts"
                call.disposition = "max_attempts"

        elif call.attempt_count >= call.max_attempts:
            call.status = "max_attempts"
            call.disposition = "max_attempts"

        db.commit()

        # Update Google Sheet
        if config:
            mapping = ColumnMapping(**config.column_mapping) if config.column_mapping else None

            if call.status in ["transferred", "completed"]:
                sheets_service.mark_lead_completed(
                    sheet_id=call.google_sheet_id,
                    sheet_name=config.google_sheet_name,
                    row_number=call.sheet_row_number,
                    outcome=call.disposition,
                    notes=call.call_summary,
                    column_mapping=mapping,
                )
            elif call.next_call_at:
                sheets_service.mark_lead_retry(
                    sheet_id=call.google_sheet_id,
                    sheet_name=config.google_sheet_name,
                    row_number=call.sheet_row_number,
                    attempt_count=call.attempt_count,
                    next_call_time=call.next_call_at,
                    column_mapping=mapping,
                )

        logger.info(f"Call {call_id} handled: status={call.status}, disposition={call.disposition}")

        return {
            "call_id": call_id,
            "status": call.status,
            "disposition": call.disposition,
            "qualified": call.qualified,
            "transferred": call.transferred,
        }

    except Exception as e:
        logger.error(f"Error handling call {call_id}: {e}")
        db.rollback()
        raise

    finally:
        db.close()


# =============================================================================
# UPDATE DAILY STATS TASK
# =============================================================================

@celery_app.task(name='app.workers.outbound_calling_tasks.update_daily_stats')
def update_daily_stats(stat_date: Optional[str] = None):
    """
    Update daily statistics for reporting.

    This task runs hourly and aggregates call metrics for the day.

    Args:
        stat_date: Date to update stats for (YYYY-MM-DD). Defaults to today.

    Returns:
        Dict with stats update results
    """
    from sqlalchemy import func
    from datetime import date

    logger.info("Updating daily call statistics")

    db = get_db()

    try:
        # Determine date
        if stat_date:
            target_date = datetime.strptime(stat_date, "%Y-%m-%d").date()
        else:
            target_date = date.today()

        # Get all facilities
        facilities = db.query(OutboundFacility).filter(
            OutboundFacility.is_active == True
        ).all()

        # Add None to process global stats
        facility_ids = [f.id for f in facilities] + [None]

        results = {"updated": 0}

        for facility_id in facility_ids:
            # Build query for this facility
            query = db.query(OutboundCallAttempt).join(OutboundCall).filter(
                func.date(OutboundCallAttempt.initiated_at) == target_date,
            )

            if facility_id:
                query = query.filter(OutboundCall.facility_id == facility_id)

            attempts = query.all()

            # Calculate stats
            total_calls = len(attempts)
            calls_answered = len([a for a in attempts if a.status in ['completed', 'transferred']])
            calls_no_answer = len([a for a in attempts if a.status == 'no_answer'])
            calls_voicemail = len([a for a in attempts if a.status == 'voicemail'])
            calls_failed = len([a for a in attempts if a.status == 'failed'])

            # Get outcomes from parent calls
            call_ids = list(set([a.call_id for a in attempts]))
            calls = db.query(OutboundCall).filter(OutboundCall.id.in_(call_ids)).all() if call_ids else []

            leads_qualified = len([c for c in calls if c.qualified == True])
            leads_transferred = len([c for c in calls if c.transferred == True])
            leads_callback = len([c for c in calls if c.status == 'callback_scheduled'])

            # Calculate duration
            total_duration = sum([a.duration_seconds or 0 for a in attempts])
            avg_duration = total_duration // max(calls_answered, 1)

            # Calculate rates
            answer_rate = (calls_answered / total_calls * 100) if total_calls > 0 else 0
            qualification_rate = (leads_qualified / calls_answered * 100) if calls_answered > 0 else 0
            transfer_rate = (leads_transferred / leads_qualified * 100) if leads_qualified > 0 else 0

            # Upsert stats record
            stats = db.query(OutboundDailyStat).filter(
                OutboundDailyStat.stat_date == target_date,
                OutboundDailyStat.facility_id == facility_id,
            ).first()

            if not stats:
                stats = OutboundDailyStat(
                    id=str(uuid.uuid4()),
                    stat_date=target_date,
                    facility_id=facility_id,
                )
                db.add(stats)

            stats.total_calls = total_calls
            stats.calls_answered = calls_answered
            stats.calls_no_answer = calls_no_answer
            stats.calls_voicemail = calls_voicemail
            stats.calls_failed = calls_failed
            stats.leads_qualified = leads_qualified
            stats.leads_transferred = leads_transferred
            stats.leads_callback_scheduled = leads_callback
            stats.total_duration_seconds = total_duration
            stats.avg_duration_seconds = avg_duration
            stats.answer_rate = round(answer_rate, 2)
            stats.qualification_rate = round(qualification_rate, 2)
            stats.transfer_rate = round(transfer_rate, 2)

            results["updated"] += 1

        db.commit()
        logger.info(f"Daily stats updated: {results}")
        return results

    finally:
        db.close()


# =============================================================================
# RESET DAILY PHONE COUNTS TASK
# =============================================================================

@celery_app.task(name='app.workers.outbound_calling_tasks.reset_daily_phone_counts')
def reset_daily_phone_counts():
    """
    Reset daily call counts for all phone numbers.

    This task runs at midnight (scheduled via beat).
    """
    logger.info("Resetting daily phone call counts")

    db = get_db()

    try:
        updated = db.query(OutboundPhoneNumber).update({
            OutboundPhoneNumber.calls_today: 0,
            OutboundPhoneNumber.last_reset_at: datetime.utcnow(),
        })

        db.commit()
        logger.info(f"Reset call counts for {updated} phone numbers")

        return {"reset_count": updated}

    finally:
        db.close()


# =============================================================================
# PROCESS CALLBACKS TASK
# =============================================================================

@celery_app.task(name='app.workers.outbound_calling_tasks.process_callbacks')
def process_callbacks(batch_size: int = 10):
    """
    Process high-priority callback queue.

    This task processes callbacks scheduled for qualified leads.
    """
    logger.info("Processing callback queue")

    db = get_db()

    try:
        now = datetime.utcnow()

        # Get due callbacks
        callbacks = db.query(OutboundCallback).filter(
            OutboundCallback.status == 'pending',
            OutboundCallback.callback_scheduled_for <= now,
            OutboundCallback.attempts < OutboundCallback.max_attempts,
        ).order_by(
            OutboundCallback.priority.desc(),
            OutboundCallback.callback_scheduled_for,
        ).limit(batch_size).all()

        results = {
            "processed": 0,
            "triggered": 0,
        }

        for callback in callbacks:
            # If there's an associated call, trigger retry
            if callback.call_id:
                call = db.query(OutboundCall).filter(
                    OutboundCall.id == callback.call_id
                ).first()

                if call:
                    call.status = 'pending'
                    call.next_call_at = datetime.utcnow()
                    call.priority = callback.priority

            callback.attempts += 1
            callback.status = 'in_progress'

            results["processed"] += 1

        db.commit()

        # Trigger process_pending_calls
        if results["processed"] > 0:
            process_pending_calls.delay(batch_size=results["processed"])
            results["triggered"] = results["processed"]

        logger.info(f"Callbacks processed: {results}")
        return results

    finally:
        db.close()
