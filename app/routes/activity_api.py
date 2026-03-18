"""
Activity Monitoring API

Provides endpoints for:
- Real-time online users (admin)
- User activity history
- Usage analytics dashboard (admin)
- Security events management (admin)
"""
from datetime import datetime, timedelta
from typing import Optional, List
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import func, desc, distinct
from pydantic import BaseModel, Field
from loguru import logger

from app.db.session import get_db
from app.models.activity_models import UserActivity, SecurityEvent, EventSeverity, SecurityEventType
from app.models.sqlalchemy_models import User, Conversation, Message, OrganizationMember
from app.core.pii_encryption import compute_pii_hash
from app.core.security import get_current_user, get_current_admin_user
from app.services.activity_service import ActivityService
from app.services.security_service import SecurityService
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter


router = APIRouter(prefix="/activity", tags=["activity"])


# =============================================================================
# Pydantic Schemas
# =============================================================================

class OnlineUserResponse(BaseModel):
    user_id: int
    email: Optional[str] = None
    full_name: Optional[str] = None
    last_seen: str
    current_page: str
    ip_address: str


class OnlineUsersResponse(BaseModel):
    count: int
    users: List[OnlineUserResponse]


class ActivityRecordResponse(BaseModel):
    id: int
    user_id: Optional[int]
    endpoint: str
    method: str
    status_code: Optional[int]
    response_time_ms: Optional[int]
    ip_address: Optional[str]
    resource_type: Optional[str]
    resource_id: Optional[str]
    created_at: datetime

    class Config:
        from_attributes = True


class DailyActiveUsersResponse(BaseModel):
    date: str
    count: int


class EndpointUsageResponse(BaseModel):
    endpoint: str
    count: int
    avg_response_ms: Optional[float]


class ActivityAnalyticsResponse(BaseModel):
    period_days: int
    total_requests: int
    unique_users: int
    avg_response_time_ms: Optional[float]
    error_rate_percent: float
    daily_active_users: List[DailyActiveUsersResponse]
    top_endpoints: List[EndpointUsageResponse]


class SecurityEventResponse(BaseModel):
    id: int
    user_id: Optional[int]
    event_type: str
    severity: str
    ip_address: str
    user_agent: Optional[str]
    endpoint: Optional[str]
    description: Optional[str]
    metadata: Optional[dict] = Field(default=None, alias="event_metadata")
    is_resolved: bool
    resolved_at: Optional[datetime]
    resolved_by: Optional[int]
    resolution_notes: Optional[str]
    created_at: datetime

    class Config:
        from_attributes = True
        populate_by_name = True


class SecuritySummaryResponse(BaseModel):
    period_days: int
    total_events: int
    total_unresolved: int
    by_severity: dict
    by_type: dict
    unresolved_by_severity: dict


class ResolveEventRequest(BaseModel):
    resolution_notes: Optional[str] = None


class TopOffendingIPResponse(BaseModel):
    ip_address: str
    event_count: int


