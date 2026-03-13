"""Add ML model versioning and A/B testing tables.

Three new tables:
  - ml_model_versions  : DB-backed registry for every trained model version
  - ml_ab_tests        : A/B test config + results between two versions
  - ml_predictions_log : Per-prediction log for computing A/B test metrics

Revision ID: 078_add_ml_model_versioning_ab_testing
Revises: 077_fix_lead_dedup_constraint
Create Date: 2026-03-12
"""
from alembic import op
from sqlalchemy import text

revision = '078_add_ml_model_versioning_ab_testing'
down_revision = '077_fix_lead_dedup_constraint'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()

    # ------------------------------------------------------------------
    # ml_model_versions
    # ------------------------------------------------------------------
    result = conn.execute(text(
        "SELECT 1 FROM information_schema.tables "
        "WHERE table_name = 'ml_model_versions'"
    )).fetchone()

    if not result:
        conn.execute(text("""
            CREATE TABLE ml_model_versions (
                id                       SERIAL PRIMARY KEY,
                model_type               VARCHAR(50)  NOT NULL,
                version_string           VARCHAR(30)  NOT NULL,
                status                   VARCHAR(20)  NOT NULL DEFAULT 'registered',
                is_active                BOOLEAN      NOT NULL DEFAULT FALSE,

                training_started_at      TIMESTAMP,
                training_completed_at    TIMESTAMP,
                training_duration_seconds INTEGER,

                training_params          JSONB,
                training_data_info       JSONB,
                metrics                  JSONB,
                feature_columns          JSONB,

                parent_version_id        INTEGER REFERENCES ml_model_versions(id) ON DELETE SET NULL,
                feedback_source          VARCHAR(100),

                model_file_path          VARCHAR(500),
                model_file_hash          VARCHAR(64),

                notes                    TEXT,
                created_at               TIMESTAMP DEFAULT NOW(),
                updated_at               TIMESTAMP DEFAULT NOW(),
                created_by_user_id       INTEGER REFERENCES users(id) ON DELETE SET NULL,
                organization_id          VARCHAR(36) REFERENCES organizations(id) ON DELETE SET NULL,

                CONSTRAINT uq_ml_model_type_version UNIQUE (model_type, version_string)
            )
        """))

        conn.execute(text("CREATE INDEX ix_ml_model_version_type_active ON ml_model_versions (model_type, is_active)"))
        conn.execute(text("CREATE INDEX ix_ml_model_version_status      ON ml_model_versions (status)"))
        conn.execute(text("CREATE INDEX ix_ml_model_version_created_at  ON ml_model_versions (created_at)"))

    # ------------------------------------------------------------------
    # ml_ab_tests
    # ------------------------------------------------------------------
    result = conn.execute(text(
        "SELECT 1 FROM information_schema.tables "
        "WHERE table_name = 'ml_ab_tests'"
    )).fetchone()

    if not result:
        conn.execute(text("""
            CREATE TABLE ml_ab_tests (
                id                          SERIAL PRIMARY KEY,
                model_type                  VARCHAR(50)  NOT NULL,
                test_name                   VARCHAR(200) NOT NULL,
                description                 TEXT,
                status                      VARCHAR(20)  NOT NULL DEFAULT 'draft',

                control_version_id          INTEGER NOT NULL REFERENCES ml_model_versions(id),
                treatment_version_id        INTEGER NOT NULL REFERENCES ml_model_versions(id),
                control_split_pct           INTEGER NOT NULL DEFAULT 50,
                treatment_split_pct         INTEGER NOT NULL DEFAULT 50,
                split_rule                  VARCHAR(30) NOT NULL DEFAULT 'random',

                started_at                  TIMESTAMP,
                ended_at                    TIMESTAMP,
                min_sample_size             INTEGER DEFAULT 100,
                primary_metric              VARCHAR(20) NOT NULL DEFAULT 'mae',
                success_criteria            TEXT,

                is_statistically_significant BOOLEAN,
                p_value                      FLOAT,
                control_mean                 FLOAT,
                treatment_mean               FLOAT,
                winner_version_id            INTEGER REFERENCES ml_model_versions(id) ON DELETE SET NULL,

                notes                        TEXT,
                created_at                   TIMESTAMP DEFAULT NOW(),
                updated_at                   TIMESTAMP DEFAULT NOW(),
                created_by_user_id           INTEGER REFERENCES users(id) ON DELETE SET NULL,
                organization_id              VARCHAR(36) REFERENCES organizations(id) ON DELETE SET NULL
            )
        """))

        conn.execute(text("CREATE INDEX ix_ml_ab_test_type_status ON ml_ab_tests (model_type, status)"))
        conn.execute(text("CREATE INDEX ix_ml_ab_test_started_at  ON ml_ab_tests (started_at)"))

    # ------------------------------------------------------------------
    # ml_predictions_log
    # ------------------------------------------------------------------
    result = conn.execute(text(
        "SELECT 1 FROM information_schema.tables "
        "WHERE table_name = 'ml_predictions_log'"
    )).fetchone()

    if not result:
        conn.execute(text("""
            CREATE TABLE ml_predictions_log (
                id                    SERIAL PRIMARY KEY,
                ab_test_id            INTEGER REFERENCES ml_ab_tests(id) ON DELETE SET NULL,
                model_type            VARCHAR(50) NOT NULL,
                model_version_id      INTEGER NOT NULL REFERENCES ml_model_versions(id),
                prediction_timestamp  TIMESTAMP DEFAULT NOW(),

                user_id               INTEGER REFERENCES users(id) ON DELETE SET NULL,
                account_id            VARCHAR(50),
                campaign_id           VARCHAR(50),
                ad_id                 VARCHAR(50),

                prediction_value      FLOAT NOT NULL,
                actual_value          FLOAT,
                residual              FLOAT,

                prediction_input      JSONB
            )
        """))

        conn.execute(text(
            "CREATE INDEX ix_ml_pred_log_abtest_type_ts "
            "ON ml_predictions_log (ab_test_id, model_type, prediction_timestamp)"
        ))
        conn.execute(text(
            "CREATE INDEX ix_ml_pred_log_version_ts "
            "ON ml_predictions_log (model_version_id, prediction_timestamp)"
        ))


def downgrade() -> None:
    op.execute(text("DROP TABLE IF EXISTS ml_predictions_log CASCADE"))
    op.execute(text("DROP TABLE IF EXISTS ml_ab_tests CASCADE"))
    op.execute(text("DROP TABLE IF EXISTS ml_model_versions CASCADE"))
