"""
CRM Duplicate Detection & Merge Service.

Uses pg_trgm trigram similarity for fuzzy name matching and
HMAC hash columns for exact phone/email matching.
"""

import uuid
from datetime import datetime
from typing import List, Optional, Dict, Any

from loguru import logger
from sqlalchemy import text, or_, and_, func
from sqlalchemy.orm import Session

from app.models.crm_models import (
    CRMLead, CRMContact, CRMAccount,
    CRMNote, CRMVOBRecord, CRMTask, CRMLeadStageTransition,
)


SIMILARITY_THRESHOLD = 0.4


# =============================================================================
# FIND DUPLICATES
# =============================================================================

def find_lead_duplicates(
    db: Session,
    org_id: str,
    lead_id: int,
    limit: int = 10,
) -> List[Dict[str, Any]]:
    """Find potential duplicate leads by name similarity + phone/email hash match."""
    lead = db.query(CRMLead).filter(CRMLead.id == lead_id).first()
    if not lead:
        return []

    candidates = []

    # Hash-based exact match on phone or email
    hash_conditions = []
    if getattr(lead, 'contact_phone_hash', None):
        hash_conditions.append(CRMLead.contact_phone_hash == lead.contact_phone_hash)
    if getattr(lead, 'contact_email_hash', None):
        hash_conditions.append(CRMLead.contact_email_hash == lead.contact_email_hash)

    if hash_conditions:
        hash_matches = (
            db.query(CRMLead)
            .filter(
                CRMLead.organization_id == org_id,
                CRMLead.id != lead_id,
                or_(CRMLead.is_deleted == False, CRMLead.is_deleted.is_(None)),
                or_(*hash_conditions),
            )
            .limit(limit)
            .all()
        )
        for m in hash_matches:
            candidates.append({
                "id": m.id,
                "lead_id": m.lead_id,
                "contact_name": m.contact_name,
                "status": m.status,
                "match_type": "phone_email",
                "score": 1.0,
                "created_at": str(m.created_at) if m.created_at else None,
            })

    # Trigram fuzzy match on name
    name = getattr(lead, 'contact_name', None)
    if name and len(name) >= 3:
        try:
            result = db.execute(
                text("""
                    SELECT id, lead_id, contact_name, status, created_at,
                           similarity(contact_name, :name) AS sim
                    FROM crm_enhancement
                    WHERE organization_id = :org_id
                      AND id != :lead_id
                      AND (is_deleted = false OR is_deleted IS NULL)
                      AND contact_name IS NOT NULL
                      AND similarity(contact_name, :name) > :threshold
                    ORDER BY sim DESC
                    LIMIT :lim
                """),
                {"name": name, "org_id": org_id, "lead_id": lead_id,
                 "threshold": SIMILARITY_THRESHOLD, "lim": limit},
            )
            seen_ids = {c["id"] for c in candidates}
            for row in result:
                if row.id not in seen_ids:
                    candidates.append({
                        "id": row.id,
                        "lead_id": row.lead_id,
                        "contact_name": row.contact_name,
                        "status": row.status,
                        "match_type": "name_similarity",
                        "score": round(float(row.sim), 3),
                        "created_at": str(row.created_at) if row.created_at else None,
                    })
        except Exception as e:
            logger.warning(f"Trigram search failed (pg_trgm may not be enabled): {e}")

    return sorted(candidates, key=lambda x: x["score"], reverse=True)[:limit]


