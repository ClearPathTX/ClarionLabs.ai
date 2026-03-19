"""
Activity Monitoring Models

SQLAlchemy models for user activity tracking and security monitoring.

Tables:
- UserActivity: Request-level activity logging for usage analytics
- SecurityEvent: Security incidents and alerts
"""
from datetime import datetime
from enum import Enum
from typing import Optional, Dict, Any

from sqlalchemy import Column, BigInteger, Integer, String, Text, DateTime, Boolean, ForeignKey, Index
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.db.session import Base


class EventSeverity(str, Enum):
    """Security event severity levels"""
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class SecurityEventType(str, Enum):
    """Types of security events"""
    FAILED_LOGIN = "failed_login"
    RATE_LIMIT_EXCEEDED = "rate_limit_exceeded"
    SUSPICIOUS_ACTIVITY = "suspicious_activity"
    NEW_IP_ADDRESS = "new_ip_address"
    BULK_EXPORT = "bulk_export"
    ADMIN_ACTION = "admin_action"
    UNUSUAL_HOURS = "unusual_hours"
    ACCOUNT_LOCKED = "account_locked"


class UserActivity(Base):
    """
    User activity tracking for usage analytics.

    Captures every API request with metadata for:
    - Usage analytics (feature popularity, session duration)
    - Performance monitoring (response times)
    - Debugging and troubleshooting

    Note: High-volume table - consider retention policies (90 days default).
    """
    __tablename__ = "user_activities"

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=True, index=True)

    # Request details
    endpoint = Column(String(255), nullable=False, index=True)
    method = Column(String(10), nullable=False)  # GET, POST, PUT, DELETE, PATCH
    status_code = Column(Integer, nullable=True, index=True)
    response_time_ms = Column(Integer, nullable=True)

    # Context
    ip_address = Column(String(45), nullable=True)  # Supports IPv6
    user_agent = Column(String(500), nullable=True)

    # Resource tracking (optional)
    resource_type = Column(String(50), nullable=True)  # 'conversation', 'campaign', 'lead', etc.
    resource_id = Column(String(255), nullable=True)
    extra_data = Column(JSONB, nullable=True)  # Flexible additional context

    # Timestamp
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow, nullable=False, index=True)

    # Relationships
    user = relationship("User", foreign_keys=[user_id])

    __table_args__ = (
        Index('ix_user_activities_user_created', 'user_id', 'created_at'),
        Index('ix_user_activities_endpoint_created', 'endpoint', 'created_at'),
        Index('ix_user_activities_resource', 'resource_type', 'resource_id', 'created_at'),
    )

    def __repr__(self):
        return f"<UserActivity(id={self.id}, user_id={self.user_id}, endpoint='{self.endpoint}', method='{self.method}')>"

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for API responses"""
        return {
            "id": self.id,
            "user_id": self.user_id,
            "endpoint": self.endpoint,
            "method": self.method,
            "status_code": self.status_code,
            "response_time_ms": self.response_time_ms,
            "ip_address": self.ip_address,
            "resource_type": self.resource_type,
            "resource_id": self.resource_id,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class SecurityEvent(Base):
    """
    Security event tracking for monitoring and alerting.

    Captures security-relevant events:
    - Failed login attempts (escalating severity)
    - Rate limit violations
    - Suspicious activity patterns
    - Admin actions for audit trail

    Note: Longer retention (1 year) for compliance.
    """
    __tablename__ = "security_events"

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='SET NULL'), nullable=True, index=True)

    # Event classification
    event_type = Column(String(50), nullable=False, index=True)
    severity = Column(String(20), nullable=False, index=True)

    # Context
    ip_address = Column(String(45), nullable=False, index=True)
    user_agent = Column(String(500), nullable=True)
    endpoint = Column(String(255), nullable=True)

    # Details
    description = Column(Text, nullable=True)
    event_metadata = Column(JSONB, nullable=True)

    # Resolution tracking
    is_resolved = Column(Boolean, default=False, nullable=False, index=True)
    resolved_at = Column(DateTime(timezone=True), nullable=True)
    resolved_by = Column(Integer, ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    resolution_notes = Column(Text, nullable=True)

    # Timestamp
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow, nullable=False, index=True)

    # Relationships
    user = relationship("User", foreign_keys=[user_id])
    resolver = relationship("User", foreign_keys=[resolved_by])

    __table_args__ = (
        Index('ix_security_events_type_created', 'event_type', 'created_at'),
        Index('ix_security_events_severity_created', 'severity', 'created_at'),
        Index('ix_security_events_ip_created', 'ip_address', 'created_at'),
    )

    def __repr__(self):
        return f"<SecurityEvent(id={self.id}, type='{self.event_type}', severity='{self.severity}', resolved={self.is_resolved})>"

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for API responses"""
        return {
            "id": self.id,
            "user_id": self.user_id,
            "event_type": self.event_type,
            "severity": self.severity,
            "ip_address": self.ip_address,
            "user_agent": self.user_agent,
            "endpoint": self.endpoint,
            "description": self.description,
            "metadata": self.event_metadata,
            "is_resolved": self.is_resolved,
            "resolved_at": self.resolved_at.isoformat() if self.resolved_at else None,
            "resolved_by": self.resolved_by,
            "resolution_notes": self.resolution_notes,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }

    @classmethod
    def create_failed_login(
        cls,
        ip_address: str,
        user_agent: Optional[str] = None,
        email: Optional[str] = None,
        attempt_count: int = 1,
        user_id: Optional[int] = None,
        organization_id: Optional[str] = None,
    ) -> "SecurityEvent":
        """Factory method for failed login events with escalating severity"""
        if attempt_count >= 5:
            severity = EventSeverity.HIGH.value
        elif attempt_count >= 3:
            severity = EventSeverity.MEDIUM.value
        else:
            severity = EventSeverity.LOW.value

        return cls(
            organization_id=organization_id,
            user_id=user_id,
            event_type=SecurityEventType.FAILED_LOGIN.value,
            severity=severity,
            ip_address=ip_address,
            user_agent=user_agent,
            endpoint="/auth/login",
            description=f"Failed login attempt #{attempt_count}" + (f" for user_id={user_id}" if user_id else ""),
            event_metadata={
                "user_id": user_id,
                "attempt_count": attempt_count,
            }
        )

    @classmethod
    def create_rate_limit(
        cls,
        ip_address: str,
        endpoint: str,
        request_count: int,
        limit: int,
        user_agent: Optional[str] = None,
        user_id: Optional[int] = None,
        organization_id: Optional[str] = None,
    ) -> "SecurityEvent":
        """Factory method for rate limit exceeded events"""
        return cls(
            organization_id=organization_id,
            user_id=user_id,
            event_type=SecurityEventType.RATE_LIMIT_EXCEEDED.value,
            severity=EventSeverity.MEDIUM.value,
            ip_address=ip_address,
            user_agent=user_agent,
            endpoint=endpoint,
            description=f"Rate limit exceeded: {request_count} requests (limit: {limit})",
            event_metadata={
                "request_count": request_count,
                "limit": limit,
            }
        )
