#!/usr/bin/env python3
"""
Salesforce Lead Insurance Backfill
===================================
Re-extracts insurance provider from `power_dialer_leads.form_responses` and
backfills both:
  1. local `power_dialer_leads.insurance_name`
  2. Salesforce `Lead.Insurance__c`

Background: a broken Zap automation caused our intake's insurance-extraction
logic to silently skip a batch of leads, so SF `Insurance__c` is empty for
records whose `form_responses` JSONB still contains the carrier.

Filter (default):
  - created_at >= now() - N days  (default 30, override with --days)
  - is_duplicate = false
  - form_responses IS NOT NULL
  - insurance_name IS NULL  (skip rows we've already filled)

Two phases (mirrors the intake flow exactly):
  Phase 1 — leads WITH cached salesforce_lead_id:
    Bulk SOQL for current Insurance__c. PATCH if empty; skip if set.

  Phase 2 — leads WITHOUT cached salesforce_lead_id (must have meta_lead_id):
    Bulk SOQL: SELECT Id, Insurance__c, Meta_Lead_ID__c FROM Lead
               WHERE Meta_Lead_ID__c IN ('123','l:123', ...)
    For each match:
      - Cache salesforce_lead_id + salesforce_instance_url +
        salesforce_link_source='insurance_backfill' on power_dialer_leads
      - PATCH Insurance__c if currently empty
      - Set local insurance_name from form_responses

We never overwrite a non-empty SF Insurance__c.

Usage:
    # Dry run (default) — writes a CSV preview, no DB or SF writes
    python scripts/backfill_lead_insurance.py

    # Execute the backfill
    python scripts/backfill_lead_insurance.py --execute

    # Override the date window
    python scripts/backfill_lead_insurance.py --days 14

    # Restrict to specific facilities (the broken-Zap batch)
    python scripts/backfill_lead_insurance.py --facilities "Wellness Haven Recovery - Meta" "Peak Path Health - Meta"

    # Custom batch size for SF API calls
    python scripts/backfill_lead_insurance.py --execute --batch-size 50

Requires: pip install httpx PyJWT cryptography python-dotenv loguru sqlalchemy psycopg2-binary
"""

import argparse
import asyncio
import csv
import os
import re
import sys
import time
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

import httpx
import jwt
from dotenv import load_dotenv
from loguru import logger

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(PROJECT_ROOT, ".env"))

from sqlalchemy import Column, DateTime, Integer, String, Text, Boolean, create_engine, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import declarative_base, sessionmaker

# ---------------------------------------------------------------------------
# Database setup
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
    insurance_name = Column(String(255), nullable=True)
    salesforce_lead_id = Column(String(18), nullable=True)
    salesforce_instance_url = Column(String(255), nullable=True)
    updated_at = Column(DateTime, nullable=True)


# ---------------------------------------------------------------------------
# Insurance extraction — mirrors app/services/salesforce_service.py
# ---------------------------------------------------------------------------
_PROVIDER_KEYWORDS = ["insurance_provider", "insurance_carrier"]
_YESNO_PATTERNS = ["do_you_actively", "do_you_have", "do_you_know"]


def _clean_insurance_value(value) -> Optional[str]:
    if value and isinstance(value, str) and value.strip():
        return value.strip().replace("_", " ")
    return None


