"""Salesforce ↔ Clarion CRM bidirectional sync substrate.

Revision ID: 227_salesforce_sync
Revises: 225_flagler_lead_information_fields
Create Date: 2026-05-29

NOTE on chain: CPTS Backend wrote a parallel `226_backfill_dca_facility_name`
revision on the shared DB. We skip the 226 number to avoid the chain
collision; our chain stays clean (225 → 227) and the DB's alembic_version
is reset to 225 by the deploy runbook before applying this revision.
See CLAUDE.md "CPTS alembic conflict" entry for the pattern.

What this does
--------------
Adds the drift-tracking columns and two new tables that make recurring
Salesforce sync possible. Sister doc: plan
twinkling-sprouting-bonbon.md.

1. crm_enhancement + crm_contacts gain four sync-tracking columns:
     salesforce_last_sync_at      — timestamp of last write from the SF sync
     salesforce_last_synced_stage — the SF stage_name we last mapped from
     salesforce_object_type       — 'Lead' or 'Opportunity' (what
                                     salesforce_id points to in SF)
     last_modified_by_sync        — true if the most recent write was the
                                     sync task itself; flipped to false
                                     by any user-driven edit. Drives the
                                     "local edits stick" conflict policy.

2. salesforce_stage_mappings — per-org table mapping SF stage_name
   strings to canonical CRM status values. Pre-seeded for Flagler
   based on the live SF stage distribution we observed (45,974
   opportunities across 24 distinct stages).

3. salesforce_sync_state — per-org cursor tracking the most recent
   last_modified_date we synced for each SF object type, so the
   incremental sync only re-reads changed rows.

Idempotent: ADD COLUMN IF NOT EXISTS, CREATE TABLE IF NOT EXISTS,
INSERT ... ON CONFLICT DO NOTHING.
"""
from alembic import op
import sqlalchemy as sa


revision = "227_salesforce_sync"
down_revision = "225_flagler_lead_information_fields"
branch_labels = None
depends_on = None


_SYNC_COLUMNS = [
    ("salesforce_last_sync_at",      "TIMESTAMPTZ", "NULL"),
    ("salesforce_last_synced_stage", "VARCHAR(64)", "NULL"),
    ("salesforce_object_type",       "VARCHAR(20)", "NULL"),
    ("last_modified_by_sync",        "BOOLEAN",     "NOT NULL DEFAULT false"),
]


# Flagler org_id — pre-seeded mapping based on the live SF stage
# distribution we observed (Pending VOB=720, Approved for Admission=12,
# etc.). Michelle can edit these later via an admin UI; the sync respects
# the per-org table.
FLAGLER_ORG_ID = "cf436d1f-fe96-4a84-a15e-7530d8eb6b90"

_FLAGLER_OPPORTUNITY_STAGE_MAP = [
    # (sf_stage_name, crm_status, is_default)
    ("Pending VOB",                    "pending_vob",                  False),
    ("Approved for Admission",         "approved_for_admission",       False),
    ("Pending Admit",                  "pending_admit",                False),
    ("Needs FU",                       "needs_followup",               False),
    ("Follow Up Needed",               "needs_followup",               False),
    ("Needs Assessment",               "needs_assessment",             False),
    ("Needs Follow Up - Ins",          "needs follow up - insurance",  False),
    ("Rebook",                         "rebook",                       False),
    ("Waiting On Direction",           "needs_followup",               False),
    ("Referred Out",                   "referred_out",                 False),
    ("Long Term Follow Up",            "long_term_follow_up",          False),
    ("Admitted",                       "admitted",                     False),
    ("Transfer Successful",            "admitted",                     False),
    ("Closed Lost",                    "closed_lost",                  False),
    ("Financially Declined",           "closed_lost",                  False),
    ("Clinically Denied",              "closed_lost",                  False),
    ("Medically Denied",               "closed_lost",                  False),
    ("No Coverage/State Insurance",    "closed_lost",                  False),
    ("Do not call",                    "closed_lost",                  False),
    ("No Contact Info",                "closed_lost",                  False),
    ("Medicare",                       "closed_lost",                  False),
    ("Spanish only",                   "closed_lost",                  False),
    ("DWA",                            "closed_lost",                  False),
    ("Already in tx",                  "closed_lost",                  False),
]

# SF Lead status → CRM status (used while a SF Lead is unconverted).
# Salesforce-default lead statuses + Flagler customizations.
_FLAGLER_LEAD_STAGE_MAP = [
    ("Open - Not Contacted",   "new",              False),
    ("Open",                   "new",              False),
    ("Working - Contacted",    "needs_assessment", False),
    ("Closed - Converted",     "qualified",        False),  # sync should usually skip these
    ("Closed - Not Converted", "closed_lost",      False),
    ("Unqualified",            "closed_lost",      False),
]


