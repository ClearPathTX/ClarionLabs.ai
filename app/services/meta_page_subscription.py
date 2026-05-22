"""
Meta Page leadgen webhook subscription helpers.

Centralizes the `POST /{page_id}/subscribed_apps?subscribed_fields=leadgen`
call so both the user-facing page-select flow and the platform-admin
resubscribe flow share one implementation.
"""
from typing import Optional, List, Dict, Any, Tuple

import httpx
from loguru import logger
from sqlalchemy.orm import Session

from app.models.sqlalchemy_models import OrganizationMetaPage

GRAPH_API_BASE = "https://graph.facebook.com/v21.0"


async def subscribe_page_to_leadgen(
    page_id: str,
    page_token: str,
    client: httpx.AsyncClient,
) -> Tuple[bool, Optional[str]]:
    """
    Subscribe a Facebook Page to leadgen webhook events.

    Idempotent on Meta's side — re-subscribing an already-subscribed page
    returns success.
    """
    try:
        resp = await client.post(
            f"{GRAPH_API_BASE}/{page_id}/subscribed_apps",
            params={
                "access_token": page_token,
                "subscribed_fields": "leadgen",
            },
        )
        if resp.status_code == 200 and resp.json().get("success"):
            return True, None
        err = resp.json().get("error", {}) if resp.content else {}
        return False, err.get("message", f"HTTP {resp.status_code}")
    except Exception as e:
        return False, str(e)


async def resubscribe_org_pages(
    org_id: str,
    db: Session,
) -> List[Dict[str, Any]]:
    """
    Re-run the leadgen webhook subscription for every active page belonging
    to an org. Updates `is_subscribed` and `subscription_error` per row.

    Returns one result dict per page.
    """
    from app.services.demo_service import is_demo_org
    if is_demo_org(org_id):
        logger.info(f"Skipping resubscribe_org_pages for demo organization {org_id}")
        return []

    page_records = (
        db.query(OrganizationMetaPage)
        .filter(
            OrganizationMetaPage.organization_id == org_id,
            OrganizationMetaPage.is_active == True,
        )
        .all()
    )

    results: List[Dict[str, Any]] = []
    if not page_records:
        return results

    async with httpx.AsyncClient(timeout=30.0) as client:
        for rec in page_records:
            token = rec.get_page_access_token()
            if not token:
                rec.is_subscribed = False
                rec.subscription_error = "no page access token stored"
                results.append({
                    "page_id": rec.page_id,
                    "page_name": rec.page_name,
                    "is_subscribed": False,
                    "subscription_error": rec.subscription_error,
                })
                continue

            success, err = await subscribe_page_to_leadgen(rec.page_id, token, client)
            rec.is_subscribed = success
            rec.subscription_error = err
            if success:
                logger.info(f"Resubscribed page {rec.page_id} ({rec.page_name}) for org {org_id}")
            else:
                logger.warning(f"Failed to resubscribe page {rec.page_id} for org {org_id}: {err}")

            results.append({
                "page_id": rec.page_id,
                "page_name": rec.page_name,
                "is_subscribed": success,
                "subscription_error": err,
            })

    db.commit()
    return results