def find_contact_duplicates(
    db: Session,
    org_id: str,
    contact_id: str,
    limit: int = 10,
) -> List[Dict[str, Any]]:
    """Find potential duplicate contacts by name similarity + phone/email hash."""
    contact = db.query(CRMContact).filter(CRMContact.id == contact_id).first()
    if not contact:
        return []

    candidates = []

    # Hash match
    hash_conditions = []
    if contact.phone_hash:
        hash_conditions.append(CRMContact.phone_hash == contact.phone_hash)
    if contact.email_hash:
        hash_conditions.append(CRMContact.email_hash == contact.email_hash)

    if hash_conditions:
        hash_matches = (
            db.query(CRMContact)
            .filter(
                CRMContact.organization_id == org_id,
                CRMContact.id != contact_id,
                or_(CRMContact.is_deleted == False, CRMContact.is_deleted.is_(None)),
                or_(*hash_conditions),
            )
            .limit(limit)
            .all()
        )
        for m in hash_matches:
            candidates.append({
                "id": m.id,
                "name": f"{m.first_name or ''} {m.last_name or ''}".strip(),
                "nurture_stage": m.nurture_stage,
                "match_type": "phone_email",
                "score": 1.0,
            })

    # Trigram on name
    full_name = f"{contact.first_name or ''} {contact.last_name or ''}".strip()
    if full_name and len(full_name) >= 3:
        try:
            result = db.execute(
                text("""
                    SELECT id, first_name, last_name, nurture_stage,
                           similarity(first_name || ' ' || last_name, :name) AS sim
                    FROM crm_contacts
                    WHERE organization_id = :org_id
                      AND id != :contact_id
                      AND (is_deleted = false OR is_deleted IS NULL)
                      AND similarity(first_name || ' ' || last_name, :name) > :threshold
                    ORDER BY sim DESC
                    LIMIT :lim
                """),
                {"name": full_name, "org_id": org_id, "contact_id": contact_id,
                 "threshold": SIMILARITY_THRESHOLD, "lim": limit},
            )
            seen_ids = {c["id"] for c in candidates}
            for row in result:
                if row.id not in seen_ids:
                    candidates.append({
                        "id": row.id,
                        "name": f"{row.first_name or ''} {row.last_name or ''}".strip(),
                        "nurture_stage": row.nurture_stage,
                        "match_type": "name_similarity",
                        "score": round(float(row.sim), 3),
                    })
        except Exception as e:
            logger.warning(f"Trigram search failed: {e}")

    return sorted(candidates, key=lambda x: x["score"], reverse=True)[:limit]


def find_account_duplicates(
    db: Session,
    org_id: str,
    account_id: str,
    limit: int = 10,
) -> List[Dict[str, Any]]:
    """Find potential duplicate accounts by name trigram similarity."""
    account = db.query(CRMAccount).filter(CRMAccount.id == account_id).first()
    if not account or not account.name:
        return []

    try:
        result = db.execute(
            text("""
                SELECT id, name, account_type, billing_city, billing_state,
                       similarity(name, :name) AS sim
                FROM crm_accounts
                WHERE organization_id = :org_id
                  AND id != :account_id
                  AND similarity(name, :name) > :threshold
                ORDER BY sim DESC
                LIMIT :lim
            """),
            {"name": account.name, "org_id": org_id, "account_id": account_id,
             "threshold": SIMILARITY_THRESHOLD, "lim": limit},
        )
        return [
            {
                "id": row.id,
                "name": row.name,
                "account_type": row.account_type,
                "billing_city": row.billing_city,
                "billing_state": row.billing_state,
                "match_type": "name_similarity",
                "score": round(float(row.sim), 3),
            }
            for row in result
        ]
    except Exception as e:
        logger.warning(f"Trigram search failed: {e}")
        return []


def check_duplicates_on_create(
    db: Session,
    org_id: str,
    name: Optional[str],
    phone_hash: Optional[str],
    email_hash: Optional[str],
    object_type: str = "lead",
    limit: int = 5,
) -> List[Dict[str, Any]]:
    """Lightweight duplicate check called during create — returns candidates without blocking."""
    candidates = []

    if object_type == "lead":
        model = CRMLead
        hash_conditions = []
        if phone_hash:
            hash_conditions.append(model.contact_phone_hash == phone_hash)
        if email_hash:
            hash_conditions.append(model.contact_email_hash == email_hash)

        if hash_conditions:
            matches = (
                db.query(model)
                .filter(
                    model.organization_id == org_id,
                    or_(model.is_deleted == False, model.is_deleted.is_(None)),
                    or_(*hash_conditions),
                )
                .limit(limit)
                .all()
            )
            for m in matches:
                candidates.append({
                    "id": m.id,
                    "name": m.contact_name,
                    "match_type": "phone_email",
                    "score": 1.0,
                })

    elif object_type == "contact":
        model = CRMContact
        hash_conditions = []
        if phone_hash:
            hash_conditions.append(model.phone_hash == phone_hash)
        if email_hash:
            hash_conditions.append(model.email_hash == email_hash)

        if hash_conditions:
            matches = (
                db.query(model)
                .filter(
                    model.organization_id == org_id,
                    or_(model.is_deleted == False, model.is_deleted.is_(None)),
                    or_(*hash_conditions),
                )
                .limit(limit)
                .all()
            )
            for m in matches:
                candidates.append({
                    "id": m.id,
                    "name": f"{m.first_name or ''} {m.last_name or ''}".strip(),
                    "match_type": "phone_email",
                    "score": 1.0,
                })

    return candidates


