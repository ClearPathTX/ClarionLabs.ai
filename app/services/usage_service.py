"""
Usage Metering Service

Tracks organization usage metrics (AI queries, leads created, etc.)
using PostgreSQL upsert for efficient counting.
"""
from datetime import date, datetime, timedelta
from typing import Optional

from loguru import logger
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models.sqlalchemy_models import OrganizationUsageMetric


def increment_usage(
    db: Session,
    org_id: str,
    metric_type: str,
    count: int = 1,
) -> None:
    """
    Increment a usage metric for an organization.

    Uses PostgreSQL INSERT ON CONFLICT DO UPDATE for atomic upsert.
    Tracks both daily and monthly periods.
    """
    today = date.today()
    month_start = today.replace(day=1)

    for period, period_start in [("daily", today), ("monthly", month_start)]:
        db.execute(
            text("""
                INSERT INTO organization_usage_metrics
                    (id, organization_id, metric_type, period, period_start, count, updated_at)
                VALUES
                    (gen_random_uuid()::text, :org_id, :metric_type, :period, :period_start, :count, NOW())
                ON CONFLICT (organization_id, metric_type, period, period_start)
                DO UPDATE SET
                    count = organization_usage_metrics.count + :count,
                    updated_at = NOW()
            """),
            {
                "org_id": org_id,
                "metric_type": metric_type,
                "period": period,
                "period_start": period_start,
                "count": count,
            },
        )


def get_usage_summary(
    db: Session,
    org_id: str,
) -> dict:
    """
    Get current usage summary for an organization.

    Returns daily and monthly counts for all tracked metrics.
    """
    today = date.today()
    month_start = today.replace(day=1)

    metrics = db.query(OrganizationUsageMetric).filter(
        OrganizationUsageMetric.organization_id == org_id,
        OrganizationUsageMetric.period_start >= month_start,
    ).all()

    daily = {}
    monthly = {}
    for m in metrics:
        if m.period == "daily" and m.period_start == today:
            daily[m.metric_type] = m.count
        elif m.period == "monthly":
            monthly[m.metric_type] = m.count

    return {
        "daily": daily,
        "monthly": monthly,
        "period": {
            "today": today.isoformat(),
            "month_start": month_start.isoformat(),
        },
    }


def get_usage_history(
    db: Session,
    org_id: str,
    metric_type: str = "ai_queries",
    period: str = "daily",
    days: int = 30,
) -> list:
    """
    Get historical usage data for charting.

    Returns list of {date, count} dicts ordered by date.
    """
    cutoff = date.today() - timedelta(days=days)

    metrics = db.query(OrganizationUsageMetric).filter(
        OrganizationUsageMetric.organization_id == org_id,
        OrganizationUsageMetric.metric_type == metric_type,
        OrganizationUsageMetric.period == period,
        OrganizationUsageMetric.period_start >= cutoff,
    ).order_by(OrganizationUsageMetric.period_start).all()

    return [
        {"date": m.period_start.isoformat(), "count": m.count}
        for m in metrics
    ]
