"""
Google Ads Data Sync Tasks

Periodic sync of campaign and keyword performance data from the Google Ads API
into the CampaignPerformance and KeywordPerformance tables.

WHY THIS EXISTS:
  Google Ads data was permanently stale because no sync worker existed.
  The AI Analyst was answering questions using data that was 30–134 days old
  with no awareness of the staleness (fix for task 86e03jwx5).

PATTERN:
  Mirrors meta_leads_sync_tasks.py — iterates active OrganizationGoogleAdsAccount
  records, fetches the last N days of data via GAQL, upserts into the DB,
  and writes a Redis heartbeat for health monitoring.
"""
import os
import time
from datetime import datetime, timedelta
from typing import Optional

import redis
from loguru import logger

from app.core.task_manager import celery_app
from app.db.session import SessionLocal
from app.models.sqlalchemy_models import (
    OrganizationGoogleAdsAccount,
    CampaignPerformance,
    KeywordPerformance,
)

# ─── Redis heartbeat ──────────────────────────────────────────────────────────
_REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/0")

_HEARTBEAT_KEY_LAST_RUN = "google_ads_sync:last_run_at"
_HEARTBEAT_KEY_STATUS = "google_ads_sync:last_run_status"
_HEARTBEAT_KEY_ACCOUNTS = "google_ads_sync:last_run_accounts"
_HEARTBEAT_KEY_ROWS = "google_ads_sync:last_run_rows"


def _get_redis() -> Optional[redis.Redis]:
    try:
        client = redis.from_url(_REDIS_URL, decode_responses=True)
        client.ping()
        return client
    except Exception:
        return None


def _write_heartbeat(status: str, accounts_synced: int = 0, rows_written: int = 0) -> None:
    """Write sync heartbeat to Redis for health monitoring (mirrors meta pattern)."""
    r = _get_redis()
    if r:
        try:
            r.set(_HEARTBEAT_KEY_LAST_RUN, str(int(time.time())))
            r.set(_HEARTBEAT_KEY_STATUS, status)
            r.set(_HEARTBEAT_KEY_ACCOUNTS, str(accounts_synced))
            r.set(_HEARTBEAT_KEY_ROWS, str(rows_written))
        except Exception as e:
            logger.warning(f"[GadsSync] Failed to write Redis heartbeat: {e}")


# ─── MCC credentials (shared across all accounts under this MCC) ─────────────
_DEVELOPER_TOKEN = os.environ.get("GOOGLE_ADS_DEVELOPER_TOKEN")
_CLIENT_ID = os.environ.get("GOOGLE_ADS_CLIENT_ID")
_CLIENT_SECRET = os.environ.get("GOOGLE_ADS_CLIENT_SECRET")
_REFRESH_TOKEN = os.environ.get("GOOGLE_ADS_REFRESH_TOKEN")
_LOGIN_CUSTOMER_ID = os.environ.get("GOOGLE_ADS_LOGIN_CUSTOMER_ID")


def _build_ads_client(customer_id: str, refresh_token: Optional[str] = None):
    """
    Build a google-ads client for the given customer_id.

    Uses the org's own refresh_token if available, otherwise falls back to
    the global MCC refresh token from env vars.
    """
    try:
        from google.ads.googleads.client import GoogleAdsClient as GAdsClient
    except ImportError:
        raise ImportError("google-ads library not installed. Run: pip install google-ads")

    token = refresh_token or _REFRESH_TOKEN
    if not all([_DEVELOPER_TOKEN, _CLIENT_ID, _CLIENT_SECRET, token]):
        raise ValueError(
            "Google Ads MCC credentials are not fully configured. "
            "Check GOOGLE_ADS_DEVELOPER_TOKEN, GOOGLE_ADS_CLIENT_ID, "
            "GOOGLE_ADS_CLIENT_SECRET, GOOGLE_ADS_REFRESH_TOKEN in .env"
        )

    config = {
        "developer_token": _DEVELOPER_TOKEN,
        "client_id": _CLIENT_ID,
        "client_secret": _CLIENT_SECRET,
        "refresh_token": token,
        "use_proto_plus": True,
    }
    if _LOGIN_CUSTOMER_ID:
        config["login_customer_id"] = _LOGIN_CUSTOMER_ID

    return GAdsClient.load_from_dict(config)


