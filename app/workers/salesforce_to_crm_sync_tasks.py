"""Bidirectional SF↔Clarion sync — the SF→CRM half.

What this does
--------------
Reads from the read-only `organization_salesforce_*` mirror tables
(populated by CPTS Backend) and UPSERTs into the active CRM tables
(`crm_enhancement`, `crm_contacts`) so they show up in the Clarion UI.

The mirror tables already exist and are healthy (45,974 opportunities,
381,344 leads, 53,960 contacts for Flagler as of 2026-05-29). What was
missing: a recurring sync that promoted those rows into the active CRM
tables. Before this module, Flagler's `crm_opportunities` was empty and
6,322 backfilled `crm_enhancement` rows had stale `status='new'` — that's
why Major Jackson III (SF Opportunity `006Vm000008hbEEIAY`, stage
"Pending VOB") was invisible in the Hotlist.

Conflict policy (per user spec 2026-05-29)
------------------------------------------
"Local edits stick; SF only fills blanks."

- For each row, the sync respects `last_modified_by_sync`:
    * If True (the row's most recent write came from the sync itself),
      overwrite all mapped fields from SF.
    * If False (a user has touched this row since the last sync), only
      fill fields that are currently NULL/empty. The user's edit wins.
- `salesforce_last_sync_at` + `salesforce_last_synced_stage` are always
  updated regardless, so drift is observable.
- The `_SyncContext` thread-local flag tells the
  CRMEnhancement.after_update listener to skip writeback queueing
  during a sync pass (otherwise sync writes would loop back to SF).

Beat schedule
-------------
- sync-salesforce-incremental: every 15 min — cursor-based, fast.
- sync-salesforce-full-reconcile: daily 03:30 — walks the whole mirror,
  picks up rows the incremental missed (mass updates without per-row
  last_modified bumps, picklist re-seeds, etc.).

Both are routed to the 'batch' queue.
"""
from __future__ import annotations

import contextlib
import threading
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, Iterable, List, Optional, Tuple

from loguru import logger
from sqlalchemy import text, select, and_, or_
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.workers.celery_app import celery_app
from app.db.session import get_unscoped_session
from app.models.sqlalchemy_models import (
    CRMEnhancement,
    CRMContact,
    SalesforceSyncState,
)
from app.services.salesforce_stage_mapper import map_sf_stage_to_crm_status


# ---------------------------------------------------------------------------
# Sync-context flag — prevents the after_update listener from re-queuing
# a CRM→SF writeback for changes that came FROM the sync.
# ---------------------------------------------------------------------------

_sync_context = threading.local()


def is_in_sync_context() -> bool:
    """True iff the current thread is currently running an SF→CRM sync.

    The CRMEnhancement after_update listener (app/models/sqlalchemy_models
    + salesforce_writeback) checks this to skip enqueuing a writeback
    task for sync-originated writes.
    """
    return getattr(_sync_context, "active", False)


@contextlib.contextmanager
def _sync_context_active():
    prev = getattr(_sync_context, "active", False)
    _sync_context.active = True
    try:
        yield
    finally:
        _sync_context.active = prev


# ---------------------------------------------------------------------------
# Field mapping helpers
# ---------------------------------------------------------------------------


