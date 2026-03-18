"""
SaaS Meta Ads API Routes

Provides Meta Ads data for SaaS users from synced database tables
(populated by the Meta Ads Pipeline). Only /accounts uses the live
Meta Graph API for account discovery during onboarding.
"""
from datetime import datetime, timedelta
from typing import List, Optional, Dict, Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError
import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, status
from loguru import logger
from pydantic import BaseModel
from sqlalchemy import func, and_
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.sqlalchemy_models import (
    User, OrganizationOAuthConnection, OrganizationMember,
    MetaAdsInsightsDaily, MetaAdsInsightsDemographics, MetaAdsImage, MetaAdsAd,
    MetaAdsCampaign, MetaAdsAdSet, OrganizationMetaAdsAccount, MetaAdsCreative, MetaAdsVideo,
)
from app.services.s3_meta_media import get_thumbnail_url_cached
from app.routes.meta_api import (
    StatePerformance, CityPerformance, RadiusBandPerformance, DMAPerformance,
    DayOfWeekHeatmapRow,
    STATE_CODES, CITY_COORDS, CITY_STATE_TO_DMA, RADIUS_BANDS,
    _get_city_targeting_with_insights,
    CampaignPacingData,
)
from app.core.saas_security import get_current_saas_user
from app.services.oauth_token_service import get_valid_token, TokenRefreshError, mark_connection_unhealthy
from app.schemas.meta_jsonb import extract_leads_from_actions
from app.services.demo_service import is_demo_org

router = APIRouter(prefix="/saas/meta", tags=["SaaS Meta Ads"])

# Meta Graph API version - unified across all Meta API calls
META_GRAPH_API_VERSION = "v21.0"
META_GRAPH_API_BASE = f"https://graph.facebook.com/{META_GRAPH_API_VERSION}"


# =============================================================================
# Pydantic Response Models
# =============================================================================

class SaaSMetaConnectionStatus(BaseModel):
    """Meta Ads connection status for SaaS user"""
    connected: bool
    account_selected: bool
    account_id: Optional[str] = None
    account_name: Optional[str] = None
    token_expires_at: Optional[datetime] = None
    is_healthy: bool = False


class SaaSMetaKPIs(BaseModel):
    """KPI metrics for Meta Ads (current period + previous period for delta computation)"""
    spend: float
    impressions: int
    clicks: int
    leads: int
    cpl: float
    ctr: float
    reach: int
    frequency: float
    last_synced_at: Optional[datetime] = None
    # Previous period values (from local DB) for delta calculation in the frontend
    prev_spend: float = 0.0
    prev_impressions: int = 0
    prev_clicks: int = 0
    prev_leads: int = 0
    prev_cpl: float = 0.0
    prev_ctr: float = 0.0


class SaaSMetaCampaign(BaseModel):
    """Campaign summary for SaaS user"""
    campaign_id: str
    campaign_name: str
    status: str
    objective: Optional[str] = None
    spend: float
    impressions: int
    clicks: int
    leads: int
    cpl: float
    ctr: float


class SaaSMetaAccount(BaseModel):
    """Meta Ads account info"""
    account_id: str
    name: str
    currency: Optional[str] = None
    business_name: Optional[str] = None
    is_selected: bool = False


# =============================================================================
# Helper Functions
# =============================================================================

def _get_user_org_id(user_id: int, db: Session) -> Optional[str]:
    """Get the organization ID for a user via membership."""
    member = db.query(OrganizationMember).filter(
        OrganizationMember.user_id == user_id,
        OrganizationMember.status == 'active'
    ).first()
    return member.organization_id if member else None


def _get_org_meta_context(user_id: int, db: Session) -> Optional[Dict[str, Any]]:
    """Get org_id and last_synced_at for a user's Meta connection (no token validation)."""
    org_id = _get_user_org_id(user_id, db)
    if not org_id:
        return None

    accounts = db.query(OrganizationMetaAdsAccount).filter(
        OrganizationMetaAdsAccount.organization_id == org_id,
        OrganizationMetaAdsAccount.is_active == True,
    ).all()

    if not accounts:
        return None

    sync_times = [a.last_sync_at for a in accounts if a.last_sync_at]
    last_synced = max(sync_times) if sync_times else None

    return {
        "org_id": org_id,
        "account_ids": [a.account_id for a in accounts],
        "last_synced_at": last_synced,
    }


async def get_user_meta_connection(
    user_id: int,
    db: Session
) -> Optional[OrganizationOAuthConnection]:
    """Get user's organization Meta Ads connection"""
    org_id = _get_user_org_id(user_id, db)
    if not org_id:
        return None
    return db.query(OrganizationOAuthConnection).filter(
        OrganizationOAuthConnection.organization_id == org_id,
        OrganizationOAuthConnection.service == "meta_ads",
        OrganizationOAuthConnection.is_connected == True
    ).first()


class MetaConnectionWithToken:
    """Container for Meta connection and its valid access token."""
    def __init__(self, connection: OrganizationOAuthConnection, access_token: str, is_demo: bool = False):
        self.connection = connection
        self.access_token = access_token
        self.is_demo = is_demo


async def require_meta_connection(
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db)
) -> MetaConnectionWithToken:
    """
    Dependency that requires a valid Meta Ads connection with selected account.

    Demo users bypass token validation — endpoints serve from seeded DB data.
    Automatically refreshes tokens if needed (for OAuth tokens).
    System User tokens don't expire.

    Returns:
        MetaConnectionWithToken with connection and valid access token
    """
    # Demo users bypass OAuth token validation — data is served from DB
    org_id = _get_user_org_id(current_user.id, db)
    if org_id and is_demo_org(org_id):
        connection = await get_user_meta_connection(current_user.id, db)
        return MetaConnectionWithToken(
            connection=connection,
            access_token="",
            is_demo=True,
        )

    connection = await get_user_meta_connection(current_user.id, db)

    if not connection:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No Meta Ads connection found. Please connect your Meta Ads account."
        )

    if not connection.access_token_encrypted:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Meta Ads token is missing. Please reconnect your account."
        )

    if not connection.account_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No ad account selected. Please select an ad account to view data."
        )

    # Get valid token (refreshes if needed)
    try:
        access_token = await get_valid_token(connection, db)
    except TokenRefreshError as e:
        if e.requires_reauth:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"Meta Ads token expired. Please reconnect your account. ({e.message})"
            )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to refresh Meta token: {e.message}"
        )

    return MetaConnectionWithToken(connection, access_token)