def _sync_campaign_performance(
    db,
    ga_client,
    customer_id: str,
    organization_id: str,
    start_date: str,
    end_date: str,
) -> int:
    """
    Fetch campaign performance data for a single customer and upsert into DB.

    Returns the number of rows written.
    """
    ga_service = ga_client.get_service("GoogleAdsService")

    query = f"""
        SELECT
            campaign.id,
            campaign.name,
            campaign.status,
            campaign.advertising_channel_type,
            campaign_budget.amount_micros,
            campaign_budget.name,
            campaign_budget.type,
            campaign.optimization_score,
            campaign.bidding_strategy_type,
            metrics.clicks,
            metrics.impressions,
            metrics.interactions,
            metrics.interaction_rate,
            metrics.cost_micros,
            metrics.average_cpm,
            metrics.average_cpc,
            metrics.average_cost,
            metrics.average_cpv,
            metrics.conversions,
            metrics.conversions_value,
            metrics.conversions_from_interactions_rate,
            metrics.cost_per_conversion,
            metrics.value_per_conversion,
            metrics.engagement_rate,
            metrics.engagements,
            metrics.search_impression_share,
            metrics.search_top_impression_share,
            metrics.search_absolute_top_impression_share,
            metrics.top_impression_percentage,
            metrics.absolute_top_impression_percentage,
            metrics.click_through_rate,
            segments.date
        FROM campaign
        WHERE segments.date BETWEEN '{start_date}' AND '{end_date}'
          AND campaign.status != REMOVED
        ORDER BY segments.date DESC
    """

    rows_written = 0

    try:
        stream = ga_service.search_stream(customer_id=customer_id, query=query)
        for batch in stream:
            for row in batch.results:
                seg_date = datetime.strptime(str(row.segments.date), "%Y-%m-%d")
                campaign_id = row.campaign.id
                status_str = str(row.campaign.status).replace("CampaignStatus.", "")

                # Check for existing row (customer_id + campaign_id + date)
                existing = (
                    db.query(CampaignPerformance)
                    .filter(
                        CampaignPerformance.customer_id == int(customer_id),
                        CampaignPerformance.campaign_id == campaign_id,
                        CampaignPerformance.date == seg_date,
                    )
                    .first()
                )

                values = dict(
                    organization_id=organization_id,
                    customer_id=int(customer_id),
                    campaign_id=campaign_id,
                    campaign_name=row.campaign.name,
                    campaign_status=status_str,
                    campaign_type=str(row.campaign.advertising_channel_type).replace(
                        "AdvertisingChannelType.", ""
                    ),
                    campaign_budget_amount=row.campaign_budget.amount_micros or None,
                    campaign_budget_name=row.campaign_budget.name or None,
                    campaign_budget_type=str(row.campaign_budget.type).replace(
                        "BudgetType.", ""
                    ) or None,
                    optimization_score=row.campaign.optimization_score or None,
                    bidding_strategy_type=str(row.campaign.bidding_strategy_type).replace(
                        "BiddingStrategyType.", ""
                    ) or None,
                    clicks=row.metrics.clicks,
                    impressions=row.metrics.impressions,
                    interactions=row.metrics.interactions,
                    interaction_rate=row.metrics.interaction_rate or None,
                    cost_micros=row.metrics.cost_micros,
                    average_cpm=row.metrics.average_cpm or None,
                    average_cpc=row.metrics.average_cpc or None,
                    average_cost=row.metrics.average_cost or None,
                    average_cpv=row.metrics.average_cpv or None,
                    conversions=row.metrics.conversions,
                    conversion_value=row.metrics.conversions_value,
                    conversion_rate=row.metrics.conversions_from_interactions_rate or None,
                    conversions_from_interactions_rate=row.metrics.conversions_from_interactions_rate or None,
                    cost_per_conversion=row.metrics.cost_per_conversion or None,
                    value_per_conversion=row.metrics.value_per_conversion or None,
                    # ROAS is not a native GAQL field — compute from conversions_value / cost
                    roas=(
                        round(row.metrics.conversions_value / (row.metrics.cost_micros / 1_000_000), 4)
                        if row.metrics.cost_micros else None
                    ),
                    engagement_rate=row.metrics.engagement_rate or None,
                    engagements=row.metrics.engagements,
                    search_impression_share=row.metrics.search_impression_share or None,
                    search_top_impression_share=row.metrics.search_top_impression_share or None,
                    search_absolute_top_impression_share=row.metrics.search_absolute_top_impression_share or None,
                    top_impression_percentage=row.metrics.top_impression_percentage or None,
                    absolute_top_impression_percentage=row.metrics.absolute_top_impression_percentage or None,
                    click_through_rate=row.metrics.click_through_rate or None,
                    date=seg_date,
                    updated_at=datetime.utcnow(),
                )

                if existing:
                    for k, v in values.items():
                        if k == "organization_id":
                            continue  # never overwrite org ownership on existing rows
                        setattr(existing, k, v)
                else:
                    values["created_at"] = datetime.utcnow()
                    db.add(CampaignPerformance(**values))

                rows_written += 1

        db.commit()

    except Exception as e:
        db.rollback()
        logger.error(f"[GadsSync] campaign_performance error for customer {customer_id}: {e}")
        raise

    return rows_written


