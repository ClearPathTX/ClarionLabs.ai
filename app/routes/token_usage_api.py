"""
Token Usage Analytics API

Provides endpoints for viewing LLM token usage and costs.
- User-level endpoints: View own usage
- Admin-level endpoints: Platform-wide analytics
"""

import logging
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, desc, text
from sqlalchemy.orm import Session
from pydantic import BaseModel

from app.db.session import get_db
from app.models.sqlalchemy_models import LLMTokenUsage, User
from app.core.security import get_current_active_user, get_current_admin_user
from app.services.token_pricing_service import TokenPricingService
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/token-usage", tags=["Token Usage"])


# =============================================================================
# Response Models
# =============================================================================

class TokenUsageSummary(BaseModel):
    """Summary of token usage for a time period."""
    total_input_tokens: int
    total_output_tokens: int
    total_tokens: int
    total_cost_cents: int
    total_cost_usd: str
    total_api_calls: int
    avg_tokens_per_call: float
    avg_cost_per_call_cents: float
    date_range: Dict[str, str]


class EndpointUsage(BaseModel):
    """Usage breakdown by endpoint."""
    endpoint: str
    total_calls: int
    total_tokens: int
    total_cost_cents: int
    total_cost_usd: str
    avg_tokens_per_call: float


class ModelUsage(BaseModel):
    """Usage breakdown by model."""
    model: str
    total_calls: int
    total_input_tokens: int
    total_output_tokens: int
    total_cost_cents: int
    total_cost_usd: str


class DailyUsage(BaseModel):
    """Daily usage data point for charting."""
    date: str
    total_calls: int
    total_tokens: int
    total_cost_cents: int
    input_tokens: int
    output_tokens: int


class UserUsage(BaseModel):
    """Usage breakdown by user (admin only)."""
    user_id: int
    email: Optional[str]
    total_calls: int
    total_tokens: int
    total_cost_cents: int
    total_cost_usd: str


class RequestTypeUsage(BaseModel):
    """Usage breakdown by request type."""
    request_type: str
    total_calls: int
    total_tokens: int
    total_cost_cents: int
    total_cost_usd: str


# =============================================================================
# User-Level Endpoints
# =============================================================================

