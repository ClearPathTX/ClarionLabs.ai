"""
Security Monitoring Service

Handles security event logging, failed login tracking, and anomaly detection.
Uses Redis for real-time tracking and PostgreSQL for persistent audit logs.
"""
import json
import os
from datetime import datetime, timedelta
from typing import Optional, Dict, Any, List
from loguru import logger
import redis

from sqlalchemy.orm import Session
from sqlalchemy import func, desc, and_, or_

from app.models.activity_models import SecurityEvent, SecurityEventType, EventSeverity


# Redis connection
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")


def get_redis_client():
    """Get Redis client with fallback for local development"""
    try:
        client = redis.from_url(REDIS_URL, decode_responses=True)
        client.ping()
        return client
    except redis.exceptions.AuthenticationError:
        logger.warning("Redis auth failed, trying localhost without password")
        return redis.Redis(host='localhost', port=6379, db=0, decode_responses=True)
    except redis.exceptions.ConnectionError:
        logger.warning("Redis connection failed, security tracking will be limited")
        return None


redis_client = get_redis_client()


# Redis key prefixes — IP-based
FAILED_LOGIN_PREFIX = "failed_login:"
BLOCKED_IP_PREFIX = "blocked_ip:"

# Redis key prefixes — per-user account lockout
ACCOUNT_FAILED_PREFIX = "account_failed:"
ACCOUNT_LOCKED_PREFIX = "account_locked:"
ACCOUNT_LOCKOUT_COUNT_PREFIX = "account_lockout_count:"

# TTL settings — IP-based
FAILED_LOGIN_TTL = 900  # 15 minutes
BLOCKED_IP_TTL = 900  # 15 minutes (reduced from 1 hour for faster recovery)

# Rate limits — IP-based
MAX_FAILED_LOGINS = 10  # Block after 10 failed attempts (supports shared office IPs)
LOGIN_RATE_LIMIT_WINDOW = 900  # 15 minute window

# Account lockout settings
MAX_ACCOUNT_FAILED_LOGINS = 5  # Lock account after 5 failed attempts
ACCOUNT_FAILED_LOGIN_TTL = 900  # 15-minute window for counting failures
ACCOUNT_LOCKOUT_COUNT_TTL = 86400  # 24 hours — reset progressive escalation after 24h of no lockouts
CAPTCHA_THRESHOLD = 3  # Require CAPTCHA after 3 failed attempts

# Progressive lockout durations (seconds) — indexed by lockout count (0-based)
PROGRESSIVE_LOCKOUT_DURATIONS = [
    60,    # 1st lockout: 1 minute
    300,   # 2nd lockout: 5 minutes
    900,   # 3rd lockout: 15 minutes
    3600,  # 4th+ lockout: 1 hour
]


