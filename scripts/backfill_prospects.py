#!/usr/bin/env python3
"""
One-off backfill: create CRM prospects for existing records.

Two modes:
  --meta    Backfill OrganizationMetaLead records that have no linked crm_lead_id
  --google  Backfill crm_enhancement records with old statuses to 'prospect'

Usage:
    python3 scripts/backfill_prospects.py --meta   [--dry-run]
    python3 scripts/backfill_prospects.py --google  [--dry-run]
"""

import os
import sys
import argparse
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from dotenv import load_dotenv
load_dotenv()

from loguru import logger


def backfill_meta(dry_run=False):
    """Create CRM prospects for OrganizationMetaLead records missing crm_lead_id."""
    from app.db.session import SessionLocal
    from app.models.sqlalchemy_models import OrganizationMetaLead
    from app.services.crm_prospect_intake import create_prospect_from_source

    db = SessionLocal()
    try:
        leads = db.query(OrganizationMetaLead).filter(
            OrganizationMetaLead.crm_lead_id.is_(None),
        ).all()

        logger.info(f"Found {len(leads)} Meta leads without CRM prospect link")

        if dry_run:
            logger.info(f"DRY RUN — would create up to {len(leads)} prospects")
            return len(leads)

        created = 0
        deduped = 0
        errors = 0

        for ml in leads:
            try:
                crm_lead, action = create_prospect_from_source(
                    db=db,
                    org_id=ml.organization_id,
                    contact_name=ml.full_name,
                    contact_phone=ml.phone_number,
                    contact_email=ml.email,
                    contact_city=ml.city,
                    contact_state=ml.state,
                    contact_zip=ml.zip_code,
                    lead_source="Meta Ads",
                    attribution_channel="meta",
                    match_method="phone" if ml.phone_number_hash else "none",
                    facebook_lead_id=ml.meta_lead_id,
                    campaign_id=ml.campaign_id,
                    campaign_name=ml.campaign_name,
                    facility_name=ml.form_name,
                    notes=f"Backfill from Meta lead {ml.meta_lead_id}",
                    meta_lead_record_id=ml.id,
                )
                db.commit()

                if action == "created":
                    created += 1
                else:
                    deduped += 1

                if (created + deduped) % 100 == 0:
                    logger.info(f"Progress: {created} created, {deduped} deduped, {errors} errors")

            except Exception as e:
                logger.error(f"Error backfilling meta lead {ml.id}: {e}")
                db.rollback()
                errors += 1

        logger.success(f"Meta backfill complete: {created} created, {deduped} deduped, {errors} errors")
        return created

    finally:
        db.close()


def backfill_google(dry_run=False):
    """Update existing Google Ads leads from old statuses to 'prospect'."""
    from app.db.session import SessionLocal
    from app.models.sqlalchemy_models import CRMEnhancement
    from sqlalchemy import or_

    db = SessionLocal()
    try:
        old_statuses = ["New Lead", "Not Interested", "Contacted"]

        leads = db.query(CRMEnhancement).filter(
            CRMEnhancement.status.in_(old_statuses),
            CRMEnhancement.lead_source.ilike("Google Ads%"),
            or_(CRMEnhancement.is_deleted == False, CRMEnhancement.is_deleted.is_(None)),
        ).all()

        logger.info(f"Found {len(leads)} Google Ads leads with old statuses")

        if dry_run:
            for status in old_statuses:
                count = sum(1 for l in leads if l.status == status)
                if count:
                    logger.info(f"  {status}: {count}")
            logger.info(f"DRY RUN — would update {len(leads)} leads to 'prospect'")
            return len(leads)

        updated = 0
        for lead in leads:
            lead.status = "prospect"
            lead.attribution_channel = lead.attribution_channel or "google_ads"
            lead.match_method = lead.match_method or "gclid"
            lead.updated_at = datetime.utcnow()
            updated += 1

            if updated % 500 == 0:
                db.commit()
                logger.info(f"Updated {updated}/{len(leads)}...")

        db.commit()
        logger.success(f"Google Ads backfill complete: {updated} leads updated to 'prospect'")
        return updated

    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser(description="Backfill CRM prospects from existing data")

    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--meta", action="store_true", help="Backfill Meta leads → CRM prospects")
    group.add_argument("--google", action="store_true", help="Backfill Google Ads leads → prospect status")

    parser.add_argument("--dry-run", action="store_true", help="Preview without making changes")

    args = parser.parse_args()

    if args.meta:
        backfill_meta(dry_run=args.dry_run)
    elif args.google:
        backfill_google(dry_run=args.dry_run)


if __name__ == "__main__":
    main()
