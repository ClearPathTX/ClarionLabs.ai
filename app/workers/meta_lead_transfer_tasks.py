"""
Meta-originated Salesforce Lead Transfer Tasks

Copies Salesforce leads from ClearPath's internal org to external tenant orgs.
Use case: ClearPath manages Meta Ads for tenants (e.g., Flagler Health) — Meta leads
flow into ClearPath's Salesforce and get synced by CPTS into ClearPath's
organization_salesforce_leads. This task copies matching leads (by lead_source)
into the target org's organization_salesforce_leads so they appear in the tenant's
CRM views alongside their own Google Ads leads.

Configuration lives in Organization.settings.sf_lead_transfer:
{
    "enabled": true,
    "source_lead_sources": ["Flagler Health & Wellness - Meta Ads"]
}
"""
from datetime import datetime, timezone

from celery import shared_task
from loguru import logger
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.db.session import get_unscoped_session
from app.models.sqlalchemy_models import Organization, OrganizationSalesforceLead
from app.services.cache_service import get_redis_client
from app.services.org_resolver import CLEARPATH_ORG_ID

WATERMARK_PREFIX = "sf_transfer"
BATCH_SIZE = 500


@shared_task(name="app.workers.meta_lead_transfer_tasks.sync_all_sf_lead_transfers")
def sync_all_sf_lead_transfers():
    """
    Beat task: find all orgs with sf_lead_transfer enabled, dispatch transfers.
    """
    db = get_unscoped_session()
    try:
        orgs = db.query(Organization).filter(
            text("settings->'sf_lead_transfer'->>'enabled' = 'true'")
        ).all()

        if not orgs:
            logger.debug("No orgs configured for SF lead transfer")
            return {"dispatched": 0}

        dispatched = 0
        for org in orgs:
            transfer_sf_leads_to_org.delay(str(org.id))
            dispatched += 1

        logger.info(f"SF lead transfer: dispatched {dispatched} org transfers")
        return {"dispatched": dispatched}
    except Exception as e:
        logger.error(f"SF lead transfer dispatch failed: {e}")
        raise
    finally:
        db.close()


@shared_task(
    name="app.workers.meta_lead_transfer_tasks.transfer_sf_leads_to_org",
    bind=True,
    max_retries=2,
    default_retry_delay=60,
)
def transfer_sf_leads_to_org(self, target_org_id: str, dry_run: bool = False):
    """
    Transfer Meta-originated SF leads from ClearPath org to a target org.

    Reads source leads from ClearPath's organization_salesforce_leads filtered
    by configured lead_source values. Deduplicates by phone_hash against the
    target org's existing SF leads. Uses Redis watermark for incremental sync.
    """
    db = get_unscoped_session()
    try:
        # Load target org config
        org = db.query(Organization).filter(Organization.id == target_org_id).first()
        if not org:
            logger.error(f"SF lead transfer: target org {target_org_id} not found")
            return {"error": "org_not_found"}

        settings = org.settings or {}
        transfer_config = settings.get("sf_lead_transfer", {})
        if not transfer_config.get("enabled"):
            logger.info(f"SF lead transfer: org {target_org_id} not enabled, skipping")
            return {"skipped": "not_enabled"}

        source_lead_sources = transfer_config.get("source_lead_sources", [])
        if not source_lead_sources:
            logger.warning(f"SF lead transfer: org {target_org_id} has no source_lead_sources configured")
            return {"skipped": "no_lead_sources"}

        # Get Redis watermark for incremental sync
        watermark = _get_watermark(target_org_id)

        # Query source leads from ClearPath org
        query = db.query(OrganizationSalesforceLead).filter(
            OrganizationSalesforceLead.organization_id == CLEARPATH_ORG_ID,
            OrganizationSalesforceLead.lead_source.in_(source_lead_sources),
            OrganizationSalesforceLead.is_deleted.is_(False),
        )
        if watermark:
            query = query.filter(OrganizationSalesforceLead.synced_at > watermark)

        query = query.order_by(OrganizationSalesforceLead.synced_at.asc())
        source_leads = query.all()

        if not source_leads:
            logger.debug(f"SF lead transfer: no new leads for org {target_org_id}")
            return {"transferred": 0, "skipped": 0, "total_source": 0}

        # Get existing phone_hashes and email_hashes in target org for dedup
        existing_phone_hashes = set(
            row[0] for row in db.query(OrganizationSalesforceLead.phone_hash).filter(
                OrganizationSalesforceLead.organization_id == target_org_id,
                OrganizationSalesforceLead.phone_hash.isnot(None),
            ).all()
        )
        existing_email_hashes = set(
            row[0] for row in db.query(OrganizationSalesforceLead.email_hash).filter(
                OrganizationSalesforceLead.organization_id == target_org_id,
                OrganizationSalesforceLead.email_hash.isnot(None),
            ).all()
        )

        transferred = 0
        skipped_dup = 0
        skipped_err = 0
        last_synced_at = None

        for i in range(0, len(source_leads), BATCH_SIZE):
            batch = source_leads[i:i + BATCH_SIZE]

            for lead in batch:
                # Dedup by phone_hash or email_hash
                is_dup = False
                if lead.phone_hash and lead.phone_hash in existing_phone_hashes:
                    is_dup = True
                elif lead.email_hash and lead.email_hash in existing_email_hashes:
                    is_dup = True

                if is_dup:
                    skipped_dup += 1
                    if lead.synced_at:
                        last_synced_at = lead.synced_at
                    continue

                if dry_run:
                    transferred += 1
                    if lead.synced_at:
                        last_synced_at = lead.synced_at
                    continue

                # Copy lead to target org using savepoint for per-row error recovery
                try:
                    insert_data = _copy_lead(lead, target_org_id)
                    savepoint = db.begin_nested()
                    try:
                        db.execute(
                            OrganizationSalesforceLead.__table__.insert().values(**insert_data)
                        )
                        savepoint.commit()
                    except IntegrityError:
                        savepoint.rollback()
                        skipped_dup += 1
                        if lead.synced_at:
                            last_synced_at = lead.synced_at
                        continue
                    except Exception:
                        savepoint.rollback()
                        raise

                    transferred += 1

                    # Add to dedup sets so later leads in same batch are caught
                    if lead.phone_hash:
                        existing_phone_hashes.add(lead.phone_hash)
                    if lead.email_hash:
                        existing_email_hashes.add(lead.email_hash)

                    if lead.synced_at:
                        last_synced_at = lead.synced_at

                except Exception as e:
                    skipped_err += 1
                    logger.warning(f"SF lead transfer: error copying lead {lead.id}: {e}")

            if not dry_run:
                db.commit()

        # Update watermark
        if last_synced_at and not dry_run:
            _set_watermark(target_org_id, last_synced_at)

        # Store last run stats in Redis
        _set_last_run_stats(target_org_id, {
            "transferred": transferred,
            "skipped_dup": skipped_dup,
            "skipped_err": skipped_err,
            "total_source": len(source_leads),
            "dry_run": dry_run,
            "ran_at": datetime.now(timezone.utc).isoformat(),
        })

        logger.info(
            f"SF lead transfer to {target_org_id}: "
            f"transferred={transferred}, skipped_dup={skipped_dup}, "
            f"skipped_err={skipped_err}, total={len(source_leads)}, dry_run={dry_run}"
        )

        return {
            "transferred": transferred,
            "skipped_dup": skipped_dup,
            "skipped_err": skipped_err,
            "total_source": len(source_leads),
            "dry_run": dry_run,
        }

    except Exception as e:
        logger.error(f"SF lead transfer to {target_org_id} failed: {e}")
        db.rollback()
        raise self.retry(exc=e)
    finally:
        db.close()