def extract_insurance_provider(form_responses: Optional[Dict]) -> Tuple[Optional[str], Optional[str]]:
    """
    Returns (carrier, source_key) where source_key is the form_responses key
    we extracted from (useful for the dry-run CSV).
    """
    if not form_responses or not isinstance(form_responses, dict):
        return (None, None)

    # Pass 1: exact known keys
    for key in [
        "who_is_your_insurance_provider?",
        "who_is_your_insurance_provider",
        "who_is_your_insurance_carrier?",
        "who_is_your_insurance_carrier",
        "insurance_provider",
    ]:
        result = _clean_insurance_value(form_responses.get(key))
        if result:
            return (result, key)

    # Pass 2: dynamic match on insurance_provider / insurance_carrier
    for key, value in form_responses.items():
        if any(kw in key.lower() for kw in _PROVIDER_KEYWORDS):
            result = _clean_insurance_value(value)
            if result:
                return (result, key)

    # Pass 3: "who provides your insurance"
    for key, value in form_responses.items():
        lk = key.lower()
        if "provides_your_insurance" in lk or "provides your insurance" in lk:
            result = _clean_insurance_value(value)
            if result:
                return (result, key)

    # Pass 4: any "insurance" key that isn't a yes/no question
    for key, value in form_responses.items():
        lk = key.lower()
        if "insurance" in lk:
            if any(skip in lk for skip in _YESNO_PATTERNS):
                continue
            result = _clean_insurance_value(value)
            if result:
                return (result, key)

    return (None, None)


# ---------------------------------------------------------------------------
# Salesforce JWT auth
# ---------------------------------------------------------------------------
SF_CONSUMER_KEY = os.getenv("SALESFORCE_CONSUMER_KEY")
SF_USERNAME = os.getenv("SALESFORCE_USERNAME")
SF_PRIVATE_KEY = os.getenv("SALESFORCE_PRIVATE_KEY_CONTENT", "").replace("\\n", "\n")
SF_LOGIN_URL = os.getenv("SALESFORCE_LOGIN_URL", "https://login.salesforce.com")
SF_INSTANCE_URL = os.getenv("SALESFORCE_INSTANCE_URL", "")

_token_cache: Dict[str, any] = {"access_token": None, "instance_url": None, "expires_at": 0}


async def get_salesforce_access_token() -> Tuple[str, str]:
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
        resp = await client.post(
            f"{SF_LOGIN_URL}/services/oauth2/token",
            data={
                "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                "assertion": assertion,
            },
        )
        if resp.status_code != 200:
            raise RuntimeError(f"Salesforce JWT auth failed: {resp.status_code} - {resp.text}")
        data = resp.json()
        access_token = data["access_token"]
        instance_url = SF_INSTANCE_URL or data.get("instance_url", "")

        _token_cache.update({"access_token": access_token, "instance_url": instance_url, "expires_at": now + 7200})
        logger.info(f"Salesforce auth OK — instance: {instance_url}")
        return (access_token, instance_url)


# ---------------------------------------------------------------------------
# Salesforce I/O
# ---------------------------------------------------------------------------
async def bulk_get_sf_insurance(
    sf_lead_ids: List[str],
    access_token: str,
    instance_url: str,
) -> Dict[str, Optional[str]]:
    """{sf_lead_id: current Insurance__c (None if empty)}."""
    results: Dict[str, Optional[str]] = {}
    chunk_size = 200

    async with httpx.AsyncClient(timeout=30.0) as client:
        for i in range(0, len(sf_lead_ids), chunk_size):
            chunk = sf_lead_ids[i : i + chunk_size]
            id_list = "','".join(chunk)
            soql = f"SELECT Id, Insurance__c FROM Lead WHERE Id IN ('{id_list}')"

            resp = await client.get(
                f"{instance_url}/services/data/v59.0/query",
                params={"q": soql},
                headers={"Authorization": f"Bearer {access_token}"},
            )
            if resp.status_code != 200:
                logger.error(f"Bulk Insurance__c query failed: {resp.status_code} {resp.text}")
                continue

            data = resp.json()
            for record in data.get("records", []):
                ins = record.get("Insurance__c")
                results[record["Id"]] = ins if (ins and str(ins).strip()) else None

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
                    ins = record.get("Insurance__c")
                    results[record["Id"]] = ins if (ins and str(ins).strip()) else None
                next_url = data.get("nextRecordsUrl")

            if i + chunk_size < len(sf_lead_ids):
                await asyncio.sleep(0.5)

    return results


