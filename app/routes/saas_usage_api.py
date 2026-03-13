"""
SaaS Usage Metering API

Endpoints for viewing organization usage metrics and history.
"""
from typing import Optional

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core.tenant import TenantContext, get_tenant_context
from app.services import usage_service

router = APIRouter(prefix="/saas/usage", tags=["SaaS Usage"])


@router.get("/")
async def get_usage(
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """
    Get current usage summary for the organization.

    Returns daily and monthly counts for all tracked metrics.
    """
    return usage_service.get_usage_summary(db, ctx.organization.id)


@router.get("/history")
async def get_usage_history(
    metric_type: str = "ai_queries",
    period: str = "daily",
    days: int = 30,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """
    Get historical usage data for charting.

    Query params:
    - metric_type: ai_queries, leads_created, api_calls
    - period: daily or monthly
    - days: lookback window (default 30)
    """
    return usage_service.get_usage_history(
        db=db,
        org_id=ctx.organization.id,
        metric_type=metric_type,
        period=period,
        days=days,
    )