# =============================================================================
# Field Copy Helper
# =============================================================================

# Columns to skip when copying (auto-generated or overridden)
_SKIP_COLUMNS = {"id", "organization_id", "synced_at", "sync_hash"}


def _copy_lead(source: OrganizationSalesforceLead, target_org_id: str) -> dict:
    """
    Build an INSERT dict for a new OrganizationSalesforceLead from source,
    overriding organization_id and synced_at.

    Uses raw column values from the DB row to avoid EncryptedString
    getattr/setattr recursion. The encrypted columns are already stored
    encrypted in the DB — we copy the raw ciphertext directly.
    """
    from sqlalchemy import inspect as sa_inspect
    from sqlalchemy.orm.attributes import NEVER_SET, NO_VALUE

    # Get raw DB values (bypasses ORM descriptors / EncryptedString)
    state = sa_inspect(source)
    table = OrganizationSalesforceLead.__table__

    insert_data = {}
    for col in table.columns:
        if col.name in _SKIP_COLUMNS:
            continue
        attr = state.attrs.get(col.name)
        if attr is not None:
            val = attr.loaded_value
            # Skip unloaded/sentinel values
            if val is NEVER_SET or val is NO_VALUE:
                val = None
            insert_data[col.name] = val
        else:
            insert_data[col.name] = None

    # Override target fields
    insert_data["organization_id"] = target_org_id
    insert_data["source_salesforce_id"] = insert_data.get("salesforce_id")  # Preserve original SF ID for audit
    insert_data["synced_at"] = datetime.now(timezone.utc)
    insert_data["sync_hash"] = None

    return insert_data


# =============================================================================
# Redis Watermark Helpers
# =============================================================================

def _get_watermark(target_org_id: str) -> datetime | None:
    redis_client = get_redis_client()
    if not redis_client:
        return None
    try:
        val = redis_client.get(f"{WATERMARK_PREFIX}:{target_org_id}:last_synced_at")
        if val:
            return datetime.fromisoformat(val)
    except Exception as e:
        logger.warning(f"Redis watermark read failed for {target_org_id}: {e}")
    return None


def _set_watermark(target_org_id: str, synced_at: datetime):
    redis_client = get_redis_client()
    if not redis_client:
        return
    try:
        redis_client.set(
            f"{WATERMARK_PREFIX}:{target_org_id}:last_synced_at",
            synced_at.isoformat(),
        )
    except Exception as e:
        logger.warning(f"Redis watermark write failed for {target_org_id}: {e}")


def _set_last_run_stats(target_org_id: str, stats: dict):
    redis_client = get_redis_client()
    if not redis_client:
        return
    try:
        import json
        redis_client.setex(
            f"{WATERMARK_PREFIX}:{target_org_id}:last_run",
            86400 * 7,  # 7 day TTL
            json.dumps(stats),
        )
    except Exception as e:
        logger.warning(f"Redis stats write failed for {target_org_id}: {e}")


def get_transfer_stats(target_org_id: str) -> dict | None:
    """Public helper — used by admin API to read last run stats."""
    redis_client = get_redis_client()
    if not redis_client:
        return None
    try:
        import json
        val = redis_client.get(f"{WATERMARK_PREFIX}:{target_org_id}:last_run")
        if val:
            return json.loads(val)
    except Exception as e:
        logger.warning(f"Redis stats read failed for {target_org_id}: {e}")
    return None


def get_watermark(target_org_id: str) -> str | None:
    """Public helper — used by admin API to read watermark."""
    wm = _get_watermark(target_org_id)
    return wm.isoformat() if wm else None
