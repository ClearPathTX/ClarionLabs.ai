"""API endpoints for notifications and email management"""
from datetime import datetime
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import desc, and_
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.sqlalchemy_models import (
    User, Notification, CampaignAlert, UserEmailPreference, AdGroupPerformance
)
from app.core.security import get_current_user
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter
from app.core.facility_context import FacilityContext, get_facility_context
from loguru import logger

router = APIRouter(prefix="/notifications", tags=["notifications"])


def _apply_notification_facility_filter(query, facility_id: Optional[str]):
    """Restrict a Notification query to the current facility (Epic 12 Phase 3.10).

    Notifications carry the relevant facility_id in their `extra_data`
    JSONB blob (see `crm_notification_service.notify_crm_event`). When
    a facility is selected we keep:
      - rows whose `extra_data->>'facility_id' = facility_id`
      - rows with NO facility_id tagged (legacy notifications + global
        org-level events like billing alerts that shouldn't disappear
        when a user picks a facility).

    All-facilities mode (`facility_id is None`) is a no-op — every
    notification for the user is returned.
    """
    if facility_id is None:
        return query
    from sqlalchemy import or_ as _or, String as _String
    # Postgres path uses the JSONB ->> operator via SQLAlchemy's astext.
    # For SQLite tests, extra_data is TEXT — fall back to substring match.
    try:
        astext_col = Notification.extra_data["facility_id"].astext
        return query.filter(
            _or(
                astext_col == facility_id,
                astext_col.is_(None),
                Notification.extra_data.is_(None),
            )
        )
    except Exception:
        # SQLite / non-JSONB backend — extra_data stored as JSON-encoded
        # TEXT. Use a LIKE on the serialized form as a defensive fallback.
        like_pattern = f'%"facility_id": "{facility_id}"%'
        return query.filter(
            _or(
                Notification.extra_data.is_(None),
                Notification.extra_data.cast(_String).like(like_pattern),
                # Legacy rows without facility_id tag should still appear.
                ~Notification.extra_data.cast(_String).like('%"facility_id"%'),
            )
        )


# Pydantic schemas
class EmailPreferenceCreate(BaseModel):
    email: EmailStr = Field(..., max_length=254)
    is_primary: bool = False


class EmailPreferenceUpdate(BaseModel):
    email_notifications_enabled: Optional[bool] = None
    campaign_alerts_enabled: Optional[bool] = None
    weekly_digest_enabled: Optional[bool] = None


class EmailPreferenceResponse(BaseModel):
    id: int
    user_id: int
    email: str
    is_primary: bool
    is_verified: bool
    email_notifications_enabled: bool
    campaign_alerts_enabled: bool
    weekly_digest_enabled: bool
    created_at: datetime

    class Config:
        from_attributes = True


class CampaignAlertCreate(BaseModel):
    campaign_id: int  # REQUIRED - Must link to real campaign
    campaign_name: str  # REQUIRED - Campaign name from Google Ads
    alert_type: str  # 'cost', 'conversions', 'ctr', 'roas', etc.
    threshold_value: float
    comparison_operator: str  # '>', '<', '>=', '<=', '='
    notification_method: str = 'both'  # 'email', 'in_app', 'both'


class CampaignAlertUpdate(BaseModel):
    threshold_value: Optional[float] = None
    is_active: Optional[bool] = None
    notification_method: Optional[str] = None


class CampaignAlertResponse(BaseModel):
    id: int
    user_id: int
    campaign_id: int
    campaign_name: str
    alert_type: str
    threshold_value: float
    comparison_operator: str
    is_active: bool
    notification_method: str
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class CampaignOption(BaseModel):
    campaign_id: int
    campaign_name: str
    total_records: int

    class Config:
        from_attributes = True


class NotificationResponse(BaseModel):
    id: int
    title: str
    message: str
    notification_type: str
    severity: str
    is_read: bool
    related_campaign_id: Optional[int]
    extra_data: Optional[dict]
    created_at: datetime
    read_at: Optional[datetime]

    class Config:
        from_attributes = True


class NotificationStats(BaseModel):
    total: int
    unread: int
    by_type: dict


# Phase 6 — sidebar inbox badge + collapsed-rail count. Returns just the
# numbers the sidebar needs without loading the full notification list.
class AnomalyUnreadSummary(BaseModel):
    count: int
    latest_severity: Optional[str] = None
    oldest_unread_at: Optional[datetime] = None


