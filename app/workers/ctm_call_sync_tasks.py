"""
CTM Call Sync Tasks

Fetches call records from CallTrackingMetrics API, parses landing page URLs
to extract search terms and gclid, and upserts into call_level_data.
Then cross-references gclid to enrich crm_enhancement with search_term.

This closes the attribution gap:
  search term -> keyword -> gclid -> call -> admit

Schedule: Every 15 minutes (recent calls)
One-time tasks: historical backfill, URL parsing backfill
"""

from datetime import datetime
from typing import Optional

from loguru import logger

from app.core.task_manager import celery_app
from app.db.session import get_unscoped_session
from app.models.sqlalchemy_models import CallLevelData, CRMEnhancement
from app.services.ctm_call_fetcher import CTMCallFetcher
from app.utils.url_parser import parse_landing_url

# Default org for ClearPath-managed accounts
CLEARPATH_ORG_ID = "00000000-0000-4000-a000-000000000001"


@celery_app.task(
    name="app.workers.ctm_call_sync_tasks.sync_ctm_calls",
    bind=True,
    max_retries=2,
    default_retry_delay=120,
    time_limit=600,
    soft_time_limit=540,
)
def sync_ctm_calls(self, days: int = 1):
    """
    Fetch recent calls from CTM API, parse landing URLs, and upsert into call_level_data.
    Then enrich matching crm_enhancement records with search_term.

    Args:
        days: Number of days of call history to fetch (default 1)
    """
    db = get_unscoped_session()
    try:
        fetcher = CTMCallFetcher()
        calls = fetcher.fetch_calls(days=days)

        if not calls:
            logger.info("[CTM-SYNC] No calls fetched from CTM")
            return {"status": "success", "calls_fetched": 0}

        logger.info(f"[CTM-SYNC] Fetched {len(calls)} calls from CTM for last {days} day(s)")

        upserted = 0
        enriched = 0
        errors = 0
        search_terms_found = 0

        for call in calls:
            try:
                params = call.tracking_params
                ctm_id = str(call.call_id)

                if params.search_term:
                    search_terms_found += 1

                # Upsert into call_level_data (dedup on ctm_call_id)
                existing = db.query(CallLevelData).filter(
                    CallLevelData.ctm_call_id == ctm_id
                ).first()

                if existing:
                    # Update fields that may have been missing
                    if params.search_term and not existing.search_term:
                        existing.search_term = params.search_term
                    if params.gclid and not existing.gclid:
                        existing.gclid = params.gclid
                    if params.keyword and not existing.keyword:
                        existing.keyword = params.keyword
                    if call.landing_url and not existing.landing_page_url:
                        existing.landing_page_url = call.landing_url
                    if call.referring_url and not existing.referring_url:
                        existing.referring_url = call.referring_url
                else:
                    new_call = CallLevelData(
                        call_id=call.call_id,
                        ctm_call_id=ctm_id,
                        organization_id=CLEARPATH_ORG_ID,
                        gclid=params.gclid,
                        caller_phone=call.caller_phone,
                        call_datetime=call.call_datetime,
                        call_duration_seconds=call.call_duration or 0,
                        call_outcome=call.call_outcome,
                        city=call.city or None,
                        state=call.state or None,
                        zip_code=call.zip_code or None,
                        keyword=params.keyword,
                        search_term=params.search_term,
                        landing_page_url=call.landing_url or None,
                        referring_url=call.referring_url or None,
                        utm_source=params.utm_source,
                        utm_medium=params.utm_medium,
                        utm_campaign=params.utm_campaign,
                        campaign_id=_safe_int(params.campaign_id),
                        ad_group_id=_safe_int(params.ad_group_id),
                    )
                    db.add(new_call)

                upserted += 1

                # Cross-enrich crm_enhancement if we have gclid + search_term
                if params.gclid and params.search_term:
                    enriched += _enrich_crm_search_term(
                        db, params.gclid, params.search_term
                    )

                # Commit in batches of 100
                if upserted % 100 == 0:
                    db.commit()

            except Exception as e:
                logger.error(f"[CTM-SYNC] Error processing call {call.call_id}: {e}")
                errors += 1
                db.rollback()

        db.commit()

        result = {
            "status": "success",
            "calls_fetched": len(calls),
            "calls_upserted": upserted,
            "search_terms_found": search_terms_found,
            "crm_enriched": enriched,
            "errors": errors,
            "timestamp": datetime.utcnow().isoformat(),
        }
        logger.info(
            f"[CTM-SYNC] Complete: {upserted} upserted, "
            f"{search_terms_found} search terms found, "
            f"{enriched} CRM records enriched, {errors} errors"
        )
        return result

    except Exception as e:
        db.rollback()
        logger.error(f"[CTM-SYNC] Failed: {e}")
        raise self.retry(exc=e)
    finally:
        db.close()