def _sync_keyword_performance(
    db,
    ga_client,
    customer_id: str,
    organization_id: str,
    start_date: str,
    end_date: str,
) -> int:
    """
    Fetch keyword performance data for a single customer and upsert into DB.

    Returns the number of rows written.
    """
    ga_service = ga_client.get_service("GoogleAdsService")

    query = f"""
        SELECT
            campaign.id,
            campaign.name,
            ad_group.id,
            ad_group.name,
            ad_group_criterion.keyword.text,
            ad_group_criterion.keyword.match_type,
            ad_group_criterion.status,
            ad_group_criterion.quality_info.quality_score,
            ad_group_criterion.quality_info.creative_quality_score,
            ad_group_criterion.quality_info.post_click_quality_score,
            ad_group_criterion.quality_info.search_predicted_ctr,
            ad_group_criterion.effective_cpc_bid_micros,
            metrics.clicks,
            metrics.impressions,
            metrics.click_through_rate,
            metrics.average_cpc,
            metrics.cost_micros,
            metrics.conversions,
            metrics.conversions_from_interactions_rate,
            metrics.cost_per_conversion,
            metrics.conversions_value,
            metrics.search_impression_share,
            metrics.search_top_impression_share,
            metrics.search_absolute_top_impression_share,
            metrics.top_impression_percentage,
            metrics.absolute_top_impression_percentage,
            segments.date
        FROM keyword_view
        WHERE segments.date BETWEEN '{start_date}' AND '{end_date}'
          AND campaign.status != REMOVED
        ORDER BY segments.date DESC
    """

    rows_written = 0

    try:
        stream = ga_service.search_stream(customer_id=customer_id, query=query)
        for batch in stream:
            for row in batch.results:
                seg_date = datetime.strptime(str(row.segments.date), "%Y-%m-%d")
                campaign_id = row.campaign.id
                ad_group_id = row.ad_group.id
                keyword_text = row.ad_group_criterion.keyword.text
                match_type = str(row.ad_group_criterion.keyword.match_type).replace(
                    "KeywordMatchType.", ""
                )

                existing = (
                    db.query(KeywordPerformance)
                    .filter(
                        KeywordPerformance.customer_id == str(customer_id),
                        KeywordPerformance.campaign_id == campaign_id,
                        KeywordPerformance.ad_group_id == ad_group_id,
                        KeywordPerformance.keyword_text == keyword_text,
                        KeywordPerformance.match_type == match_type,
                        KeywordPerformance.date == seg_date,
                    )
                    .first()
                )

                qs_raw = row.ad_group_criterion.quality_info
                status_str = str(row.ad_group_criterion.status).replace(
                    "AdGroupCriterionStatus.", ""
                )

                values = dict(
                    organization_id=organization_id,
                    customer_id=str(customer_id),
                    campaign_id=campaign_id,
                    campaign_name=row.campaign.name,
                    ad_group_id=ad_group_id,
                    ad_group_name=row.ad_group.name,
                    keyword_text=keyword_text,
                    match_type=match_type,
                    keyword_status=status_str,
                    quality_score=qs_raw.quality_score or None,
                    creative_quality_score=str(qs_raw.creative_quality_score).replace(
                        "QualityScoreBucket.", ""
                    ) or None,
                    post_click_quality_score=str(qs_raw.post_click_quality_score).replace(
                        "QualityScoreBucket.", ""
                    ) or None,
                    search_predicted_ctr=str(qs_raw.search_predicted_ctr).replace(
                        "QualityScoreBucket.", ""
                    ) or None,
                    max_cpc_bid_micros=row.ad_group_criterion.effective_cpc_bid_micros or None,
                    clicks=row.metrics.clicks,
                    impressions=row.metrics.impressions,
                    click_through_rate=row.metrics.click_through_rate or None,
                    average_cost_per_click=row.metrics.average_cpc or None,
                    cost_micros=row.metrics.cost_micros,
                    conversions=row.metrics.conversions,
                    conversions_from_interactions_rate=row.metrics.conversions_from_interactions_rate or None,
                    cost_per_conversion=row.metrics.cost_per_conversion or None,
                    conversion_value=row.metrics.conversions_value,
                    search_impression_share=row.metrics.search_impression_share or None,
                    search_top_impression_share=row.metrics.search_top_impression_share or None,
                    search_absolute_top_impression_share=row.metrics.search_absolute_top_impression_share or None,
                    top_impression_percentage=row.metrics.top_impression_percentage or None,
                    absolute_top_impression_percentage=row.metrics.absolute_top_impression_percentage or None,
                    date=seg_date,
                    updated_at=datetime.utcnow(),
                )

                if existing:
                    for k, v in values.items():
                        if k == "organization_id":
                            continue  # never overwrite org ownership on existing rows
                        setattr(existing, k, v)
                else:
                    values["created_at"] = datetime.utcnow()
                    db.add(KeywordPerformance(**values))

                rows_written += 1

        db.commit()

    except Exception as e:
        db.rollback()
        logger.error(f"[GadsSync] keyword_performance error for customer {customer_id}: {e}")
        raise

    return rows_written


