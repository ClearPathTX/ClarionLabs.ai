"""
CTM FormReactor sync.

Daily Celery task (plus on-demand refresh endpoint) that pulls the list of
FormReactors from CTM and upserts into `ctm_form_reactors`. Reactors no
longer returned by CTM are flagged inactive rather than deleted so existing
MetaLeadForm → reactor FKs survive.

When a reactor's `receiver_url` changes during sync, the new URL cascades
to every `meta_lead_forms` row linked via `ctm_form_reactor_id` in the same
transaction — one key rotation in CTM → one click here → every linked Meta
form updated.
"""
import asyncio
import re
from datetime import datetime
from typing import Any, Dict, List, Optional

from loguru import logger
from sqlalchemy.orm import Session

from app.core.task_manager import celery_app
from app.db.session import SessionLocal
from app.models.sqlalchemy_models import CtmFormReactor, MetaLeadForm
from app.services.ctm_service import list_ctm_form_reactors
from app.services.org_resolver import CLEARPATH_ORG_ID


# Accept the same URL shape as the API validator, including ?key=... query string.
_CTM_URL_RE = re.compile(
    r"^https://api\.calltrackingmetrics\.com/api/v1/formreactor/"
    r"[A-Za-z0-9_\-]+(?:\.json)?(?:\?[A-Za-z0-9_=&.%~+\-]+)?/?$"
)


def _normalize_reactor(raw: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """
    Normalize one CTM FormReactor dict into {ctm_reactor_id, name, tracking_source, receiver_url}.
    Returns None if the reactor can't be identified.

    CTM field names vary by tier; we accept several common shapes.
    """
    rid = (
        raw.get("id")
        or raw.get("reactor_id")
        or raw.get("form_reactor_id")
        or raw.get("uuid")
    )
    if rid is None:
        return None
    ctm_reactor_id = str(rid).strip()
    if not ctm_reactor_id:
        return None

    name = raw.get("name") or raw.get("label") or raw.get("title")
    tracking_source = (
        raw.get("tracking_source")
        or raw.get("source")
        or raw.get("source_name")
    )

    url_candidate = (
        raw.get("url")
        or raw.get("post_url")
        or raw.get("endpoint")
        or raw.get("submit_url")
        or raw.get("api_url")
    )
    receiver_url: Optional[str] = None
    if isinstance(url_candidate, str) and _CTM_URL_RE.match(url_candidate.strip()):
        receiver_url = url_candidate.strip()

    # If CTM returns the key but not the URL, construct it.
    if receiver_url is None:
        key = raw.get("key") or raw.get("api_key")
        if key and isinstance(key, str):
            candidate = (
                f"https://api.calltrackingmetrics.com/api/v1/formreactor/"
                f"{ctm_reactor_id}?key={key}"
            )
            if _CTM_URL_RE.match(candidate):
                receiver_url = candidate

    return {
        "ctm_reactor_id": ctm_reactor_id,
        "name": name,
        "tracking_source": tracking_source,
        "receiver_url": receiver_url,
    }


def _cascade_url(db: Session, reactor: CtmFormReactor) -> int:
    """Push reactor.receiver_url onto every MetaLeadForm linked to this reactor."""
    if not reactor.receiver_url:
        return 0
    rows = (
        db.query(MetaLeadForm)
        .filter(
            MetaLeadForm.organization_id == reactor.organization_id,
            MetaLeadForm.ctm_form_reactor_id == reactor.id,
        )
        .all()
    )
    updated = 0
    for row in rows:
        if row.ctm_receiver_url != reactor.receiver_url:
            row.ctm_receiver_url = reactor.receiver_url
            row.updated_at = datetime.utcnow()
            updated += 1
    return updated


def _upsert_reactor(
    db: Session, organization_id: str, normalized: Dict[str, Any]
) -> tuple[CtmFormReactor, bool]:
    """Upsert one reactor. Returns (row, url_changed)."""
    now = datetime.utcnow()
    row = (
        db.query(CtmFormReactor)
        .filter(
            CtmFormReactor.organization_id == organization_id,
            CtmFormReactor.ctm_reactor_id == normalized["ctm_reactor_id"],
        )
        .first()
    )

    url_changed = False
    if row:
        row.name = normalized.get("name") or row.name
        row.tracking_source = normalized.get("tracking_source") or row.tracking_source
        new_url = normalized.get("receiver_url")
        if new_url and new_url != row.receiver_url:
            row.receiver_url = new_url
            url_changed = True
        row.is_active = True
        row.last_synced_at = now
        row.updated_at = now
    else:
        row = CtmFormReactor(
            organization_id=organization_id,
            ctm_reactor_id=normalized["ctm_reactor_id"],
            name=normalized.get("name"),
            tracking_source=normalized.get("tracking_source"),
            receiver_url=normalized.get("receiver_url"),
            is_active=True,
            first_seen_at=now,
            last_synced_at=now,
        )
        db.add(row)
        db.flush()
        url_changed = bool(normalized.get("receiver_url"))

    return row, url_changed


def _sync_org(db: Session, organization_id: str) -> dict:
    raw_list = asyncio.run(list_ctm_form_reactors())
    seen_ids: set[str] = set()
    total = 0
    urls_found = 0
    cascade_updates = 0

    for raw in raw_list:
        normalized = _normalize_reactor(raw)
        if not normalized:
            continue
        seen_ids.add(normalized["ctm_reactor_id"])

        row, url_changed = _upsert_reactor(db, organization_id, normalized)
        total += 1
        if normalized.get("receiver_url"):
            urls_found += 1
        if url_changed:
            cascade_updates += _cascade_url(db, row)

    # Deactivate reactors we didn't see this cycle
    deactivated = 0
    if seen_ids:
        to_deactivate = (
            db.query(CtmFormReactor)
            .filter(
                CtmFormReactor.organization_id == organization_id,
                CtmFormReactor.is_active.is_(True),
                ~CtmFormReactor.ctm_reactor_id.in_(seen_ids),
            )
            .all()
        )
        for row in to_deactivate:
            row.is_active = False
            row.updated_at = datetime.utcnow()
            deactivated += 1

    db.commit()

    return {
        "total_reactors": total,
        "urls_found": urls_found,
        "cascade_updates": cascade_updates,
        "deactivated": deactivated,
    }


@celery_app.task(
    name="app.workers.ctm_form_reactors_sync_tasks.sync_ctm_form_reactors",
    bind=True,
    max_retries=2,
    default_retry_delay=300,
)
def sync_ctm_form_reactors(self, organization_id: Optional[str] = None) -> dict:
    """
    Pull the list of FormReactors from CTM and upsert into `ctm_form_reactors`.

    Currently only ClearPath uses CTM via system-wide creds, so org scoping
    is cosmetic — we write rows under CLEARPATH_ORG_ID regardless of the
    `organization_id` kwarg. When per-tenant CTM creds exist, switch this to
    look them up by org.
    """
    target_org = organization_id or CLEARPATH_ORG_ID
    db = SessionLocal()
    try:
        result = _sync_org(db, target_org)
        logger.info(
            f"[ctm-reactors-sync] org={target_org} "
            f"reactors={result['total_reactors']} "
            f"urls_found={result['urls_found']} "
            f"cascade_updates={result['cascade_updates']} "
            f"deactivated={result['deactivated']}"
        )
        return result
    except Exception as e:
        logger.error(f"[ctm-reactors-sync] failed: {e}")
        db.rollback()
        raise self.retry(exc=e)
    finally:
        db.close()
