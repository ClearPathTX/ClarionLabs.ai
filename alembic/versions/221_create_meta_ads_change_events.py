"""Create meta_ads_change_events table for Meta Ads Activity Log / Change History sync.

Stores every change event Meta surfaces on its activities edge for connected
ad accounts — campaign/ad-set/ad status toggles, budget changes, creative
edits, targeting updates, billing events, etc. Populated by the Meta Ads
Pipeline (separate repo) via hourly Celery beat task hitting
`GET /act_<id>/activities`. Initial backfill per account is the full 180-day
window Meta retains.

The activities edge only returns data when queried at the ad-account level
(and ad-set level, but campaign/ad nodes 404). One pull per ad account
captures every change across all object levels — events are tagged with
`object_id` + `object_type` (ACCOUNT, CAMPAIGN_GROUP, CAMPAIGN, ADGROUP in
Meta's legacy naming) so per-object history is a filter on stored rows.

Adds a per-account `last_change_events_synced_at` watermark on
`organization_meta_ads_accounts` so the pipeline can do incremental pulls
after the first full backfill.

Meta doesn't expose a stable event ID, so dedup uses a deterministic
SHA-256 over (event_time, event_type, object_id, actor_id, extra_data).
The unique constraint on (organization_id, dedup_hash) makes the upsert
idempotent: re-runs land as ON CONFLICT DO NOTHING.

Idempotent: CREATE TABLE / ADD COLUMN / CREATE INDEX / CREATE POLICY all
use IF NOT EXISTS or existence checks so CPTS Backend or repeated runs
can't break things.

Revision ID: 221_create_meta_ads_change_events
Revises: 220_f6_f10_lead_detail_columns
Create Date: 2026-05-27
"""
from typing import Sequence, Union

from alembic import op
from sqlalchemy import inspect, text


revision: str = "221_create_meta_ads_change_events"
down_revision: Union[str, None] = "220_f6_f10_lead_detail_columns"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_tables = set(inspector.get_table_names())

    # --- meta_ads_change_events ---
    if "meta_ads_change_events" not in existing_tables:
        conn.execute(text(
            """
            CREATE TABLE meta_ads_change_events (
                id                     BIGSERIAL PRIMARY KEY,
                organization_id        VARCHAR(36) NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
                account_id             VARCHAR(50) NOT NULL,
                event_time             TIMESTAMPTZ NOT NULL,
                event_type             VARCHAR(100) NOT NULL,
                translated_event_type  VARCHAR(255),
                object_id              VARCHAR(50) NOT NULL,
                object_type            VARCHAR(20) NOT NULL,
                object_name            VARCHAR(500),
                actor_id               VARCHAR(50),
                actor_name             VARCHAR(255),
                extra_data             JSONB,
                dedup_hash             VARCHAR(64) NOT NULL,
                synced_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
                CONSTRAINT uq_meta_change_events_org_hash UNIQUE (organization_id, dedup_hash)
            )
            """
        ))

    # Indexes: org+time (dashboard), org+object+time (per-object panel),
    # org+account+time (account-scoped), org+event_type (event filtering).
    conn.execute(text(
        "CREATE INDEX IF NOT EXISTS ix_meta_change_events_org_time "
        "ON meta_ads_change_events(organization_id, event_time DESC)"
    ))
    conn.execute(text(
        "CREATE INDEX IF NOT EXISTS ix_meta_change_events_org_object_time "
        "ON meta_ads_change_events(organization_id, object_id, event_time DESC)"
    ))
    conn.execute(text(
        "CREATE INDEX IF NOT EXISTS ix_meta_change_events_org_account_time "
        "ON meta_ads_change_events(organization_id, account_id, event_time DESC)"
    ))
    conn.execute(text(
        "CREATE INDEX IF NOT EXISTS ix_meta_change_events_org_event_type "
        "ON meta_ads_change_events(organization_id, event_type)"
    ))

    # --- RLS policy matching the pattern from migration 042 ---
    role_exists = conn.execute(
        text("SELECT 1 FROM pg_roles WHERE rolname = 'app_user'")
    ).scalar()
    if role_exists:
        conn.execute(text(
            "GRANT SELECT, INSERT, UPDATE, DELETE ON meta_ads_change_events TO app_user"
        ))
        conn.execute(text(
            "GRANT USAGE, SELECT ON SEQUENCE meta_ads_change_events_id_seq TO app_user"
        ))

    conn.execute(text(
        "ALTER TABLE meta_ads_change_events ENABLE ROW LEVEL SECURITY"
    ))

    policy_exists = conn.execute(text(
        "SELECT 1 FROM pg_policies "
        "WHERE schemaname = 'public' "
        "  AND tablename = 'meta_ads_change_events' "
        "  AND policyname = 'tenant_isolation'"
    )).scalar()
    if not policy_exists:
        conn.execute(text(
            """
            CREATE POLICY tenant_isolation ON meta_ads_change_events
                USING (organization_id = current_setting('app.current_org_id', true))
                WITH CHECK (organization_id = current_setting('app.current_org_id', true))
            """
        ))

    # --- watermark column on organization_meta_ads_accounts ---
    if "organization_meta_ads_accounts" in existing_tables:
        has_col = conn.execute(text(
            "SELECT 1 FROM information_schema.columns "
            "WHERE table_name = 'organization_meta_ads_accounts' "
            "  AND column_name = 'last_change_events_synced_at'"
        )).scalar()
        if not has_col:
            conn.execute(text(
                "ALTER TABLE organization_meta_ads_accounts "
                "ADD COLUMN last_change_events_synced_at TIMESTAMPTZ"
            ))


def downgrade() -> None:
    conn = op.get_bind()

    conn.execute(text(
        "ALTER TABLE organization_meta_ads_accounts "
        "DROP COLUMN IF EXISTS last_change_events_synced_at"
    ))

    policy_exists = conn.execute(text(
        "SELECT 1 FROM pg_policies "
        "WHERE schemaname = 'public' "
        "  AND tablename = 'meta_ads_change_events' "
        "  AND policyname = 'tenant_isolation'"
    )).scalar()
    if policy_exists:
        conn.execute(text("DROP POLICY tenant_isolation ON meta_ads_change_events"))

    conn.execute(text("DROP TABLE IF EXISTS meta_ads_change_events"))
