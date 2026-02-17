"""
Meta Ads Insights Sync Tasks

Syncs Meta Ads performance data (accounts, campaigns, ads, daily insights)
from the Meta Graph API into the database for AI Analyst queries.

Uses the META_ACCESS_TOKEN (System User token) which has access to all
ClearPath-managed ad accounts via Meta Business Manager.
"""
import os
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any

import httpx
from loguru import logger
from sqlalchemy import text

from app.core.task_manager import celery_app
from app.db.session import get_unscoped_session
from app.models.sqlalchemy_models import (
    MetaAdsAccount, MetaAdsCampaign, MetaAdsAdSet,
    MetaAdsAd, MetaAdsCreative, MetaAdsInsightsDaily,
)

# Meta Graph API
META_API_VERSION = "v21.0"
META_API_BASE = f"https://graph.facebook.com/{META_API_VERSION}"
META_ACCESS_TOKEN = os.getenv("META_ACCESS_TOKEN", "")

# Default org for ClearPath-managed accounts
CLEARPATH_ORG_ID = "00000000-0000-4000-a000-000000000001"


def _meta_get(endpoint: str, params: Dict[str, Any], timeout: float = 30.0) -> Dict:
    """Make a GET request to Meta Graph API (synchronous)."""
    params["access_token"] = META_ACCESS_TOKEN
    url = f"{META_API_BASE}/{endpoint}"
    resp = httpx.get(url, params=params, timeout=timeout)
    if resp.status_code != 200:
        logger.error(f"Meta API error {resp.status_code}: {resp.text[:500]}")
        raise Exception(f"Meta API {resp.status_code}: {resp.text[:200]}")
    return resp.json()


def _paginate_meta(endpoint: str, params: Dict[str, Any], limit: int = 500) -> List[Dict]:
    """Fetch all pages from a paginated Meta API endpoint."""
    params["limit"] = min(limit, 500)
    all_data = []
    url = f"{META_API_BASE}/{endpoint}"

    while url and len(all_data) < 5000:  # Safety cap
        params["access_token"] = META_ACCESS_TOKEN
        resp = httpx.get(url, params=params, timeout=60.0)
        if resp.status_code != 200:
            logger.error(f"Meta API error {resp.status_code}: {resp.text[:500]}")
            break
        body = resp.json()
        all_data.extend(body.get("data", []))
        # Next page uses full URL (no extra params needed)
        url = body.get("paging", {}).get("next")
        params = {}  # Next URL already has params

    return all_data


def sync_account(db, account_id: str) -> Optional[MetaAdsAccount]:
    """Sync a single Meta Ads account."""
    try:
        data = _meta_get(
            f"act_{account_id}",
            {"fields": "id,name,currency,timezone_name,timezone_offset_hours_utc,account_status"}
        )
        # Meta returns id with "act_" prefix
        clean_id = data["id"].replace("act_", "")

        existing = db.query(MetaAdsAccount).filter(MetaAdsAccount.account_id == clean_id).first()
        if existing:
            existing.name = data.get("name", existing.name)
            existing.currency = data.get("currency", existing.currency)
            existing.timezone_name = data.get("timezone_name", existing.timezone_name)
            existing.timezone_offset_hours = data.get("timezone_offset_hours_utc")
            existing.account_status = data.get("account_status")
            existing.last_synced_at = datetime.utcnow()
            existing.updated_at = datetime.utcnow()
        else:
            existing = MetaAdsAccount(
                account_id=clean_id,
                organization_id=CLEARPATH_ORG_ID,
                name=data.get("name", f"Account {clean_id}"),
                currency=data.get("currency"),
                timezone_name=data.get("timezone_name"),
                timezone_offset_hours=data.get("timezone_offset_hours_utc"),
                account_status=data.get("account_status"),
                last_synced_at=datetime.utcnow(),
            )
            db.add(existing)

        db.flush()
        return existing
    except Exception as e:
        logger.error(f"Failed to sync account {account_id}: {e}")
        return None


