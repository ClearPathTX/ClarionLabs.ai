"""
One-off script to backfill MCC account name/ID on existing Google Ads connections.
Run via: docker exec clearpath-backend python scripts/backfill_mcc_info.py
Or as ECS task override: python /app/scripts/backfill_mcc_info.py
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.database import SessionLocal
from app.models.saas_models import OrganizationOAuthConnection

db = SessionLocal()
try:
    conns = db.query(OrganizationOAuthConnection).filter(
        OrganizationOAuthConnection.service == "google_ads",
        OrganizationOAuthConnection.account_name.is_(None),
    ).all()

    print(f"Found {len(conns)} Google Ads connections with null account_name")

    for c in conns:
        c.account_name = "Clear Path Treatment Solutions"
        c.account_id = "582-598-1431"
        if not c.label:
            c.label = "Clear Path Treatment Solutions"
        print(f"  Updated connection {c.id}")

    db.commit()
    print("Done")
finally:
    db.close()
