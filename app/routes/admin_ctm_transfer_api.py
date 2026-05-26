"""
Admin API for CTM Call Transfer Configuration

Platform-admin-only endpoints to manage cross-org CTM call transfers.
ClearPath admins configure which external orgs receive CTM calls from
ClearPath's call_level_data, filtered by tracking_source.

Mirrors app/routes/admin_meta_transfer_api.py for the SF-leads side.
"""
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from loguru import logger
from pydantic import BaseModel
from sqlalchemy import func, text
from sqlalchemy.orm.attributes import flag_modified

from app.core.feature_gate import require_admin_role
from app.core.tenant import TenantContext
from app.db.session import get_unscoped_session
from app.models.sqlalchemy_models import CallLevelData, Organization
from app.services.cache_service import get_redis_client
from app.services.org_resolver import CLEARPATH_ORG_ID
from app.workers.ctm_call_transfer_tasks import (
    get_transfer_stats,
    get_watermark,
    sync_all_ctm_call_transfers,
    transfer_ctm_calls_to_org,
)

router = APIRouter(prefix="/admin/ctm-call-transfer", tags=["Admin CTM Call Transfer"])

# Distinct-tracking-source cache (DISTINCT scan on call_level_data is expensive).
_TRACKING_SOURCES_CACHE_KEY = "ctm_transfer:available_tracking_sources"
_TRACKING_SOURCES_CACHE_TTL = 300  # 5 min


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
    source_tracking_sources: List[str]


class TransferConfigUpdate(BaseModel):
    source_tracking_sources: Optional[List[str]] = None
    enabled: Optional[bool] = None


class TriggerRequest(BaseModel):
    target_org_id: Optional[str] = None
    dry_run: bool = False


# =============================================================================
# Config CRUD
# =============================================================================

@router.get("/configs")
async def list_transfer_configs(ctx: TenantContext = Depends(require_platform_admin)):
    """List all orgs with ctm_call_transfer configuration."""
    db = get_unscoped_session()
    try:
        orgs = db.query(Organization).filter(
            text("settings->'ctm_call_transfer' IS NOT NULL")
        ).all()

        configs = []
        for org in orgs:
            transfer_config = (org.settings or {}).get("ctm_call_transfer", {})
            configs.append({
                "org_id": str(org.id),
                "org_name": org.name,
                "enabled": transfer_config.get("enabled", False),
                "source_tracking_sources": transfer_config.get("source_tracking_sources", []),
                "last_run": get_transfer_stats(str(org.id)),
                "watermark": get_watermark(str(org.id)),
            })

        return {"configs": configs}
    finally:
        db.close()


@router.post("/configs")
async def create_transfer_config(
    body: TransferConfigCreate,
    ctx: TenantContext = Depends(require_platform_admin),
):
    """Enable CTM call transfer for a target org."""
    if body.target_org_id == CLEARPATH_ORG_ID:
        raise HTTPException(status_code=400, detail="Cannot transfer calls to ClearPath org")

    if not body.source_tracking_sources:
        raise HTTPException(status_code=400, detail="At least one tracking source is required")

    db = get_unscoped_session()
    try:
        org = db.query(Organization).filter(Organization.id == body.target_org_id).first()
        if not org:
            raise HTTPException(status_code=404, detail="Organization not found")

        settings = org.settings or {}
        if settings.get("ctm_call_transfer", {}).get("enabled"):
            raise HTTPException(status_code=409, detail="Transfer config already exists for this org")

        settings["ctm_call_transfer"] = {
            "enabled": True,
            "source_tracking_sources": body.source_tracking_sources,
        }
        org.settings = settings
        flag_modified(org, "settings")
        db.commit()

        logger.info(f"CTM call transfer config created for org {org.name} ({org.id})")
        return {
            "status": "created",
            "org_id": str(org.id),
            "org_name": org.name,
        }
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Failed to create CTM transfer config: {type(e).__name__}: {e}")
        raise HTTPException(
            status_code=500,
            detail=f"Failed to create config: {type(e).__name__}: {e}",
        )
    finally:
        db.close()


@router.put("/configs/{org_id}")
async def update_transfer_config(
    org_id: str,
    body: TransferConfigUpdate,
    ctx: TenantContext = Depends(require_platform_admin),
):
    """Update CTM call transfer config for an org."""
    db = get_unscoped_session()
    try:
        org = db.query(Organization).filter(Organization.id == org_id).first()
        if not org:
            raise HTTPException(status_code=404, detail="Organization not found")

        settings = org.settings or {}
        transfer_config = settings.get("ctm_call_transfer", {})
        if not transfer_config:
            raise HTTPException(status_code=404, detail="No transfer config for this org")

        if body.source_tracking_sources is not None:
            transfer_config["source_tracking_sources"] = body.source_tracking_sources
        if body.enabled is not None:
            transfer_config["enabled"] = body.enabled

        settings["ctm_call_transfer"] = transfer_config
        org.settings = settings
        flag_modified(org, "settings")
        db.commit()

        logger.info(f"CTM call transfer config updated for org {org.name} ({org.id})")
        return {"status": "updated", "org_id": str(org.id)}
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Failed to update CTM transfer config: {type(e).__name__}: {e}")
        raise HTTPException(
            status_code=500,
            detail=f"Failed to update config: {type(e).__name__}: {e}",
        )
    finally:
        db.close()