class UserDetailedProfileResponse(BaseModel):
    """Comprehensive user profile for admin view - EVERYTHING about a user"""
    # Basic Info
    id: int
    email: str
    full_name: Optional[str]
    role: str
    is_active: bool
    is_superuser: bool
    created_at: datetime
    updated_at: Optional[datetime]
    last_login: Optional[datetime]

    # Facility Info (for B.E.N.)
    facility_name: Optional[str]
    facility_npi: Optional[str]
    facility_taxonomy: Optional[str]
    facility_address: Optional[str]
    facility_phone: Optional[str]
    facility_tax_id: Optional[str]

    # Access Permissions
    allowed_campaign_ids: Optional[List]
    allowed_customer_ids: Optional[List]

    # Activity Stats
    total_requests_all_time: int
    total_requests_30_days: int
    total_requests_7_days: int
    total_requests_today: int
    first_activity: Optional[datetime]
    last_activity: Optional[datetime]

    # Usage Patterns
    most_used_endpoints: List[dict]
    peak_activity_hours: List[dict]
    avg_requests_per_day: float
    days_active: int

    # Device/Browser Info
    browsers_used: List[str]
    devices_used: List[str]

    # Security Info
    unique_ips_used: int
    recent_ips: List[dict]
    login_attempts_30_days: int
    failed_login_attempts_30_days: int
    security_events_count: int
    security_events_by_type: dict
    last_security_event: Optional[datetime]

    # Enhanced Security Data
    unresolved_security_events_count: int
    critical_security_events_count: int
    high_security_events_count: int
    rate_limit_violations_30_days: int
    recent_security_events: List[dict]  # Last 10 security events with details

    # Session Info
    is_currently_online: bool
    current_page: Optional[str]
    current_ip: Optional[str]
    last_seen: Optional[str]

    # Resource Usage
    conversations_count: int
    resources_accessed: dict

    # Conversations List
    recent_conversations: List[dict]

    # Recent Activity Log
    recent_activity: List[dict]

    # Performance Metrics
    avg_response_time_ms: Optional[float]
    error_rate_percent: float
    error_count_30_days: int
    success_count_30_days: int

    # Engagement Metrics
    activity_trend: str  # "increasing", "decreasing", "stable"
    activity_trend_percent: float
    activity_rank: int
    total_users_count: int
    days_since_last_active: Optional[int]

    # HTTP Method Breakdown
    http_methods_breakdown: dict  # {"GET": 100, "POST": 50, etc.}

    class Config:
        from_attributes = True


class AllUsersListResponse(BaseModel):
    """List of all users with basic activity stats"""
    id: int
    email: str
    full_name: Optional[str]
    role: str
    is_active: bool
    created_at: datetime
    last_login: Optional[datetime]
    is_online: bool
    total_requests_7_days: int
    last_activity: Optional[datetime]


# =============================================================================
# Online Users Endpoints (Admin)
# =============================================================================

