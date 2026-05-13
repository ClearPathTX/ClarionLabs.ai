"""
Celery tasks for rep analytics background processing.

Tasks:
- Nightly recalculation of daily stats from raw call attempts
- Periodic finalization of call attempts stuck with NULL outcome
- Archival of old call attempts (90+ days)
- Rep session event aggregation
"""

import logging
from datetime import datetime, timedelta
from sqlalchemy import func, and_, or_

from app.workers.celery_app import celery_app
from app.constants.dialer_outcomes import (
    ANSWERED_OUTCOMES,
    MIN_TALK_SECONDS,
    TRANSFERRED_OUTCOMES,
)
from app.db.session import SessionLocal, get_unscoped_session, get_org_scoped_session
from app.models.sqlalchemy_models import (
    DialerCallAttemptDB,
    RepSessionEventDB,
    RepDailyStatsDB,
)

logger = logging.getLogger(__name__)


@celery_app.task(name="recalculate_daily_stats", bind=True)
def recalculate_daily_stats_for_date(self, stat_date_str: str = None):
    """
    Recalculate daily stats from raw call attempts for accuracy.

    Runs nightly at 02:15 UTC. Defaults to the PREVIOUS day rather than the
    current calendar day: at 02:15 UTC most reps haven't started their shift,
    so "today" has near-zero call attempts and rebuilding it produces empty
    rows. The whole point of the nightly recalculation is to absorb the day
    that just finished — that's yesterday in UTC terms.

    Args:
        stat_date_str: ISO format date string (YYYY-MM-DD). If None, uses
            yesterday's date (UTC).
    """
    try:
        if stat_date_str is None:
            stat_date = (datetime.utcnow() - timedelta(days=1)).date()
        else:
            stat_date = datetime.fromisoformat(stat_date_str).date()

        logger.info(f"[RECALC] Starting daily stats recalculation for {stat_date}")

        with SessionLocal() as db:
            # Get all reps who had calls on this date
            reps_with_calls = db.query(
                DialerCallAttemptDB.rep_id
            ).filter(
                func.date(DialerCallAttemptDB.started_at) == stat_date
            ).distinct().all()

            if not reps_with_calls:
                logger.info(f"[RECALC] No calls found for {stat_date}")
                return {"status": "success", "reps_processed": 0}

            reps_processed = 0
            for (rep_id,) in reps_with_calls:
                try:
                    # Get all calls for this rep on this date
                    calls = db.query(DialerCallAttemptDB).filter(
                        and_(
                            DialerCallAttemptDB.rep_id == rep_id,
                            func.date(DialerCallAttemptDB.started_at) == stat_date
                        )
                    ).all()

                    if not calls:
                        continue

                    # Extract organization_id from calls
                    org_id = None
                    for c in calls:
                        if c.organization_id:
                            org_id = c.organization_id
                            break

                    # Calculate aggregates
                    total_calls = len(calls)
                    calls_answered = len([c for c in calls if c.outcome in ANSWERED_OUTCOMES])
                    calls_transferred = len([c for c in calls if c.outcome in TRANSFERRED_OUTCOMES])
                    calls_completed = len([c for c in calls if c.outcome == 'completed'])

                    no_answers = len([c for c in calls if c.outcome == 'no_answer'])
                    busy_signals = len([c for c in calls if c.outcome == 'busy'])
                    voicemails = len([c for c in calls if c.outcome == 'voicemail'])
                    screening_detected = len([c for c in calls if c.outcome == 'screening_detected'])
                    failed_calls = len([c for c in calls if c.outcome == 'failed'])

                    # Calculate timing aggregates (in seconds)
                    ring_times = [c.ring_time for c in calls if c.ring_time]
                    wait_times = [c.wait_time for c in calls if c.wait_time]
                    talk_times = [c.talk_time for c in calls if c.talk_time]

                    total_ring_time = sum(ring_times) if ring_times else 0
                    total_wait_time = sum(wait_times) if wait_times else 0
                    total_talk_time = sum(talk_times) if talk_times else 0

                    avg_ring_time = int(sum(ring_times) / len(ring_times)) if ring_times else None
                    avg_wait_time = int(sum(wait_times) / len(wait_times)) if wait_times else None
                    avg_talk_time = int(sum(talk_times) / len(talk_times)) if talk_times else None

                    # Calculate rates
                    answer_rate = (calls_answered / total_calls * 100) if total_calls > 0 else 0
                    transfer_rate = (calls_transferred / calls_answered * 100) if calls_answered > 0 else 0
                    completion_rate = (calls_completed / total_calls * 100) if total_calls > 0 else 0

                    # Get unique leads
                    unique_leads = len(set([c.lead_id for c in calls if c.lead_id]))

                    # Compute session time from session events
                    total_session_time = 0
                    total_available_time = 0
                    total_paused_time = 0
                    login_count = 0

                    day_start = datetime.combine(stat_date, datetime.min.time())
                    day_end = datetime.combine(stat_date + timedelta(days=1), datetime.min.time())

                    session_events = db.query(RepSessionEventDB).filter(
                        RepSessionEventDB.rep_id == rep_id,
                        RepSessionEventDB.event_timestamp >= day_start,
                        RepSessionEventDB.event_timestamp < day_end,
                    ).order_by(RepSessionEventDB.event_timestamp).all()

                    if session_events:
                        current_session_start = None
                        current_pause_start = None
                        session_paused_time = 0

                        for evt in session_events:
                            if evt.event_type == 'start':
                                current_session_start = evt.event_timestamp
                                session_paused_time = 0
                                current_pause_start = None
                                login_count += 1
                            elif evt.event_type == 'stop' and current_session_start:
                                ts = evt.event_timestamp
                                # Handle timezone-aware vs naive timestamps
                                if hasattr(ts, 'tzinfo') and ts.tzinfo:
                                    ts = ts.replace(tzinfo=None)
                                start_ts = current_session_start
                                if hasattr(start_ts, 'tzinfo') and start_ts.tzinfo:
                                    start_ts = start_ts.replace(tzinfo=None)
                                session_duration = int((ts - start_ts).total_seconds())
                                # If paused when stopped, count remaining pause time
                                if current_pause_start:
                                    pause_ts = current_pause_start
                                    if hasattr(pause_ts, 'tzinfo') and pause_ts.tzinfo:
                                        pause_ts = pause_ts.replace(tzinfo=None)
                                    session_paused_time += int((ts - pause_ts).total_seconds())
                                    current_pause_start = None
                                total_session_time += session_duration
                                total_paused_time += session_paused_time
                                total_available_time += (session_duration - session_paused_time)
                                current_session_start = None
                                session_paused_time = 0
                            elif evt.event_type == 'pause':
                                current_pause_start = evt.event_timestamp
                            elif evt.event_type == 'resume' and current_pause_start:
                                ts = evt.event_timestamp
                                if hasattr(ts, 'tzinfo') and ts.tzinfo:
                                    ts = ts.replace(tzinfo=None)
                                pause_ts = current_pause_start
                                if hasattr(pause_ts, 'tzinfo') and pause_ts.tzinfo:
                                    pause_ts = pause_ts.replace(tzinfo=None)
                                session_paused_time += int((ts - pause_ts).total_seconds())
                                current_pause_start = None

                        # Handle unclosed session (started but never stopped - e.g. crash)
                        if current_session_start:
                            start_ts = current_session_start
                            if hasattr(start_ts, 'tzinfo') and start_ts.tzinfo:
                                start_ts = start_ts.replace(tzinfo=None)
                            # Use the last call time or end of day as session end
                            last_call = max([c.started_at for c in calls]) if calls else day_end
                            if hasattr(last_call, 'tzinfo') and last_call.tzinfo:
                                last_call = last_call.replace(tzinfo=None)
                            session_duration = int((last_call - start_ts).total_seconds())
                            if current_pause_start:
                                pause_ts = current_pause_start
                                if hasattr(pause_ts, 'tzinfo') and pause_ts.tzinfo:
                                    pause_ts = pause_ts.replace(tzinfo=None)
                                session_paused_time += int((last_call - pause_ts).total_seconds())
                            total_session_time += max(session_duration, 0)
                            total_paused_time += max(session_paused_time, 0)
                            total_available_time += max(session_duration - session_paused_time, 0)

                    # UPSERT daily stats
                    from sqlalchemy.dialects.postgresql import insert

                    stmt = insert(RepDailyStatsDB).values(
                        rep_id=rep_id,
                        stat_date=stat_date,
                        total_calls=total_calls,
                        calls_answered=calls_answered,
                        calls_transferred=calls_transferred,
                        calls_completed=calls_completed,
                        no_answers=no_answers,
                        busy_signals=busy_signals,
                        voicemails=voicemails,
                        screening_detected=screening_detected,
                        failed_calls=failed_calls,
                        total_ring_time=total_ring_time,
                        total_wait_time=total_wait_time,
                        total_talk_time=total_talk_time,
                        avg_ring_time=avg_ring_time,
                        avg_wait_time=avg_wait_time,
                        avg_talk_time=avg_talk_time,
                        answer_rate=answer_rate,
                        transfer_rate=transfer_rate,
                        completion_rate=completion_rate,
                        unique_leads_called=unique_leads,
                        first_call_at=min([c.started_at for c in calls]),
                        last_call_at=max([c.started_at for c in calls]),
                        total_session_time_seconds=total_session_time,
                        total_available_time_seconds=total_available_time,
                        total_paused_time_seconds=total_paused_time,
                        login_count=login_count,
                        organization_id=org_id,
                    ).on_conflict_do_update(
                        index_elements=['rep_id', 'stat_date'],
                        set_={
                            'total_calls': total_calls,
                            'calls_answered': calls_answered,
                            'calls_transferred': calls_transferred,
                            'calls_completed': calls_completed,
                            'no_answers': no_answers,
                            'busy_signals': busy_signals,
                            'voicemails': voicemails,
                            'screening_detected': screening_detected,
                            'failed_calls': failed_calls,
                            'total_ring_time': total_ring_time,
                            'total_wait_time': total_wait_time,
                            'total_talk_time': total_talk_time,
                            'avg_ring_time': avg_ring_time,
                            'avg_wait_time': avg_wait_time,
                            'avg_talk_time': avg_talk_time,
                            'answer_rate': answer_rate,
                            'transfer_rate': transfer_rate,
                            'completion_rate': completion_rate,
                            'unique_leads_called': unique_leads,
                            'first_call_at': min([c.started_at for c in calls]),
                            'last_call_at': max([c.started_at for c in calls]),
                            'total_session_time_seconds': total_session_time,
                            'total_available_time_seconds': total_available_time,
                            'total_paused_time_seconds': total_paused_time,
                            'login_count': login_count,
                            'organization_id': org_id,
                            'updated_at': datetime.utcnow(),
                        }
                    )

                    db.execute(stmt)
                    reps_processed += 1
                    logger.info(f"[RECALC] Recalculated stats for rep {rep_id} on {stat_date}: {total_calls} calls")

                except Exception as e:
                    logger.error(f"[RECALC] Failed to recalculate stats for rep {rep_id}: {e}")
                    continue

            db.commit()

        logger.info(f"[RECALC] Completed daily stats recalculation for {stat_date} ({reps_processed} reps)")
        return {"status": "success", "reps_processed": reps_processed, "date": str(stat_date)}

    except Exception as e:
        logger.error(f"[RECALC] Failed to recalculate daily stats: {e}", exc_info=True)
        return {"status": "error", "message": str(e)}


