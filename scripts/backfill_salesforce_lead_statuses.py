#!/usr/bin/env python3
"""
Salesforce Lead Status Backfill
================================
Queries Salesforce for the current status of every lead in our DB, then:
  1. Stores the SF status in sf_status_override
  2. Applies the 3-tier logic + "Attempted Contact" rule:
     - DNC statuses → dialer_status='do_not_call', keep_in_dialer=False
     - "Attempted Contact" on >24h leads → keep_in_dialer=True, dialer_status='new'
     - Dialable statuses → no dialer_status change
     - Everything else (non-dialable) → dialer_status='contacted'
  3. Applies insurance auto-queue (Ambetter/Oscar → keep_in_dialer=True)

Two-phase approach for efficiency:
  Phase 1: Leads WITH salesforce_lead_id cached — bulk SOQL query by SF ID
  Phase 2: Leads WITHOUT salesforce_lead_id — individual lookup by meta_lead_id/phone

Usage:
    # Dry run (default) — shows what would change, no DB writes
    python scripts/backfill_salesforce_lead_statuses.py

    # Execute the backfill
    python scripts/backfill_salesforce_lead_statuses.py --execute

    # Only process specific facilities
    python scripts/backfill_salesforce_lead_statuses.py --execute --facilities "Flagler Health" "Golden Road Recovery"

    # Custom batch size for SF API calls
    python scripts/backfill_salesforce_lead_statuses.py --execute --batch-size 25

Requires: pip install httpx psycopg2-binary PyJWT cryptography python-dotenv loguru sqlalchemy
"""

import argparse
import asyncio
import os
import re
import sys
import time
from datetime import datetime
from typing import Dict, List, Optional, Tuple

import httpx
import jwt
from dotenv import load_dotenv
from loguru import logger

# Load .env from project root
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(PROJECT_ROOT, ".env"))

from sqlalchemy import create_engine, Column, Integer, String, Boolean, DateTime, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import sessionmaker, declarative_base

# ---------------------------------------------------------------------------
# Database Setup
# ---------------------------------------------------------------------------
POSTGRES_SERVER = os.getenv("POSTGRES_SERVER")
POSTGRES_USER = os.getenv("POSTGRES_USER")
POSTGRES_PASSWORD = os.getenv("POSTGRES_PASSWORD", "").strip("'\"")
POSTGRES_DB = os.getenv("POSTGRES_DB")
POSTGRES_PORT = os.getenv("POSTGRES_PORT", "5432")

DATABASE_URI = (
    f"postgresql://{POSTGRES_USER}:{POSTGRES_PASSWORD}"
    f"@{POSTGRES_SERVER}:{POSTGRES_PORT}/{POSTGRES_DB}?sslmode=require"
)

engine = create_engine(DATABASE_URI, pool_pre_ping=True, pool_size=3, pool_recycle=300)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


# Minimal model (only the columns we read/write)
class PowerDialerLead(Base):
    __tablename__ = "power_dialer_leads"

    id = Column(Integer, primary_key=True)
    meta_lead_id = Column(String(50), nullable=True)
    phone_number = Column(String(50), nullable=False)
    full_name = Column(String(500), nullable=True)
    facility_name = Column(String(255), nullable=True)
    form_responses = Column(JSONB, nullable=True)
    is_duplicate = Column(Boolean, default=False)
    created_at = Column(DateTime, nullable=False)
    created_time = Column(DateTime, nullable=True)
    dialer_status = Column(String(50), nullable=True)
    keep_in_dialer = Column(Boolean, default=False)
    blocked_at = Column(DateTime, nullable=True)
    blocked_reason = Column(String(200), nullable=True)
    attempts = Column(Integer, default=0)
    next_retry_at = Column(DateTime, nullable=True)
    sf_status_override = Column(String(100), nullable=True)
    salesforce_lead_id = Column(String(18), nullable=True)
    salesforce_last_sync_at = Column(DateTime, nullable=True)
    salesforce_instance_url = Column(String(255), nullable=True)
    salesforce_link_source = Column(String(20), nullable=True)
    updated_at = Column(DateTime, nullable=True)


