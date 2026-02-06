#!/usr/bin/env python3
"""
Standalone Salesforce Backfill Script
======================================
Backfills Meta_Lead_ID__c and Insurance__c on existing Salesforce Lead records
by matching PowerDialerLead records (from our DB) to Salesforce leads via phone+LeadSource.

Resilient to DB connection drops — queries lead IDs upfront, then processes each
lead with a fresh DB session. Automatically skips already-processed leads.

Usage:
    # Dry run (default) - shows what would be updated without making changes
    python scripts/backfill_salesforce_meta_ids.py

    # Dry run for specific facilities
    python scripts/backfill_salesforce_meta_ids.py --facilities "Flagler Health" "Golden Road Recovery"

    # Actually run the backfill
    python scripts/backfill_salesforce_meta_ids.py --execute

    # Execute for specific facilities with custom batch size
    python scripts/backfill_salesforce_meta_ids.py --execute --facilities "Flagler Health" --batch-size 25

Requires: pip install httpx psycopg2-binary PyJWT cryptography python-dotenv loguru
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

# SQLAlchemy imports
from sqlalchemy import create_engine, Column, Integer, String, Boolean, DateTime, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import sessionmaker, declarative_base

# ---------------------------------------------------------------------------
# Database Setup (direct connection to AWS RDS)
# ---------------------------------------------------------------------------
POSTGRES_SERVER = os.getenv("POSTGRES_SERVER")
POSTGRES_USER = os.getenv("POSTGRES_USER")
POSTGRES_PASSWORD = os.getenv("POSTGRES_PASSWORD", "").strip("'\"")
POSTGRES_DB = os.getenv("POSTGRES_DB")
POSTGRES_PORT = os.getenv("POSTGRES_PORT", "5432")

DATABASE_URI = f"postgresql://{POSTGRES_USER}:{POSTGRES_PASSWORD}@{POSTGRES_SERVER}:{POSTGRES_PORT}/{POSTGRES_DB}?sslmode=require"

engine = create_engine(DATABASE_URI, pool_pre_ping=True, pool_size=3, pool_recycle=300)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


# Minimal model definition (just the columns we need)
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
    salesforce_lead_id = Column(String(18), nullable=True)
    salesforce_last_sync_at = Column(DateTime, nullable=True)
    salesforce_instance_url = Column(String(255), nullable=True)
    salesforce_link_source = Column(String(20), nullable=True)


# ---------------------------------------------------------------------------
# Salesforce JWT Auth
# ---------------------------------------------------------------------------
SF_CONSUMER_KEY = os.getenv("SALESFORCE_CONSUMER_KEY")
SF_USERNAME = os.getenv("SALESFORCE_USERNAME")
SF_PRIVATE_KEY = os.getenv("SALESFORCE_PRIVATE_KEY_CONTENT", "").replace("\\n", "\n")
SF_LOGIN_URL = os.getenv("SALESFORCE_LOGIN_URL", "https://login.salesforce.com")
SF_INSTANCE_URL = os.getenv("SALESFORCE_INSTANCE_URL", "")

_token_cache: Dict[str, any] = {"access_token": None, "instance_url": None, "expires_at": 0}


async def get_salesforce_access_token() -> Tuple[str, str]:
    """Authenticate to Salesforce via JWT Bearer flow and return (access_token, instance_url)."""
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
            raise RuntimeError(f"Salesforce JWT auth failed: {response.status_code} - {response.text}")

        data = response.json()
        access_token = data["access_token"]
        instance_url = SF_INSTANCE_URL or data.get("instance_url", "")

        _token_cache["access_token"] = access_token
        _token_cache["instance_url"] = instance_url
        _token_cache["expires_at"] = now + 7200

        logger.info(f"Salesforce auth OK — instance: {instance_url}")
        return (access_token, instance_url)


# ---------------------------------------------------------------------------
# Phone normalization (same as salesforce_service.py)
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
# Insurance extraction (same as salesforce_service.py)
# ---------------------------------------------------------------------------
INSURANCE_KEYS = [
    "who_is_your_insurance_provider?",
    "who_is_your_insurance_provider",
    "insurance_provider",
    "who_provides_your_insurance?",
    "who_provides_your_insurance",
    "insurance",
]


def extract_insurance_provider(form_responses: Optional[Dict]) -> Optional[str]:
    if not form_responses or not isinstance(form_responses, dict):
        return None
    for key in INSURANCE_KEYS:
        value = form_responses.get(key)
        if value and isinstance(value, str) and value.strip():
            return value.strip().replace("_", " ")
    lower_resp = {k.lower(): v for k, v in form_responses.items()}
    for key in INSURANCE_KEYS:
        value = lower_resp.get(key.lower())
        if value and isinstance(value, str) and value.strip():
            return value.strip().replace("_", " ")
    return None


# ---------------------------------------------------------------------------
# Facility Name → LeadSource mapping (confirmed from Salesforce)
# Used for precise matching when the same phone appears under multiple facilities
# ---------------------------------------------------------------------------
FACILITY_LEADSOURCE_MAP = {
    "Flagler Health": ["Flagler Health & Wellness - Meta Ads"],
    "Golden Road Recovery": ["Golden Road - Meta Ad"],
    "Quest 2 Recovery": ["Quest2Recovery - Meta"],
    "Quest Behavioral Health": ["QBH - Meta Ads", "QBH - Max Census FB", "QBH - Max Cencus FB"],
    "Wellness Haven": ["Wellness Haven Recovery - Meta"],
    "New Beginnings": ["New Beginnings - Meta Ads"],
    "Crossroads": ["Crossroads Healing Centers - Meta"],
    "Maple Moon": ["MM - Meta"],
    "Bright Mission": ["Bright Mission Recovery - Meta"],
    "Stone River": ["Stone River Behavioral - Meta"],
    "Cliffside": ["Cliffside Recovery - Meta"],
    "Spark To Recovery": ["Spark To Recovery - Meta Ads"],
    "Forward Recovery": ["Forward Recovery - Meta Ads"],
    "Forward Recovery LA": ["Forward Recovery - Meta Ads"],
    "Peak Path Health": ["Peak Path Health - Meta"],
    "Willow Ridge Recovery": ["Willow Ridge Recovery - Meta"],
}


# ---------------------------------------------------------------------------
# Salesforce SOQL: find lead by phone + LeadSource (no phone-only fallback)
# ---------------------------------------------------------------------------
async def find_sf_lead_by_phone(
    phone: str,
    facility_name: Optional[str],
    access_token: str,
    instance_url: str,
) -> Optional[str]:
    """Query Salesforce for a Lead by phone + LeadSource. Returns SF Lead ID or None."""
    phone_variants = normalize_phone_number(phone)
    phone_conditions = " OR ".join([f"Phone = '{p}'" for p in phone_variants])

    async with httpx.AsyncClient(timeout=15.0) as client:
        # Match by phone + LeadSource (precise match for facility)
        if facility_name and facility_name in FACILITY_LEADSOURCE_MAP:
            lead_sources = FACILITY_LEADSOURCE_MAP[facility_name]
            source_conditions = " OR ".join(
                [f"LeadSource = '{s.replace(chr(39), chr(92) + chr(39))}'" for s in lead_sources]
            )
            soql = (
                f"SELECT Id FROM Lead "
                f"WHERE ({phone_conditions}) AND ({source_conditions}) "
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
                    return records[0]["Id"]

        # No phone-only fallback — avoids cross-facility contamination when
        # the same phone appears under multiple facilities.

    return None


# ---------------------------------------------------------------------------
# Salesforce: update lead fields
# ---------------------------------------------------------------------------
async def update_sf_lead(
    sf_lead_id: str,
    fields: Dict[str, str],
    access_token: str,
    instance_url: str,
) -> bool:
    """PATCH fields on a Salesforce Lead. Returns True on success."""
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.patch(
            f"{instance_url}/services/data/v59.0/sobjects/Lead/{sf_lead_id}",
            json=fields,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json",
            },
        )
        if resp.status_code in [200, 204]:
            return True
        logger.error(f"SF update failed for {sf_lead_id}: {resp.status_code} {resp.text}")
        return False


# ---------------------------------------------------------------------------
# Helper: get a fresh DB session and load a lead by ID
# ---------------------------------------------------------------------------
def get_lead_by_id(lead_id: int) -> Optional[PowerDialerLead]:
    """Load a lead with a fresh DB session. Returns None if not found or on error."""
    db = SessionLocal()
    try:
        lead = db.query(PowerDialerLead).filter_by(id=lead_id).first()
        return lead, db
    except Exception as e:
        db.close()
        raise


# ---------------------------------------------------------------------------
# Main backfill logic
# ---------------------------------------------------------------------------
async def run_backfill(
    dry_run: bool = True,
    facility_names: Optional[List[str]] = None,
    batch_size: int = 50,
):
    logger.info(f"=== Salesforce Meta Lead ID Backfill {'(DRY RUN)' if dry_run else '(EXECUTING)'} ===")

    # 1. Auth to Salesforce
    access_token, instance_url = await get_salesforce_access_token()

    # 2. Query lead IDs from DB (lightweight query — just IDs)
    #    Use a short-lived session just to get the list
    db = SessionLocal()
    try:
        from sqlalchemy import text
        query_sql = """
            SELECT id FROM power_dialer_leads
            WHERE meta_lead_id IS NOT NULL
              AND is_duplicate = false
              AND phone_number IS NOT NULL
              AND (salesforce_link_source IS NULL OR salesforce_link_source != 'backfill')
        """
        if facility_names:
            placeholders = ",".join([f"'{f}'" for f in facility_names])
            query_sql += f" AND facility_name IN ({placeholders})"
        query_sql += " ORDER BY created_at DESC"

        rows = db.execute(text(query_sql)).fetchall()
        lead_ids = [r[0] for r in rows]
    finally:
        db.close()

    logger.info(f"Found {len(lead_ids)} leads to process (skipping already-backfilled)")

    if not lead_ids:
        logger.info("No leads to process. Exiting.")
        return

    # Stats
    stats = {
        "total": len(lead_ids),
        "matched": 0,
        "updated": 0,
        "already_has_sf_id": 0,
        "not_found": 0,
        "errors": 0,
        "no_insurance": 0,
        "db_errors": 0,
    }
    facility_stats: Dict[str, Dict[str, int]] = {}

    # 3. Process in batches — each lead gets a fresh DB session
    for i in range(0, len(lead_ids), batch_size):
        batch_ids = lead_ids[i : i + batch_size]
        batch_num = (i // batch_size) + 1
        total_batches = (len(lead_ids) + batch_size - 1) // batch_size
        logger.info(f"--- Batch {batch_num}/{total_batches} ({len(batch_ids)} leads) ---")

        for lead_id in batch_ids:
            db = None
            try:
                # Fresh DB session per lead — survives connection drops
                db = SessionLocal()
                lead = db.query(PowerDialerLead).filter_by(id=lead_id).first()

                if not lead:
                    stats["errors"] += 1
                    continue

                # Skip if already backfilled (race condition guard)
                if lead.salesforce_link_source == "backfill":
                    stats["already_has_sf_id"] += 1
                    continue

                fac = lead.facility_name or "Unknown"
                if fac not in facility_stats:
                    facility_stats[fac] = {"matched": 0, "not_found": 0, "updated": 0, "errors": 0}

                insurance = extract_insurance_provider(lead.form_responses)
                if not insurance:
                    stats["no_insurance"] += 1

                # Find matching SF lead
                sf_lead_id = lead.salesforce_lead_id  # Use cached if available

                if sf_lead_id:
                    stats["already_has_sf_id"] += 1
                else:
                    sf_lead_id = await find_sf_lead_by_phone(
                        lead.phone_number, lead.facility_name, access_token, instance_url
                    )

                if not sf_lead_id:
                    stats["not_found"] += 1
                    facility_stats[fac]["not_found"] += 1
                    logger.debug(f"  Lead {lead.id} ({fac}) phone={lead.phone_number} — NOT FOUND in SF")
                    continue

                stats["matched"] += 1
                facility_stats[fac]["matched"] += 1

                # Build fields to update (strip l: prefix if present)
                clean_meta_id = lead.meta_lead_id[2:] if lead.meta_lead_id.startswith("l:") else lead.meta_lead_id
                fields: Dict[str, str] = {"Meta_Lead_ID__c": clean_meta_id}
                if insurance:
                    fields["Insurance__c"] = insurance

                if dry_run:
                    logger.info(
                        f"  [DRY RUN] Lead {lead.id} ({fac}) → SF {sf_lead_id} | "
                        f"Meta_Lead_ID__c={lead.meta_lead_id}, Insurance__c={insurance or '(none)'}"
                    )
                    stats["updated"] += 1
                    facility_stats[fac]["updated"] += 1
                else:
                    success = await update_sf_lead(sf_lead_id, fields, access_token, instance_url)
                    if success:
                        stats["updated"] += 1
                        facility_stats[fac]["updated"] += 1
                        # Save SF lead ID back to our DB
                        lead.salesforce_lead_id = sf_lead_id
                        lead.salesforce_instance_url = instance_url
                        lead.salesforce_link_source = "backfill"
                        lead.salesforce_last_sync_at = datetime.utcnow()
                        db.commit()
                        logger.info(
                            f"  Lead {lead.id} ({fac}) → SF {sf_lead_id} | "
                            f"Meta_Lead_ID__c={lead.meta_lead_id}, Insurance__c={insurance or '(none)'}"
                        )
                    else:
                        stats["errors"] += 1
                        facility_stats[fac]["errors"] += 1

            except httpx.HTTPStatusError as e:
                if e.response.status_code == 429:
                    logger.warning("Rate limited by Salesforce — pausing 60s")
                    await asyncio.sleep(60)
                    access_token, instance_url = await get_salesforce_access_token()
                else:
                    stats["errors"] += 1
                    logger.error(f"  Lead {lead_id}: HTTP error {e}")
            except Exception as e:
                stats["db_errors"] += 1
                logger.warning(f"  Lead {lead_id}: DB/other error: {e} — will retry on next batch")
            finally:
                if db:
                    try:
                        db.close()
                    except:
                        pass

        # Pause between batches to avoid rate limits
        if i + batch_size < len(lead_ids):
            logger.info("  Pausing 1s between batches...")
            await asyncio.sleep(1)

    # 4. Print summary
    logger.info("\n" + "=" * 60)
    logger.info(f"BACKFILL RESULTS {'(DRY RUN)' if dry_run else '(EXECUTED)'}")
    logger.info("=" * 60)
    logger.info(f"  Total leads queued:      {stats['total']}")
    logger.info(f"  Already had SF ID:       {stats['already_has_sf_id']}")
    logger.info(f"  Matched in Salesforce:   {stats['matched']}")
    logger.info(f"  Updated (or would be):   {stats['updated']}")
    logger.info(f"  Not found in Salesforce: {stats['not_found']}")
    logger.info(f"  No insurance data:       {stats['no_insurance']}")
    logger.info(f"  SF API errors:           {stats['errors']}")
    logger.info(f"  DB connection errors:    {stats['db_errors']}")
    logger.info("")
    logger.info("Per-facility breakdown:")
    for fac_name in sorted(facility_stats.keys()):
        fs = facility_stats[fac_name]
        logger.info(
            f"  {fac_name:35s} matched={fs['matched']:4d}  "
            f"updated={fs['updated']:4d}  not_found={fs['not_found']:4d}  errors={fs['errors']:3d}"
        )


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="Backfill Salesforce leads with Meta_Lead_ID__c and Insurance__c")
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Actually execute the backfill (default is dry run)",
    )
    parser.add_argument(
        "--facilities",
        nargs="+",
        help="Only process specific facilities (by name)",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=50,
        help="Number of leads per batch (default: 50)",
    )
    args = parser.parse_args()

    dry_run = not args.execute

    if not dry_run:
        logger.warning("=" * 60)
        logger.warning("  LIVE MODE — This will update Salesforce records!")
        logger.warning("=" * 60)
        confirm = input("Type 'yes' to proceed: ")
        if confirm.strip().lower() != "yes":
            logger.info("Aborted.")
            sys.exit(0)

    asyncio.run(run_backfill(dry_run=dry_run, facility_names=args.facilities, batch_size=args.batch_size))


if __name__ == "__main__":
    main()
