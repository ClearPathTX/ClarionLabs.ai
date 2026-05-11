"""
Meta Lead Ads Sync Tasks

Periodic sync of leads from Meta Lead Ads API.
Replaces the EC2 cron job (scripts/cron/sync_meta_leads.sh) that was
lost when production moved to ECS Fargate.

Also provides sync_single_form_task for on-demand form syncing via the API.
"""
import os
import time
from datetime import datetime, timedelta

import httpx
import redis
import requests
from loguru import logger

from app.core.task_manager import celery_app
from app.core.config import settings

# Redis heartbeat — read by meta_sync_health_tasks.check_meta_sync_health
_REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/0")

def _get_redis():
    try:
        client = redis.from_url(_REDIS_URL, decode_responses=True)
        client.ping()
        return client
    except Exception:
        return None


def _write_heartbeat(status: str, synced: int = 0, days_back: int = 3):
    """Write sync heartbeat to Redis for health monitoring."""
    r = _get_redis()
    if r:
        try:
            now = int(time.time())
            r.set("meta_sync:last_run_at", str(now))
            r.set("meta_sync:last_run_synced", str(synced))
            r.set("meta_sync:last_run_status", status)
            # Track coverage window so we can detect gaps after outages
            if status == "success":
                coverage_from = now - (days_back * 86400)
                r.set("meta_sync:coverage_from", str(coverage_from))
                r.set("meta_sync:coverage_to", str(now))
        except Exception:
            pass


def _calculate_days_back(default_days: int = 3) -> int:
    """
    Calculate days_back to cover any sync gap.

    If the sync has been down longer than the default window, expand the
    lookback to cover the gap so no leads are lost. Capped at 90 days
    (Meta Graph API maximum for lead form data retention).
    """
    r = _get_redis()
    if not r:
        return default_days

    try:
        last_coverage_to = r.get("meta_sync:coverage_to")
        if not last_coverage_to:
            return default_days  # No history yet, use default

        gap_seconds = time.time() - int(last_coverage_to)
        gap_days = gap_seconds / 86400

        if gap_days <= default_days:
            return default_days  # Normal operation, no gap

        # Expand window to cover the gap + 1 day overlap for safety
        needed = int(gap_days) + 1
        capped = min(needed, 90)  # Meta API max retention
        logger.warning(
            f"Sync gap detected: {gap_days:.1f} days since last coverage. "
            f"Expanding lookback to {capped} days (max 90)"
        )
        return capped
    except Exception as e:
        logger.warning(f"Error calculating days_back, using default: {e}")
        return default_days


# Internal service token (user_id=1, type=internal, expires Jan 2027)
# Same token that was used by the EC2 cron job
_SYNC_TOKEN = os.environ.get(
    "META_LEADS_SYNC_TOKEN",
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9"
    ".eyJzdWIiOiIxIiwidHlwZSI6ImludGVybmFsIiwiZXhwIjoxODAyNDUzNDQ4LCJpYXQiOjE3NzA5MTc0NDgsImp0aSI6ImNhZDMwY2ZjLTA5MGItNDVjYy04M2EyLTk3NWZmNTdjMWY0OSJ9"
    ".-ecmaL_OAw3GIBe8_qXf7-EYNsRLf030XNOHlvQdw9k",
)

# API base URL — use internal ALB in ECS, fallback to public URL
_API_BASE = os.environ.get("API_BASE_URL", "https://api.clarionlabs.ai")