# ---------------------------------------------------------------------------
# Tier configuration (same defaults as app/core/config.py)
# ---------------------------------------------------------------------------
DNC_STATUSES = [
    s.strip().lower()
    for s in os.getenv(
        "SALESFORCE_DNC_STATUSES", "Do Not Call,Not Valid,Deceased"
    ).split(",")
    if s.strip()
]

DIALABLE_STATUSES = [
    s.strip().lower()
    for s in os.getenv(
        "SALESFORCE_DIALABLE_STATUSES",
        "Open,Not Answering,Needs Follow Up,Needs Follow Up - Insurance,"
        "Missed Call,Booked and Backed Out,Hang Up/Dead Air,"
        "Looking for treatment in there area",
    ).split(",")
    if s.strip()
]

# ---------------------------------------------------------------------------
# Insurance auto-queue (same logic as meta_leads_api.py)
# ---------------------------------------------------------------------------
_INSURANCE_KEY_WORDS = {"insurance", "provider", "carrier"}
_AUTO_QUEUE_INSURANCES = {"ambetter", "oscar"}


def has_auto_queue_insurance(form_responses: Optional[dict]) -> bool:
    """Check if form_responses contain Ambetter or Oscar insurance."""
    if not form_responses or not isinstance(form_responses, dict):
        return False
    for key, value in form_responses.items():
        key_lower = key.lower()
        if any(k in key_lower for k in _INSURANCE_KEY_WORDS):
            if isinstance(value, str) and any(
                ins in value.lower() for ins in _AUTO_QUEUE_INSURANCES
            ):
                return True
    return False


# ---------------------------------------------------------------------------
# Salesforce JWT Auth
# ---------------------------------------------------------------------------
SF_CONSUMER_KEY = os.getenv("SALESFORCE_CONSUMER_KEY")
SF_USERNAME = os.getenv("SALESFORCE_USERNAME")
SF_PRIVATE_KEY = os.getenv("SALESFORCE_PRIVATE_KEY_CONTENT", "").replace("\\n", "\n")
SF_LOGIN_URL = os.getenv("SALESFORCE_LOGIN_URL", "https://login.salesforce.com")
SF_INSTANCE_URL = os.getenv("SALESFORCE_INSTANCE_URL", "")

_token_cache: Dict[str, any] = {
    "access_token": None,
    "instance_url": None,
    "expires_at": 0,
}


async def get_salesforce_access_token() -> Tuple[str, str]:
    """JWT Bearer flow → (access_token, instance_url)."""
    global _token_cache

    if _token_cache["access_token"] and _token_cache["expires_at"] > time.time() + 300:
        return (_token_cache["access_token"], _token_cache["instance_url"])

    if not SF_CONSUMER_KEY or not SF_USERNAME or not SF_PRIVATE_KEY:
        raise RuntimeError("Salesforce JWT credentials not configured in .env")

    now = int(time.time())
    claim = {
        "iss": SF_CONSUMER_KEY,
        "sub": SF_USERNAME,
        "aud": SF_LOGIN_URL,
        "exp": now + 300,
    }

    assertion = jwt.encode(claim, SF_PRIVATE_KEY, algorithm="RS256")

    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.post(
            f"{SF_LOGIN_URL}/services/oauth2/token",
            data={
                "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                "assertion": assertion,
            },
        )
        if response.status_code != 200:
            raise RuntimeError(
                f"Salesforce JWT auth failed: {response.status_code} - {response.text}"
            )

        data = response.json()
        access_token = data["access_token"]
        instance_url = SF_INSTANCE_URL or data.get("instance_url", "")

        _token_cache["access_token"] = access_token
        _token_cache["instance_url"] = instance_url
        _token_cache["expires_at"] = now + 7200

        logger.info(f"Salesforce auth OK — instance: {instance_url}")
        return (access_token, instance_url)


# ---------------------------------------------------------------------------
# Phone normalization
# ---------------------------------------------------------------------------
def normalize_phone_number(phone: str) -> List[str]:
    digits = re.sub(r"\D", "", phone)
    variants = [phone]
    if len(digits) == 10:
        variants.extend([f"+1{digits}", digits, f"({digits[:3]}) {digits[3:6]}-{digits[6:]}"])
    elif len(digits) == 11 and digits.startswith("1"):
        variants.extend([f"+{digits}", digits[1:]])
    return list(set(variants))


