"""
CRM Prospect Intake Service.

Single entry point for auto-creating CRMEnhancement leads from all
inbound lead sources (CTM calls, Google Ads, Meta lead forms).

Every lead enters the CRM pipeline at status='open' (2026-05-29 Flagler
decision — was 'new' before). The legacy prospect/new/convert workflow has
been retired; there's a single unified leads list now.
"""

import re
import uuid
from datetime import datetime
from typing import Optional, Tuple

from loguru import logger
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.sqlalchemy_models import (
    CRMEnhancement,
    CRMLeadNote as CRMNote,
)
from app.core.pii_encryption import compute_pii_hash, compute_crm_phone_hash
from app.services.audit_service import log_audit, ACTION_CREATE

DEFAULT_PROSPECT_STATUS = "new"


# ---------------------------------------------------------------------------
# Location-string filter for caller_name
# ---------------------------------------------------------------------------
# CTM's caller_name field falls back to the caller's geographic location
# (e.g. "MIAMI        FL", "Salt Lk City UT") when contact lookup fails.
# Storing that as the prospect's name pollutes the Prospects list with
# "names" like "FEDERAL WAY WA" and "NEW YORK NY". This helper detects
# the pattern so the intake path can null out the field instead — the UI
# then falls back to "Prospect <id>" which is honestly placeholder-y
# rather than misleadingly authoritative.

_US_STATE_ABBR = frozenset({
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA",
    "HI", "ID", "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD",
    "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ",
    "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI", "SC",
    "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY",
    "DC", "PR", "GU", "VI", "AS", "MP",
})

# "<one or more tokens that look like a city><whitespace><2-letter state>"
# We don't require the city to look "nice" because CTM uses fixed-width
# padding with extra spaces (e.g. "MEMPHIS      TN") so simple word counts
# break. We just require the suffix to be a real US state abbreviation.
_LOCATION_TAIL_RE = re.compile(r"^.+?\s+([A-Za-z]{2})\s*$")


def _looks_like_a_location(name: Optional[str]) -> bool:
    """Return True if ``name`` matches the CTM "City + STATE" fallback pattern.

    Examples that match:
        "MIAMI        FL"          (fixed-width CTM padding)
        "Salt Lk City UT"
        "NEW YORK, NY"
        "wilkes barre pa"
    Examples that DO NOT match:
        "Eric Arbuckle"            (real name, last token isn't a state)
        "Mary Schnitzer"           (last token isn't a state)
        ""                         (empty)
        "Ali"                      (single token, no state suffix)

    The check requires (a) the string contain at least one space-separated
    token, (b) the trailing two letters be a real US state abbreviation
    after upper-casing. A real person whose last name *happens* to be two
    letters that map to a state (e.g. "Eric Va") is a theoretical false
    positive — accept that to clean up the much larger pool of actual
    location-as-name pollution from CTM.
    """
    if not name:
        return False
    m = _LOCATION_TAIL_RE.match(name.strip())
    if not m:
        return False
    return m.group(1).upper() in _US_STATE_ABBR


def _clean_caller_name(name: Optional[str]) -> Optional[str]:
    """Return ``name`` if it's a real person's name, else ``None``.

    Wraps ``_looks_like_a_location`` so callers can use a single function
    at the boundary. Logs at debug so we can spot if CTM ever starts
    emitting a new fallback pattern we don't recognize.
    """
    if not name:
        return None
    cleaned = name.strip()
    if not cleaned:
        return None
    if _looks_like_a_location(cleaned):
        logger.debug(f"[PROSPECT-INTAKE] Dropping location-shaped caller_name: {cleaned!r}")
        return None
    return cleaned


def _get_initial_status(db: Session, org_id: str) -> str:
    """Return the initial lead status for a freshly intake-created lead.

    All intake sources (Meta lead form, Google Ads call/form, CTM, etc.)
    land at ``'new'`` (2026-06-01 — reverted the 2026-05-29 ``'open'``
    default). ``'new'`` maps to the "New" canonical pipeline stage. The
    legacy prospect/convert workflow has been retired — there's a single
    unified leads list now, no separate Prospects inbox tab.

    ``db`` and ``org_id`` are retained for signature stability with the
    callers that pass them, in case future per-org defaults return.
    """
    return DEFAULT_PROSPECT_STATUS