# ─── Celery task ──────────────────────────────────────────────────────────────

@celery_app.task(
    name="app.workers.google_ads_sync_tasks.sync_google_ads_data",
    bind=True,
    max_retries=2,
    default_retry_delay=300,
)
def sync_google_ads_data(self, days_back: int = 30):
    """
    Sync Google Ads campaign and keyword performance data for all active accounts.

    Iterates every active OrganizationGoogleAdsAccount record with sync_enabled=True,
    fetches the last `days_back` days of data from the Google Ads API using GAQL,
    and upserts into CampaignPerformance and KeywordPerformance.

    On completion, updates last_sync_at / last_sync_status on each account record
    and writes a Redis heartbeat for health monitoring.

    Args:
        days_back: Number of days of historical data to fetch (default: 30).
                   On first run or backfill, pass a higher value (e.g. 90).
    """
    logger.info(f"[GadsSync] Starting Google Ads sync (last {days_back} days)")

    if not all([_DEVELOPER_TOKEN, _CLIENT_ID, _CLIENT_SECRET, _REFRESH_TOKEN]):
        logger.error(
            "[GadsSync] Google Ads MCC credentials not configured — aborting sync. "
            "Check GOOGLE_ADS_DEVELOPER_TOKEN, GOOGLE_ADS_CLIENT_ID, "
            "GOOGLE_ADS_CLIENT_SECRET, GOOGLE_ADS_REFRESH_TOKEN in .env"
        )
        _write_heartbeat("misconfigured")
        return {"status": "misconfigured", "accounts_synced": 0}

    end_date = datetime.utcnow().date()
    start_date = end_date - timedelta(days=days_back)
    start_str = start_date.strftime("%Y-%m-%d")
    end_str = end_date.strftime("%Y-%m-%d")

    db = SessionLocal()
    accounts_synced = 0
    total_rows = 0
    errors = []

    try:
        accounts = (
            db.query(OrganizationGoogleAdsAccount)
            .filter(
                OrganizationGoogleAdsAccount.is_active == True,
                OrganizationGoogleAdsAccount.sync_enabled == True,
            )
            .all()
        )

        if not accounts:
            logger.warning("[GadsSync] No active, sync-enabled Google Ads accounts found")
            _write_heartbeat("no_accounts")
            return {"status": "no_accounts", "accounts_synced": 0}

        logger.info(f"[GadsSync] Found {len(accounts)} accounts to sync")

        # Deduplicate by customer_id — if multiple orgs share the same Google Ads
        # customer_id, only sync it once.  Admin org (00000000-...) wins; otherwise
        # the first account found is used.  This prevents race conditions where a
        # SaaS-client sync runs first on a new date and writes keyword rows tagged
        # with the wrong organization_id, causing data to be invisible to admin.
        _ADMIN_ORG = "00000000-0000-4000-a000-000000000001"
        customer_to_account: dict = {}
        for acc in accounts:
            cid = str(acc.customer_id)
            if cid not in customer_to_account:
                customer_to_account[cid] = acc
            elif str(acc.organization_id) == _ADMIN_ORG:
                # Admin org always wins over any SaaS-client account
                customer_to_account[cid] = acc
        deduped = list(customer_to_account.values())
        if len(deduped) < len(accounts):
            logger.info(
                f"[GadsSync] Deduped {len(accounts)} accounts → {len(deduped)} "
                f"(skipped {len(accounts) - len(deduped)} duplicate customer_ids)"
            )

        for account in deduped:
            customer_id = str(account.customer_id)
            org_id = account.organization_id
            logger.info(f"[GadsSync] Syncing customer_id={customer_id} (org={org_id})")

            try:
                # Use per-org refresh token if stored, otherwise fall back to MCC token
                org_refresh_token = account.refresh_token  # may be encrypted — decrypt if needed
                ga_client = _build_ads_client(customer_id, refresh_token=None)
                # Note: org_refresh_token decryption would go here if encryption is used

                campaign_rows = _sync_campaign_performance(
                    db, ga_client, customer_id, org_id, start_str, end_str
                )
                keyword_rows = _sync_keyword_performance(
                    db, ga_client, customer_id, org_id, start_str, end_str
                )

                rows_for_account = campaign_rows + keyword_rows
                total_rows += rows_for_account
                accounts_synced += 1

                # Update sync tracking on the account record
                account.last_sync_at = datetime.utcnow()
                account.last_sync_status = "success"
                account.last_sync_error = None
                account.consecutive_failures = 0
                db.commit()

                logger.info(
                    f"[GadsSync] customer_id={customer_id}: "
                    f"{campaign_rows} campaign rows, {keyword_rows} keyword rows"
                )

            except Exception as e:
                error_msg = str(e)[:500]
                logger.error(
                    f"[GadsSync] Failed to sync customer_id={customer_id}: {error_msg}"
                )
                errors.append({"customer_id": customer_id, "error": error_msg})

                # Update failure tracking
                try:
                    account.last_sync_at = datetime.utcnow()
                    account.last_sync_status = "error"
                    account.last_sync_error = error_msg
                    account.consecutive_failures = (account.consecutive_failures or 0) + 1
                    db.commit()
                except Exception:
                    db.rollback()

                # Continue to next account rather than aborting the whole run
                continue

    finally:
        db.close()

    status = "success" if not errors else ("partial" if accounts_synced > 0 else "error")
    _write_heartbeat(status, accounts_synced=accounts_synced, rows_written=total_rows)

    # Notify the AI Analyst fetch cache that new data has landed
    if total_rows > 0:
        try:
            from app.llm.fetch_cache import notify_data_written
            notify_data_written()
        except Exception as exc:
            logger.debug(f"[GadsSync] notify_data_written failed (non-fatal): {exc}")

    logger.info(
        f"[GadsSync] Complete — {accounts_synced} accounts synced, "
        f"{total_rows} rows written, {len(errors)} errors"
    )

    return {
        "status": status,
        "accounts_synced": accounts_synced,
        "total_rows_written": total_rows,
        "errors": errors,
        "date_range": f"{start_str} to {end_str}",
    }
