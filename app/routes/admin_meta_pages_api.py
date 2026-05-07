"""
Platform-admin API for Meta Page leadgen webhook subscription management.

Lets ClearPath admins re-assert the `subscribed_apps` subscription for any
SaaS org's Facebook Pages — useful after Meta App permission changes
(e.g. Advanced Access approval), token refreshes, or to recover from
silent unsubscribes.
"""
from fastapi import APIRouter, Depends, HTTPException
from loguru import logger

from app.db.session import get_unscoped_session
from app.models.sqlalchemy_models import Organization, OrganizationMetaPage
from app.core.tenant import TenantContext
from app.core.feature_gate import require_admin_role
from app.services.meta_page_subscription import resubscribe_org_pages

router = APIRouter(prefix="/admin/meta-pages", tags=["Admin Meta Pages"])


async def require_platform_admin(ctx: TenantContext = Depends(require_admin_role)):
    if not ctx.is_platform_admin:
        raise HTTPException(status_code=403, detail="Platform admin access required")
    return ctx


@router.get("/orgs/{org_id}")
async def list_org_meta_pages(
    org_id: str,
    ctx: TenantContext = Depends(require_platform_admin),
):
    """List Meta Pages for an org with subscription state."""
    db = get_unscoped_session()
    try:
        org = db.query(Organization).filter(Organization.id == org_id).first()
        if not org:
            raise HTTPException(status_code=404, detail="Organization not found")

        rows = (
            db.query(OrganizationMetaPage)
            .filter(OrganizationMetaPage.organization_id == org_id)
            .all()
        )
        return {
            "org_id": str(org.id),
            "org_name": org.name,
            "pages": [
                {
                    "page_id": r.page_id,
                    "page_name": r.page_name,
                    "is_active": r.is_active,
                    "is_subscribed": r.is_subscribed,
                    "subscription_error": r.subscription_error,
                    "has_token": bool(r.page_access_token_encrypted),
                    "leads_count": r.leads_count,
                    "last_lead_received_at": r.last_lead_received_at.isoformat()
                    if r.last_lead_received_at else None,
                }
                for r in rows
            ],
        }
    finally:
        db.close()


@router.post("/orgs/{org_id}/resubscribe")
async def resubscribe_org_meta_pages(
    org_id: str,
    ctx: TenantContext = Depends(require_platform_admin),
):
    """
    Re-run `POST /{page_id}/subscribed_apps?subscribed_fields=leadgen` for
    every active page on this org. Updates `is_subscribed` and
    `subscription_error` per row.
    """
    db = get_unscoped_session()
    try:
        org = db.query(Organization).filter(Organization.id == org_id).first()
        if not org:
            raise HTTPException(status_code=404, detail="Organization not found")

        results = await resubscribe_org_pages(org_id, db)
        success_count = sum(1 for r in results if r["is_subscribed"])

        logger.info(
            f"Platform admin {ctx.user.id} resubscribed Meta pages for org "
            f"{org.name} ({org_id}): {success_count}/{len(results)} succeeded"
        )

        return {
            "org_id": str(org.id),
            "org_name": org.name,
            "total": len(results),
            "succeeded": success_count,
            "pages": results,
        }
    finally:
        db.close()