# =============================================================================
# DB Query Helpers — Read from synced Meta Ads tables
# =============================================================================

def _db_kpis(
    db: Session, org_id: str, days: int,
    start_date: Optional[str], end_date: Optional[str],
    last_synced_at: Optional[datetime] = None,
) -> SaaSMetaKPIs:
    """Build KPI response from seeded MetaAdsInsightsDaily rows."""
    if start_date and end_date:
        dt_start = datetime.strptime(start_date, "%Y-%m-%d")
        dt_end = datetime.strptime(end_date, "%Y-%m-%d")
    else:
        dt_end = datetime.now()
        dt_start = dt_end - timedelta(days=days)

    rows = db.query(MetaAdsInsightsDaily).filter(
        MetaAdsInsightsDaily.organization_id == org_id,
        MetaAdsInsightsDaily.date >= dt_start,
        MetaAdsInsightsDaily.date <= dt_end,
    ).all()

    total_spend = sum(float(r.spend or 0) for r in rows)
    total_impressions = sum(int(r.impressions or 0) for r in rows)
    total_clicks = sum(int(r.clicks or 0) for r in rows)
    total_reach = sum(int(r.reach or 0) for r in rows)
    total_leads = sum(extract_leads_from_actions(r.actions) for r in rows)

    cpl = total_spend / total_leads if total_leads > 0 else 0
    ctr = (total_clicks / total_impressions * 100) if total_impressions > 0 else 0
    frequency = total_impressions / total_reach if total_reach > 0 else 0

    # Previous period
    period_len = (dt_end - dt_start).days or 1
    dt_prev_end = dt_start
    dt_prev_start = dt_prev_end - timedelta(days=period_len)

    prev_rows = db.query(MetaAdsInsightsDaily).filter(
        MetaAdsInsightsDaily.organization_id == org_id,
        MetaAdsInsightsDaily.date >= dt_prev_start,
        MetaAdsInsightsDaily.date < dt_prev_end,
    ).all()

    prev_spend = sum(float(r.spend or 0) for r in prev_rows)
    prev_impressions = sum(int(r.impressions or 0) for r in prev_rows)
    prev_clicks = sum(int(r.clicks or 0) for r in prev_rows)
    prev_leads = sum(extract_leads_from_actions(r.actions) for r in prev_rows)
    prev_cpl = prev_spend / prev_leads if prev_leads > 0 else 0.0
    prev_ctr = (prev_clicks / prev_impressions * 100) if prev_impressions > 0 else 0.0

    return SaaSMetaKPIs(
        spend=round(total_spend, 2),
        impressions=total_impressions,
        clicks=total_clicks,
        leads=total_leads,
        cpl=round(cpl, 2),
        ctr=round(ctr, 2),
        reach=total_reach,
        frequency=round(frequency, 2),
        prev_spend=round(prev_spend, 2),
        prev_impressions=prev_impressions,
        prev_clicks=prev_clicks,
        prev_leads=prev_leads,
        prev_cpl=round(prev_cpl, 2),
        prev_ctr=round(prev_ctr, 2),
        last_synced_at=last_synced_at,
    )


def _db_campaigns(
    db: Session, org_id: str, days: int,
    start_date: Optional[str], end_date: Optional[str],
    status_filter: Optional[str],
    account_id: Optional[str] = None,
) -> List[SaaSMetaCampaign]:
    """Build campaign list from seeded MetaAdsCampaign + MetaAdsInsightsDaily."""
    if start_date and end_date:
        dt_start = datetime.strptime(start_date, "%Y-%m-%d")
        dt_end = datetime.strptime(end_date, "%Y-%m-%d")
    else:
        dt_end = datetime.now()
        dt_start = dt_end - timedelta(days=days)

    # Strip act_ prefix — DB stores bare numeric account IDs
    if account_id and account_id.startswith("act_"):
        account_id = account_id[4:]

    # Get campaigns
    q = db.query(MetaAdsCampaign).filter(MetaAdsCampaign.organization_id == org_id)
    if account_id:
        q = q.filter(MetaAdsCampaign.account_id == account_id)
    if status_filter:
        q = q.filter(MetaAdsCampaign.status == status_filter.upper())
    campaigns = q.all()
    if not campaigns:
        return []

    campaign_ids = [c.campaign_id for c in campaigns]

    # Get aggregated insights per campaign
    insights = db.query(MetaAdsInsightsDaily).filter(
        MetaAdsInsightsDaily.organization_id == org_id,
        MetaAdsInsightsDaily.campaign_id.in_(campaign_ids),
        MetaAdsInsightsDaily.date >= dt_start,
        MetaAdsInsightsDaily.date <= dt_end,
    ).all()

    agg: Dict[str, Dict] = {}
    for r in insights:
        cid = r.campaign_id
        if cid not in agg:
            agg[cid] = {"spend": 0.0, "impressions": 0, "clicks": 0, "leads": 0}
        agg[cid]["spend"] += float(r.spend or 0)
        agg[cid]["impressions"] += int(r.impressions or 0)
        agg[cid]["clicks"] += int(r.clicks or 0)
        agg[cid]["leads"] += extract_leads_from_actions(r.actions)

    result = []
    for c in campaigns:
        ins = agg.get(c.campaign_id, {"spend": 0, "impressions": 0, "clicks": 0, "leads": 0})
        spend = ins["spend"]
        impressions = ins["impressions"]
        clicks = ins["clicks"]
        leads = ins["leads"]
        result.append(SaaSMetaCampaign(
            campaign_id=c.campaign_id,
            campaign_name=c.name or "Unknown",
            status=c.status or "UNKNOWN",
            objective=c.objective,
            spend=round(spend, 2),
            impressions=impressions,
            clicks=clicks,
            leads=leads,
            cpl=round(spend / leads, 2) if leads > 0 else 0,
            ctr=round(clicks / impressions * 100, 2) if impressions > 0 else 0,
        ))
    result.sort(key=lambda x: x.spend, reverse=True)
    return result


