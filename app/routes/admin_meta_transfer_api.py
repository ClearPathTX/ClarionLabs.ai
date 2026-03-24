"""
Admin API for SF Lead Transfer Configuration

Platform-admin-only endpoints to manage cross-org Salesforce lead transfers.
ClearPath admins can configure which external orgs receive Meta-originated
leads from ClearPath's Salesforce, trigger transfers, and view status.
"""
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session
from loguru import logger

from sqlalchemy.orm.attributes import flag_modified

from app.db.session import get_db, get_unscoped_session
from app.models.sqlalchemy_models import Organization, OrganizationSalesforceLead
from app.core.tenant import TenantContext, get_tenant_context
from app.core.feature_gate import require_admin_role
from app.services.org_resolver import CLEARPATH_ORG_ID
from app.workers.meta_lead_transfer_tasks import (
    transfer_sf_leads_to_org,
    sync_all_sf_lead_transfers,
    get_transfer_stats,
    get_watermark,
)

router = APIRouter(prefix="/admin/sf-lead-transfer", tags=["Admin SF Lead Transfer"])


# =============================================================================
# Auth Dependency — platform admin only
# =============================================================================

async def require_platform_admin(ctx: TenantContext = Depends(require_admin_role)):
    """Require platform admin (ClearPath org admin/owner)."""
    if not ctx.is_platform_admin:
        raise HTTPException(status_code=403, detail="Platform admin access required")
    return ctx


# =============================================================================
# Pydantic Models
# =============================================================================

class TransferConfigCreate(BaseModel):
    target_org_id: str
    source_lead_sources: List[str]


class TransferConfigUpdate(BaseModel):
    source_lead_sources: Optional[List[str]] = None
    enabled: Optional[bool] = None


class TriggerRequest(BaseModel):
    target_org_id: Optional[str] = None
    dry_run: bool = False


# =============================================================================
# Config CRUD
# =============================================================================

@router.get("/configs")
async def list_transfer_configs(
    ctx: TenantContext = Depends(require_platform_admin),
):
    """List all orgs with sf_lead_transfer configuration."""
    db = get_unscoped_session()
    try:
        orgs = db.query(Organization).filter(
            text("settings->'sf_lead_transfer' IS NOT NULL")
        ).all()

        configs = []
        for org in orgs:
            transfer_config = (org.settings or {}).get("sf_lead_transfer", {})
            stats = get_transfer_stats(str(org.id))
            watermark = get_watermark(str(org.id))

            configs.append({
                "org_id": str(org.id),
                "org_name": org.name,
                "enabled": transfer_config.get("enabled", False),
                "source_lead_sources": transfer_config.get("source_lead_sources", []),
                "last_run": stats,
                "watermark": watermark,
            })

        return {"configs": configs}
    finally:
        db.close()


@router.post("/configs")
async def create_transfer_config(
    body: TransferConfigCreate,
    ctx: TenantContext = Depends(require_platform_admin),
):
    """Enable SF lead transfer for a target org."""
    if body.target_org_id == CLEARPATH_ORG_ID:
        raise HTTPException(status_code=400, detail="Cannot transfer leads to ClearPath org")

    if not body.source_lead_sources:
        raise HTTPException(status_code=400, detail="At least one lead source is required")

    db = get_unscoped_session()
    try:
        org = db.query(Organization).filter(Organization.id == body.target_org_id).first()
        if not org:
            raise HTTPException(status_code=404, detail="Organization not found")

        settings = org.settings or {}
        if settings.get("sf_lead_transfer", {}).get("enabled"):
            raise HTTPException(status_code=409, detail="Transfer config already exists for this org")

        settings["sf_lead_transfer"] = {
            "enabled": True,
            "source_lead_sources": body.source_lead_sources,
        }
        org.settings = settings
        flag_modified(org, "settings")
        db.commit()

        logger.info(f"SF lead transfer config created for org {org.name} ({org.id})")
        return {"status": "created", "org_id": str(org.id), "org_name": org.name}
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Failed to create transfer config: {e}")
        raise HTTPException(status_code=500, detail="Failed to create config")
    finally:
        db.close()


@router.put("/configs/{org_id}")
async def update_transfer_config(
    org_id: str,
    body: TransferConfigUpdate,
    ctx: TenantContext = Depends(require_platform_admin),
):
    """Update SF lead transfer config for an org."""
    db = get_unscoped_session()
    try:
        org = db.query(Organization).filter(Organization.id == org_id).first()
        if not org:
            raise HTTPException(status_code=404, detail="Organization not found")

        settings = org.settings or {}
        transfer_config = settings.get("sf_lead_transfer", {})
        if not transfer_config:
            raise HTTPException(status_code=404, detail="No transfer config for this org")

        if body.source_lead_sources is not None:
            transfer_config["source_lead_sources"] = body.source_lead_sources
        if body.enabled is not None:
            transfer_config["enabled"] = body.enabled

        settings["sf_lead_transfer"] = transfer_config
        org.settings = settings
        flag_modified(org, "settings")
        db.commit()

        logger.info(f"SF lead transfer config updated for org {org.name} ({org.id})")
        return {"status": "updated", "org_id": str(org.id)}
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Failed to update transfer config: {e}")
        raise HTTPException(status_code=500, detail="Failed to update config")
    finally:
        db.close()


