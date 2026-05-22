"""
One-off manual application of migration 199's DDL.

Used because the local Postgres' alembic_version pointer is at a CPTS-written
revision (198_ec_email_opt_in) that our codebase doesn't know about. Rather
than touch the version pointer, we apply just the DDL here. Idempotent.

Run with:
    docker exec clearpath-backend python /app/app/../scripts/apply_baa_199_manual.py
or after rebuild it's mounted at /app/scripts.
"""
import uuid

from sqlalchemy import create_engine, text

from app.core.config import settings


POSTURE_SEED = [
    ("Encryption at rest",         "AES-256 (AWS KMS)",                    "shield",     10),
    ("Encryption in transit",      "TLS 1.3 · mTLS for internal",     "shield",     20),
    ("PHI storage region",         "us-east-1 only · no replication", "settings",   30),
    ("Audit log retention",        "7 years · immutable",             "activity",   40),
    ("Access controls",            "RBAC + SCIM enforced",                 "user_group", 50),
    ("Breach notification SLA",    "24h · primary & secondary contacts", "alert",   60),
    ("Sub-processor disclosures",  "6 listed · last reviewed Apr 2026", "eye",      70),
    ("Penetration test",           "Q1 2026 · NCC Group · clean", "check",     80),
]


def main() -> None:
    engine = create_engine(settings.DATABASE_URI)
    with engine.begin() as conn:
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS baa_posture_items (
                id VARCHAR(36) PRIMARY KEY,
                label VARCHAR(160) NOT NULL UNIQUE,
                value VARCHAR(400) NOT NULL,
                icon VARCHAR(40) NOT NULL DEFAULT 'shield',
                display_order INTEGER NOT NULL DEFAULT 100,
                version VARCHAR(40) NULL,
                is_active BOOLEAN NOT NULL DEFAULT true,
                last_reviewed_at TIMESTAMP NULL,
                created_at TIMESTAMP NOT NULL DEFAULT now(),
                updated_at TIMESTAMP NOT NULL DEFAULT now()
            )
        """))
        print("baa_posture_items: ensured")

        for label, value, icon, order in POSTURE_SEED:
            conn.execute(text("""
                INSERT INTO baa_posture_items (id, label, value, icon, display_order)
                VALUES (:id, :label, :value, :icon, :ord)
                ON CONFLICT (label) DO NOTHING
            """), {"id": str(uuid.uuid4()), "label": label, "value": value, "icon": icon, "ord": order})
        n = conn.execute(text("SELECT COUNT(*) FROM baa_posture_items")).scalar()
        print(f"baa_posture_items rows: {n}")

        conn.execute(text("ALTER TABLE baa_documents ALTER COLUMN s3_key DROP NOT NULL"))
        print("baa_documents.s3_key: NOT NULL dropped")

        conn.execute(text("""
            CREATE UNIQUE INDEX IF NOT EXISTS uq_baa_one_current_per_org
            ON baa_documents (organization_id)
            WHERE is_current = true
        """))
        print("uq_baa_one_current_per_org: ensured")

    print("done")


if __name__ == "__main__":
    main()