def clean_meta_lead_id(meta_lead_id: Optional[str]) -> Optional[str]:
    """Strip 'l:' prefix if present."""
    if not meta_lead_id:
        return None
    return meta_lead_id[2:] if meta_lead_id.startswith("l:") else meta_lead_id


def meta_lead_id_variants(meta_lead_id: Optional[str]) -> List[str]:
    """Return both 'l:123' and '123' for SOQL IN matching."""
    cleaned = clean_meta_lead_id(meta_lead_id)
    if not cleaned:
        return []
    return [cleaned, f"l:{cleaned}"]


async def bulk_lookup_by_meta_lead_id(
    meta_lead_ids: List[str],
    access_token: str,
    instance_url: str,
) -> Dict[str, Tuple[str, Optional[str]]]:
    """
    Bulk SOQL: find SF Leads by Meta_Lead_ID__c (both 'l:123' and '123' forms).

    Returns: {cleaned_meta_lead_id: (sf_lead_id, current_insurance_or_None)}
    Cleaned = no 'l:' prefix.
    """
    results: Dict[str, Tuple[str, Optional[str]]] = {}
    variants: List[str] = []
    for mid in meta_lead_ids:
        variants.extend(meta_lead_id_variants(mid))
    if not variants:
        return results

    chunk_size = 200

    async with httpx.AsyncClient(timeout=30.0) as client:
        for i in range(0, len(variants), chunk_size):
            chunk = variants[i : i + chunk_size]
            id_list = "','".join(chunk)
            soql = (
                "SELECT Id, Insurance__c, Meta_Lead_ID__c FROM Lead "
                f"WHERE Meta_Lead_ID__c IN ('{id_list}')"
            )

            resp = await client.get(
                f"{instance_url}/services/data/v59.0/query",
                params={"q": soql},
                headers={"Authorization": f"Bearer {access_token}"},
            )
            if resp.status_code != 200:
                logger.error(f"Bulk meta_lead_id query failed: {resp.status_code} {resp.text}")
                continue

            data = resp.json()
            for record in data.get("records", []):
                meta = record.get("Meta_Lead_ID__c") or ""
                cleaned = clean_meta_lead_id(meta)
                if not cleaned:
                    continue
                ins = record.get("Insurance__c")
                ins_clean = ins if (ins and str(ins).strip()) else None
                # First match wins (SF should have unique meta_lead_id, but be defensive)
                results.setdefault(cleaned, (record["Id"], ins_clean))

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
                    meta = record.get("Meta_Lead_ID__c") or ""
                    cleaned = clean_meta_lead_id(meta)
                    if not cleaned:
                        continue
                    ins = record.get("Insurance__c")
                    ins_clean = ins if (ins and str(ins).strip()) else None
                    results.setdefault(cleaned, (record["Id"], ins_clean))
                next_url = data.get("nextRecordsUrl")

            if i + chunk_size < len(variants):
                await asyncio.sleep(0.5)

    return results