# Phase 7 — sidebar "Recent runs" badge for template_run_complete
# notifications. Mirrors AnomalyUnreadSummary's shape exactly so the
# frontend can use the same component for both.
class TemplateRunUnreadSummary(BaseModel):
    count: int
    latest_severity: Optional[str] = None
    oldest_unread_at: Optional[datetime] = None


class CampaignMetrics(BaseModel):
    """Campaign performance metrics"""
    total_impressions: int
    total_clicks: int
    total_conversions: float
    avg_ctr: float
    avg_cpc: float
    avg_roas: float
    total_records: int
    ad_group_count: int
    date_range_start: datetime
    date_range_end: datetime


class CampaignDetailResponse(BaseModel):
    """Complete campaign information with alerts and metrics"""
    campaign_id: int
    campaign_name: str
    metrics: CampaignMetrics
    alerts: List[CampaignAlertResponse]
    has_active_alerts: bool
    total_alerts: int


# Email Preference Endpoints
@router.post("/emails", response_model=EmailPreferenceResponse, status_code=status.HTTP_201_CREATED)
def add_email_preference(
    email_data: EmailPreferenceCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Add a new email address for notifications"""
    # Check if email already exists for this user
    existing = db.query(UserEmailPreference).filter(
        and_(
            UserEmailPreference.user_id == current_user.id,
            UserEmailPreference.email == email_data.email
        )
    ).first()

    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This email address is already added to your account"
        )

    # If this is primary, unset other primary emails
    if email_data.is_primary:
        db.query(UserEmailPreference).filter(
            UserEmailPreference.user_id == current_user.id
        ).update({"is_primary": False})

    # Create new email preference (verified by default since user is authenticated)
    email_pref = UserEmailPreference(
        user_id=current_user.id,
        email=email_data.email,
        is_primary=email_data.is_primary,
        is_verified=True,  # No verification needed - user is authenticated
        verification_token=None
    )

    db.add(email_pref)
    db.commit()
    db.refresh(email_pref)

    return email_pref


@router.get("/emails", response_model=List[EmailPreferenceResponse])
def get_email_preferences(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get all email addresses for the current user"""
    email_prefs = db.query(UserEmailPreference).filter(
        UserEmailPreference.user_id == current_user.id
    ).all()

    return email_prefs


@router.patch("/emails/{email_id}", response_model=EmailPreferenceResponse)
def update_email_preference(
    email_id: int,
    update_data: EmailPreferenceUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Update email notification preferences"""
    email_pref = db.query(UserEmailPreference).filter(
        and_(
            UserEmailPreference.id == email_id,
            UserEmailPreference.user_id == current_user.id
        )
    ).first()

    if not email_pref:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Email preference not found"
        )

    # Update fields
    for field, value in update_data.model_dump(exclude_unset=True).items():
        setattr(email_pref, field, value)

    db.commit()
    db.refresh(email_pref)

    return email_pref


@router.delete("/emails/{email_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_email_preference(
    email_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Delete an email address"""
    email_pref = db.query(UserEmailPreference).filter(
        and_(
            UserEmailPreference.id == email_id,
            UserEmailPreference.user_id == current_user.id
        )
    ).first()

    if not email_pref:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Email preference not found"
        )

    db.delete(email_pref)
    db.commit()

    return None


# Campaign Endpoints (for dropdown/selection)
@router.get("/campaigns", response_model=List[CampaignOption])
def get_available_campaigns(
    current_user: User = Depends(get_current_user),
    marketing_db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Get list of available campaigns from Google Ads data.
    Used to populate campaign dropdown in alert creation form.
    """
    from sqlalchemy import func

    campaigns = marketing_db.query(
        AdGroupPerformance.campaign_id,
        AdGroupPerformance.campaign_name,
        func.count(AdGroupPerformance.id).label('total_records')
    ).filter(
        AdGroupPerformance.organization_id == ctx.org_id
    ).group_by(
        AdGroupPerformance.campaign_id,
        AdGroupPerformance.campaign_name
    ).order_by(
        AdGroupPerformance.campaign_name
    ).all()

    return [
        CampaignOption(
            campaign_id=camp.campaign_id,
            campaign_name=camp.campaign_name,
            total_records=camp.total_records
        )
        for camp in campaigns
    ]


@router.get("/campaigns/details", response_model=List[CampaignDetailResponse])
def get_campaigns_with_details(
    current_user: User = Depends(get_current_user),
    app_db: Session = Depends(get_db),
    marketing_db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Get comprehensive campaign information including metrics and alerts.
    Returns all campaigns with their performance data and associated alerts.
    Perfect for a tabbed campaign overview interface.
    """
    from sqlalchemy import func, distinct

    # Get all campaigns with metrics
    campaigns = marketing_db.query(
        AdGroupPerformance.campaign_id,
        AdGroupPerformance.campaign_name,
        func.count(AdGroupPerformance.id).label('total_records'),
        func.sum(AdGroupPerformance.impressions).label('total_impressions'),
        func.sum(AdGroupPerformance.clicks).label('total_clicks'),
        func.sum(AdGroupPerformance.conversions).label('total_conversions'),
        func.avg(AdGroupPerformance.click_through_rate).label('avg_ctr'),
        func.avg(AdGroupPerformance.average_cpc).label('avg_cpc'),
        func.avg(AdGroupPerformance.roas).label('avg_roas'),
        func.min(AdGroupPerformance.date).label('first_date'),
        func.max(AdGroupPerformance.date).label('last_date')
    ).filter(
        AdGroupPerformance.organization_id == ctx.org_id
    ).group_by(
        AdGroupPerformance.campaign_id,
        AdGroupPerformance.campaign_name
    ).order_by(
        AdGroupPerformance.campaign_name
    ).all()

    result = []

    for camp in campaigns:
        # Get ad group count for this campaign
        ad_group_count = marketing_db.query(
            func.count(distinct(AdGroupPerformance.ad_group_id))
        ).filter(
            AdGroupPerformance.campaign_id == camp.campaign_id,
            AdGroupPerformance.organization_id == ctx.org_id,
        ).scalar()

        # Get alerts for this campaign
        campaign_alerts = app_db.query(CampaignAlert).filter(
            and_(
                CampaignAlert.user_id == current_user.id,
                CampaignAlert.campaign_id == camp.campaign_id
            )
        ).all()

        # Count active alerts
        active_alerts = sum(1 for alert in campaign_alerts if alert.is_active)

        # Build metrics object
        metrics = CampaignMetrics(
            total_impressions=camp.total_impressions or 0,
            total_clicks=camp.total_clicks or 0,
            total_conversions=camp.total_conversions or 0.0,
            avg_ctr=camp.avg_ctr or 0.0,
            avg_cpc=camp.avg_cpc or 0.0,
            avg_roas=camp.avg_roas or 0.0,
            total_records=camp.total_records,
            ad_group_count=ad_group_count or 0,
            date_range_start=camp.first_date,
            date_range_end=camp.last_date
        )

        # Build campaign detail response
        campaign_detail = CampaignDetailResponse(
            campaign_id=camp.campaign_id,
            campaign_name=camp.campaign_name,
            metrics=metrics,
            alerts=[CampaignAlertResponse.model_validate(alert) for alert in campaign_alerts],
            has_active_alerts=active_alerts > 0,
            total_alerts=len(campaign_alerts)
        )

        result.append(campaign_detail)

    return result


@router.get("/campaigns/{campaign_id}/details", response_model=CampaignDetailResponse)
def get_campaign_details(
    campaign_id: int,
    current_user: User = Depends(get_current_user),
    app_db: Session = Depends(get_db),
    marketing_db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Get detailed information for a specific campaign including metrics and alerts.
    """
    from sqlalchemy import func, distinct

    # Get campaign with metrics
    campaign = marketing_db.query(
        AdGroupPerformance.campaign_id,
        AdGroupPerformance.campaign_name,
        func.count(AdGroupPerformance.id).label('total_records'),
        func.sum(AdGroupPerformance.impressions).label('total_impressions'),
        func.sum(AdGroupPerformance.clicks).label('total_clicks'),
        func.sum(AdGroupPerformance.conversions).label('total_conversions'),
        func.avg(AdGroupPerformance.click_through_rate).label('avg_ctr'),
        func.avg(AdGroupPerformance.average_cpc).label('avg_cpc'),
        func.avg(AdGroupPerformance.roas).label('avg_roas'),
        func.min(AdGroupPerformance.date).label('first_date'),
        func.max(AdGroupPerformance.date).label('last_date')
    ).filter(
        AdGroupPerformance.campaign_id == campaign_id,
        AdGroupPerformance.organization_id == ctx.org_id,
    ).group_by(
        AdGroupPerformance.campaign_id,
        AdGroupPerformance.campaign_name
    ).first()

    if not campaign:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Campaign {campaign_id} not found"
        )

    # Get ad group count
    ad_group_count = marketing_db.query(
        func.count(distinct(AdGroupPerformance.ad_group_id))
    ).filter(
        AdGroupPerformance.campaign_id == campaign_id,
        AdGroupPerformance.organization_id == ctx.org_id,
    ).scalar()

    # Get alerts for this campaign
    campaign_alerts = app_db.query(CampaignAlert).filter(
        and_(
            CampaignAlert.user_id == current_user.id,
            CampaignAlert.campaign_id == campaign_id
        )
    ).all()

    # Count active alerts
    active_alerts = sum(1 for alert in campaign_alerts if alert.is_active)

    # Build metrics object
    metrics = CampaignMetrics(
        total_impressions=campaign.total_impressions or 0,
        total_clicks=campaign.total_clicks or 0,
        total_conversions=campaign.total_conversions or 0.0,
        avg_ctr=campaign.avg_ctr or 0.0,
        avg_cpc=campaign.avg_cpc or 0.0,
        avg_roas=campaign.avg_roas or 0.0,
        total_records=campaign.total_records,
        ad_group_count=ad_group_count or 0,
        date_range_start=campaign.first_date,
        date_range_end=campaign.last_date
    )

    return CampaignDetailResponse(
        campaign_id=campaign.campaign_id,
        campaign_name=campaign.campaign_name,
        metrics=metrics,
        alerts=[CampaignAlertResponse.model_validate(alert) for alert in campaign_alerts],
        has_active_alerts=active_alerts > 0,
        total_alerts=len(campaign_alerts)
    )


# Campaign Alert Endpoints
@router.post("/alerts", response_model=CampaignAlertResponse, status_code=status.HTTP_201_CREATED)
def create_campaign_alert(
    alert_data: CampaignAlertCreate,
    current_user: User = Depends(get_current_user),
    app_db: Session = Depends(get_db),
    marketing_db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Create a new campaign alert linked to real campaign data.

    The campaign_id and campaign_name must match existing data in ad_group_performance table.
    """
    # Validate campaign exists in marketing database
    campaign_exists = marketing_db.query(AdGroupPerformance).filter(
        AdGroupPerformance.campaign_id == alert_data.campaign_id,
        AdGroupPerformance.organization_id == ctx.org_id,
    ).first()

    if not campaign_exists:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Campaign ID {alert_data.campaign_id} not found in marketing data. Please select a valid campaign."
        )

    # Validate comparison operator
    valid_operators = ['>', '<', '>=', '<=', '=']
    if alert_data.comparison_operator not in valid_operators:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid comparison operator. Must be one of: {', '.join(valid_operators)}"
        )

    # Validate alert type
    valid_alert_types = ['cost', 'conversions', 'ctr', 'roas', 'clicks', 'impressions', 'cpc']
    if alert_data.alert_type not in valid_alert_types:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid alert type. Must be one of: {', '.join(valid_alert_types)}"
        )

    # Create alert
    alert = CampaignAlert(
        user_id=current_user.id,
        organization_id=ctx.org_id,
        campaign_id=alert_data.campaign_id,
        campaign_name=alert_data.campaign_name,
        alert_type=alert_data.alert_type,
        threshold_value=alert_data.threshold_value,
        comparison_operator=alert_data.comparison_operator,
        notification_method=alert_data.notification_method
    )

    app_db.add(alert)
    app_db.commit()
    app_db.refresh(alert)

    logger.info(f"Created campaign alert for user_id={current_user.id}: {alert.campaign_name} {alert.alert_type} {alert.comparison_operator} {alert.threshold_value}")

    return alert