@celery_app.task(
    name="app.workers.meta_leads_sync_tasks.sync_meta_leads",
    bind=True,
    max_retries=2,
    default_retry_delay=180,
)
def sync_meta_leads(self, days_back: int = 3):
    """
    Sync leads from Meta Lead Ads API.

    Calls POST /meta-leads/sync-all to pull leads from all accessible
    forms over the last `days_back` days. Duplicates are automatically
    skipped by the endpoint.

    Gap recovery: If the sync has been down longer than `days_back`,
    automatically expands the lookback window to cover the gap (up to
    90 days, Meta's retention limit). This prevents permanent data loss
    during extended outages.

    Rate limit handling: On HTTP 429 (Meta rate limit), retries with
    exponential backoff (3 min, 6 min) to allow the rate limit to clear.
    """
    # Auto-expand window if there's a gap in coverage
    effective_days_back = _calculate_days_back(default_days=days_back)
    is_backfill = effective_days_back > days_back

    url = f"{_API_BASE}/meta-leads/sync-all"
    logger.info(
        f"Starting Meta leads sync (last {effective_days_back} days) → {url}"
        + (f" [BACKFILL: recovering from {effective_days_back - days_back} day gap]" if is_backfill else "")
    )

    try:
        # Use longer timeout for backfill runs (more leads to process)
        timeout = 600 if is_backfill else 300

        response = requests.post(
            url,
            json={"days_back": effective_days_back, "dry_run": False},
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {_SYNC_TOKEN}",
            },
            timeout=timeout,
        )

        if response.status_code == 200:
            data = response.json()
            synced = data.get("total_synced", 0)
            duplicates = data.get("total_duplicates_skipped", 0)
            errors = data.get("total_errors", 0)
            logger.info(
                f"Meta leads sync complete: {synced} synced, "
                f"{duplicates} duplicates, {errors} errors"
                + (f" [BACKFILL recovered {effective_days_back} days]" if is_backfill else "")
            )

            _write_heartbeat("success", synced, effective_days_back)

            # Notify AI Analyst cache that new data has landed so FastAPI
            # workers flush their in-process caches on the next query.
            if synced > 0:
                try:
                    from app.llm.fetch_cache import notify_data_written
                    notify_data_written()
                except Exception as exc:
                    logger.debug(f"[FetchCache] notify_data_written failed (non-fatal): {exc}")

            return {
                "status": "success",
                "synced": synced,
                "duplicates": duplicates,
                "errors": errors,
            }

        elif response.status_code == 429:
            # Meta API rate limit — use exponential backoff
            backoff = 180 * (2 ** self.request.retries)  # 180s, 360s
            logger.warning(
                f"Meta leads sync rate limited (HTTP 429). "
                f"Retry {self.request.retries + 1}/{self.max_retries} in {backoff}s"
            )
            _write_heartbeat("rate_limited")
            raise self.retry(
                exc=Exception("Meta API rate limit (HTTP 429)"),
                countdown=backoff,
            )

        else:
            logger.error(
                f"Meta leads sync failed: HTTP {response.status_code} — "
                f"{response.text[:500]}"
            )
            _write_heartbeat("error")
            raise self.retry(
                exc=Exception(f"HTTP {response.status_code}"),
            )

    except requests.RequestException as e:
        logger.error(f"Meta leads sync request failed: {e}")
        _write_heartbeat("error")
        raise self.retry(exc=e)


# =============================================================================
# On-Demand Single Form Sync (dispatched by POST /meta-leads/sync)
# =============================================================================

META_ACCESS_TOKEN = os.getenv("META_ACCESS_TOKEN", "")
META_GRAPH_API_VERSION = "v21.0"
META_GRAPH_API_BASE = f"https://graph.facebook.com/{META_GRAPH_API_VERSION}"


def _fetch_form_leads_sync(form_id: str, days_back: int = 7) -> list:
    """Synchronous version of fetch_form_leads for use in Celery tasks."""
    try:
        url = f"{META_GRAPH_API_BASE}/{form_id}/leads"
        params = {
            "access_token": META_ACCESS_TOKEN,
            "fields": "id,created_time,ad_id,ad_name,campaign_id,campaign_name,form_name,platform,is_organic,field_data",
        }
        since = datetime.utcnow() - timedelta(days=days_back)
        params["filtering"] = f'[{{"field":"time_created","operator":"GREATER_THAN","value":"{int(since.timestamp())}"}}]'

        all_leads = []
        with httpx.Client(timeout=60.0) as client:
            while url:
                if params:
                    response = client.get(url, params=params)
                else:
                    response = client.get(url)

                if response.status_code == 200:
                    data = response.json()
                    all_leads.extend(data.get("data", []))
                    paging = data.get("paging", {})
                    url = paging.get("next")
                    params = None
                else:
                    logger.error(f"Failed to fetch leads from form {form_id}: {response.status_code}")
                    break
        return all_leads
    except Exception as e:
        logger.error(f"Error fetching leads from form {form_id}: {e}")
        return []