# ---------------------------------------------------------------------------
# Finalize NULL-outcome call attempts by querying Twilio REST API
# ---------------------------------------------------------------------------
# Twilio CallStatus → our outcome taxonomy.
# Note: AMD machine-detected calls (AnsweredBy=machine_*) map to 'no_answer'
# per the new semantic: "lead didn't answer, went to voicemail machine".
# The distinct 'voicemail' outcome is reserved for calls where the rep was
# bridged in but talked for <MIN_TALK_SECONDS — set at transfer-complete time,
# not here.
_TWILIO_STATUS_TO_OUTCOME = {
    'completed': 'completed',  # refined to 'voicemail' below if rep-bridged + short talk
    'busy': 'busy',
    'failed': 'failed',
    'no-answer': 'no_answer',
    'canceled': 'no_answer',
}


@celery_app.task(
    name="app.workers.rep_analytics_tasks.finalize_pending_call_attempts",
    bind=True,
    soft_time_limit=240,
    time_limit=300,
)
def finalize_pending_call_attempts(self, batch_size: int = 200, min_age_minutes: int = 10):
    """
    Recover dialer_call_attempts rows stuck with outcome=NULL.

    Root causes these rows exist:
    - Silent exception in a webhook analytics write (DB pool exhausted, RLS, etc.)
    - Twilio terminal webhook dropped or retried to a stale instance
    - Cross-instance race: call owner died before finalizing

    Strategy:
    - Find rows with outcome IS NULL and started_at < now() - min_age_minutes
      (the age gate avoids racing with in-flight calls that will finalize normally).
    - For each row, call Twilio.calls(sid).fetch() to read the real terminal state.
    - Map Twilio status → outcome. If AMD detected machine and rep was never
      bridged (no transferred_at), emit 'no_answer'. If rep was bridged but
      talk_time < MIN_TALK_SECONDS, emit 'voicemail'. Otherwise map via table.
    - If Twilio has no record of the call either, mark as 'failed' so the row
      doesn't stay pending forever.
    """
    from twilio.rest import Client
    from twilio.base.exceptions import TwilioRestException
    from app.core.config import settings
    from app.services.rep_analytics_service import RepAnalyticsService

    try:
        twilio_client = Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)
    except Exception as e:
        logger.error(f"[FINALIZE] Could not init Twilio client: {e}")
        return {"status": "error", "message": "twilio_init_failed"}

    cutoff = datetime.utcnow() - timedelta(minutes=min_age_minutes)
    # Also cap the lookback so we never scan the entire 90-day history in one shot.
    lookback_floor = datetime.utcnow() - timedelta(days=7)

    finalized = 0
    orphaned = 0
    errors = 0

    with SessionLocal() as db:
        rows = (
            db.query(DialerCallAttemptDB)
            .filter(
                DialerCallAttemptDB.outcome.is_(None),
                DialerCallAttemptDB.started_at < cutoff,
                DialerCallAttemptDB.started_at >= lookback_floor,
            )
            .order_by(DialerCallAttemptDB.started_at.asc())
            .limit(batch_size)
            .all()
        )

        if not rows:
            logger.info("[FINALIZE] No pending call attempts to finalize")
            return {"status": "success", "finalized": 0, "orphaned": 0, "errors": 0}

        logger.info(f"[FINALIZE] Processing {len(rows)} pending call attempts")

        for row in rows:
            try:
                try:
                    tw_call = twilio_client.calls(row.call_sid).fetch()
                except TwilioRestException as te:
                    # 404 → Twilio has no record either. Give up and mark failed.
                    if getattr(te, 'status', None) == 404:
                        outcome = 'failed'
                        ended_at = row.started_at + timedelta(seconds=1)
                        total_duration = 0
                        orphaned += 1
                    else:
                        logger.warning(f"[FINALIZE] Twilio fetch failed for {row.call_sid}: {te}")
                        errors += 1
                        continue
                else:
                    # Only finalize if Twilio considers the call terminal.
                    if tw_call.status not in _TWILIO_STATUS_TO_OUTCOME:
                        # Still in flight on Twilio side — skip, retry next run.
                        continue

                    outcome = _TWILIO_STATUS_TO_OUTCOME[tw_call.status]
                    total_duration = int(tw_call.duration) if tw_call.duration else 0
                    ended_at = tw_call.end_time or datetime.utcnow()
                    if hasattr(ended_at, 'replace') and ended_at.tzinfo is not None:
                        ended_at = ended_at.replace(tzinfo=None)

                    # AMD machine-detected without a rep bridge → no_answer
                    # (transferred_at would have been set when bridging occurred).
                    if tw_call.answered_by in (
                        'machine_start', 'machine_end_beep',
                        'machine_end_silence', 'machine_end_other', 'fax'
                    ) and row.transferred_at is None:
                        outcome = 'no_answer'

                    # Rep was bridged (transferred_at set) but talk_time < threshold
                    # → reclassify successful-looking 'completed' as 'voicemail'
                    # (rep heard the greeting, hung up).
                    if outcome == 'completed' and row.transferred_at is not None:
                        # talk_time = ended_at - transferred_at
                        xa = row.transferred_at
                        if xa.tzinfo is not None:
                            xa = xa.replace(tzinfo=None)
                        computed_talk = int((ended_at - xa).total_seconds())
                        if computed_talk < MIN_TALK_SECONDS:
                            outcome = 'voicemail'

                RepAnalyticsService.complete_call_attempt(
                    call_sid=row.call_sid,
                    outcome=outcome,
                    ended_at=ended_at,
                    total_duration=total_duration,
                    transfer_success=(outcome in TRANSFERRED_OUTCOMES or outcome == 'completed'),
                    organization_id=row.organization_id,
                    db=db,
                )
                finalized += 1

            except Exception as e:
                logger.error(f"[FINALIZE] Failed to finalize {row.call_sid}: {e}")
                errors += 1
                db.rollback()
                continue

        db.commit()

    logger.info(
        f"[FINALIZE] Complete: finalized={finalized} orphaned={orphaned} errors={errors}"
    )
    return {
        "status": "success",
        "finalized": finalized,
        "orphaned": orphaned,
        "errors": errors,
    }