def _map_opportunity_fields(raw: Dict[str, Any], sf_row: Dict[str, Any]) -> Dict[str, Any]:
    """Project a Salesforce Opportunity (raw_data + flat columns) → a dict
    of crm_enhancement field updates.

    `raw` is the JSON `raw_data` blob from organization_salesforce_opportunities.
    `sf_row` is the flat row (name, stage_name, owner_name, created_date, etc.).

    Returns a dict suitable for an UPDATE/INSERT — keys = crm_enhancement
    columns. Excludes `status` (handled separately via stage mapper) and
    `salesforce_id` (the UPSERT key).
    """
    out: Dict[str, Any] = {}

    # Display name on the lead: prefer custom Name field, then primary contact.
    name = sf_row.get("name") or sf_row.get("primary_contact_name")
    if name:
        out["patient_name"] = name
        out["contact_name"] = name  # EncryptedString on ORM side

    # Phone from custom field Phone__c — falls back to primary contact phone.
    phone = (raw or {}).get("Phone__c") or (raw or {}).get("Primary_Contact__r", {}).get("Phone") if raw else None
    if phone:
        out["contact_phone"] = phone

    # Facility/Program mapping (Flagler uses Program__c).
    program = (raw or {}).get("Program__c")
    if program:
        out["facility_name"] = program
        out["program"] = program

    # Lead source — Salesforce's standard LeadSource on the opportunity.
    lead_source = sf_row.get("lead_source") or (raw or {}).get("LeadSource")
    if lead_source:
        out["lead_source"] = lead_source

    # When did this lead actually originate (not when we synced).
    created = sf_row.get("created_date")
    if created:
        out["lead_created_at"] = created

    # GCLID for attribution.
    gclid = sf_row.get("gclid") or (raw or {}).get("GCLID__c")
    if gclid:
        out["gclid"] = gclid

    # UTM trail.
    for src, dst in (
        ("utm_campaign", "campaign_name"),
        ("utm_source", "lead_source"),  # secondary fallback
    ):
        v = sf_row.get(src)
        if v and dst not in out:
            out[dst] = v

    # VOB workflow fields from Flagler custom fields.
    if raw:
        if raw.get("VOB_Approved__c") is not None:
            out["vob_approved"] = bool(raw["VOB_Approved__c"])
        if raw.get("VOB_Complete__c") is not None:
            out["vob_verified"] = bool(raw["VOB_Complete__c"])
        if raw.get("VOB_Approval__c"):
            out["vob_approval"] = raw["VOB_Approval__c"]
        if raw.get("VOB_Priority__c"):
            out["vob_priority"] = raw["VOB_Priority__c"]
        if raw.get("PA_Approval_Status__c"):
            out["pa_approval_status"] = raw["PA_Approval_Status__c"]
        if raw.get("PA_Approval_Notes__c"):
            out["pa_approval_notes"] = raw["PA_Approval_Notes__c"]

    # The Opportunity_ID__c custom field (e.g. "L-30103") — drives the
    # display ID Michelle quoted to me. Stored on the row's lead_id slot
    # so the Lead Detail "Opportunity ID" field renders correctly.
    if raw and raw.get("Opportunity_ID__c"):
        out["lead_id"] = str(raw["Opportunity_ID__c"])

    # Close-state flags from the SF Opportunity itself.
    if sf_row.get("is_won") is not None:
        out["admitted"] = bool(sf_row["is_won"])

    return out


def _map_lead_fields(raw: Dict[str, Any], sf_row: Dict[str, Any]) -> Dict[str, Any]:
    """SF Lead → crm_enhancement field updates. Same idea as
    `_map_opportunity_fields` but the source is `organization_salesforce_leads`.
    """
    out: Dict[str, Any] = {}

    name = sf_row.get("name")
    if not name:
        name = " ".join(
            x for x in (sf_row.get("first_name"), sf_row.get("last_name")) if x
        ).strip() or None
    if name:
        out["patient_name"] = name
        out["contact_name"] = name

    phone = sf_row.get("phone") or sf_row.get("mobile_phone")
    if phone:
        out["contact_phone"] = phone

    email = sf_row.get("email")
    if email:
        out["contact_email"] = email

    if sf_row.get("created_date"):
        out["lead_created_at"] = sf_row["created_date"]

    for fld in ("gclid", "fbclid", "utm_campaign", "utm_source", "utm_medium"):
        if sf_row.get(fld):
            out[fld if fld == "gclid" else fld] = sf_row[fld]

    if sf_row.get("lead_source"):
        out["lead_source"] = sf_row["lead_source"]

    return out


def _map_contact_fields(raw: Dict[str, Any], sf_row: Dict[str, Any]) -> Dict[str, Any]:
    """SF Contact → crm_contacts field updates."""
    out: Dict[str, Any] = {}
    for src, dst in (
        ("first_name", "first_name"),
        ("last_name", "last_name"),
        ("salutation", "salutation"),
        ("title", "title"),
        ("department", "department"),
        ("email", "email"),
        ("phone", "phone"),
        ("mobile_phone", "mobile"),
        ("fax", "fax"),
        ("gclid", "gclid"),
        ("mailing_street", "mailing_street"),
        ("mailing_city", "mailing_city"),
        ("mailing_state", "mailing_state"),
        ("mailing_postal_code", "mailing_zip"),
        ("mailing_country", "mailing_country"),
    ):
        v = sf_row.get(src)
        if v is not None:
            out[dst] = v
    # last_name is NOT NULL on crm_contacts — fall back to "Unknown".
    if not out.get("last_name"):
        out["last_name"] = sf_row.get("name") or "Unknown"
    return out


