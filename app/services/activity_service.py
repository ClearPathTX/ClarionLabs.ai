"""
User Activity Service

Handles user activity tracking, presence management, and usage analytics.
Uses Redis for real-time presence and PostgreSQL for historical data.
"""
import json
import os
from datetime import datetime, timedelta
from typing import Optional, Dict, Any, List
from loguru import logger
import redis

from sqlalchemy.orm import Session
from sqlalchemy import func, desc, and_

from app.models.activity_models import UserActivity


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
        logger.warning("Redis connection failed, presence tracking will be disabled")
        return None


redis_client = get_redis_client()


# Redis key prefixes
PRESENCE_PREFIX = "presence:"
ACTIVE_USERS_SET = "active_users"
RATE_LIMIT_PREFIX = "rate_limit:"
STATS_DAILY_PREFIX = "stats:daily:"
STATS_HOURLY_PREFIX = "stats:hourly:"

# TTL settings (in seconds)
PRESENCE_TTL = 120  # 2 minutes - user considered offline after this
RATE_LIMIT_TTL = 60  # 1 minute sliding window
STATS_TTL = 172800  # 48 hours for stats counters


class ActivityService:
    """Service for tracking user activity and presence"""

    # =========================================================================
    # PRESENCE TRACKING (Redis)
    # =========================================================================

    @staticmethod
    def update_presence(
        user_id: int,
        current_page: Optional[str] = None,
        ip_address: Optional[str] = None,
    ) -> bool:
        """
        Update user presence in Redis.
        Called on every authenticated request.

        Args:
            user_id: User's ID
            current_page: Current page/endpoint being accessed
            ip_address: User's IP address

        Returns:
            True if successful, False otherwise
        """
        if not redis_client:
            return False

        try:
            presence_data = {
                "user_id": user_id,
                "last_seen": datetime.utcnow().isoformat(),
                "current_page": current_page or "unknown",
                "ip_address": ip_address or "unknown",
            }

            # Set presence with TTL
            redis_client.setex(
                f"{PRESENCE_PREFIX}{user_id}",
                PRESENCE_TTL,
                json.dumps(presence_data),
            )

            # Add to active users set
            redis_client.sadd(ACTIVE_USERS_SET, str(user_id))

            return True
        except Exception as e:
            logger.warning(f"Failed to update presence for user {user_id}: {e}")
            return False

    @staticmethod
    def get_online_users() -> List[Dict[str, Any]]:
        """
        Get all currently online users.

        Returns:
            List of presence data for online users
        """
        if not redis_client:
            return []

        try:
            online_users = []
            user_ids = redis_client.smembers(ACTIVE_USERS_SET)

            for user_id in user_ids:
                presence_data = redis_client.get(f"{PRESENCE_PREFIX}{user_id}")
                if presence_data:
                    try:
                        online_users.append(json.loads(presence_data))
                    except json.JSONDecodeError:
                        pass
                else:
                    # User is no longer online, remove from set
                    redis_client.srem(ACTIVE_USERS_SET, user_id)

            return online_users
        except Exception as e:
            logger.warning(f"Failed to get online users: {e}")
            return []

    @staticmethod
    def get_online_user_count() -> int:
        """Get count of online users"""
        if not redis_client:
            return 0
        try:
            return redis_client.scard(ACTIVE_USERS_SET)
        except Exception:
            return 0

    @staticmethod
    def is_user_online(user_id: int) -> bool:
        """Check if a specific user is online"""
        if not redis_client:
            return False
        try:
            return redis_client.exists(f"{PRESENCE_PREFIX}{user_id}") > 0
        except Exception:
            return False

    # =========================================================================
    # RATE LIMITING (Redis)
    # =========================================================================

    @staticmethod
    def check_rate_limit(
        identifier: str,
        endpoint: str,
        limit: int,
        window_seconds: int = 60,
    ) -> tuple[bool, int]:
        """
        Check and increment rate limit counter.

        Args:
            identifier: IP address or user ID
            endpoint: Endpoint being accessed (or 'global' for all endpoints)
            limit: Maximum requests allowed in window
            window_seconds: Time window in seconds

        Returns:
            Tuple of (is_allowed, current_count)
        """
        if not redis_client:
            return True, 0

        key = f"{RATE_LIMIT_PREFIX}{identifier}:{endpoint}"

        try:
            # Increment counter
            current = redis_client.incr(key)

            # Set expiry on first request
            if current == 1:
                redis_client.expire(key, window_seconds)

            is_allowed = current <= limit
            return is_allowed, current
        except Exception as e:
            logger.warning(f"Rate limit check failed: {e}")
            return True, 0  # Fail open

    @staticmethod
    def get_rate_limit_count(identifier: str, endpoint: str) -> int:
        """Get current rate limit count without incrementing"""
        if not redis_client:
            return 0
        try:
            count = redis_client.get(f"{RATE_LIMIT_PREFIX}{identifier}:{endpoint}")
            return int(count) if count else 0
        except Exception:
            return 0

    # =========================================================================
    # REAL-TIME STATS (Redis)
    # =========================================================================

    @staticmethod
    def increment_daily_stats(date_str: Optional[str] = None) -> None:
        """Increment daily request counter"""
        if not redis_client:
            return

        date_str = date_str or datetime.utcnow().strftime("%Y-%m-%d")
        key = f"{STATS_DAILY_PREFIX}{date_str}:requests"

        try:
            redis_client.incr(key)
            redis_client.expire(key, STATS_TTL)
        except Exception as e:
            logger.warning(f"Failed to increment daily stats: {e}")

    @staticmethod
    def track_unique_user(user_id: int, date_str: Optional[str] = None) -> None:
        """Track unique user for daily active users"""
        if not redis_client or not user_id:
            return

        date_str = date_str or datetime.utcnow().strftime("%Y-%m-%d")
        key = f"{STATS_DAILY_PREFIX}{date_str}:unique_users"

        try:
            redis_client.sadd(key, str(user_id))
            redis_client.expire(key, STATS_TTL)
        except Exception as e:
            logger.warning(f"Failed to track unique user: {e}")

    @staticmethod
    def get_daily_stats(date_str: Optional[str] = None) -> Dict[str, Any]:
        """Get daily statistics from Redis"""
        if not redis_client:
            return {"requests": 0, "unique_users": 0}

        date_str = date_str or datetime.utcnow().strftime("%Y-%m-%d")

        try:
            requests = redis_client.get(f"{STATS_DAILY_PREFIX}{date_str}:requests")
            unique_users = redis_client.scard(f"{STATS_DAILY_PREFIX}{date_str}:unique_users")

            return {
                "date": date_str,
                "requests": int(requests) if requests else 0,
                "unique_users": unique_users or 0,
            }
        except Exception as e:
            logger.warning(f"Failed to get daily stats: {e}")
            return {"date": date_str, "requests": 0, "unique_users": 0}

    # =========================================================================
    # ACTIVITY LOGGING (PostgreSQL)
    # =========================================================================

    @staticmethod
    def log_activity(
        db: Session,
        user_id: Optional[int],
        endpoint: str,
        method: str,
        status_code: Optional[int] = None,
        response_time_ms: Optional[int] = None,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
        resource_type: Optional[str] = None,
        resource_id: Optional[str] = None,
        extra_data: Optional[Dict[str, Any]] = None,
    ) -> Optional[UserActivity]:
        """
        Log a user activity to the database.

        Args:
            db: Database session
            user_id: User's ID (None for unauthenticated)
            endpoint: API endpoint accessed
            method: HTTP method
            status_code: Response status code
            response_time_ms: Response time in milliseconds
            ip_address: Client IP address
            user_agent: Client user agent
            resource_type: Type of resource accessed
            resource_id: ID of resource accessed
            extra_data: Additional metadata

        Returns:
            Created UserActivity or None on error
        """
        try:
            activity = UserActivity(
                user_id=user_id,
                endpoint=endpoint,
                method=method,
                status_code=status_code,
                response_time_ms=response_time_ms,
                ip_address=ip_address,
                user_agent=user_agent[:500] if user_agent else None,
                resource_type=resource_type,
                resource_id=resource_id,
                extra_data=extra_data,
            )
            db.add(activity)
            db.commit()
            return activity
        except Exception as e:
            logger.error(f"Failed to log activity: {e}")
            db.rollback()
            return None

    @staticmethod
    def batch_log_activities(
        db: Session,
        activities: List[Dict[str, Any]],
    ) -> int:
        """
        Batch insert multiple activity records.

        Args:
            db: Database session
            activities: List of activity dictionaries

        Returns:
            Number of activities inserted
        """
        if not activities:
            return 0

        try:
            activity_objects = [
                UserActivity(**activity) for activity in activities
            ]
            db.bulk_save_objects(activity_objects)
            db.commit()
            return len(activity_objects)
        except Exception as e:
            logger.error(f"Failed to batch log activities: {e}")
            db.rollback()
            return 0

    # =========================================================================
    # ANALYTICS QUERIES (PostgreSQL)
    # =========================================================================

    @staticmethod
    def get_user_activity(
        db: Session,
        user_id: int,
        days: int = 7,
        limit: int = 100,
    ) -> List[UserActivity]:
        """Get recent activity for a specific user"""
        since = datetime.utcnow() - timedelta(days=days)
        return (
            db.query(UserActivity)
            .filter(
                UserActivity.user_id == user_id,
                UserActivity.created_at >= since,
            )
            .order_by(desc(UserActivity.created_at))
            .limit(limit)
            .all()
        )

    @staticmethod
    def get_daily_active_users(
        db: Session,
        days: int = 30,
    ) -> List[Dict[str, Any]]:
        """Get daily active user counts"""
        since = datetime.utcnow() - timedelta(days=days)

        results = (
            db.query(
                func.date(UserActivity.created_at).label("date"),
                func.count(func.distinct(UserActivity.user_id)).label("count"),
            )
            .filter(
                UserActivity.created_at >= since,
                UserActivity.user_id.isnot(None),
            )
            .group_by(func.date(UserActivity.created_at))
            .order_by(func.date(UserActivity.created_at))
            .all()
        )

        return [{"date": str(r.date), "count": r.count} for r in results]

    @staticmethod
    def get_top_endpoints(
        db: Session,
        days: int = 30,
        limit: int = 10,
    ) -> List[Dict[str, Any]]:
        """Get most accessed endpoints"""
        since = datetime.utcnow() - timedelta(days=days)

        results = (
            db.query(
                UserActivity.endpoint,
                func.count(UserActivity.id).label("count"),
                func.avg(UserActivity.response_time_ms).label("avg_response_ms"),
            )
            .filter(UserActivity.created_at >= since)
            .group_by(UserActivity.endpoint)
            .order_by(desc(func.count(UserActivity.id)))
            .limit(limit)
            .all()
        )

        return [
            {
                "endpoint": r.endpoint,
                "count": r.count,
                "avg_response_ms": round(r.avg_response_ms, 2) if r.avg_response_ms else None,
            }
            for r in results
        ]

    @staticmethod
    def get_activity_summary(
        db: Session,
        days: int = 30,
    ) -> Dict[str, Any]:
        """Get comprehensive activity summary"""
        since = datetime.utcnow() - timedelta(days=days)

        # Total requests
        total_requests = (
            db.query(func.count(UserActivity.id))
            .filter(UserActivity.created_at >= since)
            .scalar()
        )

        # Unique users
        unique_users = (
            db.query(func.count(func.distinct(UserActivity.user_id)))
            .filter(
                UserActivity.created_at >= since,
                UserActivity.user_id.isnot(None),
            )
            .scalar()
        )

        # Average response time
        avg_response_time = (
            db.query(func.avg(UserActivity.response_time_ms))
            .filter(
                UserActivity.created_at >= since,
                UserActivity.response_time_ms.isnot(None),
            )
            .scalar()
        )

        # Error rate (4xx and 5xx responses)
        error_count = (
            db.query(func.count(UserActivity.id))
            .filter(
                UserActivity.created_at >= since,
                UserActivity.status_code >= 400,
            )
            .scalar()
        )

        error_rate = (error_count / total_requests * 100) if total_requests > 0 else 0

        return {
            "period_days": days,
            "total_requests": total_requests or 0,
            "unique_users": unique_users or 0,
            "avg_response_time_ms": round(avg_response_time, 2) if avg_response_time else None,
            "error_rate_percent": round(error_rate, 2),
            "daily_active_users": ActivityService.get_daily_active_users(db, days),
            "top_endpoints": ActivityService.get_top_endpoints(db, days),
        }

    @staticmethod
    def cleanup_old_activities(
        db: Session,
        retention_days: int = 90,
    ) -> int:
        """
        Delete activities older than retention period.

        Args:
            db: Database session
            retention_days: Days to retain (default 90)

        Returns:
            Number of records deleted
        """
        cutoff = datetime.utcnow() - timedelta(days=retention_days)

        try:
            deleted = (
                db.query(UserActivity)
                .filter(UserActivity.created_at < cutoff)
                .delete(synchronize_session=False)
            )
            db.commit()
            logger.info(f"Cleaned up {deleted} old activity records")
            return deleted
        except Exception as e:
            logger.error(f"Failed to cleanup old activities: {e}")
            db.rollback()
            return 0


# Convenience functions
def update_presence(user_id: int, current_page: str = None, ip_address: str = None) -> bool:
    return ActivityService.update_presence(user_id, current_page, ip_address)


def get_online_users() -> List[Dict[str, Any]]:
    return ActivityService.get_online_users()


def check_rate_limit(identifier: str, endpoint: str, limit: int, window_seconds: int = 60) -> tuple[bool, int]:
    return ActivityService.check_rate_limit(identifier, endpoint, limit, window_seconds)