# ---------------------------------------------------------------------------
# Salesforce SOQL helpers
# ---------------------------------------------------------------------------
async def bulk_get_sf_statuses(
    sf_lead_ids: List[str],
    access_token: str,
    instance_url: str,
) -> Dict[str, str]:
    """
    Bulk query SF lead statuses by ID. Returns {sf_lead_id: status_string}.
    Batches into chunks of 200 to stay within SOQL limits.
    """
    results = {}
    chunk_size = 200

    async with httpx.AsyncClient(timeout=30.0) as client:
        for i in range(0, len(sf_lead_ids), chunk_size):
            chunk = sf_lead_ids[i : i + chunk_size]
            id_list = "','".join(chunk)
            soql = f"SELECT Id, Status FROM Lead WHERE Id IN ('{id_list}')"

            resp = await client.get(
                f"{instance_url}/services/data/v59.0/query",
                params={"q": soql},
                headers={"Authorization": f"Bearer {access_token}"},
            )

            if resp.status_code != 200:
                logger.error(f"Bulk status query failed: {resp.status_code} {resp.text}")
                continue

            data = resp.json()
            for record in data.get("records", []):
                results[record["Id"]] = record.get("Status") or ""

            # Handle queryMore for large result sets
            next_url = data.get("nextRecordsUrl")
            while next_url:
                resp = await client.get(
                    f"{instance_url}{next_url}",
                    headers={"Authorization": f"Bearer {access_token}"},
                )
                if resp.status_code != 200:
                    break
                data = resp.json()
                for record in data.get("records", []):
                    results[record["Id"]] = record.get("Status") or ""
                next_url = data.get("nextRecordsUrl")

            if i + chunk_size < len(sf_lead_ids):
                await asyncio.sleep(0.5)

    return results


def _meta_lead_id_variants(meta_lead_id: Optional[str]) -> List[str]:
    """Return both 'l:123' and '123' variants for matching."""
    if not meta_lead_id:
        return []
    cleaned = meta_lead_id[2:] if meta_lead_id.startswith("l:") else meta_lead_id
    if not cleaned:
        return []
    return [cleaned, f"l:{cleaned}"]


async def find_sf_lead_with_status(
    meta_lead_id: Optional[str],
    phone: str,
    facility_name: Optional[str],
    access_token: str,
    instance_url: str,
) -> Optional[Tuple[str, str]]:
    """
    Find a SF lead and return (sf_lead_id, status).
    Tries meta_lead_id first, then phone fallback.
    """
    async with httpx.AsyncClient(timeout=15.0) as client:
        # Try meta_lead_id first
        if meta_lead_id:
            variants = _meta_lead_id_variants(meta_lead_id)
            if variants:
                conditions = " OR ".join(
                    [f"Meta_Lead_ID__c = '{v}'" for v in variants]
                )
                soql = f"SELECT Id, Status FROM Lead WHERE ({conditions}) LIMIT 1"

                resp = await client.get(
                    f"{instance_url}/services/data/v59.0/query",
                    params={"q": soql},
                    headers={"Authorization": f"Bearer {access_token}"},
                )
                if resp.status_code == 200:
                    records = resp.json().get("records", [])
                    if records:
                        return (records[0]["Id"], records[0].get("Status") or "")

        # Fallback: phone match
        if phone:
            phone_variants = normalize_phone_number(phone)
            phone_conditions = " OR ".join([f"Phone = '{p}'" for p in phone_variants])
            soql = (
                f"SELECT Id, Status FROM Lead "
                f"WHERE ({phone_conditions}) "
                f"ORDER BY CreatedDate DESC LIMIT 1"
            )

            resp = await client.get(
                f"{instance_url}/services/data/v59.0/query",
                params={"q": soql},
                headers={"Authorization": f"Bearer {access_token}"},
            )
            if resp.status_code == 200:
                records = resp.json().get("records", [])
                if records:
                    return (records[0]["Id"], records[0].get("Status") or "")

    return None