@router.get("/summary", response_model=TokenUsageSummary)
async def get_usage_summary(
    days: int = Query(default=30, ge=1, le=365, description="Number of days to include"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get token usage summary for the current user.

    Returns total tokens, costs, and averages for the specified time period.
    """
    try:
        end_date = datetime.utcnow()
        start_date = end_date - timedelta(days=days)

        # Query aggregated stats for user
        result = db.query(
            func.sum(LLMTokenUsage.input_tokens).label('total_input'),
            func.sum(LLMTokenUsage.output_tokens).label('total_output'),
            func.sum(LLMTokenUsage.total_tokens).label('total_tokens'),
            func.sum(LLMTokenUsage.total_cost_cents).label('total_cost'),
            func.count(LLMTokenUsage.id).label('total_calls')
        ).filter(
            LLMTokenUsage.user_id == current_user.id,
            LLMTokenUsage.organization_id == ctx.org_id,
            LLMTokenUsage.created_at >= start_date,
            LLMTokenUsage.created_at <= end_date,
            LLMTokenUsage.error == False
        ).first()

        total_input = result.total_input or 0
        total_output = result.total_output or 0
        total_tokens = result.total_tokens or 0
        total_cost = result.total_cost or 0
        total_calls = result.total_calls or 0

        avg_tokens = total_tokens / total_calls if total_calls > 0 else 0
        avg_cost = total_cost / total_calls if total_calls > 0 else 0

        return TokenUsageSummary(
            total_input_tokens=total_input,
            total_output_tokens=total_output,
            total_tokens=total_tokens,
            total_cost_cents=total_cost,
            total_cost_usd=TokenPricingService.format_cost(total_cost),
            total_api_calls=total_calls,
            avg_tokens_per_call=round(avg_tokens, 2),
            avg_cost_per_call_cents=round(avg_cost, 2),
            date_range={
                "start": start_date.isoformat(),
                "end": end_date.isoformat()
            }
        )

    except Exception as e:
        logger.error(f"Error getting usage summary: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve usage summary"
        )


@router.get("/by-endpoint", response_model=List[EndpointUsage])
async def get_usage_by_endpoint(
    days: int = Query(default=30, ge=1, le=365),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get token usage breakdown by endpoint/feature.

    Shows which features consume the most tokens and cost.
    """
    try:
        end_date = datetime.utcnow()
        start_date = end_date - timedelta(days=days)

        results = db.query(
            LLMTokenUsage.endpoint,
            func.count(LLMTokenUsage.id).label('total_calls'),
            func.sum(LLMTokenUsage.total_tokens).label('total_tokens'),
            func.sum(LLMTokenUsage.total_cost_cents).label('total_cost')
        ).filter(
            LLMTokenUsage.user_id == current_user.id,
            LLMTokenUsage.organization_id == ctx.org_id,
            LLMTokenUsage.created_at >= start_date,
            LLMTokenUsage.created_at <= end_date,
            LLMTokenUsage.error == False
        ).group_by(
            LLMTokenUsage.endpoint
        ).order_by(
            desc('total_cost')
        ).all()

        return [
            EndpointUsage(
                endpoint=r.endpoint,
                total_calls=r.total_calls,
                total_tokens=r.total_tokens or 0,
                total_cost_cents=r.total_cost or 0,
                total_cost_usd=TokenPricingService.format_cost(r.total_cost or 0),
                avg_tokens_per_call=round((r.total_tokens or 0) / r.total_calls, 2) if r.total_calls > 0 else 0
            )
            for r in results
        ]

    except Exception as e:
        logger.error(f"Error getting usage by endpoint: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve endpoint usage"
        )


@router.get("/by-model", response_model=List[ModelUsage])
async def get_usage_by_model(
    days: int = Query(default=30, ge=1, le=365),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get token usage breakdown by Claude model.

    Useful for comparing costs across different models.
    """
    try:
        end_date = datetime.utcnow()
        start_date = end_date - timedelta(days=days)

        results = db.query(
            LLMTokenUsage.model,
            func.count(LLMTokenUsage.id).label('total_calls'),
            func.sum(LLMTokenUsage.input_tokens).label('total_input'),
            func.sum(LLMTokenUsage.output_tokens).label('total_output'),
            func.sum(LLMTokenUsage.total_cost_cents).label('total_cost')
        ).filter(
            LLMTokenUsage.user_id == current_user.id,
            LLMTokenUsage.organization_id == ctx.org_id,
            LLMTokenUsage.created_at >= start_date,
            LLMTokenUsage.created_at <= end_date,
            LLMTokenUsage.error == False
        ).group_by(
            LLMTokenUsage.model
        ).order_by(
            desc('total_cost')
        ).all()

        return [
            ModelUsage(
                model=r.model,
                total_calls=r.total_calls,
                total_input_tokens=r.total_input or 0,
                total_output_tokens=r.total_output or 0,
                total_cost_cents=r.total_cost or 0,
                total_cost_usd=TokenPricingService.format_cost(r.total_cost or 0)
            )
            for r in results
        ]

    except Exception as e:
        logger.error(f"Error getting usage by model: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve model usage"
        )


@router.get("/daily-trend", response_model=List[DailyUsage])
async def get_daily_usage_trend(
    days: int = Query(default=30, ge=1, le=365),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get daily token usage trend for charting.

    Returns daily aggregated data for visualization.
    """
    try:
        end_date = datetime.utcnow()
        start_date = end_date - timedelta(days=days)

        # Use raw SQL for date truncation (PostgreSQL)
        query = text("""
            SELECT
                DATE(created_at) as date,
                COUNT(*) as total_calls,
                SUM(total_tokens) as total_tokens,
                SUM(total_cost_cents) as total_cost,
                SUM(input_tokens) as input_tokens,
                SUM(output_tokens) as output_tokens
            FROM llm_token_usage
            WHERE user_id = :user_id
                AND organization_id = :org_id
                AND created_at >= :start_date
                AND created_at <= :end_date
                AND error = false
            GROUP BY DATE(created_at)
            ORDER BY date ASC
        """)

        results = db.execute(query, {
            "user_id": current_user.id,
            "org_id": str(ctx.org_id),
            "start_date": start_date,
            "end_date": end_date
        }).fetchall()

        return [
            DailyUsage(
                date=str(r.date),
                total_calls=r.total_calls,
                total_tokens=r.total_tokens or 0,
                total_cost_cents=r.total_cost or 0,
                input_tokens=r.input_tokens or 0,
                output_tokens=r.output_tokens or 0
            )
            for r in results
        ]

    except Exception as e:
        logger.error(f"Error getting daily trend: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve daily trend"
        )


@router.get("/conversation/{conversation_id}", response_model=TokenUsageSummary)
async def get_conversation_usage(
    conversation_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get token usage for a specific conversation.

    Shows the total cost of a conversation thread.
    """
    try:
        # Query aggregated stats for conversation
        result = db.query(
            func.sum(LLMTokenUsage.input_tokens).label('total_input'),
            func.sum(LLMTokenUsage.output_tokens).label('total_output'),
            func.sum(LLMTokenUsage.total_tokens).label('total_tokens'),
            func.sum(LLMTokenUsage.total_cost_cents).label('total_cost'),
            func.count(LLMTokenUsage.id).label('total_calls'),
            func.min(LLMTokenUsage.created_at).label('first_call'),
            func.max(LLMTokenUsage.created_at).label('last_call')
        ).filter(
            LLMTokenUsage.conversation_id == conversation_id,
            LLMTokenUsage.user_id == current_user.id,  # Security: ensure user owns conversation
            LLMTokenUsage.organization_id == ctx.org_id,
            LLMTokenUsage.error == False
        ).first()

        if not result or result.total_calls == 0:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Conversation not found or has no usage data"
            )

        total_input = result.total_input or 0
        total_output = result.total_output or 0
        total_tokens = result.total_tokens or 0
        total_cost = result.total_cost or 0
        total_calls = result.total_calls or 0

        avg_tokens = total_tokens / total_calls if total_calls > 0 else 0
        avg_cost = total_cost / total_calls if total_calls > 0 else 0

        return TokenUsageSummary(
            total_input_tokens=total_input,
            total_output_tokens=total_output,
            total_tokens=total_tokens,
            total_cost_cents=total_cost,
            total_cost_usd=TokenPricingService.format_cost(total_cost),
            total_api_calls=total_calls,
            avg_tokens_per_call=round(avg_tokens, 2),
            avg_cost_per_call_cents=round(avg_cost, 2),
            date_range={
                "start": result.first_call.isoformat() if result.first_call else "",
                "end": result.last_call.isoformat() if result.last_call else ""
            }
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting conversation usage: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve conversation usage"
        )


# =============================================================================
# Admin-Level Endpoints
# =============================================================================

@router.get("/admin/summary", response_model=TokenUsageSummary)
async def get_admin_usage_summary(
    days: int = Query(default=30, ge=1, le=365),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get organization-wide token usage summary (Admin only).

    Shows total usage across all users in the organization.
    """
    try:
        end_date = datetime.utcnow()
        start_date = end_date - timedelta(days=days)

        result = db.query(
            func.sum(LLMTokenUsage.input_tokens).label('total_input'),
            func.sum(LLMTokenUsage.output_tokens).label('total_output'),
            func.sum(LLMTokenUsage.total_tokens).label('total_tokens'),
            func.sum(LLMTokenUsage.total_cost_cents).label('total_cost'),
            func.count(LLMTokenUsage.id).label('total_calls')
        ).filter(
            LLMTokenUsage.organization_id == ctx.org_id,
            LLMTokenUsage.created_at >= start_date,
            LLMTokenUsage.created_at <= end_date,
            LLMTokenUsage.error == False
        ).first()

        total_input = result.total_input or 0
        total_output = result.total_output or 0
        total_tokens = result.total_tokens or 0
        total_cost = result.total_cost or 0
        total_calls = result.total_calls or 0

        avg_tokens = total_tokens / total_calls if total_calls > 0 else 0
        avg_cost = total_cost / total_calls if total_calls > 0 else 0

        return TokenUsageSummary(
            total_input_tokens=total_input,
            total_output_tokens=total_output,
            total_tokens=total_tokens,
            total_cost_cents=total_cost,
            total_cost_usd=TokenPricingService.format_cost(total_cost),
            total_api_calls=total_calls,
            avg_tokens_per_call=round(avg_tokens, 2),
            avg_cost_per_call_cents=round(avg_cost, 2),
            date_range={
                "start": start_date.isoformat(),
                "end": end_date.isoformat()
            }
        )

    except Exception as e:
        logger.error(f"Error getting admin summary: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve admin summary"
        )


@router.get("/admin/by-user", response_model=List[UserUsage])
async def get_admin_usage_by_user(
    days: int = Query(default=30, ge=1, le=365),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get token usage breakdown by user (Admin only).

    Shows top users by cost for billing and monitoring.
    """
    try:
        end_date = datetime.utcnow()
        start_date = end_date - timedelta(days=days)

        results = db.query(
            LLMTokenUsage.user_id,
            User.email,
            func.count(LLMTokenUsage.id).label('total_calls'),
            func.sum(LLMTokenUsage.total_tokens).label('total_tokens'),
            func.sum(LLMTokenUsage.total_cost_cents).label('total_cost')
        ).join(
            User, User.id == LLMTokenUsage.user_id, isouter=True
        ).filter(
            LLMTokenUsage.organization_id == ctx.org_id,
            LLMTokenUsage.created_at >= start_date,
            LLMTokenUsage.created_at <= end_date,
            LLMTokenUsage.error == False,
            LLMTokenUsage.user_id.isnot(None)
        ).group_by(
            LLMTokenUsage.user_id,
            User.email
        ).order_by(
            desc('total_cost')
        ).limit(limit).all()

        return [
            UserUsage(
                user_id=r.user_id,
                email=r.email,
                total_calls=r.total_calls,
                total_tokens=r.total_tokens or 0,
                total_cost_cents=r.total_cost or 0,
                total_cost_usd=TokenPricingService.format_cost(r.total_cost or 0)
            )
            for r in results
        ]

    except Exception as e:
        logger.error(f"Error getting admin user usage: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve user usage"
        )


@router.get("/admin/request-types", response_model=List[RequestTypeUsage])
async def get_admin_usage_by_request_type(
    days: int = Query(default=30, ge=1, le=365),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get token usage breakdown by request type (Admin only).

    Shows which features/request types consume the most resources.
    """
    try:
        end_date = datetime.utcnow()
        start_date = end_date - timedelta(days=days)

        results = db.query(
            LLMTokenUsage.request_type,
            func.count(LLMTokenUsage.id).label('total_calls'),
            func.sum(LLMTokenUsage.total_tokens).label('total_tokens'),
            func.sum(LLMTokenUsage.total_cost_cents).label('total_cost')
        ).filter(
            LLMTokenUsage.organization_id == ctx.org_id,
            LLMTokenUsage.created_at >= start_date,
            LLMTokenUsage.created_at <= end_date,
            LLMTokenUsage.error == False,
            LLMTokenUsage.request_type.isnot(None)
        ).group_by(
            LLMTokenUsage.request_type
        ).order_by(
            desc('total_cost')
        ).all()

        return [
            RequestTypeUsage(
                request_type=r.request_type or "unknown",
                total_calls=r.total_calls,
                total_tokens=r.total_tokens or 0,
                total_cost_cents=r.total_cost or 0,
                total_cost_usd=TokenPricingService.format_cost(r.total_cost or 0)
            )
            for r in results
        ]

    except Exception as e:
        logger.error(f"Error getting request type usage: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve request type usage"
        )