@celery_app.task(
    name="app.workers.ctm_call_sync_tasks.backfill_search_terms",
    bind=True,
    max_retries=1,
    time_limit=1800,
    soft_time_limit=1700,
)
def backfill_search_terms(self):
    """
    One-time backfill: Parse existing landing URLs in crm_enhancement and call_level_data
    to extract search terms. Then cross-enrich CRM records via gclid.
    """
    db = get_unscoped_session()
    try:
        # Part 1: Parse crm_enhancement.landing_url_ctm
        crm_records = db.query(CRMEnhancement).filter(
            CRMEnhancement.landing_url_ctm.isnot(None),
            CRMEnhancement.landing_url_ctm != "",
            CRMEnhancement.search_term.is_(None),
        ).all()

        crm_from_url = 0
        for record in crm_records:
            params = parse_landing_url(record.landing_url_ctm)
            if params.search_term:
                record.search_term = params.search_term
                crm_from_url += 1
            if params.gclid and not record.gclid:
                record.gclid = params.gclid

        logger.info(f"[CTM-BACKFILL] Part 1: {crm_from_url} CRM records enriched from landing_url_ctm")
        db.commit()

        # Part 2: Parse call_level_data.landing_page_url
        call_records = db.query(CallLevelData).filter(
            CallLevelData.landing_page_url.isnot(None),
            CallLevelData.landing_page_url != "",
            CallLevelData.search_term.is_(None),
        ).all()

        calls_from_url = 0
        for record in call_records:
            params = parse_landing_url(record.landing_page_url)
            if params.search_term:
                record.search_term = params.search_term
                calls_from_url += 1
            if params.keyword and not record.keyword:
                record.keyword = params.keyword
            if params.gclid and not record.gclid:
                record.gclid = params.gclid

        logger.info(f"[CTM-BACKFILL] Part 2: {calls_from_url} call records enriched from landing_page_url")
        db.commit()

        # Part 3: Cross-enrich CRM from call_level_data via gclid
        crm_without_search = db.query(CRMEnhancement).filter(
            CRMEnhancement.gclid.isnot(None),
            CRMEnhancement.gclid != "",
            CRMEnhancement.search_term.is_(None),
        ).all()

        cross_enriched = 0
        for crm_record in crm_without_search:
            call = db.query(CallLevelData).filter(
                CallLevelData.gclid == crm_record.gclid,
                CallLevelData.search_term.isnot(None),
            ).first()
            if call:
                crm_record.search_term = call.search_term
                cross_enriched += 1

        logger.info(f"[CTM-BACKFILL] Part 3: {cross_enriched} CRM records cross-enriched via gclid")
        db.commit()

        result = {
            "status": "success",
            "crm_from_url": crm_from_url,
            "calls_from_url": calls_from_url,
            "crm_cross_enriched": cross_enriched,
        }
        logger.info(f"[CTM-BACKFILL] Complete: {result}")
        return result

    except Exception as e:
        db.rollback()
        logger.error(f"[CTM-BACKFILL] Failed: {e}")
        raise self.retry(exc=e)
    finally:
        db.close()


