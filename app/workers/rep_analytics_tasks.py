"""
Celery tasks for rep analytics background processing.

Tasks:
- Nightly recalculation of daily stats from raw call attempts
- Archival of old call attempts (90+ days)
- Rep session event aggregation
"""

import logging
from datetime import datetime, timedelta
from sqlalchemy import func, and_

from app.workers.celery_app import celery_app
from app.constants.dialer_outcomes import ANSWERED_OUTCOMES, TRANSFERRED_OUTCOMES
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

    Runs nightly (2 AM) to ensure stats are accurate in case of
    any missed updates during the day.

    Args:
        stat_date_str: ISO format date string (YYYY-MM-DD). If None, uses today's date.
    """
    try:
        if stat_date_str is None:
            stat_date = datetime.utcnow().date()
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