# ---------------------------------------------------------------------------
# Fill-blanks conflict logic
# ---------------------------------------------------------------------------


def _apply_fill_blanks(
    target_row: Any,        # CRMEnhancement or CRMContact instance
    updates: Dict[str, Any],
    new_status: Optional[str],
    sf_stage_name: Optional[str],
    sf_object_type: str,
    salesforce_id: str,
    sync_now: datetime,
) -> List[str]:
    """Mutate `target_row` with `updates` per the fill-blanks policy.

    Returns the list of field names that were actually changed (for
    logging + metrics).
    """
    changed: List[str] = []
    sync_owns_row = bool(getattr(target_row, "last_modified_by_sync", False))

    for col, value in updates.items():
        current = getattr(target_row, col, None)
        if sync_owns_row:
            # The previous write was a sync — we can safely overwrite.
            if current != value:
                setattr(target_row, col, value)
                changed.append(col)
        else:
            # User has edited since the last sync — only fill blanks.
            if current is None or current == "":
                if value is not None and value != "":
                    setattr(target_row, col, value)
                    changed.append(col)

    # Status is handled as a single field with the same policy.
    if new_status:
        cur_status = getattr(target_row, "status", None)
        if sync_owns_row or not cur_status:
            if cur_status != new_status:
                target_row.status = new_status
                changed.append("status")

    # Always update sync-tracking fields, regardless of conflict policy.
    target_row.salesforce_id = salesforce_id
    target_row.salesforce_object_type = sf_object_type
    target_row.salesforce_last_sync_at = sync_now
    if sf_stage_name:
        target_row.salesforce_last_synced_stage = sf_stage_name
    target_row.last_modified_by_sync = True

    return changed


# ---------------------------------------------------------------------------
# Per-object sync routines
# ---------------------------------------------------------------------------


_BATCH_SIZE = 1000


def _sync_opportunities(
    db: Session, organization_id: str, full_resync: bool = False
) -> Dict[str, int]:
    """SF Opportunities → crm_enhancement for one org. Returns counts."""
    state = (
        db.query(SalesforceSyncState)
        .filter(SalesforceSyncState.organization_id == organization_id)
        .one_or_none()
    )
    if state is None:
        state = SalesforceSyncState(organization_id=organization_id)
        db.add(state)
        db.flush()

    cursor = None if full_resync else state.last_opp_modified_seen
    sync_now = datetime.now(timezone.utc)

    cursor_clause = "" if cursor is None else "AND last_modified_date > :cursor"
    rows_iter = db.execute(
        text(
            f"""
            SELECT salesforce_id, name, stage_name, primary_contact_name,
                   owner_name, lead_source, created_date, last_modified_date,
                   is_closed, is_won, raw_data, account_name, fbclid, gclid,
                   utm_campaign, utm_medium, utm_source
            FROM organization_salesforce_opportunities
            WHERE organization_id = :org {cursor_clause}
            ORDER BY last_modified_date ASC
            """
        ),
        {"org": organization_id, "cursor": cursor},
    )

    inserted = updated = skipped = 0
    max_modified_seen = cursor

    batch: List[Dict[str, Any]] = []
    for r in rows_iter:
        batch.append(dict(r._mapping))
        if len(batch) >= _BATCH_SIZE:
            ins, upd, skp = _flush_opportunity_batch(
                db, organization_id, batch, sync_now
            )
            inserted += ins
            updated += upd
            skipped += skp
            max_modified_seen = max(
                max_modified_seen or datetime.min.replace(tzinfo=timezone.utc),
                max(b["last_modified_date"] for b in batch if b.get("last_modified_date")),
            )
            # Commit each batch so progress is visible mid-sync and a
            # killed task doesn't lose all work. The state row is also
            # advanced here for the same reason.
            state.last_opp_sync_at = sync_now
            if max_modified_seen and max_modified_seen != datetime.min.replace(tzinfo=timezone.utc):
                state.last_opp_modified_seen = max_modified_seen
            db.commit()
            logger.info(
                "SF-SYNC: opp batch committed org={} inserted={} updated={} skipped={}",
                organization_id, inserted, updated, skipped,
            )
            batch = []

    if batch:
        ins, upd, skp = _flush_opportunity_batch(db, organization_id, batch, sync_now)
        inserted += ins
        updated += upd
        skipped += skp
        last_mods = [b["last_modified_date"] for b in batch if b.get("last_modified_date")]
        if last_mods:
            max_modified_seen = max(
                max_modified_seen or datetime.min.replace(tzinfo=timezone.utc),
                max(last_mods),
            )

    state.last_opp_sync_at = sync_now
    if max_modified_seen and max_modified_seen != datetime.min.replace(tzinfo=timezone.utc):
        state.last_opp_modified_seen = max_modified_seen
    if full_resync:
        state.full_resync_at = sync_now
    db.commit()

    return {"inserted": inserted, "updated": updated, "skipped": skipped}


