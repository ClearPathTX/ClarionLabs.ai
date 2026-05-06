"""
CRM Prospect Sync — daily Google Ads call sync across all active orgs.

Loops through every active organization and syncs new calls from
call_level_data into crm_enhancement as status='prospect' via the
universal intake service.
"""

from celery import shared_task
from loguru import logger


@shared_task(name="crm_prospect_sync_all_orgs")
def crm_prospect_sync_all_orgs():
    """
    Daily dispatcher: sync Google Ads calls → prospects for every active org.

    Queries all active organizations, then runs the sync for each.
    Errors in one org do not block the others.
    """
    from app.db.session import SessionLocal
    from app.models.sqlalchemy_models import Organization
    from scripts.sync_crm_from_calls import sync_calls_to_crm

    db = SessionLocal()
    try:
        orgs = db.query(Organization.id, Organization.name).filter(
            Organization.status == "active",
        ).all()

        logger.info(f"[PROSPECT-SYNC] Starting daily sync for {len(orgs)} active org(s)")

        total_synced = 0
        errors = 0

        for org_id, org_name in orgs:
            try:
                count = sync_calls_to_crm(org_id=org_id, backfill=False, dry_run=False, db=db)
                total_synced += count
                if count > 0:
                    logger.info(f"[PROSPECT-SYNC] {org_name}: synced {count} calls as prospects")
            except Exception as e:
                logger.error(f"[PROSPECT-SYNC] {org_name} ({org_id}) failed: {e}")
                errors += 1

        logger.success(
            f"[PROSPECT-SYNC] Complete: {total_synced} prospects across {len(orgs)} orgs "
            f"({errors} errors)"
        )
        return {
            "success": True,
            "orgs_processed": len(orgs),
            "total_synced": total_synced,
            "errors": errors,
        }

    except Exception as e:
        logger.error(f"[PROSPECT-SYNC] Fatal error: {e}")
        return {"success": False, "error": str(e)}
    finally:
        db.close()
