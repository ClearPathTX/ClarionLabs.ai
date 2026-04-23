"""
Meta lead-form discovery task.

Periodically (hourly) enumerates every org's connected Facebook pages and
upserts the lead-forms attached to each page into `meta_lead_forms`. Populates
the settings-page list that users pick from when wiring CTM forwarding.

Does NOT hard-delete forms that disappear from Meta — just leaves
`last_seen_at` stale so operators can spot archived forms in the UI.
"""
from datetime import datetime
from typing import List, Optional

import httpx
from loguru import logger
from sqlalchemy.orm import Session

from app.core.task_manager import celery_app
from app.db.session import SessionLocal
from app.models.sqlalchemy_models import (
    MetaLeadForm,
    OrganizationMetaPage,
)

META_GRAPH_API_URL = "https://graph.facebook.com/v21.0"


def _fetch_page_lead_forms(page_id: str, page_token: str) -> List[dict]:
    """Fetch all lead gen forms for a Facebook page (paginated)."""
    url = f"{META_GRAPH_API_URL}/{page_id}/leadgen_forms"
    params = {
        "access_token": page_token,
        "fields": "id,name,status,created_time",
        "limit": "100",
    }

    all_forms: List[dict] = []
    try:
        with httpx.Client(timeout=30.0) as client:
            while url:
                response = client.get(url, params=params) if params else client.get(url)
                if response.status_code != 200:
                    logger.error(
                        f"[meta-forms-discovery] Failed to fetch forms for page {page_id}: "
                        f"status={response.status_code}, body={response.text[:500]}"
                    )
                    break

                data = response.json()
                all_forms.extend(data.get("data", []))
                url = data.get("paging", {}).get("next")
                params = None
    except Exception as e:
        logger.error(f"[meta-forms-discovery] Error fetching forms for page {page_id}: {e}")

    return all_forms


def _upsert_forms_for_page(db: Session, page: OrganizationMetaPage, forms: List[dict]) -> int:
    """Upsert a batch of forms discovered for a single page. Returns count touched."""
    touched = 0
    now = datetime.utcnow()

    for form in forms:
        form_id = str(form.get("id") or "").strip()
        if not form_id:
            continue
        form_name = form.get("name") or None

        existing = (
            db.query(MetaLeadForm)
            .filter(
                MetaLeadForm.organization_id == page.organization_id,
                MetaLeadForm.form_id == form_id,
            )
            .first()
        )

        if existing:
            existing.form_name = form_name or existing.form_name
            existing.page_id = page.page_id
            existing.page_id_ref = page.id
            existing.last_seen_at = now
            existing.updated_at = now
        else:
            db.add(
                MetaLeadForm(
                    organization_id=page.organization_id,
                    page_id_ref=page.id,
                    page_id=page.page_id,
                    form_id=form_id,
                    form_name=form_name,
                    first_seen_at=now,
                    last_seen_at=now,
                )
            )
        touched += 1

    return touched


def _discover_for_org(db: Session, organization_id: Optional[str] = None) -> dict:
    query = db.query(OrganizationMetaPage).filter(OrganizationMetaPage.is_active.is_(True))
    if organization_id:
        query = query.filter(OrganizationMetaPage.organization_id == organization_id)

    pages = query.all()
    total_pages = 0
    total_forms = 0

    for page in pages:
        token = page.get_page_access_token()
        if not token:
            logger.warning(
                f"[meta-forms-discovery] Page {page.page_id} (org {page.organization_id}) has no token; skipping"
            )
            continue

        forms = _fetch_page_lead_forms(page.page_id, token)
        if not forms:
            continue

        touched = _upsert_forms_for_page(db, page, forms)
        total_forms += touched
        total_pages += 1

    db.commit()
    return {"pages_processed": total_pages, "forms_upserted": total_forms}


@celery_app.task(
    name="app.workers.meta_forms_discovery_tasks.discover_meta_lead_forms",
    bind=True,
    max_retries=2,
    default_retry_delay=300,
)
def discover_meta_lead_forms(self, organization_id: Optional[str] = None) -> dict:
    """
    Enumerate lead forms for every connected Meta page (or a single org if provided)
    and upsert into `meta_lead_forms`. Safe to run on a schedule and on-demand.
    """
    db = SessionLocal()
    try:
        result = _discover_for_org(db, organization_id=organization_id)
        logger.info(
            f"[meta-forms-discovery] complete: org={organization_id or 'ALL'} "
            f"pages={result['pages_processed']} forms={result['forms_upserted']}"
        )
        return result
    except Exception as e:
        logger.error(f"[meta-forms-discovery] failed: {e}")
        db.rollback()
        raise self.retry(exc=e)
    finally:
        db.close()