def _flush_opportunity_batch(
    db: Session,
    organization_id: str,
    batch: List[Dict[str, Any]],
    sync_now: datetime,
) -> Tuple[int, int, int]:
    """Process one batch of SF Opportunity rows. Returns (inserted, updated, skipped)."""
    inserted = updated = skipped = 0

    sf_ids = [b["salesforce_id"] for b in batch]
    existing = {
        e.salesforce_id: e
        for e in db.query(CRMEnhancement)
        .filter(
            CRMEnhancement.organization_id == organization_id,
            CRMEnhancement.salesforce_id.in_(sf_ids),
        )
        .all()
    }

    for sf_row in batch:
        sf_id = sf_row["salesforce_id"]
        raw = sf_row.get("raw_data") or {}
        if isinstance(raw, str):
            try:
                import json
                raw = json.loads(raw)
            except Exception:
                raw = {}

        crm_status = map_sf_stage_to_crm_status(
            db, organization_id, "Opportunity", sf_row.get("stage_name")
        )
        if not crm_status:
            skipped += 1
            # Even if we can't map status, we may still want to UPSERT the
            # row for visibility — but for now skip cleanly so unknown
            # stages don't pollute the pipeline.
            continue

        field_updates = _map_opportunity_fields(raw, sf_row)
        existing_row = existing.get(sf_id)

        if existing_row is None:
            new_row = CRMEnhancement(
                organization_id=organization_id,
                salesforce_id=sf_id,
                salesforce_object_type="Opportunity",
                salesforce_last_sync_at=sync_now,
                salesforce_last_synced_stage=sf_row.get("stage_name"),
                last_modified_by_sync=True,
                status=crm_status,
                **field_updates,
            )
            db.add(new_row)
            inserted += 1
        else:
            changes = _apply_fill_blanks(
                target_row=existing_row,
                updates=field_updates,
                new_status=crm_status,
                sf_stage_name=sf_row.get("stage_name"),
                sf_object_type="Opportunity",
                salesforce_id=sf_id,
                sync_now=sync_now,
            )
            if changes:
                updated += 1
            else:
                skipped += 1

    return inserted, updated, skipped