@router.get("/online-users", response_model=OnlineUsersResponse)
async def get_online_users(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get currently online users (Admin only).

    Returns list of users who have made a request in the last 2 minutes.
    """
    online_data = ActivityService.get_online_users()

    # Enrich with user details - only show users from same org
    users = []
    for data in online_data:
        user_id = data.get("user_id")
        if user_id:
            user = db.query(User).join(
                OrganizationMember, OrganizationMember.user_id == User.id
            ).filter(
                User.id == user_id,
                OrganizationMember.organization_id == ctx.org_id,
                OrganizationMember.status == 'active',
            ).first()
            if not user:
                continue
            users.append(OnlineUserResponse(
                user_id=user_id,
                email=user.email if user else None,
                full_name=user.full_name if user else None,
                last_seen=data.get("last_seen", ""),
                current_page=data.get("current_page", "unknown"),
                ip_address=data.get("ip_address", "unknown"),
            ))

    return OnlineUsersResponse(count=len(users), users=users)


@router.get("/online-users/count")
async def get_online_user_count(
    current_user: User = Depends(get_current_user),
):
    """Get count of online users (any authenticated user)."""
    count = ActivityService.get_online_user_count()
    return {"count": count}


# =============================================================================
# User Activity Endpoints
# =============================================================================

@router.get("/my-activity", response_model=List[ActivityRecordResponse])
async def get_my_activity(
    days: int = Query(default=7, ge=1, le=90),
    limit: int = Query(default=50, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Get current user's own activity history.

    Returns recent API requests made by the authenticated user.
    """
    activities = ActivityService.get_user_activity(
        db, current_user.id, days=days, limit=limit
    )
    return activities


@router.get("/user/{user_id}", response_model=List[ActivityRecordResponse])
async def get_user_activity(
    user_id: int,
    days: int = Query(default=7, ge=1, le=90),
    limit: int = Query(default=50, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin_user),
):
    """
    Get specific user's activity history (Admin only).
    """
    activities = ActivityService.get_user_activity(db, user_id, days=days, limit=limit)
    return activities


@router.get("/user/{user_id}/details", response_model=UserDetailedProfileResponse)
async def get_user_details(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get comprehensive details about a specific user (Admin only).

    Returns EVERYTHING about a user including:
    - Profile information
    - Activity statistics
    - Usage patterns
    - Security events
    - Device/browser info
    - IP history
    - Resource access
    """
    # Get user profile - must be in same org
    user = db.query(User).join(
        OrganizationMember, OrganizationMember.user_id == User.id
    ).filter(
        User.id == user_id,
        OrganizationMember.organization_id == ctx.org_id,
        OrganizationMember.status == 'active',
    ).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    now = datetime.utcnow()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    seven_days_ago = now - timedelta(days=7)
    thirty_days_ago = now - timedelta(days=30)

    # Activity counts
    total_all_time = db.query(func.count(UserActivity.id)).filter(
        UserActivity.user_id == user_id
    ).scalar() or 0

    total_30_days = db.query(func.count(UserActivity.id)).filter(
        UserActivity.user_id == user_id,
        UserActivity.created_at >= thirty_days_ago
    ).scalar() or 0

    total_7_days = db.query(func.count(UserActivity.id)).filter(
        UserActivity.user_id == user_id,
        UserActivity.created_at >= seven_days_ago
    ).scalar() or 0

    total_today = db.query(func.count(UserActivity.id)).filter(
        UserActivity.user_id == user_id,
        UserActivity.created_at >= today_start
    ).scalar() or 0

    # First and last activity
    first_activity = db.query(func.min(UserActivity.created_at)).filter(
        UserActivity.user_id == user_id
    ).scalar()

    last_activity = db.query(func.max(UserActivity.created_at)).filter(
        UserActivity.user_id == user_id
    ).scalar()

    # Most used endpoints
    most_used = db.query(
        UserActivity.endpoint,
        func.count(UserActivity.id).label('count')
    ).filter(
        UserActivity.user_id == user_id,
        UserActivity.created_at >= thirty_days_ago
    ).group_by(UserActivity.endpoint).order_by(
        desc(func.count(UserActivity.id))
    ).limit(10).all()

    most_used_endpoints = [{"endpoint": r.endpoint, "count": r.count} for r in most_used]

    # Peak activity hours
    peak_hours = db.query(
        func.extract('hour', UserActivity.created_at).label('hour'),
        func.count(UserActivity.id).label('count')
    ).filter(
        UserActivity.user_id == user_id,
        UserActivity.created_at >= thirty_days_ago
    ).group_by(
        func.extract('hour', UserActivity.created_at)
    ).order_by(desc(func.count(UserActivity.id))).limit(24).all()

    peak_activity_hours = [{"hour": int(r.hour), "count": r.count} for r in peak_hours]

    # Days active
    days_active = db.query(
        func.count(distinct(func.date(UserActivity.created_at)))
    ).filter(
        UserActivity.user_id == user_id
    ).scalar() or 0

    # Average requests per day
    avg_requests_per_day = total_30_days / 30.0 if total_30_days > 0 else 0

    # Unique IPs and recent IPs
    unique_ips = db.query(
        func.count(distinct(UserActivity.ip_address))
    ).filter(
        UserActivity.user_id == user_id,
        UserActivity.ip_address.isnot(None)
    ).scalar() or 0

    recent_ip_data = db.query(
        UserActivity.ip_address,
        func.max(UserActivity.created_at).label('last_seen'),
        func.count(UserActivity.id).label('request_count')
    ).filter(
        UserActivity.user_id == user_id,
        UserActivity.ip_address.isnot(None),
        UserActivity.created_at >= thirty_days_ago
    ).group_by(UserActivity.ip_address).order_by(
        desc(func.max(UserActivity.created_at))
    ).limit(10).all()

    recent_ips = [
        {"ip": r.ip_address, "last_seen": r.last_seen.isoformat(), "requests": r.request_count}
        for r in recent_ip_data
    ]

    # Browser/Device info from user agents
    user_agents = db.query(
        distinct(UserActivity.user_agent)
    ).filter(
        UserActivity.user_id == user_id,
        UserActivity.user_agent.isnot(None),
        UserActivity.created_at >= thirty_days_ago
    ).limit(20).all()

    browsers = set()
    devices = set()
    for ua in user_agents:
        if ua[0]:
            if 'Chrome' in ua[0]:
                browsers.add('Chrome')
            elif 'Firefox' in ua[0]:
                browsers.add('Firefox')
            elif 'Safari' in ua[0]:
                browsers.add('Safari')
            elif 'Edge' in ua[0]:
                browsers.add('Edge')

            if 'Windows' in ua[0]:
                devices.add('Windows')
            elif 'Macintosh' in ua[0]:
                devices.add('Mac')
            elif 'iPhone' in ua[0]:
                devices.add('iPhone')
            elif 'Android' in ua[0]:
                devices.add('Android')
            elif 'Linux' in ua[0]:
                devices.add('Linux')

    # Security events
    security_events_count = db.query(func.count(SecurityEvent.id)).filter(
        SecurityEvent.user_id == user_id
    ).scalar() or 0

    # Login attempts (from activity logs)
    login_attempts = db.query(func.count(UserActivity.id)).filter(
        UserActivity.endpoint == '/auth/login',
        UserActivity.ip_address.in_(
            db.query(distinct(UserActivity.ip_address)).filter(
                UserActivity.user_id == user_id
            )
        ),
        UserActivity.created_at >= thirty_days_ago
    ).scalar() or 0

    # Failed logins for this user
    failed_logins = db.query(func.count(SecurityEvent.id)).filter(
        SecurityEvent.user_id == user_id,
        SecurityEvent.event_type == 'failed_login',
        SecurityEvent.created_at >= thirty_days_ago
    ).scalar() or 0

    # Security events by type
    security_by_type = db.query(
        SecurityEvent.event_type,
        func.count(SecurityEvent.id).label('count')
    ).filter(
        SecurityEvent.user_id == user_id
    ).group_by(SecurityEvent.event_type).all()

    security_events_by_type = {r.event_type: r.count for r in security_by_type}

    last_security_event = db.query(func.max(SecurityEvent.created_at)).filter(
        SecurityEvent.user_id == user_id
    ).scalar()

    # =========================================================================
    # ENHANCED SECURITY DATA
    # =========================================================================

    # Unresolved security events for this user
    unresolved_security_events = db.query(func.count(SecurityEvent.id)).filter(
        SecurityEvent.user_id == user_id,
        SecurityEvent.is_resolved == False
    ).scalar() or 0

    # Critical severity events for this user
    critical_security_events = db.query(func.count(SecurityEvent.id)).filter(
        SecurityEvent.user_id == user_id,
        SecurityEvent.severity == 'critical'
    ).scalar() or 0

    # High severity events for this user
    high_security_events = db.query(func.count(SecurityEvent.id)).filter(
        SecurityEvent.user_id == user_id,
        SecurityEvent.severity == 'high'
    ).scalar() or 0

    # Rate limit violations in last 30 days
    rate_limit_violations = db.query(func.count(SecurityEvent.id)).filter(
        SecurityEvent.user_id == user_id,
        SecurityEvent.event_type == 'rate_limit_exceeded',
        SecurityEvent.created_at >= thirty_days_ago
    ).scalar() or 0

    # Recent security events (last 10 with full details)
    recent_sec_events = db.query(SecurityEvent).filter(
        SecurityEvent.user_id == user_id
    ).order_by(desc(SecurityEvent.created_at)).limit(10).all()

    recent_security_events = [
        {
            "id": evt.id,
            "event_type": evt.event_type,
            "severity": evt.severity,
            "ip_address": evt.ip_address,
            "endpoint": evt.endpoint,
            "description": evt.description,
            "is_resolved": evt.is_resolved,
            "created_at": evt.created_at.isoformat() if evt.created_at else None,
            "resolved_at": evt.resolved_at.isoformat() if evt.resolved_at else None,
        }
        for evt in recent_sec_events
    ]

    # Online status
    is_online = ActivityService.is_user_online(user_id)
    online_data = None
    if is_online:
        online_users = ActivityService.get_online_users()
        for ou in online_users:
            if ou.get('user_id') == user_id:
                online_data = ou
                break

    # Conversations count
    conversations_count = db.query(func.count(Conversation.id)).filter(
        Conversation.user_id == user_id
    ).scalar() or 0

    # Recent Conversations with message count
    conversations = db.query(Conversation).filter(
        Conversation.user_id == user_id
    ).order_by(desc(Conversation.updated_at)).limit(20).all()

    recent_conversations = []
    for conv in conversations:
        # Get message count for each conversation
        msg_count = db.query(func.count(Message.id)).filter(
            Message.conversation_id == conv.id
        ).scalar() or 0
        # Get last message preview
        last_msg = db.query(Message).filter(
            Message.conversation_id == conv.id
        ).order_by(desc(Message.created_at)).first()
        recent_conversations.append({
            "id": conv.id,
            "title": conv.title,
            "created_at": conv.created_at.isoformat() if conv.created_at else None,
            "updated_at": conv.updated_at.isoformat() if conv.updated_at else None,
            "message_count": msg_count,
            "last_message_preview": (last_msg.content[:100] + "..." if len(last_msg.content) > 100 else last_msg.content) if last_msg else None,
            "is_pinned": conv.is_pinned,
            "is_archived": conv.is_archived,
        })

    # Recent Activity Log (last 50 activities)
    recent_activities = db.query(UserActivity).filter(
        UserActivity.user_id == user_id
    ).order_by(desc(UserActivity.created_at)).limit(50).all()

    recent_activity = [
        {
            "id": act.id,
            "endpoint": act.endpoint,
            "method": act.method,
            "status_code": act.status_code,
            "response_time_ms": act.response_time_ms,
            "ip_address": act.ip_address,
            "resource_type": act.resource_type,
            "resource_id": act.resource_id,
            "created_at": act.created_at.isoformat() if act.created_at else None,
        }
        for act in recent_activities
    ]

    # Resources accessed (by type)
    resources = db.query(
        UserActivity.resource_type,
        func.count(distinct(UserActivity.resource_id)).label('count')
    ).filter(
        UserActivity.user_id == user_id,
        UserActivity.resource_type.isnot(None),
        UserActivity.created_at >= thirty_days_ago
    ).group_by(UserActivity.resource_type).all()

    resources_accessed = {r.resource_type: r.count for r in resources}

    # =========================================================================
    # NEW METRICS: Performance, Engagement, HTTP Methods
    # =========================================================================

    # Performance Metrics - Average response time
    avg_response_time = db.query(
        func.avg(UserActivity.response_time_ms)
    ).filter(
        UserActivity.user_id == user_id,
        UserActivity.response_time_ms.isnot(None),
        UserActivity.created_at >= thirty_days_ago
    ).scalar()

    # Error rate (4xx and 5xx responses)
    error_count = db.query(func.count(UserActivity.id)).filter(
        UserActivity.user_id == user_id,
        UserActivity.status_code >= 400,
        UserActivity.created_at >= thirty_days_ago
    ).scalar() or 0

    success_count = db.query(func.count(UserActivity.id)).filter(
        UserActivity.user_id == user_id,
        UserActivity.status_code.isnot(None),
        UserActivity.status_code >= 200,
        UserActivity.status_code < 400,
        UserActivity.created_at >= thirty_days_ago
    ).scalar() or 0

    total_with_status = error_count + success_count
    error_rate = (error_count / total_with_status * 100) if total_with_status > 0 else 0.0

    # Engagement Metrics - Activity trend (compare last 7 days vs previous 7 days)
    fourteen_days_ago = now - timedelta(days=14)

    requests_last_7_days = total_7_days
    requests_prev_7_days = db.query(func.count(UserActivity.id)).filter(
        UserActivity.user_id == user_id,
        UserActivity.created_at >= fourteen_days_ago,
        UserActivity.created_at < seven_days_ago
    ).scalar() or 0

    if requests_prev_7_days > 0:
        trend_percent = ((requests_last_7_days - requests_prev_7_days) / requests_prev_7_days) * 100
    elif requests_last_7_days > 0:
        trend_percent = 100.0  # New activity
    else:
        trend_percent = 0.0

    if trend_percent > 10:
        activity_trend = "increasing"
    elif trend_percent < -10:
        activity_trend = "decreasing"
    else:
        activity_trend = "stable"

    # Activity rank among all users (based on 30-day activity)
    all_user_activity = db.query(
        UserActivity.user_id,
        func.count(UserActivity.id).label('count')
    ).filter(
        UserActivity.created_at >= thirty_days_ago,
        UserActivity.user_id.isnot(None)
    ).group_by(UserActivity.user_id).order_by(
        desc(func.count(UserActivity.id))
    ).all()

    total_active_users = len(all_user_activity)
    activity_rank = 1
    for idx, (uid, count) in enumerate(all_user_activity, 1):
        if uid == user_id:
            activity_rank = idx
            break

    # Total users count (same org)
    org_user_ids = db.query(OrganizationMember.user_id).filter(
        OrganizationMember.organization_id == ctx.org_id,
        OrganizationMember.status == 'active',
    )
    total_users_count = db.query(func.count(User.id)).filter(User.id.in_(org_user_ids)).scalar() or 0

    # Days since last active
    days_since_last_active = None
    if last_activity:
        days_since_last_active = (now - last_activity).days

    # HTTP Method Breakdown
    method_counts = db.query(
        UserActivity.method,
        func.count(UserActivity.id).label('count')
    ).filter(
        UserActivity.user_id == user_id,
        UserActivity.created_at >= thirty_days_ago
    ).group_by(UserActivity.method).all()

    http_methods_breakdown = {r.method: r.count for r in method_counts}

    return UserDetailedProfileResponse(
        # Basic Info
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        is_active=user.is_active,
        is_superuser=user.is_superuser,
        created_at=user.created_at,
        updated_at=user.updated_at,
        last_login=user.last_login,
        # Facility Info
        facility_name=user.facility_name,
        facility_npi=user.facility_npi,
        facility_taxonomy=user.facility_taxonomy,
        facility_address=user.facility_address,
        facility_phone=user.facility_phone,
        facility_tax_id=user.facility_tax_id,
        # Access Permissions (legacy fields removed in multi-tenant migration)
        allowed_campaign_ids=getattr(user, 'allowed_campaign_ids', None),
        allowed_customer_ids=getattr(user, 'allowed_customer_ids', None),
        # Activity Stats
        total_requests_all_time=total_all_time,
        total_requests_30_days=total_30_days,
        total_requests_7_days=total_7_days,
        total_requests_today=total_today,
        first_activity=first_activity,
        last_activity=last_activity,
        # Usage Patterns
        most_used_endpoints=most_used_endpoints,
        peak_activity_hours=peak_activity_hours,
        avg_requests_per_day=round(avg_requests_per_day, 2),
        days_active=days_active,
        # Device/Browser
        browsers_used=list(browsers),
        devices_used=list(devices),
        # Security
        unique_ips_used=unique_ips,
        recent_ips=recent_ips,
        login_attempts_30_days=login_attempts,
        failed_login_attempts_30_days=failed_logins,
        security_events_count=security_events_count,
        security_events_by_type=security_events_by_type,
        last_security_event=last_security_event,
        # Enhanced Security Data
        unresolved_security_events_count=unresolved_security_events,
        critical_security_events_count=critical_security_events,
        high_security_events_count=high_security_events,
        rate_limit_violations_30_days=rate_limit_violations,
        recent_security_events=recent_security_events,
        # Session Info
        is_currently_online=is_online,
        current_page=online_data.get('current_page') if online_data else None,
        current_ip=online_data.get('ip_address') if online_data else None,
        last_seen=online_data.get('last_seen') if online_data else None,
        # Resource Usage
        conversations_count=conversations_count,
        resources_accessed=resources_accessed,
        # Conversations & Activity
        recent_conversations=recent_conversations,
        recent_activity=recent_activity,
        # Performance Metrics
        avg_response_time_ms=round(avg_response_time, 2) if avg_response_time else None,
        error_rate_percent=round(error_rate, 2),
        error_count_30_days=error_count,
        success_count_30_days=success_count,
        # Engagement Metrics
        activity_trend=activity_trend,
        activity_trend_percent=round(trend_percent, 1),
        activity_rank=activity_rank,
        total_users_count=total_users_count,
        days_since_last_active=days_since_last_active,
        # HTTP Method Breakdown
        http_methods_breakdown=http_methods_breakdown,
    )


@router.get("/users", response_model=List[AllUsersListResponse])
async def get_all_users_with_activity(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get all users with their activity status (Admin only).

    Returns a list of all users with:
    - Basic profile info
    - Online status
    - Recent activity stats
    """
    try:
        seven_days_ago = datetime.utcnow() - timedelta(days=7)

        # Get all users in same organization
        org_user_ids = db.query(OrganizationMember.user_id).filter(
            OrganizationMember.organization_id == ctx.org_id,
            OrganizationMember.status == 'active',
        )
        users = db.query(User).filter(User.id.in_(org_user_ids)).order_by(desc(User.last_login)).limit(500).all()

        # Get online users
        online_user_ids = set()
        for ou in ActivityService.get_online_users():
            if ou.get('user_id'):
                online_user_ids.add(ou['user_id'])

        # Get activity counts for last 7 days
        activity_counts = db.query(
            UserActivity.user_id,
            func.count(UserActivity.id).label('count'),
            func.max(UserActivity.created_at).label('last_activity')
        ).filter(
            UserActivity.created_at >= seven_days_ago,
            UserActivity.user_id.isnot(None)
        ).group_by(UserActivity.user_id).all()

        activity_map = {r.user_id: {'count': r.count, 'last': r.last_activity} for r in activity_counts}

        result = []
        for user in users:
            activity_data = activity_map.get(user.id, {'count': 0, 'last': None})
            result.append(AllUsersListResponse(
                id=user.id,
                email=user.email,
                full_name=user.full_name,
                role=user.role,
                is_active=user.is_active,
                created_at=user.created_at,
                last_login=user.last_login,
                is_online=user.id in online_user_ids,
                total_requests_7_days=activity_data['count'],
                last_activity=activity_data['last'],
            ))

        return result
    except Exception as e:
        logger.error(f"Error fetching all users: {e}")
        # Return just the current user if error
        return [AllUsersListResponse(
            id=current_user.id,
            email=current_user.email,
            full_name=current_user.full_name,
            role=current_user.role,
            is_active=current_user.is_active,
            created_at=current_user.created_at,
            last_login=current_user.last_login,
            is_online=False,
            total_requests_7_days=0,
            last_activity=None,
        )]


# =============================================================================
# Analytics Endpoints (Admin)
# =============================================================================

@router.get("/analytics", response_model=ActivityAnalyticsResponse)
async def get_activity_analytics(
    days: int = Query(default=30, ge=1, le=90),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin_user),
):
    """
    Get comprehensive activity analytics (Admin only).

    Returns:
    - Daily active users
    - Top endpoints by usage
    - Average response times
    - Error rates
    """
    summary = ActivityService.get_activity_summary(db, days=days)
    return ActivityAnalyticsResponse(**summary)


@router.get("/analytics/daily-stats")
async def get_daily_stats(
    date: Optional[str] = None,
    current_user: User = Depends(get_current_admin_user),
):
    """
    Get real-time daily stats from Redis (Admin only).

    Provides live counts for today (or specified date).
    """
    return ActivityService.get_daily_stats(date)


# =============================================================================
# Security Events Endpoints (Admin)
# =============================================================================

@router.get("/security-events", response_model=List[SecurityEventResponse])
async def get_security_events(
    event_type: Optional[str] = None,
    severity: Optional[str] = None,
    is_resolved: Optional[bool] = None,
    ip_address: Optional[str] = None,
    days: int = Query(default=7, ge=1, le=365),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get security events with optional filters (Admin only).

    Filters:
    - event_type: failed_login, rate_limit_exceeded, suspicious_activity, etc.
    - severity: low, medium, high, critical
    - is_resolved: true/false
    - ip_address: Filter by specific IP
    """
    events = SecurityService.get_security_events(
        db,
        event_type=event_type,
        severity=severity,
        is_resolved=is_resolved,
        ip_address=ip_address,
        days=days,
        limit=limit,
        offset=offset,
        organization_id=ctx.org_id,
    )
    return events


@router.get("/security-events/summary", response_model=SecuritySummaryResponse)
async def get_security_summary(
    days: int = Query(default=7, ge=1, le=365),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get security events summary for dashboard (Admin only).

    Returns counts by severity and type.
    """
    return SecurityService.get_security_summary(db, days=days, organization_id=ctx.org_id)


@router.get("/security-events/unresolved", response_model=List[SecurityEventResponse])
async def get_unresolved_events(
    severity: Optional[str] = None,
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get unresolved security events (Admin only).

    Useful for security dashboard to show pending issues.
    """
    return SecurityService.get_unresolved_events(db, severity=severity, limit=limit, organization_id=ctx.org_id)


@router.post("/security-events/{event_id}/resolve", response_model=SecurityEventResponse)
async def resolve_security_event(
    event_id: int,
    request: ResolveEventRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Mark a security event as resolved (Admin only).
    """
    event = SecurityService.resolve_event(
        db,
        event_id=event_id,
        resolved_by=current_user.id,
        resolution_notes=request.resolution_notes,
        organization_id=ctx.org_id,
    )

    if not event:
        raise HTTPException(status_code=404, detail="Security event not found")

    return event


@router.get("/security-events/top-ips", response_model=List[TopOffendingIPResponse])
async def get_top_offending_ips(
    days: int = Query(default=7, ge=1, le=90),
    limit: int = Query(default=10, ge=1, le=50),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get IPs with most security events (Admin only).
    """
    return SecurityService.get_top_offending_ips(db, days=days, limit=limit, organization_id=ctx.org_id)


@router.post("/security-events/unblock-ip")
async def unblock_ip(
    ip_address: str = Query(..., description="IP address to unblock"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Unblock a blocked IP address (Admin only).
    """
    success = SecurityService.unblock_ip(ip_address)

    if success:
        # Log the admin action
        SecurityService.log_security_event(
            db,
            event_type=SecurityEventType.ADMIN_ACTION.value,
            severity=EventSeverity.LOW.value,
            ip_address=ip_address,
            description=f"IP unblocked by admin {current_user.email}",
            user_id=current_user.id,
            organization_id=ctx.org_id,
        )
        return {"message": f"IP {ip_address} has been unblocked"}
    else:
        raise HTTPException(status_code=500, detail="Failed to unblock IP")


@router.post("/security-events/unlock-account")
async def unlock_account(
    user_id: int = Query(None, description="User ID to unlock"),
    email: str = Query(None, description="Email of user to unlock (alternative to user_id)"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Unlock a locked user account (Admin only).

    Clears the progressive lockout and failed attempt counters.
    Accepts either user_id or email to identify the account.
    """
    if not user_id and not email:
        raise HTTPException(status_code=400, detail="Provide either user_id or email")

    # Resolve user
    if email and not user_id:
        from app.models.sqlalchemy_models import User as UserModel
        email_hash = compute_pii_hash(email, "email")
        target_user = db.query(UserModel).filter(UserModel.email_hash == email_hash).first()
        if not target_user:
            raise HTTPException(status_code=404, detail=f"User with email {email} not found")
        user_id = target_user.id

    success = SecurityService.unlock_account(user_id)

    if success:
        # Log the admin action
        SecurityService.log_security_event(
            db,
            event_type=SecurityEventType.ADMIN_ACTION.value,
            severity=EventSeverity.LOW.value,
            ip_address="admin",
            description=f"Account {user_id} unlocked by admin {current_user.email}",
            user_id=current_user.id,
            organization_id=ctx.org_id,
        )
        return {"message": f"Account {user_id} has been unlocked"}
    else:
        raise HTTPException(status_code=500, detail="Failed to unlock account")