@celery_app.task(
    name="app.workers.meta_leads_sync_tasks.sync_single_form_task",
    bind=True,
    max_retries=2,
    default_retry_delay=60,
)
def sync_single_form_task(self, form_id: str, facility_name: str, days_back: int = 7, org_id: str = None):
    """
    Sync leads from a single Meta lead form (dispatched by POST /meta-leads/sync).

    Returns dict with synced/duplicates/errors counts.
    """
    from app.db.session import get_org_scoped_session
    from app.models.sqlalchemy_models import PowerDialerLead
    from app.routes.meta_leads_api import parse_lead_fields, normalize_phone, normalize_state, parse_iso_datetime
    from sqlalchemy.exc import IntegrityError
    from app.services.org_resolver import CLEARPATH_ORG_ID

    sync_org_id = org_id or CLEARPATH_ORG_ID

    # Demo orgs never call Meta — placeholder tokens would explode against the API.
    from app.services.demo_service import is_demo_org
    if is_demo_org(sync_org_id):
        logger.info(f"sync_single_form_task: skipping demo organization {sync_org_id}")
        return {"synced": 0, "duplicates_skipped": 0, "errors": 0, "forms_processed": [], "skipped": "demo_org"}

    # Block ignored forms early (before any DB or API calls)
    from app.routes.meta_leads_api import _BLOCKED_FORM_IDS
    if form_id in _BLOCKED_FORM_IDS:
        logger.info(f"sync_single_form_task: skipping blocked form {form_id}")
        return {"synced": 0, "duplicates_skipped": 0, "errors": 0, "forms_processed": [], "skipped": "blocked_form"}

    logger.info(f"sync_single_form_task: form={form_id}, facility={facility_name}, days={days_back}, org={sync_org_id}")

    db = get_org_scoped_session(sync_org_id)
    try:
        leads = _fetch_form_leads_sync(form_id, days_back)
        synced = 0
        duplicates = 0
        errors = 0
        new_lead_ids: list[int] = []
        observed_ads: dict[str, dict] = {}

        for lead_data in leads:
            lead_id = lead_data.get("id")

            existing = db.query(PowerDialerLead).filter(
                PowerDialerLead.meta_lead_id == lead_id,
                PowerDialerLead.organization_id == sync_org_id,
            ).first()

            if existing:
                duplicates += 1
                continue

            try:
                field_data = parse_lead_fields(lead_data.get("field_data", []))
                phone = normalize_phone(field_data.get("phone_number") or field_data.get("phone"))
                if not phone:
                    errors += 1
                    continue

                full_name = field_data.get("full_name") or ""
                if not full_name:
                    first = field_data.get("first_name", "")
                    last = field_data.get("last_name", "")
                    full_name = f"{first} {last}".strip()

                standard_fields = {
                    "full_name", "first_name", "last_name", "email",
                    "phone_number", "phone", "city", "state", "zip",
                    "zip_code", "country", "street_address",
                }
                form_responses = {k: v for k, v in field_data.items() if k not in standard_fields}

                from app.core.pii_encryption import compute_pii_hash
                raw_phone = field_data.get("phone_number") or field_data.get("phone")
                new_lead = PowerDialerLead(
                    organization_id=sync_org_id,
                    meta_lead_id=lead_id,
                    form_id=form_id,
                    ad_id=lead_data.get("ad_id"),
                    campaign_id=lead_data.get("campaign_id"),
                    ad_name=lead_data.get("ad_name"),
                    campaign_name=lead_data.get("campaign_name"),
                    form_name=lead_data.get("form_name", ""),
                    full_name=full_name or None,
                    phone_number=phone,
                    phone_raw=raw_phone,
                    state=normalize_state(field_data.get("state")),
                    created_time=parse_iso_datetime(lead_data.get("created_time")),
                    platform=lead_data.get("platform", "fb"),
                    is_organic=lead_data.get("is_organic", False),
                    sheet_name=f"meta_sync_{facility_name[:30]}",
                    facility_name=facility_name,
                    meta_lead_status="CREATED",
                    dialer_status="new",
                    max_attempts=5,
                    form_responses=form_responses if form_responses else None,
                    is_duplicate=False,
                    phone_number_hash=compute_pii_hash(phone, "phone"),
                    phone_raw_hash=compute_pii_hash(raw_phone, "phone") if raw_phone else None,
                )
                # Use savepoint so a duplicate doesn't roll back the entire batch
                try:
                    nested = db.begin_nested()
                    db.add(new_lead)
                    db.flush()
                except IntegrityError:
                    nested.rollback()
                    logger.debug(f"Duplicate lead {lead_id} caught by DB constraint, skipping")
                    duplicates += 1
                    continue

                synced += 1
                new_lead_ids.append(new_lead.id)
                ad_key = new_lead.ad_id or ""
                if ad_key and ad_key not in observed_ads:
                    observed_ads[ad_key] = {
                        "ad_id": new_lead.ad_id,
                        "ad_name": new_lead.ad_name,
                        "campaign_name": new_lead.campaign_name,
                    }

            except Exception as e:
                logger.error(f"Error creating lead {lead_id}: {e}")
                errors += 1

        db.commit()

        # Update the MetaLeadForm row's linked_ads + enqueue CTM forwarding for
        # each freshly-inserted lead. Non-fatal: failures here don't roll back
        # the lead inserts.
        if synced > 0:
            try:
                from app.models.sqlalchemy_models import MetaLeadForm
                from app.workers.ctm_forward_tasks import forward_lead_to_ctm

                form_row = db.query(MetaLeadForm).filter(
                    MetaLeadForm.organization_id == sync_org_id,
                    MetaLeadForm.form_id == form_id,
                ).first()

                if form_row and observed_ads:
                    now_iso = datetime.utcnow().isoformat()
                    existing = list(form_row.linked_ads or [])
                    by_ad_id = {entry.get("ad_id"): entry for entry in existing if entry.get("ad_id")}
                    for ad_id_key, info in observed_ads.items():
                        by_ad_id[ad_id_key] = {
                            "ad_id": info.get("ad_id"),
                            "ad_name": info.get("ad_name"),
                            "campaign_name": info.get("campaign_name"),
                            "last_seen_at": now_iso,
                        }
                    merged = list(by_ad_id.values())
                    merged.sort(key=lambda e: e.get("last_seen_at") or "", reverse=True)
                    form_row.linked_ads = merged[:50]
                    db.commit()

                for lid in new_lead_ids:
                    try:
                        forward_lead_to_ctm.delay(lead_id=lid)
                    except Exception as enq_err:
                        logger.warning(f"CTM forward enqueue failed for lead {lid}: {enq_err}")
            except Exception as e:
                logger.warning(f"CTM forward bookkeeping failed (non-fatal): {e}")

        # Queue welcome messages for leads created in THIS sync run only.
        # Using new_lead_ids (not a broad NULL query) prevents re-queuing old leads.
        if new_lead_ids:
            try:
                from app.workers.mac_mini_polling_tasks import send_welcome_message
                for lead_id in new_lead_ids:
                    send_welcome_message.delay(
                        lead_id=lead_id,
                        organization_id=sync_org_id,
                    )
            except Exception as e:
                logger.warning(f"Welcome message queueing failed (non-fatal): {e}")

        logger.info(f"sync_single_form_task complete: {synced} synced, {duplicates} duplicates, {errors} errors")
        return {
            "synced": synced,
            "duplicates_skipped": duplicates,
            "errors": errors,
            "forms_processed": [form_id],
        }

    except Exception as e:
        logger.error(f"sync_single_form_task failed: {e}")
        db.rollback()
        raise self.retry(exc=e)
    finally:
        db.close()