def sync_campaigns(db, account_id: str) -> int:
    """Sync campaigns for an account."""
    try:
        campaigns = _paginate_meta(
            f"act_{account_id}/campaigns",
            {
                "fields": "id,name,objective,status,effective_status,"
                          "special_ad_categories,daily_budget,lifetime_budget,created_time",
            }
        )
        count = 0
        for c in campaigns:
            cid = c["id"]
            existing = db.query(MetaAdsCampaign).filter(MetaAdsCampaign.campaign_id == cid).first()
            if existing:
                existing.name = c.get("name", existing.name)
                existing.objective = c.get("objective")
                existing.status = c.get("status", existing.status)
                existing.effective_status = c.get("effective_status")
                existing.special_ad_categories = c.get("special_ad_categories")
                existing.daily_budget = int(c["daily_budget"]) if c.get("daily_budget") else None
                existing.lifetime_budget = int(c["lifetime_budget"]) if c.get("lifetime_budget") else None
                existing.updated_at = datetime.utcnow()
            else:
                db.add(MetaAdsCampaign(
                    campaign_id=cid,
                    organization_id=CLEARPATH_ORG_ID,
                    account_id=account_id,
                    name=c.get("name", f"Campaign {cid}"),
                    objective=c.get("objective"),
                    status=c.get("status", "UNKNOWN"),
                    effective_status=c.get("effective_status"),
                    special_ad_categories=c.get("special_ad_categories"),
                    daily_budget=int(c["daily_budget"]) if c.get("daily_budget") else None,
                    lifetime_budget=int(c["lifetime_budget"]) if c.get("lifetime_budget") else None,
                    meta_created_time=datetime.fromisoformat(c["created_time"].replace("+0000", "+00:00")) if c.get("created_time") else None,
                ))
            count += 1

        db.flush()
        logger.info(f"Synced {count} campaigns for account {account_id}")
        return count
    except Exception as e:
        logger.error(f"Failed to sync campaigns for {account_id}: {e}")
        return 0


def sync_adsets(db, account_id: str) -> int:
    """Sync ad sets for an account."""
    try:
        adsets = _paginate_meta(
            f"act_{account_id}/adsets",
            {
                "fields": "id,name,campaign_id,status,effective_status,"
                          "optimization_goal,billing_event,destination_type,targeting,created_time",
            }
        )
        count = 0
        for a in adsets:
            aid = a["id"]
            existing = db.query(MetaAdsAdSet).filter(MetaAdsAdSet.adset_id == aid).first()
            if existing:
                existing.name = a.get("name", existing.name)
                existing.status = a.get("status", existing.status)
                existing.effective_status = a.get("effective_status")
                existing.optimization_goal = a.get("optimization_goal")
                existing.billing_event = a.get("billing_event")
                existing.destination_type = a.get("destination_type")
                existing.targeting = a.get("targeting")
                existing.updated_at = datetime.utcnow()
            else:
                db.add(MetaAdsAdSet(
                    adset_id=aid,
                    organization_id=CLEARPATH_ORG_ID,
                    account_id=account_id,
                    campaign_id=a.get("campaign_id", ""),
                    name=a.get("name", f"AdSet {aid}"),
                    status=a.get("status", "UNKNOWN"),
                    effective_status=a.get("effective_status"),
                    optimization_goal=a.get("optimization_goal"),
                    billing_event=a.get("billing_event"),
                    destination_type=a.get("destination_type"),
                    targeting=a.get("targeting"),
                    meta_created_time=datetime.fromisoformat(a["created_time"].replace("+0000", "+00:00")) if a.get("created_time") else None,
                ))
            count += 1

        db.flush()
        logger.info(f"Synced {count} ad sets for account {account_id}")
        return count
    except Exception as e:
        logger.error(f"Failed to sync ad sets for {account_id}: {e}")
        return 0


def sync_ads(db, account_id: str) -> int:
    """Sync ads for an account."""
    try:
        ads = _paginate_meta(
            f"act_{account_id}/ads",
            {
                "fields": "id,name,campaign_id,adset_id,creative{id},status,"
                          "effective_status,created_time,updated_time",
            }
        )
        count = 0
        for a in ads:
            ad_id = a["id"]
            creative_id = a.get("creative", {}).get("id")
            existing = db.query(MetaAdsAd).filter(MetaAdsAd.ad_id == ad_id).first()
            if existing:
                existing.name = a.get("name", existing.name)
                existing.campaign_id = a.get("campaign_id", existing.campaign_id)
                existing.adset_id = a.get("adset_id")
                existing.creative_id = creative_id
                existing.status = a.get("status", existing.status)
                existing.effective_status = a.get("effective_status")
                existing.updated_at = datetime.utcnow()
            else:
                db.add(MetaAdsAd(
                    ad_id=ad_id,
                    organization_id=CLEARPATH_ORG_ID,
                    account_id=account_id,
                    campaign_id=a.get("campaign_id", ""),
                    adset_id=a.get("adset_id"),
                    creative_id=creative_id,
                    name=a.get("name", f"Ad {ad_id}"),
                    status=a.get("status", "UNKNOWN"),
                    effective_status=a.get("effective_status"),
                    meta_created_time=datetime.fromisoformat(a["created_time"].replace("+0000", "+00:00")) if a.get("created_time") else None,
                    meta_updated_time=datetime.fromisoformat(a["updated_time"].replace("+0000", "+00:00")) if a.get("updated_time") else None,
                ))
            count += 1

        db.flush()
        logger.info(f"Synced {count} ads for account {account_id}")
        return count
    except Exception as e:
        logger.error(f"Failed to sync ads for {account_id}: {e}")
        return 0


