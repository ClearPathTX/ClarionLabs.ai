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
from app.models.sqlalchemy_models import (
    CtmFormReactor,
    MetaLeadForm,
    OrganizationCtmAccount,
)
from app.services.ctm_service import list_ctm_form_reactors, resolve_ctm_credentials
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
    db: Session,
    organization_id: str,
    account_id: str,
    normalized: Dict[str, Any],
    *,
    create_if_missing: bool = True,
) -> tuple[Optional[CtmFormReactor], bool]:
    """
    Upsert one reactor scoped to a CTM account. Returns (row, url_changed).

    When create_if_missing is False, a reactor with no existing row is skipped
    (returns (None, False)) — used by the recurring sync so reactors the user
    did not select are never auto-created.
    """
    now = datetime.utcnow()
    row = (
        db.query(CtmFormReactor)
        .filter(
            CtmFormReactor.organization_ctm_account_id == account_id,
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
    elif create_if_missing:
        row = CtmFormReactor(
            organization_id=organization_id,
            organization_ctm_account_id=account_id,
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
    else:
        return None, False

    return row, url_changed


def _sync_account(db: Session, account: OrganizationCtmAccount) -> dict:
    """
    Sync one CTM account's FormReactors into `ctm_form_reactors`, scoped to the
    account. Commits its own transaction so a multi-account batch isolates
    per-account failures.

    Selection semantics:
      - Default account (selected_ctm_reactor_ids is None) syncs ALL reactors
        and creates rows for new ones — preserving the original single-account
        behavior.
      - Connected accounts sync only the reactor ids in selected_ctm_reactor_ids
        and never auto-create rows outside that set.

    Deactivation is account-scoped: reactors with a row under THIS account that
    CTM no longer returns are flagged inactive. Reactors belonging to other
    accounts are never touched (the cross-account churn bug).
    """
    creds = resolve_ctm_credentials(account)
    if not creds:
        logger.warning(
            f"[ctm-reactors-sync] no usable creds for account={account.id} "
            f"(ctm_account_id={account.ctm_account_id}); skipping"
        )
        return {"total_reactors": 0, "urls_found": 0, "cascade_updates": 0, "deactivated": 0, "skipped": True}

    selected = account.selected_ctm_reactor_ids
    selected_set: Optional[set[str]] = set(selected) if selected else None
    # Default account (None selection) syncs everything. Connected accounts only
    # sync reactors in selected_set; that filter — applied below — already gates
    # what gets created, so any reactor reaching the upsert is in-scope and may
    # be created if it doesn't exist yet.

    raw_list = asyncio.run(list_ctm_form_reactors(creds))
    seen_ids: set[str] = set()
    total = 0
    urls_found = 0
    cascade_updates = 0

    for raw in raw_list:
        normalized = _normalize_reactor(raw)
        if not normalized:
            continue
        rid = normalized["ctm_reactor_id"]
        # Respect the selected subset for connected accounts.
        if selected_set is not None and rid not in selected_set:
            continue
        seen_ids.add(rid)

        row, url_changed = _upsert_reactor(
            db, account.organization_id, account.id, normalized,
            create_if_missing=True,
        )
        if row is None:
            continue
        total += 1
        if normalized.get("receiver_url"):
            urls_found += 1
        if url_changed:
            cascade_updates += _cascade_url(db, row)

    # Deactivate reactors under THIS account that CTM no longer returns.
    deactivated = 0
    if seen_ids:
        to_deactivate = (
            db.query(CtmFormReactor)
            .filter(
                CtmFormReactor.organization_ctm_account_id == account.id,
                CtmFormReactor.is_active.is_(True),
                ~CtmFormReactor.ctm_reactor_id.in_(seen_ids),
            )
            .all()
        )
        for row in to_deactivate:
            row.is_active = False
            row.updated_at = datetime.utcnow()
            deactivated += 1

    account.last_sync_at = datetime.utcnow()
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
def sync_ctm_form_reactors(
    self,
    organization_id: Optional[str] = None,
    ctm_account_id: Optional[str] = None,
) -> dict:
    """
    Pull FormReactors from CTM and upsert into `ctm_form_reactors`.

    If `ctm_account_id` (an OrganizationCtmAccount.id) is given, syncs just that
    account. Otherwise loops over every active CTM account for the org, isolating
    per-account failures so one bad credential set doesn't abort the batch.
    """
    target_org = organization_id or CLEARPATH_ORG_ID
    db = SessionLocal()
    try:
        # NOTE: is_active is a Python property (not a column) — filter on the
        # real `status` column instead. We sync every non-deleted account
        # regardless of CPTS's sync_enabled flag (that flag governs CPTS call
        # syncing, not our form-reactor sync).
        q = db.query(OrganizationCtmAccount).filter(
            OrganizationCtmAccount.organization_id == target_org,
            OrganizationCtmAccount.status.notin_(["deleted", "disabled", "archived"]),
        )
        if ctm_account_id:
            try:
                q = q.filter(OrganizationCtmAccount.id == int(ctm_account_id))
            except (TypeError, ValueError):
                return {"total_reactors": 0, "urls_found": 0, "cascade_updates": 0, "deactivated": 0, "accounts": 0}
        accounts = q.all()

        agg = {"total_reactors": 0, "urls_found": 0, "cascade_updates": 0, "deactivated": 0, "accounts": 0}
        for account in accounts:
            try:
                result = _sync_account(db, account)
            except Exception as e:
                logger.error(f"[ctm-reactors-sync] account={account.id} failed: {e}")
                db.rollback()
                continue
            agg["accounts"] += 1
            for k in ("total_reactors", "urls_found", "cascade_updates", "deactivated"):
                agg[k] += result.get(k, 0)

        logger.info(
            f"[ctm-reactors-sync] org={target_org} accounts={agg['accounts']} "
            f"reactors={agg['total_reactors']} urls_found={agg['urls_found']} "
            f"cascade_updates={agg['cascade_updates']} deactivated={agg['deactivated']}"
        )
        return agg
    except Exception as e:
        logger.error(f"[ctm-reactors-sync] failed: {e}")
        db.rollback()
        raise self.retry(exc=e)
    finally:
        db.close()
