"""Add ml_video_features table for video creative analysis.

Stores Claude Vision analysis of video thumbnails combined with
video engagement metrics (hook rate, completion rate, thruplay rate)
extracted from meta_ads_insights_daily JSONB fields.

Revision ID: 079_add_ml_video_features
Revises: 078_add_ml_model_versioning_ab_testing
Create Date: 2026-03-12
"""
from alembic import op
from sqlalchemy import text

revision = '079_add_ml_video_features'
down_revision = '078_add_ml_model_versioning_ab_testing'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()

    result = conn.execute(text(
        "SELECT 1 FROM information_schema.tables "
        "WHERE table_name = 'ml_video_features'"
    )).fetchone()

    if not result:
        conn.execute(text("""
            CREATE TABLE ml_video_features (
                id                       SERIAL PRIMARY KEY,
                organization_id          VARCHAR(36)  NOT NULL,
                account_id               VARCHAR(50)  NOT NULL,
                video_id                 VARCHAR(50)  NOT NULL,

                -- Thumbnail visual analysis (same fields as ml_image_features)
                dominant_colors          JSONB,
                color_temperature        VARCHAR(20),
                contrast_level           VARCHAR(20),
                brightness               VARCHAR(20),

                has_people               BOOLEAN      DEFAULT FALSE,
                people_count             INTEGER      DEFAULT 0,
                has_faces                BOOLEAN      DEFAULT FALSE,
                face_count               INTEGER      DEFAULT 0,
                emotions                 JSONB,
                demographics             JSONB,

                has_text_overlay         BOOLEAN      DEFAULT FALSE,
                text_amount              VARCHAR(20),
                text_readability         VARCHAR(20),
                text_content             TEXT,

                main_subject             VARCHAR(100),
                objects_detected         JSONB,
                scene_type               VARCHAR(50),

                thumbnail_style          VARCHAR(50),
                thumbnail_quality        VARCHAR(20),
                mood                     VARCHAR(50),
                visual_complexity        VARCHAR(20),

                layout_type              VARCHAR(50),
                focal_point              VARCHAR(50),
                whitespace_amount        VARCHAR(20),

                has_logo                 BOOLEAN      DEFAULT FALSE,
                logo_position            VARCHAR(50),
                brand_colors_present     BOOLEAN      DEFAULT FALSE,

                -- Video engagement metrics (computed from MetaAdsInsightsDaily JSONB)
                hook_rate                FLOAT,
                midpoint_rate            FLOAT,
                completion_rate          FLOAT,
                thruplay_rate            FLOAT,
                avg_watch_seconds        FLOAT,

                -- Performance metrics
                total_spend              FLOAT,
                total_impressions        BIGINT,
                total_clicks             BIGINT,
                total_leads              INTEGER,
                avg_cpl                  FLOAT,
                avg_ctr                  FLOAT,
                ads_using_video          INTEGER,

                -- Analysis metadata
                raw_analysis             JSONB,
                analysis_model           VARCHAR(50),
                analysis_confidence      FLOAT,
                analyzed_at              TIMESTAMP    DEFAULT NOW(),
                updated_at               TIMESTAMP    DEFAULT NOW(),

                UNIQUE(account_id, video_id)
            )
        """))

        conn.execute(text(
            "CREATE INDEX ix_ml_video_features_org_account "
            "ON ml_video_features(organization_id, account_id)"
        ))
        conn.execute(text(
            "CREATE INDEX ix_ml_video_features_hook_rate "
            "ON ml_video_features(hook_rate) WHERE hook_rate IS NOT NULL"
        ))
        conn.execute(text(
            "CREATE INDEX ix_ml_video_features_completion "
            "ON ml_video_features(completion_rate) WHERE completion_rate IS NOT NULL"
        ))
        conn.execute(text(
            "CREATE INDEX ix_ml_video_features_cpl "
            "ON ml_video_features(avg_cpl) WHERE avg_cpl IS NOT NULL"
        ))


def downgrade() -> None:
    op.execute(text("DROP TABLE IF EXISTS ml_video_features CASCADE"))