@celery_app.task(name="archive_old_call_attempts", bind=True)
def archive_old_call_attempts(self, days_to_keep: int = 90):
    """
    Archive (delete) old call attempts beyond retention period.

    Runs monthly to maintain database performance and reduce storage.
    Data is useful for trend analysis for 90 days; older data rarely needed.

    Args:
        days_to_keep: Number of days of call attempt data to keep (default: 90).
    """
    try:
        cutoff_date = datetime.utcnow() - timedelta(days=days_to_keep)

        logger.info(f"[ARCHIVE] Starting archival of call attempts older than {cutoff_date}")

        with SessionLocal() as db:
            # Count records to be archived
            count = db.query(DialerCallAttemptDB).filter(
                DialerCallAttemptDB.created_at < cutoff_date
            ).count()

            if count == 0:
                logger.info(f"[ARCHIVE] No call attempts to archive (older than {cutoff_date})")
                return {"status": "success", "archived_count": 0}

            # Delete old call attempts
            # Note: In a production system, you might want to archive to a separate table first
            db.query(DialerCallAttemptDB).filter(
                DialerCallAttemptDB.created_at < cutoff_date
            ).delete()

            db.commit()

            logger.info(f"[ARCHIVE] Archived {count} call attempts older than {cutoff_date}")
            return {"status": "success", "archived_count": count, "cutoff_date": str(cutoff_date)}

    except Exception as e:
        logger.error(f"[ARCHIVE] Failed to archive call attempts: {e}", exc_info=True)
        return {"status": "error", "message": str(e)}


