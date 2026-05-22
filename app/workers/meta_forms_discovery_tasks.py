"""
Meta lead-form discovery task.

Periodically (hourly) enumerates every org's connected Facebook pages and
upserts the lead-forms attached to each page into `meta_lead_forms`. Populates
the settings-page list that users pick from when wiring CTM forwarding.

Two discovery paths:
1. Per-org OAuth tokens stored on `organization_meta_pages` (SaaS tenants).
2. System user token `META_ACCESS_TOKEN` env var → `/me/accounts` → pages, used
   for the ClearPath org (which historically doesn't populate that table).

Does NOT hard-delete forms that disappear from Meta — just leaves
`last_seen_at` stale so operators can spot archived forms in the UI.
"""
import os
from datetime import datetime, timezone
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
from app.services.org_resolver import CLEARPATH_ORG_ID

META_GRAPH_API_URL = "https://graph.facebook.com/v21.0"


def _system_access_token() -> Optional[str]:
    token = os.getenv("META_ACCESS_TOKEN", "")
    return token or None


def _fetch_accessible_pages(system_token: str) -> List[dict]:
    """Use the system user token to enumerate Pages accessible to the app."""
    url = f"{META_GRAPH_API_URL}/me/accounts"
    params = {"access_token": system_token, "fields": "id,name,access_token", "limit": "100"}

    all_pages: List[dict] = []
    try:
        with httpx.Client(timeout=30.0) as client:
            while url:
                response = client.get(url, params=params) if params else client.get(url)
                if response.status_code != 200:
                    logger.error(
                        f"[meta-forms-discovery] /me/accounts failed: "
                        f"status={response.status_code} body={response.text[:500]}"
                    )
                    break
                data = response.json()
                all_pages.extend(data.get("data", []))
                url = data.get("paging", {}).get("next")
                params = None
    except Exception as e:
        logger.error(f"[meta-forms-discovery] Error calling /me/accounts: {e}")

    return all_pages


def _upsert_org_meta_page(
    db: Session,
    organization_id: str,
    page_id: str,
    page_name: Optional[str],
    page_token: Optional[str],
) -> OrganizationMetaPage:
    page = (
        db.query(OrganizationMetaPage)
        .filter(
            OrganizationMetaPage.organization_id == organization_id,
            OrganizationMetaPage.page_id == page_id,
        )
        .first()
    )
    if page:
        if page_name:
            page.page_name = page_name
        if page_token:
            page.set_page_access_token(page_token)
        page.is_active = True
    else:
        page = OrganizationMetaPage(
            organization_id=organization_id,
            page_id=page_id,
            page_name=page_name,
            is_active=True,
        )
        if page_token:
            page.set_page_access_token(page_token)
        db.add(page)
        db.flush()
    return page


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


def _parse_meta_created_time(value: Optional[str]) -> Optional[datetime]:
    """Parse Meta's `created_time` ISO 8601 string into a naive UTC datetime
    (matches the rest of the model's datetime fields, which are naive UTC)."""
    if not value:
        return None
    try:
        # Meta returns RFC3339 like "2025-04-12T10:34:56+0000". datetime
        # accepts ":00" or "+0000" — normalize and strip tz to naive UTC.
        s = str(value).strip().replace("Z", "+00:00")
        # fromisoformat doesn't accept "+0000", needs "+00:00"
        if len(s) >= 5 and (s[-5] in '+-') and s[-3] != ':':
            s = s[:-2] + ':' + s[-2:]
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is not None:
            dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
        return dt
    except Exception:
        return None


def _upsert_forms_for_page(db: Session, page: OrganizationMetaPage, forms: List[dict]) -> int:
    """Upsert a batch of forms discovered for a single page. Returns count touched."""
    touched = 0
    now = datetime.utcnow()

    for form in forms:
        form_id = str(form.get("id") or "").strip()
        if not form_id:
            continue
        form_name = form.get("name") or None
        meta_created = _parse_meta_created_time(form.get("created_time"))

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
            # Backfill meta_created_time on existing rows whenever Meta returns
            # one and ours is empty. Meta's value is immutable so we don't
            # overwrite if we already have it.
            if meta_created and existing.meta_created_time is None:
                existing.meta_created_time = meta_created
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
                    meta_created_time=meta_created,
                )
            )
        touched += 1

    return touched


def _discover_for_org(db: Session, organization_id: Optional[str] = None) -> dict:
    from app.services.demo_service import is_demo_org

    # If invoked explicitly for the demo org, skip the entire discovery run.
    if organization_id and is_demo_org(organization_id):
        logger.info(f"[meta-forms-discovery] Skipping demo organization {organization_id}")
        return {"pages_processed": 0, "forms_upserted": 0}

    total_pages = 0
    total_forms = 0
    seen_page_keys: set[tuple[str, str]] = set()

    # --- Path 1: org-scoped OAuth tokens from organization_meta_pages ---
    query = db.query(OrganizationMetaPage).filter(OrganizationMetaPage.is_active.is_(True))
    if organization_id:
        query = query.filter(OrganizationMetaPage.organization_id == organization_id)

    for page in query.all():
        # When run-for-all-orgs (no organization_id arg), skip demo rows in the loop.
        if is_demo_org(page.organization_id):
            continue
        token = page.get_page_access_token()
        if not token:
            continue
        seen_page_keys.add((page.organization_id, page.page_id))
        forms = _fetch_page_lead_forms(page.page_id, token)
        if not forms:
            continue
        touched = _upsert_forms_for_page(db, page, forms)
        total_forms += touched
        total_pages += 1

    # --- Path 2: system user token fallback (ClearPath org only) ---
    target_org = organization_id or CLEARPATH_ORG_ID
    if target_org == CLEARPATH_ORG_ID:
        system_token = _system_access_token()
        if not system_token:
            logger.info(
                "[meta-forms-discovery] No META_ACCESS_TOKEN configured; skipping system-token path"
            )
        else:
            pages_from_system = _fetch_accessible_pages(system_token)
            logger.info(
                f"[meta-forms-discovery] /me/accounts returned {len(pages_from_system)} pages"
            )
            for page_data in pages_from_system:
                page_id = str(page_data.get("id") or "").strip()
                if not page_id:
                    continue
                if (CLEARPATH_ORG_ID, page_id) in seen_page_keys:
                    continue  # already handled via stored token
                page_name = page_data.get("name")
                page_token = page_data.get("access_token")
                if not page_token:
                    continue

                page_row = _upsert_org_meta_page(
                    db,
                    organization_id=CLEARPATH_ORG_ID,
                    page_id=page_id,
                    page_name=page_name,
                    page_token=page_token,
                )
                seen_page_keys.add((CLEARPATH_ORG_ID, page_id))

                forms = _fetch_page_lead_forms(page_id, page_token)
                if not forms:
                    continue
                touched = _upsert_forms_for_page(db, page_row, forms)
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