def sync_daily_insights(db, account_id: str, days_back: int = 30) -> int:
    """
    Sync daily insights for an account.
    Fetches at ad level for maximum granularity. Upserts by (ad_id, date).
    """
    try:
        end_date = datetime.now().strftime("%Y-%m-%d")
        start_date = (datetime.now() - timedelta(days=days_back)).strftime("%Y-%m-%d")

        insights = _paginate_meta(
            f"act_{account_id}/insights",
            {
                "fields": "ad_id,ad_name,campaign_id,adset_id,"
                          "impressions,reach,frequency,spend,"
                          "clicks,unique_clicks,inline_link_clicks,unique_inline_link_clicks,"
                          "ctr,unique_ctr,inline_link_click_ctr,"
                          "cpc,cpm,cost_per_unique_click,"
                          "actions,action_values,cost_per_action_type,"
                          "conversions,conversion_values,"
                          "video_play_actions,video_p25_watched_actions,video_p50_watched_actions,"
                          "video_p75_watched_actions,video_p100_watched_actions,"
                          "video_thruplay_watched_actions,video_avg_time_watched_actions,"
                          "quality_ranking,engagement_rate_ranking,conversion_rate_ranking,"
                          "estimated_ad_recall_lift,estimated_ad_recallers",
                "level": "ad",
                "time_increment": 1,  # Daily
                "time_range": f'{{"since":"{start_date}","until":"{end_date}"}}',
            },
            limit=500,
        )

        count = 0
        for row in insights:
            ad_id = row.get("ad_id")
            date_str = row.get("date_start")
            if not ad_id or not date_str:
                continue

            date_val = datetime.strptime(date_str, "%Y-%m-%d")
            campaign_id = row.get("campaign_id", "")

            # Check for existing row (upsert)
            existing = db.query(MetaAdsInsightsDaily).filter(
                MetaAdsInsightsDaily.ad_id == ad_id,
                MetaAdsInsightsDaily.date == date_val,
            ).first()

            values = dict(
                organization_id=CLEARPATH_ORG_ID,
                ad_id=ad_id,
                account_id=account_id,
                campaign_id=campaign_id,
                adset_id=row.get("adset_id", ""),
                date=date_val,
                impressions=int(row.get("impressions", 0)),
                reach=int(row.get("reach", 0)),
                frequency=float(row.get("frequency", 0)),
                spend=float(row.get("spend", 0)),
                clicks=int(row.get("clicks", 0)),
                unique_clicks=int(row.get("unique_clicks", 0)),
                inline_link_clicks=int(row.get("inline_link_clicks", 0)),
                unique_inline_link_clicks=int(row.get("unique_inline_link_clicks", 0)),
                ctr=float(row.get("ctr", 0)),
                unique_ctr=float(row.get("unique_ctr", 0)),
                inline_link_click_ctr=float(row.get("inline_link_click_ctr", 0)),
                cpc=float(row.get("cpc", 0)),
                cpm=float(row.get("cpm", 0)),
                cost_per_unique_click=float(row.get("cost_per_unique_click", 0)),
                actions=row.get("actions"),
                action_values=row.get("action_values"),
                cost_per_action_type=row.get("cost_per_action_type"),
                conversions=row.get("conversions"),
                conversion_values=row.get("conversion_values"),
                video_play_actions=row.get("video_play_actions"),
                video_p25_watched=row.get("video_p25_watched_actions"),
                video_p50_watched=row.get("video_p50_watched_actions"),
                video_p75_watched=row.get("video_p75_watched_actions"),
                video_p100_watched=row.get("video_p100_watched_actions"),
                video_thruplay=row.get("video_thruplay_watched_actions"),
                video_avg_time_watched=row.get("video_avg_time_watched_actions"),
                quality_ranking=row.get("quality_ranking"),
                engagement_rate_ranking=row.get("engagement_rate_ranking"),
                conversion_rate_ranking=row.get("conversion_rate_ranking"),
                estimated_ad_recall_lift=float(row["estimated_ad_recall_lift"]) if row.get("estimated_ad_recall_lift") else None,
                estimated_ad_recallers=int(row["estimated_ad_recallers"]) if row.get("estimated_ad_recallers") else None,
            )

            if existing:
                for k, v in values.items():
                    if k not in ("organization_id", "ad_id", "date"):
                        setattr(existing, k, v)
            else:
                db.add(MetaAdsInsightsDaily(**values))
            count += 1

        db.flush()
        logger.info(f"Synced {count} daily insight rows for account {account_id} ({days_back}d)")
        return count
    except Exception as e:
        logger.error(f"Failed to sync insights for {account_id}: {e}")
        return 0