async def patch_sf_insurance(
    sf_lead_id: str,
    carrier: str,
    access_token: str,
    instance_url: str,
) -> bool:
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.patch(
            f"{instance_url}/services/data/v59.0/sobjects/Lead/{sf_lead_id}",
            json={"Insurance__c": carrier},
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json",
            },
        )
        if resp.status_code not in (200, 204):
            logger.error(f"  PATCH SF {sf_lead_id} failed: {resp.status_code} {resp.text}")
            return False
        return True


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
async def run_backfill(
    dry_run: bool,
    days: int,
    facilities: Optional[List[str]],
    batch_size: int,
    csv_path: str,
):
    mode = "(DRY RUN)" if dry_run else "(EXECUTING)"
    logger.info(f"=== Lead Insurance Backfill {mode} ===")
    logger.info(f"Window: created_at >= now() - {days} days")
    if facilities:
        logger.info(f"Facilities: {facilities}")

    cutoff = datetime.utcnow() - timedelta(days=days)

    # 1. Pull candidates (no SF-link filter — Phase 2 will resolve those)
    db = SessionLocal()
    try:
        q = (
            db.query(PowerDialerLead)
            .filter(PowerDialerLead.created_at >= cutoff)
            .filter(PowerDialerLead.is_duplicate == False)  # noqa: E712
            .filter(PowerDialerLead.form_responses.isnot(None))
            .filter(PowerDialerLead.insurance_name.is_(None))
        )
        if facilities:
            q = q.filter(PowerDialerLead.facility_name.in_(facilities))

        candidates = q.order_by(PowerDialerLead.created_at.desc()).all()
    finally:
        db.close()

    logger.info(f"Found {len(candidates)} candidate leads (form_responses present, insurance_name null)")

    # 2. Extract carriers and split by SF-link status
    extractable_with_sf: List[Tuple[PowerDialerLead, str, str]] = []
    extractable_without_sf: List[Tuple[PowerDialerLead, str, str]] = []
    no_carrier = 0
    no_sf_no_meta = 0
    for lead in candidates:
        carrier, source_key = extract_insurance_provider(lead.form_responses)
        if not carrier:
            no_carrier += 1
            continue
        if lead.salesforce_lead_id:
            extractable_with_sf.append((lead, carrier, source_key))
        elif clean_meta_lead_id(lead.meta_lead_id):
            extractable_without_sf.append((lead, carrier, source_key))
        else:
            no_sf_no_meta += 1

    logger.info(f"  Extractable carrier + cached SF ID:        {len(extractable_with_sf)}")
    logger.info(f"  Extractable carrier + needs SF lookup:     {len(extractable_without_sf)}")
    logger.info(f"  No insurance key in form_responses:        {no_carrier}")
    logger.info(f"  No SF link AND no meta_lead_id (skipped):  {no_sf_no_meta}")

    if not extractable_with_sf and not extractable_without_sf:
        logger.warning("Nothing to backfill — exiting.")
        return

    # 3. Auth once for all SF I/O
    access_token, instance_url = await get_salesforce_access_token()

    # 4. Phase 1 — bulk check Insurance__c for already-linked leads
    actions: List[Dict] = []
    if extractable_with_sf:
        sf_ids = [lead.salesforce_lead_id for lead, _, _ in extractable_with_sf]
        sf_current = await bulk_get_sf_insurance(sf_ids, access_token, instance_url)
        logger.info(f"  Phase 1: got Insurance__c for {len(sf_current)}/{len(sf_ids)} SF leads")

        for lead, carrier, source_key in extractable_with_sf:
            sf_existing = sf_current.get(lead.salesforce_lead_id, "MISSING")
            if sf_existing == "MISSING":
                decision = "SKIP_SF_NOT_FOUND"
                needs_sf_patch = False
                needs_link = False
                needs_local_insurance = False
            elif sf_existing is None:
                decision = "WILL_FILL"
                needs_sf_patch = True
                needs_link = False
                needs_local_insurance = True
            else:
                decision = "SKIP_SF_ALREADY_SET"
                needs_sf_patch = False
                needs_link = False
                needs_local_insurance = False

            actions.append({
                "phase": "1",
                "lead_id": lead.id,
                "facility": lead.facility_name or "",
                "meta_lead_id": lead.meta_lead_id or "",
                "sf_lead_id": lead.salesforce_lead_id,
                "parsed_carrier": carrier,
                "source_key": source_key,
                "sf_current_insurance": sf_existing if sf_existing not in ("MISSING", None) else "",
                "decision": decision,
                "needs_sf_patch": needs_sf_patch,
                "needs_link": needs_link,
                "needs_local_insurance": needs_local_insurance,
            })

    # 5. Phase 2 — bulk lookup by Meta_Lead_ID__c for unlinked leads
    if extractable_without_sf:
        meta_ids = [
            clean_meta_lead_id(lead.meta_lead_id)
            for lead, _, _ in extractable_without_sf
            if clean_meta_lead_id(lead.meta_lead_id)
        ]
        sf_by_meta = await bulk_lookup_by_meta_lead_id(meta_ids, access_token, instance_url)
        logger.info(f"  Phase 2: matched SF leads for {len(sf_by_meta)}/{len(meta_ids)} meta_lead_ids")

        for lead, carrier, source_key in extractable_without_sf:
            cleaned_meta = clean_meta_lead_id(lead.meta_lead_id)
            match = sf_by_meta.get(cleaned_meta) if cleaned_meta else None

            if not match:
                actions.append({
                    "phase": "2",
                    "lead_id": lead.id,
                    "facility": lead.facility_name or "",
                    "meta_lead_id": lead.meta_lead_id or "",
                    "sf_lead_id": "",
                    "parsed_carrier": carrier,
                    "source_key": source_key,
                    "sf_current_insurance": "",
                    "decision": "SKIP_SF_NOT_FOUND",
                    "needs_sf_patch": False,
                    "needs_link": False,
                    "needs_local_insurance": False,
                })
                continue

            sf_lead_id, sf_existing_ins = match
            if sf_existing_ins is None:
                decision = "WILL_LINK_AND_FILL"
                needs_sf_patch = True
                needs_link = True
                needs_local_insurance = True
            else:
                # SF already has insurance — link locally, but don't overwrite SF or local carrier
                decision = "WILL_LINK_ONLY"
                needs_sf_patch = False
                needs_link = True
                needs_local_insurance = False

            actions.append({
                "phase": "2",
                "lead_id": lead.id,
                "facility": lead.facility_name or "",
                "meta_lead_id": lead.meta_lead_id or "",
                "sf_lead_id": sf_lead_id,
                "parsed_carrier": carrier,
                "source_key": source_key,
                "sf_current_insurance": sf_existing_ins or "",
                "decision": decision,
                "needs_sf_patch": needs_sf_patch,
                "needs_link": needs_link,
                "needs_local_insurance": needs_local_insurance,
            })

    # 6. Write CSV preview
    csv_fields = [
        "phase", "lead_id", "facility", "meta_lead_id", "sf_lead_id",
        "parsed_carrier", "source_key", "sf_current_insurance", "decision",
        "needs_sf_patch", "needs_link", "needs_local_insurance",
    ]
    with open(csv_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=csv_fields)
        writer.writeheader()
        writer.writerows(actions)
    logger.info(f"Wrote preview CSV: {csv_path}")

    from collections import Counter
    decision_counts = Counter(a["decision"] for a in actions)
    logger.info("Decision summary:")
    for d, n in decision_counts.most_common():
        logger.info(f"  {d:25s} {n}")

    will_act = [a for a in actions if a["decision"] in ("WILL_FILL", "WILL_LINK_AND_FILL", "WILL_LINK_ONLY")]
    dist = Counter(a["parsed_carrier"] for a in will_act if a["needs_local_insurance"])
    if dist:
        logger.info("Carrier distribution (writes):")
        for carrier, n in dist.most_common():
            logger.info(f"    {n:4d}  {carrier}")

    if dry_run:
        logger.info("\nDry run complete. Re-run with --execute to apply.")
        return

    # 7. EXECUTE
    logger.info(f"\n--- Executing {len(will_act)} actions ---")
    stats = {
        "sf_patch_ok": 0, "sf_patch_failed": 0,
        "linked": 0, "local_insurance_set": 0,
        "db_failed": 0,
    }

    for i in range(0, len(will_act), batch_size):
        batch = will_act[i : i + batch_size]
        total_batches = (len(will_act) + batch_size - 1) // batch_size
        logger.info(f"  Batch {i // batch_size + 1}/{total_batches} ({len(batch)} actions)")
        db = None
        try:
            db = SessionLocal()
            for action in batch:
                try:
                    if action["needs_sf_patch"]:
                        ok = await patch_sf_insurance(
                            action["sf_lead_id"],
                            action["parsed_carrier"],
                            access_token,
                            instance_url,
                        )
                        if ok:
                            stats["sf_patch_ok"] += 1
                        else:
                            stats["sf_patch_failed"] += 1
                            continue

                    lead = db.query(PowerDialerLead).filter_by(id=action["lead_id"]).first()
                    if not lead:
                        stats["db_failed"] += 1
                        continue

                    if action["needs_link"]:
                        lead.salesforce_lead_id = action["sf_lead_id"]
                        lead.salesforce_instance_url = instance_url
                        lead.salesforce_link_source = "insurance_backfill"
                        stats["linked"] += 1

                    if action["needs_local_insurance"]:
                        lead.insurance_name = action["parsed_carrier"]
                        stats["local_insurance_set"] += 1

                    lead.updated_at = datetime.utcnow()

                    logger.info(
                        f"    [{action['decision']}] pdl={action['lead_id']} "
                        f"sf={action['sf_lead_id']} carrier={action['parsed_carrier']!r}"
                    )
                except httpx.HTTPStatusError as e:
                    if e.response.status_code == 429:
                        logger.warning("Rate limited — pausing 60s and re-auth")
                        await asyncio.sleep(60)
                        access_token, instance_url = await get_salesforce_access_token()
                    else:
                        stats["sf_patch_failed"] += 1
                        logger.error(f"    pdl={action['lead_id']}: HTTP error {e}")
                except Exception as e:
                    stats["db_failed"] += 1
                    logger.error(f"    pdl={action['lead_id']}: {e}")

            db.commit()
        except Exception as e:
            logger.error(f"  Batch error: {e}")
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

        if i + batch_size < len(will_act):
            await asyncio.sleep(1)

    logger.info("\n" + "=" * 60)
    logger.info("BACKFILL COMPLETE")
    logger.info("=" * 60)
    logger.info(f"  SF Insurance__c PATCH ok:     {stats['sf_patch_ok']}")
    logger.info(f"  SF Insurance__c PATCH failed: {stats['sf_patch_failed']}")
    logger.info(f"  Local SF link cached:         {stats['linked']}")
    logger.info(f"  Local insurance_name set:     {stats['local_insurance_set']}")
    logger.info(f"  DB row update failures:       {stats['db_failed']}")