# ---------------------------------------------------------------------------
# Apply tier logic to a single lead
# ---------------------------------------------------------------------------
def apply_status_logic(
    lead: PowerDialerLead,
    sf_status: str,
    dry_run: bool,
) -> str:
    """
    Apply the 3-tier + attempted contact + insurance logic to a lead.
    Returns a string describing the action taken.
    """
    status_lower = sf_status.strip().lower()
    now = datetime.utcnow()

    # Always store the SF status
    if not dry_run:
        lead.sf_status_override = sf_status
        lead.updated_at = now

    # Insurance auto-queue check (independent of SF status)
    insurance_auto = has_auto_queue_insurance(lead.form_responses)

    # "Attempted Contact" special case
    if status_lower == "attempted contact":
        effective_created = lead.created_time or lead.created_at
        if effective_created and hasattr(effective_created, "tzinfo") and effective_created.tzinfo is not None:
            effective_created = effective_created.replace(tzinfo=None)
        age_hours = (
            (now - effective_created).total_seconds() / 3600
            if effective_created
            else 9999
        )

        if age_hours > 24:
            if not dry_run:
                lead.keep_in_dialer = True
                lead.dialer_status = "new"
                lead.blocked_at = None
                lead.blocked_reason = None
                lead.attempts = 0
                lead.next_retry_at = None
            return f"ACTIVATED (attempted contact + age {age_hours:.0f}h > 24h)"
        else:
            # Under 24h — just store status, but apply insurance rule if applicable
            if insurance_auto and not lead.keep_in_dialer:
                if not dry_run:
                    lead.keep_in_dialer = True
                return f"stored (attempted contact, {age_hours:.0f}h <= 24h) + INSURANCE AUTO-QUEUE"
            return f"stored (attempted contact, {age_hours:.0f}h <= 24h, no action)"

    # Tier 1: DNC → hard block
    if status_lower in DNC_STATUSES:
        if lead.dialer_status != "do_not_call":
            if not dry_run:
                lead.dialer_status = "do_not_call"
                lead.keep_in_dialer = False
                lead.blocked_at = now
                lead.blocked_reason = f"salesforce_dnc:{status_lower}"[:200]
            return f"DNC ({sf_status})"
        return f"DNC ({sf_status}) — already do_not_call"

    # Tier 2: Dialable → no dialer_status change, but apply insurance rule
    if status_lower in DIALABLE_STATUSES:
        if insurance_auto and not lead.keep_in_dialer:
            if not dry_run:
                lead.keep_in_dialer = True
            return f"dialable ({sf_status}) + INSURANCE AUTO-QUEUE"
        return f"dialable ({sf_status}) — no change"

    # Tier 3: Non-dialable → soft remove
    if lead.dialer_status not in ("do_not_call", "contacted"):
        if not dry_run:
            lead.dialer_status = "contacted"
            lead.blocked_at = now
            lead.blocked_reason = f"salesforce_status:{status_lower}"[:200]
        return f"SOFT REMOVE ({sf_status})"

    return f"soft remove ({sf_status}) — already {lead.dialer_status}"