def _db_daily_breakdown(
    db: Session, org_id: str, days: int,
    start_date: Optional[str], end_date: Optional[str],
    last_synced_at: Optional[datetime] = None,
) -> dict:
    """Build daily breakdown from seeded MetaAdsInsightsDaily rows."""
    if start_date and end_date:
        dt_start = datetime.strptime(start_date, "%Y-%m-%d")
        dt_end = datetime.strptime(end_date, "%Y-%m-%d")
    else:
        dt_end = datetime.now()
        dt_start = dt_end - timedelta(days=days)

    rows = db.query(MetaAdsInsightsDaily).filter(
        MetaAdsInsightsDaily.organization_id == org_id,
        MetaAdsInsightsDaily.date >= dt_start,
        MetaAdsInsightsDaily.date <= dt_end,
    ).all()

    # Aggregate by date
    daily: Dict[str, Dict] = {}
    for r in rows:
        d = r.date.strftime("%Y-%m-%d") if r.date else ""
        if not d:
            continue
        if d not in daily:
            daily[d] = {"spend": 0.0, "impressions": 0, "clicks": 0, "reach": 0, "leads": 0}
        daily[d]["spend"] += float(r.spend or 0)
        daily[d]["impressions"] += int(r.impressions or 0)
        daily[d]["clicks"] += int(r.clicks or 0)
        daily[d]["reach"] += int(r.reach or 0)
        daily[d]["leads"] += extract_leads_from_actions(r.actions)

    result = []
    for d in sorted(daily.keys()):
        v = daily[d]
        spend = v["spend"]
        impressions = v["impressions"]
        clicks = v["clicks"]
        leads = v["leads"]
        result.append({
            "date": d,
            "spend": round(spend, 2),
            "impressions": impressions,
            "clicks": clicks,
            "reach": v["reach"],
            "leads": leads,
            "cpl": round(spend / leads, 2) if leads > 0 else 0,
            "ctr": round(clicks / impressions * 100, 2) if impressions > 0 else 0,
        })
    resp = {"data": result}
    if last_synced_at:
        resp["last_synced_at"] = last_synced_at.isoformat()
    return resp



# =============================================================================
# API Endpoints
# =============================================================================

@router.get("/status", response_model=SaaSMetaConnectionStatus)
async def get_connection_status(
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db)
):
    """Get Meta Ads connection status for current user"""
    connection = await get_user_meta_connection(current_user.id, db)

    if not connection:
        return SaaSMetaConnectionStatus(
            connected=False,
            account_selected=False,
            is_healthy=False
        )

    return SaaSMetaConnectionStatus(
        connected=True,
        account_selected=connection.account_id is not None,
        account_id=connection.account_id,
        account_name=connection.account_name,
        token_expires_at=connection.token_expires_at,
        is_healthy=connection.is_healthy
    )


@router.get("/accounts", response_model=List[SaaSMetaAccount])
async def get_available_accounts(
    meta_conn: MetaConnectionWithToken = Depends(require_meta_connection),
):
    """Get available Meta ad accounts for the connected user"""
    if meta_conn.is_demo:
        from app.services.demo_service import DEMO_META_ACCOUNT_ID, DEMO_ORG_NAME
        return [SaaSMetaAccount(
            account_id=DEMO_META_ACCOUNT_ID,
            name=f"{DEMO_ORG_NAME} - Meta Ads",
            currency="USD",
            business_name=DEMO_ORG_NAME,
            is_selected=True,
        )]

    connection = meta_conn.connection
    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{META_GRAPH_API_BASE}/me/adaccounts",
                params={
                    "access_token": meta_conn.access_token,
                    "fields": "id,name,currency,business_name,account_status"
                }
            )

            if response.status_code != 200:
                logger.error(f"Meta API error: {response.text}")
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Failed to fetch accounts from Meta"
                )

            data = response.json().get("data", [])

            return [
                SaaSMetaAccount(
                    account_id=acc.get("id", ""),
                    name=acc.get("name", "Unknown"),
                    currency=acc.get("currency"),
                    business_name=acc.get("business_name"),
                    is_selected=acc.get("id") == connection.account_id
                )
                for acc in data
                if acc.get("account_status") == 1 and acc.get("id")  # Active accounts with valid id only
            ]

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching Meta accounts: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error fetching accounts"
        )


@router.get("/kpis", response_model=SaaSMetaKPIs)
async def get_kpis(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None, description="Start date YYYY-MM-DD (overrides days)"),
    end_date: Optional[str] = Query(None, description="End date YYYY-MM-DD (overrides days)"),
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """Get KPI metrics from synced Meta Ads data."""
    ctx = _get_org_meta_context(current_user.id, db)
    if not ctx:
        return SaaSMetaKPIs(
            spend=0, impressions=0, clicks=0, leads=0,
            cpl=0, ctr=0, reach=0, frequency=0
        )
    return _db_kpis(db, ctx["org_id"], days, start_date, end_date, last_synced_at=ctx["last_synced_at"])


@router.get("/campaigns", response_model=List[SaaSMetaCampaign])
async def get_campaigns(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None, description="Start date YYYY-MM-DD (overrides days)"),
    end_date: Optional[str] = Query(None, description="End date YYYY-MM-DD (overrides days)"),
    status_filter: Optional[str] = Query(None, description="Filter by status: ACTIVE, PAUSED, etc."),
    account_id: Optional[str] = Query(None, description="Filter by Meta ad account ID"),
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """Get campaign performance data from synced Meta Ads data."""
    ctx = _get_org_meta_context(current_user.id, db)
    if not ctx:
        return []
    return _db_campaigns(db, ctx["org_id"], days, start_date, end_date, status_filter, account_id)


