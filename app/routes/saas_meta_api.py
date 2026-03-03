"""
SaaS Meta Ads API Routes

Provides Meta Ads data for SaaS users using their connected Meta accounts.
Fetches data live from Meta Graph API using user's System User access token.

System User tokens are set to never expire in Meta Business Manager.
"""
from datetime import datetime, timedelta
from typing import List, Optional, Dict, Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, status
from loguru import logger
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.sqlalchemy_models import User, OrganizationOAuthConnection, OrganizationMember
from app.core.saas_security import get_current_saas_user
from app.services.oauth_token_service import get_valid_token, TokenRefreshError, mark_connection_unhealthy
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter
from app.schemas.meta_jsonb import extract_leads_from_actions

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
    """KPI metrics for Meta Ads"""
    spend: float
    impressions: int
    clicks: int
    leads: int
    cpl: float
    ctr: float
    reach: int
    frequency: float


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
    def __init__(self, connection: OrganizationOAuthConnection, access_token: str):
        self.connection = connection
        self.access_token = access_token


async def require_meta_connection(
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db)
) -> MetaConnectionWithToken:
    """
    Dependency that requires a valid Meta Ads connection with selected account.

    Automatically refreshes tokens if needed (for OAuth tokens).
    System User tokens don't expire.

    Returns:
        MetaConnectionWithToken with connection and valid access token
    """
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
                    account_id=acc["id"],
                    name=acc.get("name", "Unknown"),
                    currency=acc.get("currency"),
                    business_name=acc.get("business_name"),
                    is_selected=acc["id"] == connection.account_id
                )
                for acc in data
                if acc.get("account_status") == 1  # Active accounts only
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
    meta_conn: MetaConnectionWithToken = Depends(require_meta_connection),
):
    """Get KPI metrics for the selected Meta ad account"""
    connection = meta_conn.connection
    try:
        if start_date and end_date:
            pass  # Use provided dates as-is
        else:
            end_date = datetime.now().strftime("%Y-%m-%d")
            start_date = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")

        # Fetch account insights from Meta API
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(
                f"{META_GRAPH_API_BASE}/{connection.account_id}/insights",
                params={
                    "access_token": meta_conn.access_token,
                    "time_range": f'{{"since":"{start_date}","until":"{end_date}"}}',
                    "fields": "spend,impressions,clicks,reach,frequency,actions",
                    "level": "account"
                }
            )

            if response.status_code != 200:
                logger.error(f"Meta API error: {response.text}")
                # Return empty KPIs if API fails
                return SaaSMetaKPIs(
                    spend=0, impressions=0, clicks=0, leads=0,
                    cpl=0, ctr=0, reach=0, frequency=0
                )

            data = response.json().get("data", [])

            if not data:
                return SaaSMetaKPIs(
                    spend=0, impressions=0, clicks=0, leads=0,
                    cpl=0, ctr=0, reach=0, frequency=0
                )

            # Aggregate data
            total_spend = sum(float(d.get("spend", 0)) for d in data)
            total_impressions = sum(int(d.get("impressions", 0)) for d in data)
            total_clicks = sum(int(d.get("clicks", 0)) for d in data)
            total_reach = sum(int(d.get("reach", 0)) for d in data)
            total_leads = sum(extract_leads_from_actions(d.get("actions", [])) for d in data)

            # Calculate derived metrics
            cpl = total_spend / total_leads if total_leads > 0 else 0
            ctr = (total_clicks / total_impressions * 100) if total_impressions > 0 else 0
            frequency = total_impressions / total_reach if total_reach > 0 else 0

            return SaaSMetaKPIs(
                spend=round(total_spend, 2),
                impressions=total_impressions,
                clicks=total_clicks,
                leads=total_leads,
                cpl=round(cpl, 2),
                ctr=round(ctr, 2),
                reach=total_reach,
                frequency=round(frequency, 2)
            )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching Meta KPIs: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error fetching KPIs"
        )