@celery_app.task(name="cleanup_session_events", bind=True)
def cleanup_old_session_events(self, days_to_keep: int = 30):
    """
    Clean up old session events to manage database size.

    Session events are useful for audit trails but can be cleaned up
    after 30 days since we keep daily_stats for longer-term analysis.

    Args:
        days_to_keep: Number of days of session event data to keep (default: 30).
    """
    try:
        cutoff_date = datetime.utcnow() - timedelta(days=days_to_keep)

        logger.info(f"[CLEANUP] Starting cleanup of session events older than {cutoff_date}")

        with SessionLocal() as db:
            # Count records to be cleaned
            count = db.query(RepSessionEventDB).filter(
                RepSessionEventDB.created_at < cutoff_date
            ).count()

            if count == 0:
                logger.info(f"[CLEANUP] No session events to cleanup")
                return {"status": "success", "deleted_count": 0}

            # Delete old session events
            db.query(RepSessionEventDB).filter(
                RepSessionEventDB.created_at < cutoff_date
            ).delete()

            db.commit()

            logger.info(f"[CLEANUP] Cleaned up {count} session events older than {cutoff_date}")
            return {"status": "success", "deleted_count": count, "cutoff_date": str(cutoff_date)}

    except Exception as e:
        logger.error(f"[CLEANUP] Failed to cleanup session events: {e}", exc_info=True)
        return {"status": "error", "message": str(e)}