# ---------------------------------------------------------------------------
# Main backfill
# ---------------------------------------------------------------------------
async def run_backfill(
    dry_run: bool = True,
    facility_names: Optional[List[str]] = None,
    batch_size: int = 50,
    status_only: bool = False,
):
    mode = "(DRY RUN)" if dry_run else "(EXECUTING)"
    logger.info(f"=== Salesforce Lead Status Backfill {mode} ===")
    logger.info(f"DNC statuses: {DNC_STATUSES}")
    logger.info(f"Dialable statuses: {DIALABLE_STATUSES}")

    # 1. Auth
    access_token, instance_url = await get_salesforce_access_token()

    # 2. Get all lead IDs + their salesforce_lead_id (if cached)
    db = SessionLocal()
    try:
        query_sql = """
            SELECT id, salesforce_lead_id
            FROM power_dialer_leads
            WHERE is_duplicate = false
              AND phone_number IS NOT NULL
        """
        if facility_names:
            placeholders = ",".join([f"'{f}'" for f in facility_names])
            query_sql += f" AND facility_name IN ({placeholders})"
        query_sql += " ORDER BY created_at DESC"

        rows = db.execute(text(query_sql)).fetchall()
    finally:
        db.close()

    # Split into two groups
    leads_with_sf_id = [(r[0], r[1]) for r in rows if r[1]]
    leads_without_sf_id = [(r[0], None) for r in rows if not r[1]]

    logger.info(
        f"Found {len(rows)} total leads: "
        f"{len(leads_with_sf_id)} with cached SF ID, "
        f"{len(leads_without_sf_id)} need SF lookup"
    )

    stats = {
        "total": len(rows),
        "sf_queried": 0,
        "sf_found": 0,
        "sf_not_found": 0,
        "dnc": 0,
        "soft_removed": 0,
        "activated": 0,
        "dialable_no_change": 0,
        "insurance_auto_queue": 0,
        "errors": 0,
    }

    # -----------------------------------------------------------------------
    # Phase 1: Bulk query leads that already have salesforce_lead_id
    # -----------------------------------------------------------------------
    if leads_with_sf_id:
        logger.info(f"\n--- Phase 1: Bulk status query for {len(leads_with_sf_id)} leads with cached SF ID ---")

        sf_ids = [sf_id for _, sf_id in leads_with_sf_id]
        sf_status_map = await bulk_get_sf_statuses(sf_ids, access_token, instance_url)
        logger.info(f"Got statuses for {len(sf_status_map)}/{len(sf_ids)} SF leads")

        # Process in batches (for DB writes)
        for i in range(0, len(leads_with_sf_id), batch_size):
            batch = leads_with_sf_id[i : i + batch_size]
            db = None
            try:
                db = SessionLocal()
                for lead_id, sf_lead_id in batch:
                    stats["sf_queried"] += 1
                    sf_status = sf_status_map.get(sf_lead_id)

                    if sf_status is None:
                        # SF lead not found (deleted?)
                        stats["sf_not_found"] += 1
                        logger.debug(f"  Lead {lead_id}: SF ID {sf_lead_id} not found (deleted?)")
                        continue

                    stats["sf_found"] += 1
                    lead = db.query(PowerDialerLead).filter_by(id=lead_id).first()
                    if not lead:
                        continue

                    if status_only:
                        if not dry_run:
                            lead.sf_status_override = sf_status
                            lead.updated_at = datetime.utcnow()
                        action = f"status-only: '{sf_status}'"
                        stats["dialable_no_change"] += 1
                    else:
                        action = apply_status_logic(lead, sf_status, dry_run)
                        _track_action(action, stats)

                    logger.info(
                        f"  Lead {lead_id} ({lead.facility_name or 'N/A'}) "
                        f"SF={sf_lead_id} status='{sf_status}' → {action}"
                    )

                if not dry_run:
                    db.commit()
            except Exception as e:
                stats["errors"] += 1
                logger.error(f"  Phase 1 batch error: {e}")
                if db:
                    try:
                        db.rollback()
                    except Exception:
                        pass
            finally:
                if db:
                    try:
                        db.close()
                    except Exception:
                        pass

    # -----------------------------------------------------------------------
    # Phase 2: Individual lookup for leads without salesforce_lead_id
    # -----------------------------------------------------------------------
    if leads_without_sf_id:
        logger.info(
            f"\n--- Phase 2: Individual SF lookup for {len(leads_without_sf_id)} leads ---"
        )

        for i in range(0, len(leads_without_sf_id), batch_size):
            batch_ids = [lid for lid, _ in leads_without_sf_id[i : i + batch_size]]
            batch_num = (i // batch_size) + 1
            total_batches = (len(leads_without_sf_id) + batch_size - 1) // batch_size
            logger.info(f"  Batch {batch_num}/{total_batches} ({len(batch_ids)} leads)")

            for lead_id in batch_ids:
                db = None
                try:
                    db = SessionLocal()
                    lead = db.query(PowerDialerLead).filter_by(id=lead_id).first()
                    if not lead:
                        continue

                    stats["sf_queried"] += 1
                    result = await find_sf_lead_with_status(
                        lead.meta_lead_id,
                        lead.phone_number,
                        lead.facility_name,
                        access_token,
                        instance_url,
                    )

                    if not result:
                        stats["sf_not_found"] += 1
                        logger.debug(
                            f"    Lead {lead_id} ({lead.facility_name or 'N/A'}) "
                            f"phone={lead.phone_number} — not found in SF"
                        )
                        continue

                    sf_lead_id, sf_status = result
                    stats["sf_found"] += 1

                    # Cache the SF lead ID
                    if not dry_run:
                        lead.salesforce_lead_id = sf_lead_id
                        lead.salesforce_instance_url = instance_url
                        lead.salesforce_link_source = "status_backfill"
                        lead.salesforce_last_sync_at = datetime.utcnow()

                    if status_only:
                        if not dry_run:
                            lead.sf_status_override = sf_status
                            lead.updated_at = datetime.utcnow()
                        action = f"status-only: '{sf_status}'"
                        stats["dialable_no_change"] += 1
                    else:
                        action = apply_status_logic(lead, sf_status, dry_run)
                        _track_action(action, stats)

                    logger.info(
                        f"    Lead {lead_id} ({lead.facility_name or 'N/A'}) "
                        f"SF={sf_lead_id} status='{sf_status}' → {action}"
                    )

                    if not dry_run:
                        db.commit()

                except httpx.HTTPStatusError as e:
                    if e.response.status_code == 429:
                        logger.warning("Rate limited — pausing 60s")
                        await asyncio.sleep(60)
                        access_token, instance_url = await get_salesforce_access_token()
                    else:
                        stats["errors"] += 1
                        logger.error(f"    Lead {lead_id}: HTTP error {e}")
                except Exception as e:
                    stats["errors"] += 1
                    logger.warning(f"    Lead {lead_id}: error: {e}")
                finally:
                    if db:
                        try:
                            db.close()
                        except Exception:
                            pass

            # Pause between batches
            if i + batch_size < len(leads_without_sf_id):
                await asyncio.sleep(1)

    # -----------------------------------------------------------------------
    # Summary
    # -----------------------------------------------------------------------
    logger.info("\n" + "=" * 60)
    logger.info(f"BACKFILL RESULTS {mode}")
    logger.info("=" * 60)
    logger.info(f"  Total leads in DB:         {stats['total']}")
    logger.info(f"  Queried against SF:        {stats['sf_queried']}")
    logger.info(f"  Found in SF:               {stats['sf_found']}")
    logger.info(f"  Not found in SF:           {stats['sf_not_found']}")
    logger.info(f"  DNC (hard blocked):        {stats['dnc']}")
    logger.info(f"  Soft removed (contacted):  {stats['soft_removed']}")
    logger.info(f"  Activated (attempted ctc): {stats['activated']}")
    logger.info(f"  Dialable (no change):      {stats['dialable_no_change']}")
    logger.info(f"  Insurance auto-queued:     {stats['insurance_auto_queue']}")
    logger.info(f"  Errors:                    {stats['errors']}")


def _track_action(action: str, stats: dict):
    """Increment stats counters based on the action string."""
    action_lower = action.lower()
    if action_lower.startswith("dnc"):
        stats["dnc"] += 1
    elif action_lower.startswith("soft remove"):
        stats["soft_removed"] += 1
    elif action_lower.startswith("activated"):
        stats["activated"] += 1
    elif "insurance auto-queue" in action_lower:
        stats["insurance_auto_queue"] += 1
    elif "dialable" in action_lower or "no change" in action_lower or "no action" in action_lower:
        stats["dialable_no_change"] += 1


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(
        description="Backfill sf_status_override and apply tier logic from Salesforce"
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Actually execute (default is dry run)",
    )
    parser.add_argument(
        "--facilities",
        nargs="+",
        help="Only process specific facilities",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=50,
        help="Leads per batch (default: 50)",
    )
    parser.add_argument(
        "--status-only",
        action="store_true",
        help="Only update sf_status_override, don't change keep_in_dialer or dialer_status",
    )
    args = parser.parse_args()

    dry_run = not args.execute

    if not dry_run:
        logger.warning("=" * 60)
        logger.warning("  LIVE MODE — This will update the database!")
        logger.warning("=" * 60)
        confirm = input("Type 'yes' to proceed: ")
        if confirm.strip().lower() != "yes":
            logger.info("Aborted.")
            sys.exit(0)

    asyncio.run(
        run_backfill(
            dry_run=dry_run,
            facility_names=args.facilities,
            batch_size=args.batch_size,
            status_only=args.status_only,
        )
    )


if __name__ == "__main__":
    main()