class SecurityService:
    """Service for security monitoring and event tracking"""

    # =========================================================================
    # FAILED LOGIN TRACKING (Redis)
    # =========================================================================

    @staticmethod
    def record_failed_login(
        ip_address: str,
        email: Optional[str] = None,
    ) -> tuple[int, bool]:
        """
        Record a failed login attempt.

        Args:
            ip_address: IP address of the attempt
            email: Email that was attempted (if known)

        Returns:
            Tuple of (attempt_count, is_blocked)
        """
        if not redis_client:
            return 1, False

        key = f"{FAILED_LOGIN_PREFIX}{ip_address}"

        try:
            # Increment failed login counter
            count = redis_client.incr(key)

            # Set expiry on first attempt
            if count == 1:
                redis_client.expire(key, FAILED_LOGIN_TTL)

            # Check if should block
            is_blocked = count >= MAX_FAILED_LOGINS

            if is_blocked:
                # Block the IP
                redis_client.setex(
                    f"{BLOCKED_IP_PREFIX}{ip_address}",
                    BLOCKED_IP_TTL,
                    json.dumps({
                        "reason": "too_many_failed_logins",
                        "email": email,
                        "attempt_count": count,
                        "blocked_at": datetime.utcnow().isoformat(),
                    })
                )
                logger.warning(f"IP {ip_address} blocked after {count} failed login attempts")

            return count, is_blocked
        except Exception as e:
            logger.warning(f"Failed to record failed login: {e}")
            return 1, False

    @staticmethod
    def get_failed_login_count(ip_address: str) -> int:
        """Get current failed login count for an IP"""
        if not redis_client:
            return 0
        try:
            count = redis_client.get(f"{FAILED_LOGIN_PREFIX}{ip_address}")
            return int(count) if count else 0
        except Exception:
            return 0

    @staticmethod
    def clear_failed_logins(ip_address: str) -> bool:
        """Clear failed login count (on successful login)"""
        if not redis_client:
            return False
        try:
            redis_client.delete(f"{FAILED_LOGIN_PREFIX}{ip_address}")
            return True
        except Exception:
            return False

    @staticmethod
    def is_ip_blocked(ip_address: str) -> tuple[bool, Optional[str]]:
        """
        Check if an IP is blocked.

        Returns:
            Tuple of (is_blocked, reason)
        """
        if not redis_client:
            return False, None

        try:
            data = redis_client.get(f"{BLOCKED_IP_PREFIX}{ip_address}")
            if data:
                block_info = json.loads(data)
                return True, block_info.get("reason", "blocked")
            return False, None
        except Exception:
            return False, None

    @staticmethod
    def unblock_ip(ip_address: str) -> bool:
        """Manually unblock an IP address"""
        if not redis_client:
            return False
        try:
            redis_client.delete(f"{BLOCKED_IP_PREFIX}{ip_address}")
            redis_client.delete(f"{FAILED_LOGIN_PREFIX}{ip_address}")
            logger.info(f"IP {ip_address} unblocked")
            return True
        except Exception as e:
            logger.error(f"Failed to unblock IP {ip_address}: {e}")
            return False

    # =========================================================================
    # PER-USER ACCOUNT LOCKOUT (Redis)
    # =========================================================================

    @staticmethod
    def record_failed_login_for_user(
        user_id: int,
        email: Optional[str] = None,
    ) -> tuple[int, bool, bool]:
        """
        Record a failed login attempt against a specific user account.

        Returns:
            Tuple of (attempt_count, is_locked, captcha_required)
        """
        if not redis_client:
            return 1, False, False

        key = f"{ACCOUNT_FAILED_PREFIX}{user_id}"

        try:
            count = redis_client.incr(key)

            # Set expiry on first attempt
            if count == 1:
                redis_client.expire(key, ACCOUNT_FAILED_LOGIN_TTL)

            captcha_required = count >= CAPTCHA_THRESHOLD
            is_locked = count >= MAX_ACCOUNT_FAILED_LOGINS

            if is_locked:
                SecurityService._lock_account(user_id, email)

            return count, is_locked, captcha_required
        except Exception as e:
            logger.warning(f"Failed to record user failed login: {e}")
            return 1, False, False

    @staticmethod
    def _lock_account(user_id: int, email: Optional[str] = None) -> None:
        """Lock an account with progressive duration."""
        if not redis_client:
            return

        try:
            # Get current lockout count (how many times previously locked)
            count_key = f"{ACCOUNT_LOCKOUT_COUNT_PREFIX}{user_id}"
            lockout_count = redis_client.incr(count_key)
            redis_client.expire(count_key, ACCOUNT_LOCKOUT_COUNT_TTL)

            # Calculate duration based on lockout count (1-indexed from incr)
            idx = min(lockout_count - 1, len(PROGRESSIVE_LOCKOUT_DURATIONS) - 1)
            duration = PROGRESSIVE_LOCKOUT_DURATIONS[idx]

            # Set lockout flag with TTL
            lock_key = f"{ACCOUNT_LOCKED_PREFIX}{user_id}"
            redis_client.setex(
                lock_key,
                duration,
                json.dumps({
                    "email": email,
                    "user_id": user_id,
                    "lockout_number": lockout_count,
                    "duration_seconds": duration,
                    "locked_at": datetime.utcnow().isoformat(),
                })
            )

            # Clear the failed attempt counter (it served its purpose)
            redis_client.delete(f"{ACCOUNT_FAILED_PREFIX}{user_id}")

            logger.warning(
                f"Account locked: user_id={user_id} email={email} "
                f"lockout #{lockout_count} for {duration}s"
            )
        except Exception as e:
            logger.error(f"Failed to lock account {user_id}: {e}")

    @staticmethod
    def is_account_locked(user_id: int) -> tuple[bool, Optional[Dict[str, Any]]]:
        """
        Check if a user account is locked.

        Returns:
            Tuple of (is_locked, lock_info_dict_or_None)
        """
        if not redis_client:
            return False, None

        try:
            data = redis_client.get(f"{ACCOUNT_LOCKED_PREFIX}{user_id}")
            if data:
                lock_info = json.loads(data)
                ttl = redis_client.ttl(f"{ACCOUNT_LOCKED_PREFIX}{user_id}")
                lock_info["seconds_remaining"] = max(ttl, 0)
                return True, lock_info
            return False, None
        except Exception:
            return False, None

    @staticmethod
    def get_user_failed_login_count(user_id: int) -> int:
        """Get current per-user failed login count."""
        if not redis_client:
            return 0
        try:
            count = redis_client.get(f"{ACCOUNT_FAILED_PREFIX}{user_id}")
            return int(count) if count else 0
        except Exception:
            return 0

    @staticmethod
    def requires_captcha(user_id: int) -> bool:
        """Check if CAPTCHA is required for this user based on failed attempts."""
        return SecurityService.get_user_failed_login_count(user_id) >= CAPTCHA_THRESHOLD

    @staticmethod
    def clear_user_failed_logins(user_id: int) -> bool:
        """Clear per-user failed login count and lockout (on successful login)."""
        if not redis_client:
            return False
        try:
            redis_client.delete(f"{ACCOUNT_FAILED_PREFIX}{user_id}")
            redis_client.delete(f"{ACCOUNT_LOCKED_PREFIX}{user_id}")
            # Note: lockout_count is NOT cleared — progressive escalation persists for 24h
            return True
        except Exception:
            return False

    @staticmethod
    def unlock_account(user_id: int) -> bool:
        """Admin: manually unlock an account and reset all lockout state."""
        if not redis_client:
            return False
        try:
            redis_client.delete(f"{ACCOUNT_FAILED_PREFIX}{user_id}")
            redis_client.delete(f"{ACCOUNT_LOCKED_PREFIX}{user_id}")
            redis_client.delete(f"{ACCOUNT_LOCKOUT_COUNT_PREFIX}{user_id}")
            logger.info(f"Account unlocked by admin: user_id={user_id}")
            return True
        except Exception as e:
            logger.error(f"Failed to unlock account {user_id}: {e}")
            return False

    # =========================================================================
    # SECURITY EVENT LOGGING (PostgreSQL)
    # =========================================================================

    @staticmethod
    def log_security_event(
        db: Session,
        event_type: str,
        severity: str,
        ip_address: str,
        user_agent: Optional[str] = None,
        endpoint: Optional[str] = None,
        description: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        user_id: Optional[int] = None,
        organization_id: Optional[str] = None,
    ) -> Optional[SecurityEvent]:
        """
        Log a security event to the database.

        Args:
            db: Database session
            event_type: Type of event (from SecurityEventType)
            severity: Severity level (from EventSeverity)
            ip_address: Client IP address
            user_agent: Client user agent
            endpoint: API endpoint (if applicable)
            description: Human-readable description
            metadata: Additional event data
            user_id: Associated user ID (if known)

        Returns:
            Created SecurityEvent or None on error
        """
        try:
            event = SecurityEvent(
                organization_id=organization_id,
                user_id=user_id,
                event_type=event_type,
                severity=severity,
                ip_address=ip_address,
                user_agent=user_agent[:500] if user_agent else None,
                endpoint=endpoint,
                description=description,
                event_metadata=metadata,
            )
            db.add(event)
            db.commit()
            db.refresh(event)

            logger.info(f"Security event logged: {event_type} ({severity}) from {ip_address}")
            return event
        except Exception as e:
            logger.error(f"Failed to log security event: {e}")
            db.rollback()
            return None

    @staticmethod
    def log_failed_login_event(
        db: Session,
        ip_address: str,
        email: Optional[str] = None,
        user_agent: Optional[str] = None,
        user_id: Optional[int] = None,
        organization_id: Optional[str] = None,
    ) -> Optional[SecurityEvent]:
        """
        Log a failed login attempt as a security event.
        Automatically escalates severity based on attempt count.
        """
        # Get current attempt count
        attempt_count = SecurityService.get_failed_login_count(ip_address)

        # Record the failed login (increments counter)
        new_count, is_blocked = SecurityService.record_failed_login(ip_address, email)

        # Create security event with appropriate severity
        event = SecurityEvent.create_failed_login(
            ip_address=ip_address,
            user_agent=user_agent,
            email=email,
            attempt_count=new_count,
            user_id=user_id,
            organization_id=organization_id,
        )

        try:
            db.add(event)
            db.commit()
            db.refresh(event)

            if is_blocked:
                logger.warning(f"IP {ip_address} blocked after {new_count} failed login attempts for {email}")

            return event
        except Exception as e:
            logger.error(f"Failed to log failed login event: {e}")
            db.rollback()
            return None

    @staticmethod
    def log_rate_limit_event(
        db: Session,
        ip_address: str,
        endpoint: str,
        request_count: int,
        limit: int,
        user_agent: Optional[str] = None,
        user_id: Optional[int] = None,
        organization_id: Optional[str] = None,
    ) -> Optional[SecurityEvent]:
        """Log a rate limit exceeded event"""
        event = SecurityEvent.create_rate_limit(
            ip_address=ip_address,
            endpoint=endpoint,
            request_count=request_count,
            limit=limit,
            user_agent=user_agent,
            user_id=user_id,
            organization_id=organization_id,
        )

        try:
            db.add(event)
            db.commit()
            db.refresh(event)
            return event
        except Exception as e:
            logger.error(f"Failed to log rate limit event: {e}")
            db.rollback()
            return None

    # =========================================================================
    # SECURITY EVENT QUERIES (PostgreSQL)
    # =========================================================================

    @staticmethod
    def get_security_events(
        db: Session,
        event_type: Optional[str] = None,
        severity: Optional[str] = None,
        is_resolved: Optional[bool] = None,
        ip_address: Optional[str] = None,
        days: int = 7,
        limit: int = 100,
        offset: int = 0,
        organization_id: Optional[str] = None,
    ) -> List[SecurityEvent]:
        """
        Get security events with optional filters.

        Args:
            db: Database session
            event_type: Filter by event type
            severity: Filter by severity
            is_resolved: Filter by resolution status
            ip_address: Filter by IP address
            days: Number of days to look back
            limit: Maximum results to return
            offset: Pagination offset
            organization_id: Filter by organization

        Returns:
            List of matching SecurityEvent objects
        """
        since = datetime.utcnow() - timedelta(days=days)

        query = db.query(SecurityEvent).filter(SecurityEvent.created_at >= since)

        if organization_id:
            query = query.filter(SecurityEvent.organization_id == organization_id)
        if event_type:
            query = query.filter(SecurityEvent.event_type == event_type)
        if severity:
            query = query.filter(SecurityEvent.severity == severity)
        if is_resolved is not None:
            query = query.filter(SecurityEvent.is_resolved == is_resolved)
        if ip_address:
            query = query.filter(SecurityEvent.ip_address == ip_address)

        return (
            query.order_by(desc(SecurityEvent.created_at))
            .offset(offset)
            .limit(limit)
            .all()
        )

    @staticmethod
    def get_unresolved_events(
        db: Session,
        severity: Optional[str] = None,
        limit: int = 50,
        organization_id: Optional[str] = None,
    ) -> List[SecurityEvent]:
        """Get unresolved security events, optionally filtered by severity"""
        query = db.query(SecurityEvent).filter(SecurityEvent.is_resolved == False)

        if organization_id:
            query = query.filter(SecurityEvent.organization_id == organization_id)
        if severity:
            query = query.filter(SecurityEvent.severity == severity)

        return query.order_by(desc(SecurityEvent.created_at)).limit(limit).all()

    @staticmethod
    def get_security_summary(
        db: Session,
        days: int = 7,
        organization_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Get security events summary for dashboard.

        Returns:
            Summary dict with counts by severity and type
        """
        since = datetime.utcnow() - timedelta(days=days)

        base_filters = [SecurityEvent.created_at >= since]
        if organization_id:
            base_filters.append(SecurityEvent.organization_id == organization_id)

        # Events by severity
        severity_counts = (
            db.query(
                SecurityEvent.severity,
                func.count(SecurityEvent.id).label("count"),
            )
            .filter(*base_filters)
            .group_by(SecurityEvent.severity)
            .all()
        )

        # Events by type
        type_counts = (
            db.query(
                SecurityEvent.event_type,
                func.count(SecurityEvent.id).label("count"),
            )
            .filter(*base_filters)
            .group_by(SecurityEvent.event_type)
            .all()
        )

        # Unresolved counts by severity
        unresolved_counts = (
            db.query(
                SecurityEvent.severity,
                func.count(SecurityEvent.id).label("count"),
            )
            .filter(
                *base_filters,
                SecurityEvent.is_resolved == False,
            )
            .group_by(SecurityEvent.severity)
            .all()
        )

        # Total events
        total_events = (
            db.query(func.count(SecurityEvent.id))
            .filter(*base_filters)
            .scalar()
        )

        # Total unresolved
        total_unresolved = (
            db.query(func.count(SecurityEvent.id))
            .filter(
                *base_filters,
                SecurityEvent.is_resolved == False,
            )
            .scalar()
        )

        return {
            "period_days": days,
            "total_events": total_events or 0,
            "total_unresolved": total_unresolved or 0,
            "by_severity": {r.severity: r.count for r in severity_counts},
            "by_type": {r.event_type: r.count for r in type_counts},
            "unresolved_by_severity": {r.severity: r.count for r in unresolved_counts},
        }

    @staticmethod
    def resolve_event(
        db: Session,
        event_id: int,
        resolved_by: int,
        resolution_notes: Optional[str] = None,
        organization_id: Optional[str] = None,
    ) -> Optional[SecurityEvent]:
        """
        Mark a security event as resolved.

        Args:
            db: Database session
            event_id: ID of event to resolve
            resolved_by: User ID resolving the event
            resolution_notes: Optional notes about resolution
            organization_id: If provided, verify event belongs to this org

        Returns:
            Updated SecurityEvent or None if not found
        """
        try:
            query = db.query(SecurityEvent).filter(SecurityEvent.id == event_id)
            if organization_id:
                query = query.filter(SecurityEvent.organization_id == organization_id)
            event = query.first()
            if not event:
                return None

            event.is_resolved = True
            event.resolved_at = datetime.utcnow()
            event.resolved_by = resolved_by
            event.resolution_notes = resolution_notes

            db.commit()
            db.refresh(event)

            logger.info(f"Security event {event_id} resolved by user {resolved_by}")
            return event
        except Exception as e:
            logger.error(f"Failed to resolve security event: {e}")
            db.rollback()
            return None

    @staticmethod
    def get_top_offending_ips(
        db: Session,
        days: int = 7,
        limit: int = 10,
        organization_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Get IPs with most security events"""
        since = datetime.utcnow() - timedelta(days=days)

        filters = [SecurityEvent.created_at >= since]
        if organization_id:
            filters.append(SecurityEvent.organization_id == organization_id)

        results = (
            db.query(
                SecurityEvent.ip_address,
                func.count(SecurityEvent.id).label("event_count"),
            )
            .filter(*filters)
            .group_by(SecurityEvent.ip_address)
            .order_by(desc(func.count(SecurityEvent.id)))
            .limit(limit)
            .all()
        )

        return [
            {"ip_address": r.ip_address, "event_count": r.event_count}
            for r in results
        ]


# Convenience functions
def is_ip_blocked(ip_address: str) -> tuple[bool, Optional[str]]:
    return SecurityService.is_ip_blocked(ip_address)


def record_failed_login(ip_address: str, email: str = None) -> tuple[int, bool]:
    return SecurityService.record_failed_login(ip_address, email)


def clear_failed_logins(ip_address: str) -> bool:
    return SecurityService.clear_failed_logins(ip_address)


def is_account_locked(user_id: int) -> tuple[bool, Optional[Dict[str, Any]]]:
    return SecurityService.is_account_locked(user_id)


def clear_user_failed_logins(user_id: int) -> bool:
    return SecurityService.clear_user_failed_logins(user_id)