@router.get("/campaigns", response_model=List[SaaSMetaCampaign])
async def get_campaigns(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None, description="Start date YYYY-MM-DD (overrides days)"),
    end_date: Optional[str] = Query(None, description="End date YYYY-MM-DD (overrides days)"),
    status_filter: Optional[str] = Query(None, description="Filter by status: ACTIVE, PAUSED, etc."),
    meta_conn: MetaConnectionWithToken = Depends(require_meta_connection),
):
    """Get campaign performance data for the selected Meta ad account"""
    connection = meta_conn.connection
    try:
        if start_date and end_date:
            pass  # Use provided dates as-is
        else:
            end_date = datetime.now().strftime("%Y-%m-%d")
            start_date = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")

        async with httpx.AsyncClient(timeout=30.0) as client:
            # First, get campaigns
            campaigns_response = await client.get(
                f"{META_GRAPH_API_BASE}/{connection.account_id}/campaigns",
                params={
                    "access_token": meta_conn.access_token,
                    "fields": "id,name,status,objective",
                    "limit": 100
                }
            )

            if campaigns_response.status_code != 200:
                logger.error(f"Meta API error getting campaigns: {campaigns_response.text}")
                return []

            campaigns_data = campaigns_response.json().get("data", [])

            if not campaigns_data:
                return []

            # Build campaign lookup
            campaign_lookup = {
                c["id"]: {
                    "name": c.get("name", "Unknown"),
                    "status": c.get("status", "UNKNOWN"),
                    "objective": c.get("objective")
                }
                for c in campaigns_data
            }

            # Filter by status if specified
            if status_filter:
                campaign_lookup = {
                    k: v for k, v in campaign_lookup.items()
                    if v["status"] == status_filter.upper()
                }

            if not campaign_lookup:
                return []

            # Get insights for campaigns
            insights_response = await client.get(
                f"{META_GRAPH_API_BASE}/{connection.account_id}/insights",
                params={
                    "access_token": meta_conn.access_token,
                    "time_range": f'{{"since":"{start_date}","until":"{end_date}"}}',
                    "fields": "campaign_id,campaign_name,spend,impressions,clicks,actions",
                    "level": "campaign",
                    "limit": 100
                }
            )

            if insights_response.status_code != 200:
                logger.warning(f"Meta API error getting insights: {insights_response.text}")
                # Return campaigns without insights
                return [
                    SaaSMetaCampaign(
                        campaign_id=cid,
                        campaign_name=info["name"],
                        status=info["status"],
                        objective=info["objective"],
                        spend=0, impressions=0, clicks=0, leads=0, cpl=0, ctr=0
                    )
                    for cid, info in campaign_lookup.items()
                ]

            insights_data = insights_response.json().get("data", [])

            # Aggregate insights by campaign
            campaign_insights: Dict[str, Dict] = {}
            for insight in insights_data:
                cid = insight.get("campaign_id")
                if cid not in campaign_insights:
                    campaign_insights[cid] = {
                        "spend": 0, "impressions": 0, "clicks": 0, "leads": 0
                    }

                campaign_insights[cid]["spend"] += float(insight.get("spend", 0))
                campaign_insights[cid]["impressions"] += int(insight.get("impressions", 0))
                campaign_insights[cid]["clicks"] += int(insight.get("clicks", 0))
                campaign_insights[cid]["leads"] += extract_leads_from_actions(insight.get("actions", []))

            # Build response
            result = []
            for cid, info in campaign_lookup.items():
                ins = campaign_insights.get(cid, {"spend": 0, "impressions": 0, "clicks": 0, "leads": 0})

                spend = ins["spend"]
                impressions = ins["impressions"]
                clicks = ins["clicks"]
                leads = ins["leads"]

                cpl = spend / leads if leads > 0 else 0
                ctr = (clicks / impressions * 100) if impressions > 0 else 0

                result.append(SaaSMetaCampaign(
                    campaign_id=cid,
                    campaign_name=info["name"],
                    status=info["status"],
                    objective=info["objective"],
                    spend=round(spend, 2),
                    impressions=impressions,
                    clicks=clicks,
                    leads=leads,
                    cpl=round(cpl, 2),
                    ctr=round(ctr, 2)
                ))

            # Sort by spend descending
            result.sort(key=lambda x: x.spend, reverse=True)

            return result

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching Meta campaigns: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error fetching campaigns"
        )


@router.get("/daily-breakdown")
async def get_daily_breakdown(
    days: int = Query(30, ge=1, le=365),
    start_date: Optional[str] = Query(None, description="Start date YYYY-MM-DD (overrides days)"),
    end_date: Optional[str] = Query(None, description="End date YYYY-MM-DD (overrides days)"),
    meta_conn: MetaConnectionWithToken = Depends(require_meta_connection),
):
    """Get daily performance breakdown for the selected Meta ad account"""
    connection = meta_conn.connection
    try:
        if start_date and end_date:
            pass  # Use provided dates as-is
        else:
            end_date = datetime.now().strftime("%Y-%m-%d")
            start_date = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")

        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.get(
                f"{META_GRAPH_API_BASE}/{connection.account_id}/insights",
                params={
                    "access_token": meta_conn.access_token,
                    "time_range": f'{{"since":"{start_date}","until":"{end_date}"}}',
                    "fields": "spend,impressions,clicks,reach,actions",
                    "level": "account",
                    "time_increment": 1,  # Daily breakdown
                    "limit": 400
                }
            )

            if response.status_code != 200:
                logger.error(f"Meta API error: {response.text}")
                return {"data": []}

            data = response.json().get("data", [])

            result = []
            for day in data:
                date_start = day.get("date_start", "")
                spend = float(day.get("spend", 0))
                impressions = int(day.get("impressions", 0))
                clicks = int(day.get("clicks", 0))
                reach = int(day.get("reach", 0))
                leads = extract_leads_from_actions(day.get("actions", []))

                cpl = spend / leads if leads > 0 else 0
                ctr = (clicks / impressions * 100) if impressions > 0 else 0

                result.append({
                    "date": date_start,
                    "spend": round(spend, 2),
                    "impressions": impressions,
                    "clicks": clicks,
                    "reach": reach,
                    "leads": leads,
                    "cpl": round(cpl, 2),
                    "ctr": round(ctr, 2)
                })

            return {"data": result}

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching daily breakdown: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error fetching daily data"
        )