@router.get("/campaigns/pacing", response_model=List[CampaignPacingData])
async def get_campaign_pacing(
    account_id: Optional[str] = Query(None),
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """Budget pacing for all campaigns — today's spend vs daily/lifetime budget."""
    ctx = _get_org_meta_context(current_user.id, db)
    if not ctx:
        return []

    org_id = ctx["org_id"]
    now = datetime.utcnow()

    # Strip act_ prefix — DB stores bare numeric account IDs
    if account_id and account_id.startswith("act_"):
        account_id = account_id[4:]

    # Find most recent date with data (pipeline may lag 1 day)
    latest_date_q = db.query(func.max(MetaAdsInsightsDaily.date)).filter(
        MetaAdsInsightsDaily.organization_id == org_id
    )
    if account_id:
        latest_date_q = latest_date_q.filter(MetaAdsInsightsDaily.account_id == account_id)
    latest_date = latest_date_q.scalar()

    if not latest_date:
        return []

    data_date = latest_date.date() if hasattr(latest_date, 'date') else latest_date
    today = now.date()
    yesterday = today - timedelta(days=1)
    if data_date == today:
        data_label = "Today"
        hours_elapsed = now.hour + now.minute / 60.0
    elif data_date == yesterday:
        data_label = "Yesterday"
        hours_elapsed = 24.0
    else:
        data_label = data_date.strftime("%b %-d")
        hours_elapsed = 24.0

    day_start = datetime(data_date.year, data_date.month, data_date.day)
    day_end = day_start + timedelta(days=1)

    campaign_query = db.query(
        MetaAdsCampaign.campaign_id,
        MetaAdsCampaign.name,
        MetaAdsCampaign.status,
        MetaAdsCampaign.account_id,
        MetaAdsCampaign.daily_budget,
        MetaAdsCampaign.lifetime_budget,
    ).filter(MetaAdsCampaign.organization_id == org_id)
    if account_id:
        campaign_query = campaign_query.filter(MetaAdsCampaign.account_id == account_id)
    campaigns = campaign_query.all()

    spend_q = db.query(
        MetaAdsInsightsDaily.campaign_id,
        func.sum(MetaAdsInsightsDaily.spend).label("today_spend")
    ).filter(
        MetaAdsInsightsDaily.organization_id == org_id,
        MetaAdsInsightsDaily.date >= day_start,
        MetaAdsInsightsDaily.date < day_end,
    )
    if account_id:
        spend_q = spend_q.filter(MetaAdsInsightsDaily.account_id == account_id)
    today_spend_by_campaign = {
        row.campaign_id: float(row.today_spend or 0)
        for row in spend_q.group_by(MetaAdsInsightsDaily.campaign_id).all()
    }

    account_name_map = {
        a.account_id: a.account_name
        for a in db.query(
            OrganizationMetaAdsAccount.account_id,
            OrganizationMetaAdsAccount.account_name,
        ).filter(OrganizationMetaAdsAccount.organization_id == org_id).all()
    }

    result = []
    for c in campaigns:
        today_spend = today_spend_by_campaign.get(c.campaign_id, 0.0)

        if c.daily_budget:
            budget_type = "daily"
            budget_amount = c.daily_budget / 100.0
        elif c.lifetime_budget:
            budget_type = "lifetime"
            budget_amount = c.lifetime_budget / 100.0
        else:
            budget_type = "none"
            budget_amount = 0.0

        if c.status not in ("ACTIVE", "active"):
            pacing_status = "paused"
            pacing_pct = (today_spend / budget_amount * 100) if budget_amount else 0.0
            expected_pct = 0.0
            delivery_rate = 0.0
        elif budget_type == "none":
            pacing_status = "no_budget"
            pacing_pct = expected_pct = delivery_rate = 0.0
        elif budget_type == "daily":
            pacing_pct = (today_spend / budget_amount * 100) if budget_amount else 0.0
            expected_pct = (hours_elapsed / 24.0) * 100.0
            delivery_rate = (pacing_pct / expected_pct * 100) if expected_pct > 0 else 0.0
            if delivery_rate >= 110:
                pacing_status = "overpacing"
            elif delivery_rate >= 80:
                pacing_status = "on_track"
            else:
                pacing_status = "underpacing"
        else:
            pacing_pct = (today_spend / budget_amount * 100) if budget_amount else 0.0
            expected_pct = delivery_rate = 0.0
            pacing_status = "on_track"

        result.append(CampaignPacingData(
            campaign_id=c.campaign_id,
            campaign_name=c.name,
            status=c.status,
            account_id=c.account_id,
            account_name=account_name_map.get(c.account_id),
            budget_type=budget_type,
            budget_amount=budget_amount,
            today_spend=today_spend,
            pacing_pct=round(pacing_pct, 1),
            expected_pct=round(expected_pct, 1),
            delivery_rate=round(delivery_rate, 1),
            pacing_status=pacing_status,
            data_date=data_date.isoformat(),
            data_label=data_label,
        ))

    status_order = {"overpacing": 0, "underpacing": 1, "on_track": 2, "no_budget": 3, "paused": 4}
    result.sort(key=lambda x: (status_order.get(x.pacing_status, 5), -x.today_spend))
    return result


@router.get("/daily-breakdown")
async def get_daily_breakdown(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None, description="Start date YYYY-MM-DD (overrides days)"),
    end_date: Optional[str] = Query(None, description="End date YYYY-MM-DD (overrides days)"),
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """Get daily performance breakdown from synced Meta Ads data."""
    ctx = _get_org_meta_context(current_user.id, db)
    if not ctx:
        return {"data": []}
    return _db_daily_breakdown(db, ctx["org_id"], days, start_date, end_date, last_synced_at=ctx["last_synced_at"])


# =============================================================================
# Top Ads Endpoints (DB-backed — from meta_ads_insights_daily)
# =============================================================================

def _get_date_range(days: int, start_date: Optional[str], end_date: Optional[str]):
    """Return (dt_start, dt_end) as datetime objects."""
    if start_date and end_date:
        return datetime.strptime(start_date, "%Y-%m-%d"), datetime.strptime(end_date, "%Y-%m-%d")
    dt_end = datetime.now()
    return dt_end - timedelta(days=days), dt_end


@router.get("/ads/top-by-leads")
async def get_top_ads_by_leads(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    limit: int = Query(10, ge=1, le=50),
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """Top ads ranked by lead count from synced meta_ads_insights_daily."""
    org_id = _get_user_org_id(current_user.id, db)
    if not org_id:
        return []

    dt_start, dt_end = _get_date_range(days, start_date, end_date)

    rows = db.query(MetaAdsInsightsDaily).filter(
        MetaAdsInsightsDaily.organization_id == org_id,
        MetaAdsInsightsDaily.date >= dt_start,
        MetaAdsInsightsDaily.date <= dt_end,
        MetaAdsInsightsDaily.ad_id.isnot(None),
    ).all()

    # Aggregate by ad_id in Python (actions is JSONB, easier than SQL)
    ad_agg: Dict[str, Dict] = {}
    for r in rows:
        aid = r.ad_id
        if aid not in ad_agg:
            ad_agg[aid] = {"spend": 0.0, "impressions": 0, "clicks": 0, "leads": 0}
        ad_agg[aid]["spend"] += float(r.spend or 0)
        ad_agg[aid]["impressions"] += int(r.impressions or 0)
        ad_agg[aid]["clicks"] += int(r.clicks or 0)
        ad_agg[aid]["leads"] += extract_leads_from_actions(r.actions)

    # Fetch ad names
    ad_names: Dict[str, str] = {}
    if ad_agg:
        ads = db.query(MetaAdsAd).filter(
            MetaAdsAd.organization_id == org_id,
            MetaAdsAd.ad_id.in_(list(ad_agg.keys())),
        ).all()
        ad_names = {a.ad_id: a.name for a in ads}

    result = []
    for aid, agg in sorted(ad_agg.items(), key=lambda x: x[1]["leads"], reverse=True)[:limit]:
        spend = agg["spend"]
        leads = agg["leads"]
        impressions = agg["impressions"]
        clicks = agg["clicks"]
        result.append({
            "ad_id": aid,
            "ad_name": ad_names.get(aid, f"Ad {aid}"),
            "spend": round(spend, 2),
            "leads": leads,
            "cpl": round(spend / leads, 2) if leads > 0 else 0,
            "impressions": impressions,
            "clicks": clicks,
            "ctr": round(clicks / impressions * 100, 2) if impressions > 0 else 0,
        })
    return result


@router.get("/ads/top-by-efficiency")
async def get_top_ads_by_efficiency(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    limit: int = Query(10, ge=1, le=50),
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """Top ads ranked by CPL efficiency (lowest CPL with at least 1 lead)."""
    org_id = _get_user_org_id(current_user.id, db)
    if not org_id:
        return []

    dt_start, dt_end = _get_date_range(days, start_date, end_date)

    rows = db.query(MetaAdsInsightsDaily).filter(
        MetaAdsInsightsDaily.organization_id == org_id,
        MetaAdsInsightsDaily.date >= dt_start,
        MetaAdsInsightsDaily.date <= dt_end,
        MetaAdsInsightsDaily.ad_id.isnot(None),
    ).all()

    ad_agg: Dict[str, Dict] = {}
    for r in rows:
        aid = r.ad_id
        if aid not in ad_agg:
            ad_agg[aid] = {"spend": 0.0, "impressions": 0, "clicks": 0, "leads": 0}
        ad_agg[aid]["spend"] += float(r.spend or 0)
        ad_agg[aid]["impressions"] += int(r.impressions or 0)
        ad_agg[aid]["clicks"] += int(r.clicks or 0)
        ad_agg[aid]["leads"] += extract_leads_from_actions(r.actions)

    ad_names: Dict[str, str] = {}
    if ad_agg:
        ads = db.query(MetaAdsAd).filter(
            MetaAdsAd.organization_id == org_id,
            MetaAdsAd.ad_id.in_(list(ad_agg.keys())),
        ).all()
        ad_names = {a.ad_id: a.name for a in ads}

    # Only ads with at least 1 lead, sorted by lowest CPL
    eligible = [(aid, agg) for aid, agg in ad_agg.items() if agg["leads"] > 0]
    eligible.sort(key=lambda x: x[1]["spend"] / x[1]["leads"])

    result = []
    for aid, agg in eligible[:limit]:
        spend = agg["spend"]
        leads = agg["leads"]
        impressions = agg["impressions"]
        clicks = agg["clicks"]
        result.append({
            "ad_id": aid,
            "ad_name": ad_names.get(aid, f"Ad {aid}"),
            "spend": round(spend, 2),
            "leads": leads,
            "cpl": round(spend / leads, 2) if leads > 0 else 0,
            "impressions": impressions,
            "clicks": clicks,
            "ctr": round(clicks / impressions * 100, 2) if impressions > 0 else 0,
        })
    return result


# =============================================================================
# Demographics Endpoints (DB-backed — from meta_ads_insights_demographics)
# =============================================================================

def _aggregate_demographics(rows, group_key: str) -> List[Dict]:
    """Aggregate demographic rows by a single key (age or gender)."""
    agg: Dict[str, Dict] = {}
    for r in rows:
        key = getattr(r, group_key) or "unknown"
        if key not in agg:
            agg[key] = {"spend": 0.0, "impressions": 0, "clicks": 0, "leads": 0}
        agg[key]["spend"] += float(r.spend or 0)
        agg[key]["impressions"] += int(r.impressions or 0)
        agg[key]["clicks"] += int(r.clicks or 0)
        agg[key]["leads"] += extract_leads_from_actions(r.actions)

    total_leads = sum(v["leads"] for v in agg.values()) or 1
    result = []
    for key, v in sorted(agg.items()):
        spend = v["spend"]
        leads = v["leads"]
        result.append({
            group_key: key,
            "spend": round(spend, 2),
            "impressions": v["impressions"],
            "clicks": v["clicks"],
            "leads": leads,
            "cpl": round(spend / leads, 2) if leads > 0 else 0,
            "pct_total": round(leads / total_leads * 100, 1),
        })
    return result


@router.get("/demographics/age")
async def get_demographics_age(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    org_id = _get_user_org_id(current_user.id, db)
    if not org_id:
        return []
    dt_start, dt_end = _get_date_range(days, start_date, end_date)
    rows = db.query(MetaAdsInsightsDemographics).filter(
        MetaAdsInsightsDemographics.organization_id == org_id,
        MetaAdsInsightsDemographics.date >= dt_start,
        MetaAdsInsightsDemographics.date <= dt_end,
    ).all()
    return _aggregate_demographics(rows, "age")


@router.get("/demographics/gender")
async def get_demographics_gender(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    org_id = _get_user_org_id(current_user.id, db)
    if not org_id:
        return []
    dt_start, dt_end = _get_date_range(days, start_date, end_date)
    rows = db.query(MetaAdsInsightsDemographics).filter(
        MetaAdsInsightsDemographics.organization_id == org_id,
        MetaAdsInsightsDemographics.date >= dt_start,
        MetaAdsInsightsDemographics.date <= dt_end,
    ).all()
    return _aggregate_demographics(rows, "gender")


@router.get("/demographics/age-gender-heatmap")
async def get_age_gender_heatmap(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    org_id = _get_user_org_id(current_user.id, db)
    if not org_id:
        return []
    dt_start, dt_end = _get_date_range(days, start_date, end_date)
    rows = db.query(MetaAdsInsightsDemographics).filter(
        MetaAdsInsightsDemographics.organization_id == org_id,
        MetaAdsInsightsDemographics.date >= dt_start,
        MetaAdsInsightsDemographics.date <= dt_end,
    ).all()

    agg: Dict[str, Dict] = {}
    for r in rows:
        age = r.age or "unknown"
        gender = r.gender or "unknown"
        key = f"{age}|{gender}"
        if key not in agg:
            agg[key] = {"age": age, "gender": gender, "spend": 0.0, "leads": 0}
        agg[key]["spend"] += float(r.spend or 0)
        agg[key]["leads"] += extract_leads_from_actions(r.actions)

    result = []
    for v in sorted(agg.values(), key=lambda x: (x["age"], x["gender"])):
        spend = v["spend"]
        leads = v["leads"]
        result.append({
            "age": v["age"],
            "gender": v["gender"],
            "spend": round(spend, 2),
            "leads": leads,
            "cpl": round(spend / leads, 2) if leads > 0 else 0,
        })
    return result


@router.get("/demographics/platform")
async def get_demographics_platform(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """Publisher platform breakdown (Facebook vs Instagram) derived from adset targeting config"""
    org_id = _get_user_org_id(current_user.id, db)
    if not org_id:
        return []
    dt_start, dt_end = _get_date_range(days, start_date, end_date)

    rows = db.query(
        MetaAdsInsightsDemographics.spend,
        MetaAdsInsightsDemographics.clicks,
        MetaAdsInsightsDemographics.actions,
        MetaAdsAdSet.targeting,
    ).outerjoin(
        MetaAdsAdSet, and_(
            MetaAdsInsightsDemographics.adset_id == MetaAdsAdSet.adset_id,
            MetaAdsInsightsDemographics.organization_id == MetaAdsAdSet.organization_id,
        )
    ).filter(
        MetaAdsInsightsDemographics.organization_id == org_id,
        MetaAdsInsightsDemographics.date >= dt_start,
        MetaAdsInsightsDemographics.date <= dt_end,
    ).all()

    def _platform_label(targeting) -> str:
        if not targeting:
            return "All Platforms (Auto)"
        platforms = targeting.get("publisher_platforms", []) if isinstance(targeting, dict) else []
        if not platforms:
            return "All Platforms (Auto)"
        s = set(p.lower() for p in platforms)
        if s == {"facebook"}:
            return "Facebook"
        if s == {"instagram"}:
            return "Instagram"
        if "facebook" in s and "instagram" in s:
            return "Facebook + Instagram"
        return " + ".join(p.capitalize() for p in sorted(s))

    agg: Dict[str, Dict] = {}
    for r in rows:
        label = _platform_label(r.targeting)
        if label not in agg:
            agg[label] = {"spend": 0.0, "clicks": 0, "leads": 0}
        agg[label]["spend"] += float(r.spend or 0)
        agg[label]["clicks"] += int(r.clicks or 0)
        agg[label]["leads"] += extract_leads_from_actions(r.actions)

    total_leads = sum(v["leads"] for v in agg.values()) or 1
    return [
        {
            "platform": label,
            "spend": round(v["spend"], 2),
            "clicks": v["clicks"],
            "leads": v["leads"],
            "cpl": round(v["spend"] / v["leads"], 2) if v["leads"] > 0 else 0,
            "pct_total": round(v["leads"] / total_leads * 100, 1),
        }
        for label, v in sorted(agg.items(), key=lambda x: -x[1]["spend"])
    ]


# =============================================================================
# Geographic Demographics Endpoints (DB-backed — from adset targeting)
# =============================================================================

@router.get("/demographics/states")
async def get_demographics_states(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """Get performance by US state from adset targeting data."""
    import types
    org_id = _get_user_org_id(current_user.id, db)
    if not org_id:
        return []
    dt_start, dt_end = _get_date_range(days, start_date, end_date)
    ctx = types.SimpleNamespace(org_id=org_id)

    adsets = db.query(MetaAdsAdSet.adset_id, MetaAdsAdSet.targeting).filter(
        MetaAdsAdSet.organization_id == org_id,
        MetaAdsAdSet.targeting.isnot(None)
    ).all()

    adset_states = {}
    for adset in adsets:
        targeting = adset.targeting or {}
        geo = targeting.get('geo_locations', {})
        state_codes_for_adset = set()
        for region in geo.get('regions', []):
            state_name = region.get('name', '')
            if state_name in STATE_CODES:
                state_codes_for_adset.add(STATE_CODES[state_name])
        for city in geo.get('cities', []):
            region_name = city.get('region', '')
            if region_name and region_name in STATE_CODES:
                state_codes_for_adset.add(STATE_CODES[region_name])
        if state_codes_for_adset:
            adset_states[adset.adset_id] = list(state_codes_for_adset)

    def _query_insights(use_date_filter: bool = True):
        base_filter = [MetaAdsInsightsDaily.organization_id == org_id]
        if use_date_filter:
            base_filter.append(MetaAdsInsightsDaily.date.between(dt_start, dt_end))
        return db.query(
            MetaAdsInsightsDaily.adset_id,
            MetaAdsInsightsDaily.spend,
            MetaAdsInsightsDaily.impressions,
            MetaAdsInsightsDaily.actions
        ).filter(
            *base_filter,
            MetaAdsInsightsDaily.adset_id.in_(adset_states.keys())
        ).all()

    insights = _query_insights(use_date_filter=True)
    if not insights:
        insights = _query_insights(use_date_filter=False)

    state_data = {}
    for insight in insights:
        states = adset_states.get(insight.adset_id, [])
        if not states:
            continue
        num_states = len(states)
        spend_per_state = float(insight.spend or 0) / num_states
        impressions_per_state = int(insight.impressions or 0) / num_states
        leads = extract_leads_from_actions(insight.actions)
        leads_per_state = leads / num_states
        for state_code in states:
            if state_code not in state_data:
                state_data[state_code] = {'spend': 0, 'impressions': 0, 'leads': 0}
            state_data[state_code]['spend'] += spend_per_state
            state_data[state_code]['impressions'] += impressions_per_state
            state_data[state_code]['leads'] += leads_per_state

    code_to_name = {v: k for k, v in STATE_CODES.items()}
    total_leads = sum(d['leads'] for d in state_data.values())

    results = []
    for state_code, data in state_data.items():
        if data['spend'] > 0 or data['leads'] > 0:
            raw_leads = data['leads']
            results.append(StatePerformance(
                state_code=state_code,
                state_name=code_to_name.get(state_code, state_code),
                leads=round(raw_leads),
                spend=round(data['spend'], 2),
                cpl=round(data['spend'] / max(raw_leads, 0.1), 2),
                impressions=round(data['impressions']),
                percentage=round((raw_leads / max(total_leads, 1)) * 100, 1)
            ))

    return sorted(results, key=lambda x: x.leads, reverse=True)


@router.get("/demographics/cities")
async def get_demographics_cities(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """Get performance by city for map markers."""
    import types
    org_id = _get_user_org_id(current_user.id, db)
    if not org_id:
        return []
    dt_start, dt_end = _get_date_range(days, start_date, end_date)
    ctx = types.SimpleNamespace(org_id=org_id)

    city_data = _get_city_targeting_with_insights(db, ctx, dt_start, dt_end, None, require_coords=True)

    results = []
    for data in city_data.values():
        if data['spend'] > 0 or data['leads'] > 0:
            results.append(CityPerformance(
                city_name=data['city_name'],
                state=data['state'],
                state_code=data['state_code'],
                lat=data['lat'],
                lng=data['lng'],
                radius=data['radius'],
                leads=int(round(data['leads'])),
                spend=round(data['spend'], 2),
                cpl=data['spend'] / max(data['leads'], 1),
                impressions=int(round(data['impressions']))
            ))

    return sorted(results, key=lambda x: x.leads, reverse=True)


@router.get("/demographics/cities-by-radius")
async def get_demographics_cities_by_radius(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """Get performance grouped by targeting radius band."""
    import types
    org_id = _get_user_org_id(current_user.id, db)
    if not org_id:
        return []
    dt_start, dt_end = _get_date_range(days, start_date, end_date)
    ctx = types.SimpleNamespace(org_id=org_id)

    city_data = _get_city_targeting_with_insights(db, ctx, dt_start, dt_end, None, require_coords=False)
    if not city_data:
        return []

    band_data = {}
    for band_min, band_max, band_label in RADIUS_BANDS:
        band_data[band_label] = {'band': band_label, 'band_min': band_min, 'cities': set(), 'leads': 0, 'spend': 0.0, 'impressions': 0}

    for data in city_data.values():
        if data['spend'] <= 0 and data['leads'] <= 0:
            continue
        radius = data['radius']
        r = radius if radius and radius > 0 else 0
        matched_band = "Exact (0 mi)"
        for band_min, band_max, band_label in RADIUS_BANDS:
            if band_min <= r <= band_max:
                matched_band = band_label
                break
        band_data[matched_band]['cities'].add(data['city_name'])
        band_data[matched_band]['leads'] += data['leads']
        band_data[matched_band]['spend'] += data['spend']
        band_data[matched_band]['impressions'] += data['impressions']

    total_leads = sum(b['leads'] for b in band_data.values())

    results = []
    for bd in band_data.values():
        if bd['leads'] > 0 or bd['spend'] > 0:
            leads = int(round(bd['leads']))
            results.append(RadiusBandPerformance(
                band=bd['band'],
                band_min=bd['band_min'],
                city_count=len(bd['cities']),
                leads=leads,
                spend=round(bd['spend'], 2),
                cpl=round(bd['spend'] / max(leads, 1), 2),
                impressions=int(round(bd['impressions'])),
                percentage=round(bd['leads'] / max(total_leads, 1) * 100, 1)
            ))

    return sorted(results, key=lambda x: x.band_min)


@router.get("/demographics/dma")
async def get_demographics_dma(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """Get estimated performance by Designated Market Area (DMA)."""
    import types
    org_id = _get_user_org_id(current_user.id, db)
    if not org_id:
        return []
    dt_start, dt_end = _get_date_range(days, start_date, end_date)
    ctx = types.SimpleNamespace(org_id=org_id)

    city_data = _get_city_targeting_with_insights(db, ctx, dt_start, dt_end, None, require_coords=False)
    if not city_data:
        return []

    dma_data = {}
    for data in city_data.values():
        if data['spend'] <= 0 and data['leads'] <= 0:
            continue
        lookup_key = f"{data['city_name']}|{data['state_code']}"
        dma_code, dma_name = CITY_STATE_TO_DMA.get(lookup_key, (0, 'Other / Unmapped'))
        if dma_code not in dma_data:
            dma_data[dma_code] = {'dma_name': dma_name, 'dma_code': dma_code, 'cities': set(), 'leads': 0, 'spend': 0.0, 'impressions': 0}
        dma_data[dma_code]['cities'].add(data['city_name'])
        dma_data[dma_code]['leads'] += data['leads']
        dma_data[dma_code]['spend'] += data['spend']
        dma_data[dma_code]['impressions'] += data['impressions']

    total_leads = sum(d['leads'] for d in dma_data.values())

    results = []
    for dd in dma_data.values():
        leads = int(round(dd['leads']))
        results.append(DMAPerformance(
            dma_name=dd['dma_name'],
            dma_code=dd['dma_code'],
            city_count=len(dd['cities']),
            leads=leads,
            spend=round(dd['spend'], 2),
            cpl=round(dd['spend'] / max(leads, 1), 2),
            impressions=int(round(dd['impressions'])),
            percentage=round(dd['leads'] / max(total_leads, 1) * 100, 1),
            is_estimated=True
        ))

    results.sort(key=lambda x: (x.dma_code == 0, -x.leads))
    return results[:20]


# =============================================================================
# Creative Gallery Endpoint (DB-backed — from meta_ads_images)
# =============================================================================

@router.get("/media/gallery/{account_id}")
async def get_media_gallery(
    account_id: str,
    limit: int = Query(50, ge=1, le=200),
    include_videos: bool = Query(True, description="Include video creatives in gallery"),
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """Ad creative gallery from S3-backed meta_ads_images and meta_ads_videos."""
    org_id = _get_user_org_id(current_user.id, db)
    if not org_id:
        return {"account_id": account_id, "total_images": 0, "images": []}

    # Normalize: strip "act_" prefix if present (frontend sends act_123, DB stores 123)
    normalized_account_id = account_id.removeprefix("act_")

    images = db.query(MetaAdsImage).filter(
        MetaAdsImage.organization_id == org_id,
        MetaAdsImage.account_id == normalized_account_id,
        MetaAdsImage.download_status == "success",
    ).order_by(MetaAdsImage.meta_created_time.desc()).limit(limit).all()

    s3_client = boto3.client("s3", region_name="us-east-2")

    def _presign(s3_path: str) -> str:
        try:
            key = s3_path.replace("s3://clarion-meta-ads-media/", "")
            return s3_client.generate_presigned_url(
                "get_object",
                Params={"Bucket": "clarion-meta-ads-media", "Key": key},
                ExpiresIn=3600,
            )
        except (BotoCoreError, ClientError) as e:
            logger.warning(f"Failed to generate presigned URL for {s3_path}: {e}")
            return ""

    media_list = []

    for img in images:
        url = _presign(img.s3_path) if img.s3_path else (img.original_url or "")
        media_list.append({
            "image_hash": img.image_hash,
            "video_id": None,
            "media_type": "image",
            "account_id": img.account_id,
            "url": url,
            "name": img.name or "Untitled",
            "width": img.width,
            "height": img.height,
            "created_time": img.meta_created_time.isoformat() if img.meta_created_time else None,
        })

    if include_videos:
        videos = db.query(MetaAdsVideo).filter(
            MetaAdsVideo.organization_id == org_id,
            MetaAdsVideo.account_id == normalized_account_id,
            MetaAdsVideo.download_status == "success",
        ).order_by(MetaAdsVideo.meta_created_time.desc()).limit(limit).all()

        for vid in videos:
            thumb_url = get_thumbnail_url_cached(normalized_account_id, vid.video_id) or ""
            if not thumb_url:
                continue  # Skip videos whose thumbnails haven't been downloaded yet
            media_list.append({
                "image_hash": None,
                "video_id": vid.video_id,
                "media_type": "video",
                "account_id": vid.account_id,
                "url": thumb_url,
                "name": vid.title or "Untitled Video",
                "width": vid.width,
                "height": vid.height,
                "created_time": vid.meta_created_time.isoformat() if vid.meta_created_time else None,
            })

    # Sort merged list by created_time descending (most recent first)
    media_list.sort(key=lambda x: x["created_time"] or "", reverse=True)

    return {
        "account_id": account_id,
        "total_images": len(media_list),
        "images": media_list,
    }


@router.get("/creative/day-of-week-heatmap", response_model=List[DayOfWeekHeatmapRow])
async def get_day_of_week_heatmap(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """Day-of-week x creative type CPL heatmap. DOW derived from existing date column — no schema changes."""
    org_id = _get_user_org_id(current_user.id, db)
    if not org_id:
        return []
    dt_start, dt_end = _get_date_range(days, start_date, end_date)

    rows = (
        db.query(
            MetaAdsInsightsDaily.date,
            MetaAdsInsightsDaily.spend,
            MetaAdsInsightsDaily.actions,
            MetaAdsAd.media_type,
            MetaAdsCreative.creative_type,
        )
        .outerjoin(MetaAdsAd, and_(
            MetaAdsInsightsDaily.ad_id == MetaAdsAd.ad_id,
            MetaAdsInsightsDaily.organization_id == MetaAdsAd.organization_id,
        ))
        .outerjoin(MetaAdsCreative, and_(
            MetaAdsAd.creative_id == MetaAdsCreative.creative_id,
            MetaAdsAd.organization_id == MetaAdsCreative.organization_id,
        ))
        .filter(
            MetaAdsInsightsDaily.organization_id == org_id,
            MetaAdsInsightsDaily.date >= dt_start,
            MetaAdsInsightsDaily.date <= dt_end,
            MetaAdsInsightsDaily.spend > 0,
        )
        .all()
    )

    DOW_LABELS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
    agg: Dict[tuple, Dict] = {}
    for row in rows:
        dow = row.date.weekday()          # Mon=0…Sun=6
        dow_sun_first = (dow + 1) % 7    # Sun=0…Sat=6
        label = DOW_LABELS[dow_sun_first]
        ctype = row.creative_type or row.media_type or "unknown"
        key = (dow_sun_first, label, ctype)
        if key not in agg:
            agg[key] = {"spend": 0.0, "leads": 0}
        agg[key]["spend"] += float(row.spend or 0)
        agg[key]["leads"] += extract_leads_from_actions(row.actions)

    result = []
    for (dow_val, day_label, ctype), v in sorted(agg.items(), key=lambda x: (x[0][0], x[0][2])):
        leads = v["leads"]
        spend = v["spend"]
        result.append(DayOfWeekHeatmapRow(
            day=day_label,
            dow=dow_val,
            creative_type=ctype,
            spend=round(spend, 2),
            leads=leads,
            cpl=round(spend / leads, 2) if leads > 0 else 0.0,
        ))
    return result