def _sync_leads(
    db: Session, organization_id: str, full_resync: bool = False
) -> Dict[str, int]:
    """SF Leads (unconverted) → crm_enhancement for one org.

    Converted leads are skipped — their data lives in the Opportunity now.
    If we previously synced a Lead that has since been converted, we
    transition the existing crm_enhancement row over to the Opportunity
    (update salesforce_id + salesforce_object_type).
    """
    state = (
        db.query(SalesforceSyncState)
        .filter(SalesforceSyncState.organization_id == organization_id)
        .one_or_none()
    )
    if state is None:
        state = SalesforceSyncState(organization_id=organization_id)
        db.add(state)
        db.flush()

    cursor = None if full_resync else state.last_lead_modified_seen
    sync_now = datetime.now(timezone.utc)
    cursor_clause = "" if cursor is None else "AND last_modified_date > :cursor"

    rows = db.execute(
        text(
            f"""
            SELECT salesforce_id, name, first_name, last_name, email, phone,
                   mobile_phone, status, stage_status, lead_source,
                   created_date, last_modified_date, is_converted,
                   converted_opportunity_id, raw_data, fbclid, gclid,
                   utm_campaign, utm_medium, utm_source
            FROM organization_salesforce_leads
            WHERE organization_id = :org {cursor_clause}
            ORDER BY last_modified_date ASC
            """
        ),
        {"org": organization_id, "cursor": cursor},
    ).all()

    inserted = updated = skipped = transitioned = 0
    max_modified_seen = cursor

    sf_ids = [r._mapping["salesforce_id"] for r in rows]
    existing = {
        e.salesforce_id: e
        for e in db.query(CRMEnhancement)
        .filter(
            CRMEnhancement.organization_id == organization_id,
            CRMEnhancement.salesforce_id.in_(sf_ids),
        )
        .all()
    }

    for r in rows:
        sf_row = dict(r._mapping)
        sf_id = sf_row["salesforce_id"]
        last_mod = sf_row.get("last_modified_date")
        if last_mod:
            max_modified_seen = max(
                max_modified_seen or datetime.min.replace(tzinfo=timezone.utc),
                last_mod,
            )

        # Conversion transition: a Lead that was previously synced now has
        # is_converted=True with a converted_opportunity_id. Re-link the
        # CRM row to the Opportunity so subsequent syncs use the Opp's
        # mirror, not the Lead's.
        if sf_row.get("is_converted") and sf_row.get("converted_opportunity_id"):
            row = existing.get(sf_id)
            if row is not None:
                row.salesforce_id = sf_row["converted_opportunity_id"]
                row.salesforce_object_type = "Opportunity"
                row.salesforce_last_sync_at = sync_now
                row.last_modified_by_sync = True
                transitioned += 1
            else:
                skipped += 1
            continue

        # Unconverted Lead: normal upsert via field map.
        raw = sf_row.get("raw_data") or {}
        if isinstance(raw, str):
            try:
                import json
                raw = json.loads(raw)
            except Exception:
                raw = {}

        crm_status = map_sf_stage_to_crm_status(
            db, organization_id, "Lead",
            sf_row.get("status") or sf_row.get("stage_status"),
        )
        if not crm_status:
            skipped += 1
            continue

        field_updates = _map_lead_fields(raw, sf_row)
        existing_row = existing.get(sf_id)

        if existing_row is None:
            new_row = CRMEnhancement(
                organization_id=organization_id,
                salesforce_id=sf_id,
                salesforce_object_type="Lead",
                salesforce_last_sync_at=sync_now,
                salesforce_last_synced_stage=sf_row.get("status"),
                last_modified_by_sync=True,
                status=crm_status,
                **field_updates,
            )
            db.add(new_row)
            inserted += 1
        else:
            changes = _apply_fill_blanks(
                target_row=existing_row,
                updates=field_updates,
                new_status=crm_status,
                sf_stage_name=sf_row.get("status"),
                sf_object_type="Lead",
                salesforce_id=sf_id,
                sync_now=sync_now,
            )
            if changes:
                updated += 1
            else:
                skipped += 1

    state.last_lead_sync_at = sync_now
    if max_modified_seen and max_modified_seen != datetime.min.replace(tzinfo=timezone.utc):
        state.last_lead_modified_seen = max_modified_seen
    if full_resync:
        state.full_resync_at = sync_now
    db.commit()

    return {
        "inserted": inserted,
        "updated": updated,
        "skipped": skipped,
        "transitioned": transitioned,
    }