def _get_all_managed_account_ids() -> List[str]:
    """Return all Meta account IDs managed by ClearPath (from facility registry)."""
    try:
        from app.llm.facility_registry import FACILITY_REGISTRY_DATA
        ids = []
        for facility in FACILITY_REGISTRY_DATA:
            ids.extend(facility.meta_account_ids)
        return list(set(ids))  # Deduplicate
    except Exception:
        # Fallback to hardcoded list from META_ACCOUNT_MAPPINGS
        from app.llm.facility_matcher import META_ACCOUNT_MAPPINGS
        return list(set(v["account_id"] for v in META_ACCOUNT_MAPPINGS.values()))


@celery_app.task(
    name="app.workers.meta_insights_sync_tasks.sync_meta_insights",
    bind=True,
    max_retries=1,
    default_retry_delay=300,
    time_limit=1800,  # 30 min hard limit
    soft_time_limit=1500,  # 25 min soft limit
)
def sync_meta_insights(self, days_back: int = 30, account_ids: Optional[List[str]] = None):
    """
    Sync Meta Ads data (accounts, campaigns, ads, daily insights) from
    the Meta Graph API into the database.

    Args:
        days_back: Number of days of insights to sync (default 30)
        account_ids: Optional list of specific account IDs. If None, syncs all managed accounts.
    """
    if not META_ACCESS_TOKEN:
        logger.error("META_ACCESS_TOKEN not configured — cannot sync Meta insights")
        return {"status": "error", "message": "META_ACCESS_TOKEN not set"}

    target_accounts = account_ids or _get_all_managed_account_ids()
    logger.info(f"Starting Meta insights sync: {len(target_accounts)} accounts, {days_back} days back")

    results = {
        "accounts_synced": 0,
        "accounts_failed": 0,
        "total_campaigns": 0,
        "total_adsets": 0,
        "total_ads": 0,
        "total_insights": 0,
        "errors": [],
    }

    db = get_unscoped_session()
    try:
        for acct_id in target_accounts:
            try:
                logger.info(f"Syncing account {acct_id}...")

                # 1. Sync account metadata
                account = sync_account(db, acct_id)
                if not account:
                    results["accounts_failed"] += 1
                    results["errors"].append(f"Account {acct_id}: failed to fetch metadata")
                    continue

                # 2. Sync campaigns
                n_campaigns = sync_campaigns(db, acct_id)
                results["total_campaigns"] += n_campaigns

                # 3. Sync ad sets
                n_adsets = sync_adsets(db, acct_id)
                results["total_adsets"] += n_adsets

                # 4. Sync ads
                n_ads = sync_ads(db, acct_id)
                results["total_ads"] += n_ads

                # 5. Sync daily insights
                n_insights = sync_daily_insights(db, acct_id, days_back)
                results["total_insights"] += n_insights

                # Commit per account to avoid huge transactions
                db.commit()
                results["accounts_synced"] += 1
                logger.info(
                    f"Account {acct_id} ({account.name}): "
                    f"{n_campaigns} campaigns, {n_adsets} ad sets, "
                    f"{n_ads} ads, {n_insights} insight rows"
                )

            except Exception as e:
                db.rollback()
                results["accounts_failed"] += 1
                results["errors"].append(f"Account {acct_id}: {str(e)[:200]}")
                logger.error(f"Failed to sync account {acct_id}: {e}")

        logger.info(
            f"Meta insights sync complete: "
            f"{results['accounts_synced']}/{len(target_accounts)} accounts, "
            f"{results['total_insights']} insight rows"
        )
        return {"status": "success", **results}

    except Exception as e:
        db.rollback()
        logger.error(f"Meta insights sync failed: {e}")
        raise self.retry(exc=e)
    finally:
        db.close()