def create_prospect_from_source(
    db: Session,
    org_id: str,
    *,
    # Contact info — at least one of name/phone/email should be provided
    contact_name: Optional[str] = None,
    contact_phone: Optional[str] = None,
    contact_email: Optional[str] = None,
    contact_city: Optional[str] = None,
    contact_state: Optional[str] = None,
    contact_zip: Optional[str] = None,
    contact_address: Optional[str] = None,
    # Attribution (required)
    lead_source: str,
    attribution_channel: str,
    match_method: str = "none",
    # Source-specific identifiers
    gclid: Optional[str] = None,
    facebook_lead_id: Optional[str] = None,
    ctm_call_id: Optional[str] = None,
    campaign_id: Optional[str] = None,
    campaign_name: Optional[str] = None,
    ad_group_id: Optional[str] = None,
    # Optional metadata
    facility_id: Optional[str] = None,
    facility_name: Optional[str] = None,
    notes: Optional[str] = None,
    # Meta reverse-link
    meta_lead_record_id: Optional[int] = None,
    # Override the org's skip_prospect_stage setting — when set, this status is
    # used regardless of org config. Use 'prospect' to force a source into the
    # Prospects intake queue (e.g. CTM inbound calls).
    initial_status_override: Optional[str] = None,
) -> Tuple[CRMEnhancement, str]:
    """Create a CRM prospect from an automated source, with cross-source dedup.

    Returns:
        (lead, action) where action is ``"created"`` or ``"deduped"``.
    """

    # ── Filter caller_name through location-detection ───────────────────
    # CTM falls back to "City STATE" when contact lookup fails — see
    # _clean_caller_name() at the top of this file. Drop the field rather
    # than persist a misleading name. Hash recomputed off the cleaned
    # value so cross-source name-match dedup doesn't keep using the bad
    # string either.
    contact_name = _clean_caller_name(contact_name)

    # ── Compute PII hashes ───────────────────────────────────────────────
    phone_hash = compute_crm_phone_hash(contact_phone)
    email_hash = compute_pii_hash(contact_email, "email") if contact_email else None
    name_hash = compute_pii_hash(contact_name, "name") if contact_name else None

    # ── Cross-source phone dedup ─────────────────────────────────────────
    if phone_hash:
        existing = db.query(CRMEnhancement).filter(
            CRMEnhancement.organization_id == org_id,
            CRMEnhancement.contact_phone_hash == phone_hash,
            or_(CRMEnhancement.is_deleted == False, CRMEnhancement.is_deleted.is_(None)),
        ).first()

        if existing:
            existing.last_activity_at = datetime.utcnow()
            existing.updated_at = datetime.utcnow()

            note = CRMNote(
                id=str(uuid.uuid4()),
                organization_id=org_id,
                lead_id=existing.id,
                user_id=None,
                content=(
                    f"Duplicate contact from {lead_source} (phone match). "
                    f"Original source: {existing.lead_source or 'unknown'}."
                ),
                note_type="system",
            )
            db.add(note)

            logger.info(
                f"[PROSPECT-INTAKE] Deduped phone match for org {org_id}: "
                f"existing lead {existing.id}, new source={lead_source}"
            )
            return (existing, "deduped")

    # ── GCLID dedup (Google Ads) ─────────────────────────────────────────
    if gclid:
        existing = db.query(CRMEnhancement).filter(
            CRMEnhancement.organization_id == org_id,
            CRMEnhancement.gclid == gclid,
            or_(CRMEnhancement.is_deleted == False, CRMEnhancement.is_deleted.is_(None)),
        ).first()

        if existing:
            existing.last_activity_at = datetime.utcnow()
            existing.updated_at = datetime.utcnow()

            note = CRMNote(
                id=str(uuid.uuid4()),
                organization_id=org_id,
                lead_id=existing.id,
                user_id=None,
                content=f"Duplicate GCLID match from {lead_source}.",
                note_type="system",
            )
            db.add(note)

            logger.info(
                f"[PROSPECT-INTAKE] Deduped GCLID match for org {org_id}: "
                f"existing lead {existing.id}, gclid={gclid}"
            )
            return (existing, "deduped")

    # ── Determine initial status from org settings ────────────────────────
    initial_status = initial_status_override or _get_initial_status(db, org_id)

    # ── Create new prospect ──────────────────────────────────────────────
    lead = CRMEnhancement(
        organization_id=org_id,
        facility_id=facility_id,  # Phase 4 (4.3) — resolved upstream by ingest task
        lead_id=f"PROSPECT-{uuid.uuid4().hex[:12].upper()}",
        status=initial_status,
        lead_source=lead_source,
        attribution_channel=attribution_channel,
        match_method=match_method,
        is_manual_entry=False,
        # Contact
        contact_name=contact_name,
        contact_phone=contact_phone,
        contact_email=contact_email,
        contact_address=contact_address,
        contact_city=contact_city,
        contact_state=contact_state,
        contact_zip=contact_zip,
        # PII hashes
        contact_phone_hash=phone_hash,
        contact_email_hash=email_hash,
        contact_name_hash=name_hash,
        # Source-specific IDs
        gclid=gclid,
        facebook_lead_id=facebook_lead_id,
        ctm_call_id=ctm_call_id,
        campaign_id=campaign_id,
        campaign_name=campaign_name,
        ad_group_id=ad_group_id,
        # Metadata
        facility_name=facility_name,
        notes=notes,
        custom_fields={},
        # Timestamps
        lead_created_at=datetime.utcnow(),
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
        last_activity_at=datetime.utcnow(),
        # Defaults
        is_deleted=False,
        lead_score=0,
    )

    # Race-safe INSERT: the partial unique index ix_crm_enh_phone_org_active_uniq
    # (migration 237) on (organization_id, contact_phone_hash) WHERE
    # contact_phone_hash IS NOT NULL AND is_deleted IS NOT TRUE will raise
    # IntegrityError if a concurrent webhook just inserted the same phone for
    # the same org. We wrap in SAVEPOINT so the outer transaction survives the
    # rollback and we can re-SELECT the winning row and upsert against it. See
    # the analogous SAVEPOINT pattern in vob_records.py:756 for why the outer
    # txn survives — without nested(), the failed flush() poisons the session
    # and every subsequent query raises InFailedSqlTransaction.
    nested = db.begin_nested()
    try:
        db.add(lead)
        db.flush()  # Get lead.id before commit
        nested.commit()
    except IntegrityError as exc:
        nested.rollback()

        # Only the phone-hash unique index can produce a recoverable
        # collision here. Other IntegrityErrors (FK violation, malformed
        # data) should re-raise unchanged.
        if phone_hash is None or "ix_crm_enh_phone_org_active_uniq" not in str(exc.orig):
            raise

        existing = db.query(CRMEnhancement).filter(
            CRMEnhancement.organization_id == org_id,
            CRMEnhancement.contact_phone_hash == phone_hash,
            or_(CRMEnhancement.is_deleted == False, CRMEnhancement.is_deleted.is_(None)),
        ).first()

        if existing is None:
            # Defensive — the index said "duplicate" but our SELECT can't
            # find it. Possible if the racing row was soft-deleted between
            # the IntegrityError and this re-query. Bail loudly rather than
            # silently retry-insert (which would infinite-loop the racer).
            logger.error(
                f"[PROSPECT-INTAKE] IntegrityError on phone hash but no live row found "
                f"for org {org_id}, phone_hash={phone_hash[:8]}... — re-raising"
            )
            raise

        existing.last_activity_at = datetime.utcnow()
        existing.updated_at = datetime.utcnow()

        db.add(CRMNote(
            id=str(uuid.uuid4()),
            organization_id=org_id,
            lead_id=existing.id,
            user_id=None,
            content=(
                f"Race-deduped concurrent intake from {lead_source} "
                f"(phone match, lost INSERT race)."
            ),
            note_type="system",
        ))

        logger.info(
            f"[PROSPECT-INTAKE] Race-deduped against existing lead {existing.id} "
            f"for org {org_id}, new_source={lead_source}"
        )
        return (existing, "deduped")

    # ── Meta reverse-link ────────────────────────────────────────────────
    if meta_lead_record_id:
        try:
            from app.models.sqlalchemy_models import OrganizationMetaLead
            meta_lead = db.query(OrganizationMetaLead).get(meta_lead_record_id)
            if meta_lead:
                meta_lead.crm_lead_id = lead.id
        except Exception as e:
            logger.warning(f"[PROSPECT-INTAKE] Failed to set meta reverse-link: {e}")

    # ── Workflow rules ───────────────────────────────────────────────────
    try:
        from app.services.crm_workflow_engine import evaluate_rules
        evaluate_rules(
            db=db, app_db=db, org_id=org_id, lead=lead,
            changed_fields={"status": initial_status},
            user_id=None,
        )
    except Exception as e:
        logger.warning(f"[PROSPECT-INTAKE] Workflow evaluation failed: {e}")

    # ── Audit log ────────────────────────────────────────────────────────
    try:
        log_audit(
            db, org_id, None, ACTION_CREATE, "crm_prospect",
            resource_id=str(lead.id),
            changes={"lead_source": lead_source, "attribution_channel": attribution_channel},
        )
    except Exception as e:
        logger.warning(f"[PROSPECT-INTAKE] Audit log failed: {e}")

    logger.info(
        f"[PROSPECT-INTAKE] Created prospect {lead.id} for org {org_id} "
        f"from {lead_source} (channel={attribution_channel})"
    )
    return (lead, "created")