@router.delete("/configs/{org_id}")
async def delete_transfer_config(
    org_id: str,
    ctx: TenantContext = Depends(require_platform_admin),
):
    """Remove CTM call transfer config from an org."""
    db = get_unscoped_session()
    try:
        org = db.query(Organization).filter(Organization.id == org_id).first()
        if not org:
            raise HTTPException(status_code=404, detail="Organization not found")

        settings = org.settings or {}
        if "ctm_call_transfer" not in settings:
            raise HTTPException(status_code=404, detail="No transfer config for this org")

        del settings["ctm_call_transfer"]
        org.settings = settings
        flag_modified(org, "settings")
        db.commit()

        logger.info(f"CTM call transfer config deleted for org {org.name} ({org.id})")
        return {"status": "deleted", "org_id": str(org.id)}
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Failed to delete CTM transfer config: {type(e).__name__}: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to delete config: {e}")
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
    """Trigger CTM call transfer manually."""
    if body.target_org_id:
        task = transfer_ctm_calls_to_org.delay(body.target_org_id, dry_run=body.dry_run)
        return {
            "status": "dispatched",
            "task_id": task.id,
            "target_org_id": body.target_org_id,
            "dry_run": body.dry_run,
        }
    task = sync_all_ctm_call_transfers.delay()
    return {"status": "dispatched_all", "task_id": task.id}


@router.get("/status")
async def get_transfer_status(ctx: TenantContext = Depends(require_platform_admin)):
    """Get transfer status for all configured orgs."""
    db = get_unscoped_session()
    try:
        orgs = db.query(Organization).filter(
            text("settings->'ctm_call_transfer' IS NOT NULL")
        ).all()

        statuses = []
        for org in orgs:
            transfer_config = (org.settings or {}).get("ctm_call_transfer", {})
            watermark = get_watermark(str(org.id))

            pending_query = db.query(CallLevelData).filter(
                CallLevelData.organization_id == CLEARPATH_ORG_ID,
                CallLevelData.tracking_source.in_(
                    transfer_config.get("source_tracking_sources", []) or [""]
                ),
            )
            if watermark:
                from datetime import datetime
                pending_query = pending_query.filter(
                    CallLevelData.call_datetime > datetime.fromisoformat(watermark)
                )
            pending_count = pending_query.count()

            statuses.append({
                "org_id": str(org.id),
                "org_name": org.name,
                "enabled": transfer_config.get("enabled", False),
                "source_tracking_sources": transfer_config.get("source_tracking_sources", []),
                "last_run": get_transfer_stats(str(org.id)),
                "watermark": watermark,
                "pending_count": pending_count,
            })

        return {"statuses": statuses}
    finally:
        db.close()


# =============================================================================
# Helpers for UI dropdowns
# =============================================================================

@router.get("/available-tracking-sources")
async def get_available_tracking_sources(
    ctx: TenantContext = Depends(require_platform_admin),
):
    """Distinct tracking_source values from ClearPath's call_level_data. Cached 5 min."""
    redis_client = get_redis_client()
    if redis_client:
        try:
            import json
            cached = redis_client.get(_TRACKING_SOURCES_CACHE_KEY)
            if cached:
                return {"tracking_sources": json.loads(cached)}
        except Exception as e:
            logger.warning(f"Tracking-sources cache read failed: {e}")

    db = get_unscoped_session()
    try:
        rows = db.query(CallLevelData.tracking_source).filter(
            CallLevelData.organization_id == CLEARPATH_ORG_ID,
            CallLevelData.tracking_source.isnot(None),
        ).distinct().all()

        sources = sorted({r[0] for r in rows if r[0]})
    finally:
        db.close()

    if redis_client:
        try:
            import json
            redis_client.setex(
                _TRACKING_SOURCES_CACHE_KEY,
                _TRACKING_SOURCES_CACHE_TTL,
                json.dumps(sources),
            )
        except Exception as e:
            logger.warning(f"Tracking-sources cache write failed: {e}")

    return {"tracking_sources": sources}


@router.get("/available-orgs")
async def get_available_orgs(ctx: TenantContext = Depends(require_platform_admin)):
    """List external orgs (excluding ClearPath) for target org selection."""
    db = get_unscoped_session()
    try:
        orgs = db.query(Organization).filter(
            Organization.id != CLEARPATH_ORG_ID,
            Organization.status == 'active',
        ).order_by(Organization.name).all()

        return {
            "orgs": [{"id": str(org.id), "name": org.name} for org in orgs]
        }
    finally:
        db.close()