@router.get("/alerts", response_model=List[CampaignAlertResponse])
def get_campaign_alerts(
    active_only: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get all campaign alerts for the current user"""
    query = db.query(CampaignAlert).filter(
        CampaignAlert.user_id == current_user.id
    )

    if active_only:
        query = query.filter(CampaignAlert.is_active == True)

    alerts = query.order_by(desc(CampaignAlert.created_at)).all()

    return alerts


@router.patch("/alerts/{alert_id}", response_model=CampaignAlertResponse)
def update_campaign_alert(
    alert_id: int,
    update_data: CampaignAlertUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Update a campaign alert"""
    alert = db.query(CampaignAlert).filter(
        and_(
            CampaignAlert.id == alert_id,
            CampaignAlert.user_id == current_user.id
        )
    ).first()

    if not alert:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Campaign alert not found"
        )

    # Update fields
    for field, value in update_data.model_dump(exclude_unset=True).items():
        setattr(alert, field, value)

    db.commit()
    db.refresh(alert)

    return alert


@router.delete("/alerts/{alert_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_campaign_alert(
    alert_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Delete a campaign alert"""
    alert = db.query(CampaignAlert).filter(
        and_(
            CampaignAlert.id == alert_id,
            CampaignAlert.user_id == current_user.id
        )
    ).first()

    if not alert:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Campaign alert not found"
        )

    db.delete(alert)
    db.commit()

    return None


# Notification Endpoints
@router.get("/", response_model=List[NotificationResponse])
def get_notifications(
    limit: int = 50,
    unread_only: bool = False,
    notification_type: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
):
    """Get notifications for the current user.

    Epic 12 Phase 3.10 — scoped to the current facility. Notifications
    with a `facility_id` in their `extra_data` show only when that
    facility matches the active selection; notifications without a
    `facility_id` (legacy + org-level events) always show.
    """
    query = db.query(Notification).filter(
        Notification.user_id == current_user.id
    )
    query = _apply_notification_facility_filter(query, fctx.facility_id)

    if unread_only:
        query = query.filter(Notification.is_read == False)

    if notification_type:
        query = query.filter(Notification.notification_type == notification_type)

    notifications = query.order_by(
        desc(Notification.created_at)
    ).limit(limit).all()

    return notifications


@router.get("/stats", response_model=NotificationStats)
def get_notification_stats(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
):
    """Get notification statistics (facility-scoped — Epic 12 Phase 3.10)."""
    base_q = db.query(Notification).filter(
        Notification.user_id == current_user.id
    )
    base_q = _apply_notification_facility_filter(base_q, fctx.facility_id)
    notifications = base_q.all()

    unread_count = sum(1 for n in notifications if not n.is_read)

    by_type = {}
    for notification in notifications:
        by_type[notification.notification_type] = by_type.get(notification.notification_type, 0) + 1

    return {
        "total": len(notifications),
        "unread": unread_count,
        "by_type": by_type
    }


# Phase 6 — sidebar anomaly-inbox summary. Lightweight enough to poll
# every 60s for the badge without loading the full list.
@router.get("/anomalies/unread-summary", response_model=AnomalyUnreadSummary)
def get_anomaly_unread_summary(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
):
    """Return count + latest-severity + oldest-unread for the sidebar badge."""
    q = db.query(Notification).filter(
        Notification.user_id == current_user.id,
        Notification.notification_type == 'anomaly_detected',
        Notification.is_read == False,  # noqa: E712  (SQLAlchemy comparison idiom)
    )
    q = _apply_notification_facility_filter(q, fctx.facility_id)
    rows = q.order_by(Notification.created_at.asc()).all()

    if not rows:
        return AnomalyUnreadSummary(count=0)

    # Pick the worst severity present. critical > warning > info.
    severity_rank = {"info": 0, "warning": 1, "critical": 2}
    worst = max(rows, key=lambda n: severity_rank.get(n.severity or "info", 0))

    return AnomalyUnreadSummary(
        count=len(rows),
        latest_severity=worst.severity,
        oldest_unread_at=rows[0].created_at,
    )


# Phase 7 — sidebar Recent-runs badge. Same shape as the anomaly summary so
# the frontend can use one component for both inbox sources.
@router.get("/template-runs/unread-summary", response_model=TemplateRunUnreadSummary)
def get_template_run_unread_summary(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
):
    """Return count + latest-severity + oldest-unread for the Recent-runs badge."""
    q = db.query(Notification).filter(
        Notification.user_id == current_user.id,
        Notification.notification_type == 'template_run_complete',
        Notification.is_read == False,  # noqa: E712  (SQLAlchemy comparison idiom)
    )
    q = _apply_notification_facility_filter(q, fctx.facility_id)
    rows = q.order_by(Notification.created_at.asc()).all()

    if not rows:
        return TemplateRunUnreadSummary(count=0)

    # 'warning' is the strongest signal a template_run can carry (failed /
    # empty); 'info' is the steady-state. Reuse the same rank so a future
    # 'critical' (e.g. quota exceeded) sorts correctly.
    severity_rank = {"info": 0, "warning": 1, "critical": 2}
    worst = max(rows, key=lambda n: severity_rank.get(n.severity or "info", 0))

    return TemplateRunUnreadSummary(
        count=len(rows),
        latest_severity=worst.severity,
        oldest_unread_at=rows[0].created_at,
    )


@router.patch("/{notification_id}/read", response_model=NotificationResponse)
def mark_notification_read(
    notification_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Mark a notification as read"""
    notification = db.query(Notification).filter(
        and_(
            Notification.id == notification_id,
            Notification.user_id == current_user.id
        )
    ).first()

    if not notification:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notification not found"
        )

    notification.is_read = True
    notification.read_at = datetime.utcnow()

    db.commit()
    db.refresh(notification)

    return notification


