"""
Rep Analytics Service

Provides methods for tracking rep analytics data:
- Call attempts with timing metrics
- Session events (login/logout/pause/resume)
- Daily aggregated statistics

This service isolates analytics tracking logic to avoid bloating AutoDialerService.
"""

import logging
from datetime import datetime, date
from typing import Optional
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert  # PG insert supports .on_conflict_do_update()
from sqlalchemy.orm import Session

from app.constants.dialer_outcomes import ANSWERED_OUTCOMES, TRANSFERRED_OUTCOMES
from app.db.session import SessionLocal, get_unscoped_session, get_org_scoped_session
from app.models.sqlalchemy_models import (
    DialerCallAttemptDB,
    RepSessionEventDB,
    RepDailyStatsDB,
)

logger = logging.getLogger(__name__)


class RepAnalyticsService:
    """Service for tracking rep analytics data"""

    @staticmethod
    def create_call_attempt(
        call_sid: str,
        lead_id: Optional[int],
        rep_id: int,
        session_id: Optional[int],
        from_number: str,
        to_number: str,
        lead_name: Optional[str] = None,
        lead_state: Optional[str] = None,
        facility_name: Optional[str] = None,
        attempt_number: Optional[int] = None,
        organization_id: Optional[str] = None,
        db: Optional[Session] = None,
    ) -> Optional[DialerCallAttemptDB]:
        """
        Create initial call attempt record when call starts.

        Args:
            call_sid: Twilio call SID
            lead_id: ID of the lead being called
            rep_id: ID of the rep making the call
            session_id: ID of the rep's dialer session
            from_number: Caller ID number
            to_number: Lead's phone number
            lead_name: Lead name (for denormalization)
            lead_state: Lead state (for denormalization)
            facility_name: Facility name (for denormalization)
            attempt_number: Which attempt this is (1, 2, 3...)
            db: Database session (optional, will create if not provided)

        Returns:
            DialerCallAttemptDB record if successful, None on error
        """
        try:
            if db is None:
                db = get_unscoped_session()
                close_session = True
            else:
                close_session = False

            attempt = DialerCallAttemptDB(
                call_sid=call_sid,
                lead_id=lead_id,
                rep_id=rep_id,
                session_id=session_id,
                from_number=from_number,
                to_number=to_number,
                lead_name=lead_name,
                lead_state=lead_state,
                facility_name=facility_name,
                attempt_number=attempt_number,
                organization_id=organization_id,
                status='dialing',
                started_at=datetime.utcnow(),
            )

            db.add(attempt)
            db.commit()

            logger.info(
                f"Created call attempt: call_sid={call_sid}, rep_id={rep_id}, "
                f"to_number={to_number}"
            )

            return attempt

        except Exception as e:
            logger.error(f"Failed to create call attempt: {e}")
            if db:
                db.rollback()
            return None

        finally:
            if close_session and db:
                db.close()

    @staticmethod
    def update_call_status(
        call_sid: str,
        status: str,
        timestamp: datetime,
        organization_id: Optional[str] = None,
        db: Optional[Session] = None,
    ) -> bool:
        """
        Update call status as it progresses.

        Args:
            call_sid: Twilio call SID
            status: New status (ringing, answered, transferred, completed, etc.)
            timestamp: When status change occurred
            db: Database session (optional)

        Returns:
            True if successful, False otherwise
        """
        try:
            if db is None:
                db = get_unscoped_session()
                close_session = True
            else:
                close_session = False

            query = db.query(DialerCallAttemptDB).filter_by(call_sid=call_sid)
            if organization_id is not None:
                query = query.filter(DialerCallAttemptDB.organization_id == organization_id)
            attempt = query.first()

            if not attempt:
                logger.warning(f"Call attempt not found: {call_sid}")
                return False

            # Normalize to timezone-aware UTC so arithmetic with DB columns doesn't throw.
            from datetime import timezone as _tz
            if timestamp.tzinfo is None:
                timestamp = timestamp.replace(tzinfo=_tz.utc)

            def _to_utc_aware(dt):
                if dt is None:
                    return None
                return dt if dt.tzinfo is not None else dt.replace(tzinfo=_tz.utc)

            attempt.status = status

            # Update specific timestamps based on status
            if status == 'ringing':
                attempt.ringing_at = timestamp
            elif status == 'answered':
                attempt.answered_at = timestamp
                # Calculate ring time
                if attempt.ringing_at:
                    attempt.ring_time = int((timestamp - _to_utc_aware(attempt.ringing_at)).total_seconds())
            elif status == 'transferred':
                attempt.transferred_at = timestamp
                # Calculate wait time
                if attempt.answered_at:
                    attempt.wait_time = int((timestamp - _to_utc_aware(attempt.answered_at)).total_seconds())

            db.commit()

            logger.debug(f"Updated call status: {call_sid} -> {status}")

            return True

        except Exception as e:
            logger.error(f"Failed to update call status: {e}")
            if db:
                db.rollback()
            return False

        finally:
            if close_session and db:
                db.close()

    @staticmethod
    def complete_call_attempt(
        call_sid: str,
        outcome: str,
        ended_at: datetime,
        total_duration: Optional[int] = None,
        transfer_success: Optional[bool] = None,
        organization_id: Optional[str] = None,
        db: Optional[Session] = None,
    ) -> bool:
        """
        Finalize call attempt with outcome and timing calculations.

        Args:
            call_sid: Twilio call SID
            outcome: Call outcome (transferred, no_answer, busy, voicemail, failed, etc.)
            ended_at: When call ended
            total_duration: Total call duration in seconds (from Twilio)
            transfer_success: Whether transfer completed successfully
            db: Database session (optional)

        Returns:
            True if successful, False otherwise
        """
        try:
            if db is None:
                db = get_unscoped_session()
                close_session = True
            else:
                close_session = False

            query = db.query(DialerCallAttemptDB).filter_by(call_sid=call_sid)
            if organization_id is not None:
                query = query.filter(DialerCallAttemptDB.organization_id == organization_id)
            attempt = query.first()

            if not attempt:
                logger.warning(f"Call attempt not found: {call_sid}")
                return False

            # Normalize ended_at to timezone-aware UTC so arithmetic with DB
            # columns (which come back as tz-aware) doesn't blow up with
            # "can't subtract offset-naive and offset-aware datetimes".
            from datetime import timezone as _tz
            if ended_at.tzinfo is None:
                ended_at = ended_at.replace(tzinfo=_tz.utc)

            attempt.status = 'completed'
            attempt.outcome = outcome
            attempt.ended_at = ended_at
            attempt.total_duration = total_duration
            attempt.transfer_success = transfer_success

            def _to_utc_aware(dt):
                if dt is None:
                    return None
                return dt if dt.tzinfo is not None else dt.replace(tzinfo=_tz.utc)

            # ⏱️ Calculate talk time (from transfer/rep answer to call end)
            # This is the actual conversation time with the rep
            if attempt.transferred_at and not attempt.talk_time:
                transferred_aware = _to_utc_aware(attempt.transferred_at)
                attempt.talk_time = int((ended_at - transferred_aware).total_seconds())
                logger.info(f"[TIMING] Call {attempt.call_sid} talk_time: {attempt.talk_time}s (from transfer to end)")

            # Calculate wait time if not already set (time from call start to transfer)
            if attempt.started_at and attempt.transferred_at and not attempt.wait_time:
                started_aware = _to_utc_aware(attempt.started_at)
                transferred_aware = _to_utc_aware(attempt.transferred_at)
                attempt.wait_time = int((transferred_aware - started_aware).total_seconds())
                logger.info(f"[TIMING] Call {attempt.call_sid} wait_time: {attempt.wait_time}s (from start to transfer)")

            db.commit()

            logger.info(f"Completed call attempt: {call_sid}, outcome={outcome}")

            # Update daily stats
            if attempt.rep_id:
                RepAnalyticsService.update_daily_stats_for_call(
                    rep_id=attempt.rep_id,
                    call_attempt=attempt,
                    organization_id=organization_id,
                    db=db,
                )

            return True

        except Exception as e:
            logger.error(f"Failed to complete call attempt: {e}")
            if db:
                db.rollback()
            return False

        finally:
            if close_session and db:
                db.close()

    @staticmethod
    def log_session_event(
        session_id: int,
        rep_id: int,
        event_type: str,
        previous_status: Optional[str],
        new_status: str,
        previous_availability: Optional[bool],
        new_availability: bool,
        triggered_by: str = 'user',
        reason: Optional[str] = None,
        active_calls: int = 0,
        completed_today: int = 0,
        transferred_today: int = 0,
        organization_id: Optional[str] = None,
        db: Optional[Session] = None,
    ) -> bool:
        """
        Log a session state change event.

        Args:
            session_id: ID of the rep's dialer session
            rep_id: ID of the rep
            event_type: Type of event (login, logout, start, pause, resume, stop)
            previous_status: Previous dialer status
            new_status: New dialer status
            previous_availability: Previous availability state
            new_availability: New availability state
            triggered_by: Who triggered the event ('user', 'system', 'admin')
            reason: Optional reason for the event
            active_calls: Number of active calls at time of event
            completed_today: Number of calls completed today at time of event
            transferred_today: Number of transfers today at time of event
            db: Database session (optional)

        Returns:
            True if successful, False otherwise
        """
        try:
            if db is None:
                db = get_unscoped_session()
                close_session = True
            else:
                close_session = False

            event = RepSessionEventDB(
                session_id=session_id,
                rep_id=rep_id,
                event_type=event_type,
                previous_status=previous_status,
                new_status=new_status,
                previous_availability=previous_availability,
                new_availability=new_availability,
                event_timestamp=datetime.utcnow(),
                triggered_by=triggered_by,
                reason=reason,
                active_calls_at_event=active_calls,
                completed_today_at_event=completed_today,
                transferred_today_at_event=transferred_today,
                organization_id=organization_id,
            )

            db.add(event)
            db.commit()

            logger.info(
                f"Logged session event: rep_id={rep_id}, type={event_type}, "
                f"status={previous_status}->{new_status}"
            )

            return True

        except Exception as e:
            logger.error(f"Failed to log session event: {e}")
            if db:
                db.rollback()
            return False

        finally:
            if close_session and db:
                db.close()

    @staticmethod
    def update_daily_stats_for_call(
        rep_id: int,
        call_attempt: DialerCallAttemptDB,
        organization_id: Optional[str] = None,
        db: Optional[Session] = None,
    ) -> bool:
        """
        Update daily stats in real-time using PostgreSQL UPSERT.

        Args:
            rep_id: ID of the rep
            call_attempt: The completed call attempt
            db: Database session (optional)

        Returns:
            True if successful, False otherwise
        """
        try:
            if db is None:
                db = get_unscoped_session()
                close_session = True
            else:
                close_session = False

            stat_date = call_attempt.started_at.date() if call_attempt.started_at else date.today()

            # Determine call outcome counters
            calls_answered = 1 if call_attempt.outcome in ANSWERED_OUTCOMES else 0
            calls_transferred = 1 if call_attempt.outcome in TRANSFERRED_OUTCOMES else 0
            calls_completed = 1 if call_attempt.outcome == 'completed' else 0
            no_answers = 1 if call_attempt.outcome == 'no_answer' else 0
            busy_signals = 1 if call_attempt.outcome == 'busy' else 0
            voicemails = 1 if call_attempt.outcome == 'voicemail' else 0
            screening_detected = 1 if call_attempt.outcome == 'screening_detected' else 0
            failed_calls = 1 if call_attempt.outcome == 'failed' else 0

            # Build the update values
            update_values = {
                'total_calls': RepDailyStatsDB.total_calls + 1,
                'calls_answered': RepDailyStatsDB.calls_answered + calls_answered,
                'calls_transferred': RepDailyStatsDB.calls_transferred + calls_transferred,
                'calls_completed': RepDailyStatsDB.calls_completed + calls_completed,
                'no_answers': RepDailyStatsDB.no_answers + no_answers,
                'busy_signals': RepDailyStatsDB.busy_signals + busy_signals,
                'voicemails': RepDailyStatsDB.voicemails + voicemails,
                'screening_detected': RepDailyStatsDB.screening_detected + screening_detected,
                'failed_calls': RepDailyStatsDB.failed_calls + failed_calls,
                'updated_at': datetime.utcnow(),
            }

            # Add timing data if available
            if call_attempt.ring_time:
                update_values['total_ring_time'] = RepDailyStatsDB.total_ring_time + call_attempt.ring_time
            if call_attempt.wait_time:
                update_values['total_wait_time'] = RepDailyStatsDB.total_wait_time + call_attempt.wait_time
            if call_attempt.talk_time:
                update_values['total_talk_time'] = RepDailyStatsDB.total_talk_time + call_attempt.talk_time

            # Update timestamps
            if call_attempt.started_at:
                update_values['first_call_at'] = func.coalesce(RepDailyStatsDB.first_call_at, call_attempt.started_at)
                update_values['last_call_at'] = call_attempt.started_at

            # Insert or update
            stmt = (
                insert(RepDailyStatsDB).values(
                    rep_id=rep_id,
                    stat_date=stat_date,
                    total_calls=1,
                    calls_answered=calls_answered,
                    calls_transferred=calls_transferred,
                    calls_completed=calls_completed,
                    no_answers=no_answers,
                    busy_signals=busy_signals,
                    voicemails=voicemails,
                    screening_detected=screening_detected,
                    failed_calls=failed_calls,
                    total_ring_time=call_attempt.ring_time or 0,
                    total_wait_time=call_attempt.wait_time or 0,
                    total_talk_time=call_attempt.talk_time or 0,
                    unique_leads_called=1 if call_attempt.lead_id else 0,
                    first_call_at=call_attempt.started_at,
                    last_call_at=call_attempt.started_at,
                    organization_id=organization_id,
                    created_at=datetime.utcnow(),
                )
                .on_conflict_do_update(
                    index_elements=['rep_id', 'stat_date'],
                    set_=update_values,
                )
            )

            db.execute(stmt)
            db.commit()

            logger.debug(f"Updated daily stats: rep_id={rep_id}, date={stat_date}")

            return True

        except Exception as e:
            logger.error(f"Failed to update daily stats: {e}")
            if db:
                db.rollback()
            return False

        finally:
            if close_session and db:
                db.close()

    @staticmethod
    def get_call_attempts_for_rep(
        rep_id: int,
        start_date: datetime,
        end_date: datetime,
        organization_id: Optional[str] = None,
        db: Optional[Session] = None,
    ) -> list:
        """
        Get all call attempts for a rep within a date range.

        Args:
            rep_id: ID of the rep
            start_date: Start of date range
            end_date: End of date range
            db: Database session (optional)

        Returns:
            List of DialerCallAttemptDB records
        """
        try:
            if db is None:
                db = get_unscoped_session()
                close_session = True
            else:
                close_session = False

            query = (
                db.query(DialerCallAttemptDB)
                .filter(
                    DialerCallAttemptDB.rep_id == rep_id,
                    DialerCallAttemptDB.started_at >= start_date,
                    DialerCallAttemptDB.started_at <= end_date,
                )
            )
            if organization_id is not None:
                query = query.filter(DialerCallAttemptDB.organization_id == organization_id)
            calls = query.order_by(DialerCallAttemptDB.started_at.desc()).all()

            return calls

        except Exception as e:
            logger.error(f"Failed to get call attempts: {e}")
            return []

        finally:
            if close_session and db:
                db.close()

    @staticmethod
    def get_daily_stats(
        rep_id: int,
        start_date: date,
        end_date: date,
        organization_id: Optional[str] = None,
        db: Optional[Session] = None,
    ) -> list:
        """
        Get daily stats for a rep within a date range.

        Args:
            rep_id: ID of the rep
            start_date: Start date
            end_date: End date
            db: Database session (optional)

        Returns:
            List of RepDailyStatsDB records
        """
        try:
            if db is None:
                db = get_unscoped_session()
                close_session = True
            else:
                close_session = False

            query = (
                db.query(RepDailyStatsDB)
                .filter(
                    RepDailyStatsDB.rep_id == rep_id,
                    RepDailyStatsDB.stat_date >= start_date,
                    RepDailyStatsDB.stat_date <= end_date,
                )
            )
            if organization_id is not None:
                query = query.filter(RepDailyStatsDB.organization_id == organization_id)
            stats = query.order_by(RepDailyStatsDB.stat_date.desc()).all()

            return stats

        except Exception as e:
            logger.error(f"Failed to get daily stats: {e}")
            return []

        finally:
            if close_session and db:
                db.close()