# =============================================================================
# MERGE RECORDS
# =============================================================================

def merge_leads(
    db: Session,
    org_id: str,
    winner_id: int,
    loser_id: int,
    user_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Merge two leads: reassign child records from loser to winner, soft-delete loser."""
    winner = db.query(CRMLead).filter(
        CRMLead.id == winner_id,
        CRMLead.organization_id == org_id,
    ).first()
    loser = db.query(CRMLead).filter(
        CRMLead.id == loser_id,
        CRMLead.organization_id == org_id,
    ).first()

    if not winner or not loser:
        raise ValueError("Both leads must exist in the same organization")

    # Reassign child records
    notes_moved = db.query(CRMNote).filter(CRMNote.lead_id == loser_id).update(
        {"lead_id": winner_id}, synchronize_session=False
    )
    tasks_moved = db.query(Task).filter(Task.lead_id == loser_id).update(
        {"lead_id": winner_id}, synchronize_session=False
    )
    vobs_moved = db.query(CRMVOBRecord).filter(CRMVOBRecord.lead_id == loser_id).update(
        {"lead_id": winner_id}, synchronize_session=False
    )

    # Merge custom fields (winner takes precedence)
    loser_cf = loser.custom_fields or {}
    winner_cf = winner.custom_fields or {}
    merged_cf = {**loser_cf, **winner_cf}  # winner overwrites
    if merged_cf:
        winner.custom_fields = merged_cf

    # Soft-delete loser
    loser.is_deleted = True
    loser.deleted_at = datetime.utcnow()
    if user_id:
        loser.deleted_by_user_id = user_id

    # Add merge note to winner
    merge_note = CRMNote(
        id=str(uuid.uuid4()),
        organization_id=org_id,
        lead_id=winner_id,
        user_id=user_id,
        content=f"Merged with lead #{loser_id}. Moved {notes_moved} notes, {tasks_moved} tasks, {vobs_moved} VOB records.",
        note_type="system",
        metadata_json={"merged_from": loser_id, "action": "merge"},
    )
    db.add(merge_note)

    db.commit()

    return {
        "winner_id": winner_id,
        "loser_id": loser_id,
        "notes_moved": notes_moved,
        "tasks_moved": tasks_moved,
        "vobs_moved": vobs_moved,
    }


def merge_contacts(
    db: Session,
    org_id: str,
    winner_id: str,
    loser_id: str,
    user_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Merge two contacts: reassign child records from loser to winner, soft-delete loser."""
    winner = db.query(CRMContact).filter(
        CRMContact.id == winner_id,
        CRMContact.organization_id == org_id,
    ).first()
    loser = db.query(CRMContact).filter(
        CRMContact.id == loser_id,
        CRMContact.organization_id == org_id,
    ).first()

    if not winner or not loser:
        raise ValueError("Both contacts must exist in the same organization")

    # Reassign child records
    notes_moved = db.query(CRMNote).filter(CRMNote.contact_id == loser_id).update(
        {"contact_id": winner_id}, synchronize_session=False
    )
    tasks_moved = db.query(Task).filter(Task.contact_id == loser_id).update(
        {"contact_id": winner_id}, synchronize_session=False
    )

    # Merge custom fields
    loser_cf = loser.custom_fields or {}
    winner_cf = winner.custom_fields or {}
    merged_cf = {**loser_cf, **winner_cf}
    if merged_cf:
        winner.custom_fields = merged_cf

    # Merge activity counts
    winner.activity_count = (winner.activity_count or 0) + (loser.activity_count or 0)

    # Soft-delete loser
    loser.is_deleted = True
    loser.deleted_at = datetime.utcnow()
    if user_id:
        loser.deleted_by_user_id = user_id

    db.commit()

    return {
        "winner_id": winner_id,
        "loser_id": loser_id,
        "notes_moved": notes_moved,
        "tasks_moved": tasks_moved,
    }