@router.post("/mark-all-read")
def mark_all_notifications_read(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Mark all notifications as read"""
    db.query(Notification).filter(
        and_(
            Notification.user_id == current_user.id,
            Notification.is_read == False
        )
    ).update({
        "is_read": True,
        "read_at": datetime.utcnow()
    })

    db.commit()

    return {"message": "All notifications marked as read"}


@router.delete("/{notification_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_notification(
    notification_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Delete a notification"""
    notification = db.query(Notification).filter(
        and_(
            Notification.id == notification_id,
            Notification.user_id == current_user.id
        )
    ).first()

    if not notification:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notification not found"
        )

    db.delete(notification)
    db.commit()

    return None


# =============================================================================
# CRM NOTIFICATION PREFERENCES
# =============================================================================

class CRMNotifPrefResponse(BaseModel):
    event_type: str
    in_app_enabled: bool
    email_enabled: bool

    class Config:
        from_attributes = True


class CRMNotifPrefUpdate(BaseModel):
    event_type: str
    in_app_enabled: Optional[bool] = None
    email_enabled: Optional[bool] = None


@router.get("/crm-preferences", response_model=List[CRMNotifPrefResponse])
def get_crm_notification_prefs(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Get CRM notification preferences for the current user."""
    from app.models.sqlalchemy_models import CRMNotificationPref
    from app.services.crm_notification_service import CRM_EVENT_TYPES, DEFAULT_PREFS

    prefs = (
        db.query(CRMNotificationPref)
        .filter(CRMNotificationPref.user_id == current_user.id)
        .all()
    )
    pref_map = {p.event_type: p for p in prefs}

    result = []
    for event_type in CRM_EVENT_TYPES:
        if event_type in pref_map:
            p = pref_map[event_type]
            result.append(CRMNotifPrefResponse(
                event_type=event_type,
                in_app_enabled=p.in_app_enabled,
                email_enabled=p.email_enabled,
            ))
        else:
            defaults = DEFAULT_PREFS.get(event_type, {"in_app": True, "email": False})
            result.append(CRMNotifPrefResponse(
                event_type=event_type,
                in_app_enabled=defaults["in_app"],
                email_enabled=defaults["email"],
            ))

    return result


@router.patch("/crm-preferences", response_model=CRMNotifPrefResponse)
def update_crm_notification_pref(
    data: CRMNotifPrefUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Update a CRM notification preference."""
    from app.models.sqlalchemy_models import CRMNotificationPref

    pref = (
        db.query(CRMNotificationPref)
        .filter(
            CRMNotificationPref.user_id == current_user.id,
            CRMNotificationPref.event_type == data.event_type,
        )
        .first()
    )

    if not pref:
        pref = CRMNotificationPref(
            organization_id=ctx.org_id,
            user_id=current_user.id,
            event_type=data.event_type,
        )
        db.add(pref)

    if data.in_app_enabled is not None:
        pref.in_app_enabled = data.in_app_enabled
    if data.email_enabled is not None:
        pref.email_enabled = data.email_enabled

    db.commit()
    db.refresh(pref)

    return CRMNotifPrefResponse(
        event_type=pref.event_type,
        in_app_enabled=pref.in_app_enabled,
        email_enabled=pref.email_enabled,
    )
