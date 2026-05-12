"""Add Phase 6 anomaly-detection columns + dedupe index.

Revision ID: 161_phase6_anomaly_detection
Revises: 160_phase4_track_b_project_memory

Phase 6 (Proactive Surface) introduces an hourly anomaly detector that writes
in-app `Notification` rows with `notification_type='anomaly_detected'`. Two
schema changes back the feature:

1. Three new columns on ``user_preferences`` to gate detector volume per user:

   - ``anomaly_sensitivity``           VARCHAR(10) low|medium|high (default
                                       'medium'). Maps to z-score thresholds
                                       3.0 / 2.5 / 2.0 inside the detector.
   - ``anomaly_min_confidence``        DOUBLE PRECISION clamped 0.4..0.9
                                       (default 0.6). The detector computes
                                       ``min(z/3.0, 1.0) * band_severity_weight``
                                       and only fires when this floor is met.
   - ``anomaly_notifications_enabled`` BOOLEAN (default true). Master kill
                                       switch the user can flip from Settings
                                       -> Preferences.

2. A partial index on ``notifications`` keyed by ``extra_data->>'dedupe_key'``
   so the worker's 24-hour dedupe lookup ("did I already fire this exact
   anomaly recently?") is a fast index probe instead of a JSONB scan. The
   index is partial on ``notification_type = 'anomaly_detected'`` because no
   other notification type carries a ``dedupe_key`` and we don't want to bloat
   the index with the rest of the table.

Idempotent (``ADD COLUMN IF NOT EXISTS``, ``CREATE INDEX IF NOT EXISTS``) so
CPTS replay scenarios are safe.
"""
from alembic import op


revision = '161_phase6_anomaly_detection'
down_revision = '160_phase4_track_b_project_memory'
branch_labels = None
depends_on = None


def upgrade():
    op.execute(
        """
        ALTER TABLE user_preferences
            ADD COLUMN IF NOT EXISTS anomaly_sensitivity VARCHAR(10) NOT NULL DEFAULT 'medium'
        """
    )
    op.execute(
        """
        ALTER TABLE user_preferences
            ADD COLUMN IF NOT EXISTS anomaly_min_confidence DOUBLE PRECISION NOT NULL DEFAULT 0.6
        """
    )
    op.execute(
        """
        ALTER TABLE user_preferences
            ADD COLUMN IF NOT EXISTS anomaly_notifications_enabled BOOLEAN NOT NULL DEFAULT true
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS ix_notifications_anomaly_org_dedup
            ON notifications (organization_id, notification_type, (extra_data->>'dedupe_key'), created_at)
            WHERE notification_type = 'anomaly_detected'
        """
    )


def downgrade():
    op.execute("DROP INDEX IF EXISTS ix_notifications_anomaly_org_dedup")
    op.execute("ALTER TABLE user_preferences DROP COLUMN IF EXISTS anomaly_notifications_enabled")
    op.execute("ALTER TABLE user_preferences DROP COLUMN IF EXISTS anomaly_min_confidence")
    op.execute("ALTER TABLE user_preferences DROP COLUMN IF EXISTS anomaly_sensitivity")