def _sync_contacts(
    db: Session, organization_id: str, full_resync: bool = False
) -> Dict[str, int]:
    """SF Contacts → crm_contacts for one org."""
    state = (
        db.query(SalesforceSyncState)
        .filter(SalesforceSyncState.organization_id == organization_id)
        .one_or_none()
    )
    if state is None:
        state = SalesforceSyncState(organization_id=organization_id)
        db.add(state)
        db.flush()

    cursor = None if full_resync else state.last_contact_modified_seen
    sync_now = datetime.now(timezone.utc)
    cursor_clause = "" if cursor is None else "AND last_modified_date > :cursor"

    rows = db.execute(
        text(
            f"""
            SELECT salesforce_id, name, first_name, last_name, salutation,
                   title, department, email, phone, mobile_phone, fax,
                   gclid, mailing_street, mailing_city, mailing_state,
                   mailing_postal_code, mailing_country, raw_data,
                   created_date, last_modified_date, lead_source
            FROM organization_salesforce_contacts
            WHERE organization_id = :org {cursor_clause}
            ORDER BY last_modified_date ASC
            """
        ),
        {"org": organization_id, "cursor": cursor},
    ).all()

    inserted = updated = skipped = 0
    max_modified_seen = cursor

    sf_ids = [r._mapping["salesforce_id"] for r in rows]
    existing = {
        c.salesforce_id: c
        for c in db.query(CRMContact)
        .filter(
            CRMContact.organization_id == organization_id,
            CRMContact.salesforce_id.in_(sf_ids),
        )
        .all()
    }

    for r in rows:
        sf_row = dict(r._mapping)
        sf_id = sf_row["salesforce_id"]
        last_mod = sf_row.get("last_modified_date")
        if last_mod:
            max_modified_seen = max(
                max_modified_seen or datetime.min.replace(tzinfo=timezone.utc),
                last_mod,
            )

        raw = sf_row.get("raw_data") or {}
        if isinstance(raw, str):
            try:
                import json
                raw = json.loads(raw)
            except Exception:
                raw = {}

        field_updates = _map_contact_fields(raw, sf_row)
        existing_row = existing.get(sf_id)

        if existing_row is None:
            import uuid
            new_row = CRMContact(
                id=str(uuid.uuid4()),
                organization_id=organization_id,
                salesforce_id=sf_id,
                salesforce_object_type="Contact",
                salesforce_last_sync_at=sync_now,
                last_modified_by_sync=True,
                source="salesforce_sync",
                **field_updates,
            )
            db.add(new_row)
            inserted += 1
        else:
            changes = _apply_fill_blanks(
                target_row=existing_row,
                updates=field_updates,
                new_status=None,
                sf_stage_name=None,
                sf_object_type="Contact",
                salesforce_id=sf_id,
                sync_now=sync_now,
            )
            if changes:
                updated += 1
            else:
                skipped += 1

    state.last_contact_sync_at = sync_now
    if max_modified_seen and max_modified_seen != datetime.min.replace(tzinfo=timezone.utc):
        state.last_contact_modified_seen = max_modified_seen
    if full_resync:
        state.full_resync_at = sync_now
    db.commit()

    return {"inserted": inserted, "updated": updated, "skipped": skipped}


# ---------------------------------------------------------------------------
# Celery tasks
# ---------------------------------------------------------------------------


@celery_app.task(
    name="app.workers.salesforce_to_crm_sync_tasks.sync_sf_opportunities_for_org",
    bind=True,
    max_retries=2,
    soft_time_limit=1500,
    time_limit=1800,
)
def sync_sf_opportunities_for_org(self, organization_id: str, full_resync: bool = False):
    logger.info(
        "SF-SYNC: opportunities start org={} full={}", organization_id, full_resync
    )
    db = get_unscoped_session()
    try:
        with _sync_context_active():
            stats = _sync_opportunities(db, organization_id, full_resync=full_resync)
        logger.info("SF-SYNC: opportunities done org={} {}", organization_id, stats)
        return stats
    finally:
        db.close()


@celery_app.task(
    name="app.workers.salesforce_to_crm_sync_tasks.sync_sf_leads_for_org",
    bind=True,
    max_retries=2,
    soft_time_limit=1500,
    time_limit=1800,
)
def sync_sf_leads_for_org(self, organization_id: str, full_resync: bool = False):
    logger.info("SF-SYNC: leads start org={} full={}", organization_id, full_resync)
    db = get_unscoped_session()
    try:
        with _sync_context_active():
            stats = _sync_leads(db, organization_id, full_resync=full_resync)
        logger.info("SF-SYNC: leads done org={} {}", organization_id, stats)
        return stats
    finally:
        db.close()