def upgrade() -> None:
    conn = op.get_bind()

    # --- 1. Add sync columns to crm_enhancement + crm_contacts ---
    # crm_contacts doesn't yet carry salesforce_id; add it here so SF
    # Contact sync has its UPSERT key.
    conn.execute(sa.text(
        "ALTER TABLE crm_contacts ADD COLUMN IF NOT EXISTS "
        "salesforce_id VARCHAR(18) NULL"
    ))
    conn.execute(sa.text(
        "CREATE INDEX IF NOT EXISTS ix_crm_contacts_salesforce_id "
        "ON crm_contacts (salesforce_id) WHERE salesforce_id IS NOT NULL"
    ))

    for table in ("crm_enhancement", "crm_contacts"):
        for col_name, col_type, null in _SYNC_COLUMNS:
            conn.execute(sa.text(
                f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS "
                f"{col_name} {col_type} {null}"
            ))
        # Partial index on salesforce_last_sync_at for "what needs
        # writeback?" queries (rows where updated_at > last_sync).
        conn.execute(sa.text(
            f"CREATE INDEX IF NOT EXISTS ix_{table[:20]}_sf_last_sync "
            f"ON {table} (salesforce_last_sync_at) "
            f"WHERE salesforce_last_sync_at IS NOT NULL"
        ))

    # --- 2. salesforce_stage_mappings ---
    conn.execute(sa.text("""
        CREATE TABLE IF NOT EXISTS salesforce_stage_mappings (
            id              SERIAL PRIMARY KEY,
            organization_id VARCHAR(36) NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            sf_object_type  VARCHAR(20) NOT NULL,    -- 'Lead' or 'Opportunity'
            sf_stage_name   VARCHAR(128) NOT NULL,
            crm_status      VARCHAR(64) NOT NULL,
            is_default      BOOLEAN NOT NULL DEFAULT false,
            created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            CONSTRAINT uq_sf_stage_mapping
                UNIQUE (organization_id, sf_object_type, sf_stage_name)
        )
    """))
    conn.execute(sa.text(
        "CREATE INDEX IF NOT EXISTS ix_sf_stage_mappings_org "
        "ON salesforce_stage_mappings (organization_id, sf_object_type)"
    ))

    # --- 3. salesforce_sync_state ---
    conn.execute(sa.text("""
        CREATE TABLE IF NOT EXISTS salesforce_sync_state (
            organization_id            VARCHAR(36) PRIMARY KEY
                                         REFERENCES organizations(id) ON DELETE CASCADE,
            last_opp_sync_at           TIMESTAMPTZ NULL,
            last_opp_modified_seen     TIMESTAMPTZ NULL,
            last_lead_sync_at          TIMESTAMPTZ NULL,
            last_lead_modified_seen    TIMESTAMPTZ NULL,
            last_contact_sync_at       TIMESTAMPTZ NULL,
            last_contact_modified_seen TIMESTAMPTZ NULL,
            full_resync_at             TIMESTAMPTZ NULL,
            created_at                 TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at                 TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
    """))

    # --- 4. Seed Flagler mappings (idempotent) ---
    for stage, status, is_default in _FLAGLER_OPPORTUNITY_STAGE_MAP:
        conn.execute(
            sa.text(
                "INSERT INTO salesforce_stage_mappings "
                "(organization_id, sf_object_type, sf_stage_name, crm_status, is_default) "
                "VALUES (:org, 'Opportunity', :stage, :status, :is_default) "
                "ON CONFLICT (organization_id, sf_object_type, sf_stage_name) DO NOTHING"
            ),
            {"org": FLAGLER_ORG_ID, "stage": stage, "status": status, "is_default": is_default},
        )
    for stage, status, is_default in _FLAGLER_LEAD_STAGE_MAP:
        conn.execute(
            sa.text(
                "INSERT INTO salesforce_stage_mappings "
                "(organization_id, sf_object_type, sf_stage_name, crm_status, is_default) "
                "VALUES (:org, 'Lead', :stage, :status, :is_default) "
                "ON CONFLICT (organization_id, sf_object_type, sf_stage_name) DO NOTHING"
            ),
            {"org": FLAGLER_ORG_ID, "stage": stage, "status": status, "is_default": is_default},
        )

    # Seed sync_state row for Flagler so the first incremental run knows
    # it's an initial sync (NULL cursors → full pass).
    conn.execute(
        sa.text(
            "INSERT INTO salesforce_sync_state (organization_id) "
            "VALUES (:org) ON CONFLICT (organization_id) DO NOTHING"
        ),
        {"org": FLAGLER_ORG_ID},
    )


def downgrade() -> None:
    conn = op.get_bind()

    conn.execute(sa.text("DROP TABLE IF EXISTS salesforce_sync_state"))
    conn.execute(sa.text("DROP TABLE IF EXISTS salesforce_stage_mappings"))

    for table in ("crm_enhancement", "crm_contacts"):
        conn.execute(sa.text(
            f"DROP INDEX IF EXISTS ix_{table[:20]}_sf_last_sync"
        ))
        for col_name, _t, _n in reversed(_SYNC_COLUMNS):
            conn.execute(sa.text(
                f"ALTER TABLE {table} DROP COLUMN IF EXISTS {col_name}"
            ))

    conn.execute(sa.text("DROP INDEX IF EXISTS ix_crm_contacts_salesforce_id"))
    conn.execute(sa.text("ALTER TABLE crm_contacts DROP COLUMN IF EXISTS salesforce_id"))