@celery_app.task(
    name="app.workers.ctm_call_sync_tasks.sync_ctm_calls_historical",
    bind=True,
    max_retries=1,
    time_limit=3600,
    soft_time_limit=3300,
)
def sync_ctm_calls_historical(self, days: int = 365):
    """
    One-time task: Fetch all historical calls from CTM and sync to call_level_data.
    Intended for initial deployment to backfill the last year of data.

    Args:
        days: Number of days of history to fetch (default 365)
    """
    db = get_unscoped_session()
    try:
        fetcher = CTMCallFetcher()
        calls = fetcher.fetch_calls(days=days, limit=50000)

        if not calls:
            logger.info("[CTM-HISTORICAL] No calls fetched")
            return {"status": "success", "calls_fetched": 0}

        logger.info(f"[CTM-HISTORICAL] Fetched {len(calls)} historical calls")

        upserted = 0
        enriched = 0
        errors = 0
        search_terms_found = 0

        for i, call in enumerate(calls):
            try:
                params = call.tracking_params
                ctm_id = str(call.call_id)

                if params.search_term:
                    search_terms_found += 1

                existing = db.query(CallLevelData).filter(
                    CallLevelData.ctm_call_id == ctm_id
                ).first()

                if not existing:
                    new_call = CallLevelData(
                        call_id=call.call_id,
                        ctm_call_id=ctm_id,
                        organization_id=CLEARPATH_ORG_ID,
                        gclid=params.gclid,
                        caller_phone=call.caller_phone,
                        call_datetime=call.call_datetime,
                        call_duration_seconds=call.call_duration or 0,
                        call_outcome=call.call_outcome,
                        city=call.city or None,
                        state=call.state or None,
                        zip_code=call.zip_code or None,
                        keyword=params.keyword,
                        search_term=params.search_term,
                        landing_page_url=call.landing_url or None,
                        referring_url=call.referring_url or None,
                        utm_source=params.utm_source,
                        utm_medium=params.utm_medium,
                        utm_campaign=params.utm_campaign,
                        campaign_id=_safe_int(params.campaign_id),
                        ad_group_id=_safe_int(params.ad_group_id),
                    )
                    db.add(new_call)
                    upserted += 1

                    if params.gclid and params.search_term:
                        enriched += _enrich_crm_search_term(
                            db, params.gclid, params.search_term
                        )

                # Commit + log progress every 500 records
                if (i + 1) % 500 == 0:
                    db.commit()
                    logger.info(f"[CTM-HISTORICAL] Progress: {i + 1}/{len(calls)} processed, {upserted} upserted")

            except Exception as e:
                logger.error(f"[CTM-HISTORICAL] Error processing call {call.call_id}: {e}")
                errors += 1
                db.rollback()

        db.commit()

        result = {
            "status": "success",
            "calls_fetched": len(calls),
            "calls_upserted": upserted,
            "search_terms_found": search_terms_found,
            "crm_enriched": enriched,
            "errors": errors,
        }
        logger.info(f"[CTM-HISTORICAL] Complete: {result}")
        return result

    except Exception as e:
        db.rollback()
        logger.error(f"[CTM-HISTORICAL] Failed: {e}")
        raise self.retry(exc=e)
    finally:
        db.close()


def _enrich_crm_search_term(db, gclid: str, search_term: str) -> int:
    """
    Find CRM Enhancement records matching this gclid and populate search_term.
    Only fills records that don't already have a search_term.

    Returns count of records enriched.
    """
    records = db.query(CRMEnhancement).filter(
        CRMEnhancement.gclid == gclid,
        CRMEnhancement.search_term.is_(None),
    ).all()

    count = 0
    for record in records:
        record.search_term = search_term
        count += 1

    return count


def _safe_int(val: Optional[str]) -> Optional[int]:
    """Convert string to int, returning None if not a valid integer."""
    if not val:
        return None
    try:
        return int(val)
    except (ValueError, TypeError):
        return None