def main():
    parser = argparse.ArgumentParser(description="Backfill missing insurance on SF Leads from form_responses")
    parser.add_argument("--execute", action="store_true", help="Actually execute (default is dry run)")
    parser.add_argument("--days", type=int, default=30, help="Lookback window in days (default: 30)")
    parser.add_argument("--facilities", nargs="+", help="Only process specific facilities")
    parser.add_argument("--batch-size", type=int, default=50, help="Leads per batch (default: 50)")
    parser.add_argument(
        "--csv",
        default=os.path.join(PROJECT_ROOT, "scripts", "backfill_lead_insurance_preview.csv"),
        help="Path for preview CSV (default: scripts/backfill_lead_insurance_preview.csv)",
    )
    args = parser.parse_args()

    dry_run = not args.execute

    if not dry_run:
        logger.warning("=" * 60)
        logger.warning("  LIVE MODE — This will write to Salesforce AND power_dialer_leads!")
        logger.warning("=" * 60)
        confirm = input("Type 'yes' to proceed: ")
        if confirm.strip().lower() != "yes":
            logger.info("Aborted.")
            sys.exit(0)

    asyncio.run(
        run_backfill(
            dry_run=dry_run,
            days=args.days,
            facilities=args.facilities,
            batch_size=args.batch_size,
            csv_path=args.csv,
        )
    )


if __name__ == "__main__":
    main()