@router.delete("/configs/{org_id}")
async def delete_transfer_config(
    org_id: str,
    ctx: TenantContext = Depends(require_platform_admin),
):
    """Remove SF lead transfer config from an org."""
    db = get_unscoped_session()
    try:
        org = db.query(Organization).filter(Organization.id == org_id).first()
        if not org:
            raise HTTPException(status_code=404, detail="Organization not found")

        settings = org.settings or {}
        if "sf_lead_transfer" not in settings:
            raise HTTPException(status_code=404, detail="No transfer config for this org")

        del settings["sf_lead_transfer"]
        org.settings = settings
        flag_modified(org, "settings")
        db.commit()

        logger.info(f"SF lead transfer config deleted for org {org.name} ({org.id})")
        return {"status": "deleted", "org_id": str(org.id)}
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Failed to delete transfer config: {e}")
        raise HTTPException(status_code=500, detail="Failed to delete config")
    finally:
        db.close()


# =============================================================================
# Operations
# =============================================================================

@router.post("/trigger")
async def trigger_transfer(
    body: TriggerRequest,
    ctx: TenantContext = Depends(require_platform_admin),
):
    """Trigger SF lead transfer manually. Dispatches Celery task."""
    if body.target_org_id:
        task = transfer_sf_leads_to_org.delay(body.target_org_id, dry_run=body.dry_run)
        return {
            "status": "dispatched",
            "task_id": task.id,
            "target_org_id": body.target_org_id,
            "dry_run": body.dry_run,
        }
    else:
        task = sync_all_sf_lead_transfers.delay()
        return {"status": "dispatched_all", "task_id": task.id}


@router.get("/status")
async def get_transfer_status(
    ctx: TenantContext = Depends(require_platform_admin),
):
    """Get transfer status for all configured orgs."""
    db = get_unscoped_session()
    try:
        orgs = db.query(Organization).filter(
            text("settings->'sf_lead_transfer' IS NOT NULL")
        ).all()

        statuses = []
        for org in orgs:
            transfer_config = (org.settings or {}).get("sf_lead_transfer", {})
            stats = get_transfer_stats(str(org.id))
            watermark = get_watermark(str(org.id))

            # Count pending leads (new since watermark)
            pending_query = db.query(OrganizationSalesforceLead).filter(
                OrganizationSalesforceLead.organization_id == CLEARPATH_ORG_ID,
                OrganizationSalesforceLead.lead_source.in_(
                    transfer_config.get("source_lead_sources", [])
                ),
                OrganizationSalesforceLead.is_deleted.is_(False),
            )
            if watermark:
                from datetime import datetime
                pending_query = pending_query.filter(
                    OrganizationSalesforceLead.synced_at > datetime.fromisoformat(watermark)
                )
            pending_count = pending_query.count()

            statuses.append({
                "org_id": str(org.id),
                "org_name": org.name,
                "enabled": transfer_config.get("enabled", False),
                "source_lead_sources": transfer_config.get("source_lead_sources", []),
                "last_run": stats,
                "watermark": watermark,
                "pending_count": pending_count,
            })

        return {"statuses": statuses}
    finally:
        db.close()


# =============================================================================
# Helpers for UI dropdowns
# =============================================================================

@router.get("/available-lead-sources")
async def get_available_lead_sources(
    ctx: TenantContext = Depends(require_platform_admin),
):
    """Get distinct lead_source values from ClearPath's SF leads."""
    db = get_unscoped_session()
    try:
        rows = db.query(OrganizationSalesforceLead.lead_source).filter(
            OrganizationSalesforceLead.organization_id == CLEARPATH_ORG_ID,
            OrganizationSalesforceLead.lead_source.isnot(None),
            OrganizationSalesforceLead.is_deleted.is_(False),
        ).distinct().all()

        sources = sorted([row[0] for row in rows if row[0]])
        return {"lead_sources": sources}
    finally:
        db.close()


@router.get("/available-orgs")
async def get_available_orgs(
    ctx: TenantContext = Depends(require_platform_admin),
):
    """List external orgs (excluding ClearPath) for target org selection."""
    db = get_unscoped_session()
    try:
        orgs = db.query(Organization).filter(
            Organization.id != CLEARPATH_ORG_ID,
            Organization.status == 'active',
        ).order_by(Organization.name).all()

        return {
            "orgs": [
                {"id": str(org.id), "name": org.name}
                for org in orgs
            ]
        }
    finally:
        db.close()
