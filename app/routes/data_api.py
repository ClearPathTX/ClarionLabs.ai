from datetime import datetime, timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from loguru import logger
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.security import get_api_key, get_api_key_audited
from app.db.session import get_db
from app.models.sqlalchemy_models import AdGroupPerformance, KeywordPerformance, CallLevelData, CRMEnhancement
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter

router = APIRouter(prefix="/data", tags=["Data Access"])


class CampaignStats(BaseModel):
    """Campaign statistics model"""
    campaign_id: int
    campaign_name: str
    total_clicks: int
    total_impressions: int
    avg_cpc: float
    avg_ctr: float
    conversions: float
    avg_conversion_value: float


@router.get("/campaigns")
async def get_campaigns(
    days: int = Query(default=30, description="Number of days to look back"),
    api_key: str = Depends(get_api_key_audited),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Get campaign performance data from AWS database

    This endpoint fetches campaign metrics for ML feature engineering.
    """
    logger.info(f"Fetching campaign data for last {days} days")

    try:
        # Calculate date range
        end_date = datetime.now()
        start_date = end_date - timedelta(days=days)

        # Query campaign performance from AdGroupPerformance
        base_q = apply_org_filter(
            db.query(
                AdGroupPerformance.campaign_id,
                AdGroupPerformance.campaign_name,
                func.sum(AdGroupPerformance.clicks).label('total_clicks'),
                func.sum(AdGroupPerformance.impressions).label('total_impressions'),
                func.avg(AdGroupPerformance.average_cpc).label('avg_cpc'),
                func.avg(AdGroupPerformance.click_through_rate).label('avg_ctr'),
                func.sum(AdGroupPerformance.conversions).label('conversions'),
                func.avg(AdGroupPerformance.conversion_value).label('avg_conversion_value')
            ),
            AdGroupPerformance,
            ctx.org_id,
        )
        campaigns = base_q.filter(
            AdGroupPerformance.date >= start_date,
            AdGroupPerformance.date <= end_date
        ).group_by(
            AdGroupPerformance.campaign_id,
            AdGroupPerformance.campaign_name
        ).all()

        results = []
        for campaign in campaigns:
            results.append({
                "campaign_id": campaign.campaign_id,
                "campaign_name": campaign.campaign_name,
                "total_clicks": campaign.total_clicks or 0,
                "total_impressions": campaign.total_impressions or 0,
                "avg_cpc": float(campaign.avg_cpc or 0),
                "avg_ctr": float(campaign.avg_ctr or 0),
                "conversions": float(campaign.conversions or 0),
                "avg_conversion_value": float(campaign.avg_conversion_value or 0)
            })

        logger.success(f"Retrieved {len(results)} campaigns")
        return {
            "count": len(results),
            "date_range": {
                "start": start_date.isoformat(),
                "end": end_date.isoformat()
            },
            "campaigns": results
        }

    except Exception as e:
        logger.error(f"Error fetching campaigns: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")


@router.get("/keywords")
async def get_keywords(
    campaign_id: Optional[int] = Query(default=None, description="Filter by campaign ID"),
    days: int = Query(default=30, description="Number of days to look back"),
    limit: int = Query(default=100, description="Maximum number of results"),
    api_key: str = Depends(get_api_key_audited),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Get keyword performance data for ML analysis
    """
    logger.info(f"Fetching keyword data for last {days} days")

    try:
        end_date = datetime.now()
        start_date = end_date - timedelta(days=days)

        query = apply_org_filter(
            db.query(KeywordPerformance),
            KeywordPerformance,
            ctx.org_id,
        ).filter(
            KeywordPerformance.date >= start_date,
            KeywordPerformance.date <= end_date
        )

        if campaign_id:
            query = query.filter(KeywordPerformance.campaign_id == campaign_id)

        keywords = query.order_by(KeywordPerformance.date.desc()).limit(limit).all()

        results = []
        for kw in keywords:
            results.append({
                "keyword_text": kw.keyword_text,
                "campaign_id": kw.campaign_id,
                "campaign_name": kw.campaign_name,
                "ad_group_name": kw.ad_group_name,
                "match_type": kw.match_type,
                "clicks": kw.clicks or 0,
                "impressions": kw.impressions or 0,
                "ctr": float(kw.click_through_rate or 0),
                "avg_cpc": float(kw.average_cost_per_click or 0),
                "cost": (kw.cost_micros or 0) / 1_000_000,
                "conversions": float(kw.conversions or 0),
                "conversion_value": float(kw.conversion_value or 0),
                "quality_score": kw.quality_score,
                "keyword_status": kw.keyword_status,
                "date": kw.date.isoformat() if kw.date else None
            })

        logger.success(f"Retrieved {len(results)} keywords")
        return {
            "count": len(results),
            "date_range": {
                "start": start_date.isoformat(),
                "end": end_date.isoformat()
            },
            "keywords": results
        }

    except Exception as e:
        logger.error(f"Error fetching keywords: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")