@celery_app.task(
    name="app.workers.salesforce_to_crm_sync_tasks.sync_sf_contacts_for_org",
    bind=True,
    max_retries=2,
    soft_time_limit=1500,
    time_limit=1800,
)
def sync_sf_contacts_for_org(self, organization_id: str, full_resync: bool = False):
    logger.info("SF-SYNC: contacts start org={} full={}", organization_id, full_resync)
    db = get_unscoped_session()
    try:
        with _sync_context_active():
            stats = _sync_contacts(db, organization_id, full_resync=full_resync)
        logger.info("SF-SYNC: contacts done org={} {}", organization_id, stats)
        return stats
    finally:
        db.close()


def _iter_orgs_with_salesforce(db: Session) -> Iterable[str]:
    """Yield organization_ids that have any row in any SF mirror table."""
    rows = db.execute(
        text(
            """
            SELECT DISTINCT organization_id FROM (
                SELECT organization_id FROM organization_salesforce_opportunities
                UNION ALL
                SELECT organization_id FROM organization_salesforce_leads
                UNION ALL
                SELECT organization_id FROM organization_salesforce_contacts
            ) t
            """
        )
    ).all()
    for r in rows:
        yield r[0]


@celery_app.task(
    name="app.workers.salesforce_to_crm_sync_tasks.sync_all_orgs_with_salesforce",
    bind=True,
    max_retries=0,
    soft_time_limit=300,
    time_limit=600,
)
def sync_all_orgs_with_salesforce(self):
    """Beat entrypoint — dispatches per-org per-object sync tasks.

    Runs every 15 minutes. Each per-org sync is its own task so a slow
    org doesn't block fast ones, and so retries are scoped correctly.
    """
    db = get_unscoped_session()
    try:
        orgs = list(_iter_orgs_with_salesforce(db))
    finally:
        db.close()

    logger.info("SF-SYNC: dispatching incremental sync for {} orgs", len(orgs))
    for org_id in orgs:
        sync_sf_opportunities_for_org.delay(org_id, full_resync=False)
        sync_sf_leads_for_org.delay(org_id, full_resync=False)
        sync_sf_contacts_for_org.delay(org_id, full_resync=False)
    return {"orgs_dispatched": len(orgs)}


@celery_app.task(
    name="app.workers.salesforce_to_crm_sync_tasks.full_reconcile_all_orgs",
    bind=True,
    max_retries=0,
    soft_time_limit=300,
    time_limit=600,
)
def full_reconcile_all_orgs(self):
    """Nightly: walk the whole mirror, ignoring cursors. Picks up rows
    the incremental missed (mass updates that didn't bump last_modified_date,
    picklist re-seeds, etc.)."""
    db = get_unscoped_session()
    try:
        orgs = list(_iter_orgs_with_salesforce(db))
    finally:
        db.close()

    logger.info("SF-SYNC: dispatching full reconcile for {} orgs", len(orgs))
    for org_id in orgs:
        sync_sf_opportunities_for_org.delay(org_id, full_resync=True)
        sync_sf_leads_for_org.delay(org_id, full_resync=True)
        sync_sf_contacts_for_org.delay(org_id, full_resync=True)
    return {"orgs_dispatched": len(orgs)}


@celery_app.task(
    name="app.workers.salesforce_to_crm_sync_tasks.sync_all_for_org",
    bind=True,
    max_retries=0,
    soft_time_limit=3000,
    time_limit=3600,
)
def sync_all_for_org(self, organization_id: str, full_resync: bool = True):
    """Convenience entrypoint: opp + lead + contact sync for one org, inline.

    Used for the initial Flagler backfill (Phase 4) via ECS one-off task:
        python -c "from app.workers.salesforce_to_crm_sync_tasks import sync_all_for_org;
                   print(sync_all_for_org('cf436d1f-...', full_resync=True))"
    """
    out = {}
    db = get_unscoped_session()
    try:
        with _sync_context_active():
            out["opportunities"] = _sync_opportunities(db, organization_id, full_resync=full_resync)
            out["leads"] = _sync_leads(db, organization_id, full_resync=full_resync)
            out["contacts"] = _sync_contacts(db, organization_id, full_resync=full_resync)
    finally:
        db.close()
    logger.info("SF-SYNC: sync_all_for_org done org={} {}", organization_id, out)
    return out
