"""Widen free-text Meta fields from VARCHAR(255) to TEXT.

Revision ID: 216_widen_meta_free_text_columns
Revises: ('214_ben_is_aso', '215_schedule_rotation_engine')

Meta's generative-AI image/creative tools auto-generate names that
routinely exceed 255 chars (e.g. Image Expansion / Uncrop produces
names like
"tree/uncrop_output_images/.../GLQ_..._RATIO_3_4_..._supercrop_withpadding_ok.png_RATIO_9_16_..._colorpatch.png"
at ~280 chars). One such row aborts the whole sync_images_metadata
INSERT transaction and breaks the entire structure -> insights chain
for the affected org (observed on Golden Road Recovery 2026-05-22).

Widening every "free-text name Meta returns" column proactively rather
than waiting for each one to hit the same wall. Status/enum-like
VARCHAR columns intentionally left alone.

Also serves as the merge node reuniting the parallel 214 / 215 heads.
"""

from alembic import op
import sqlalchemy as sa


revision = "216_widen_meta_free_text_columns"
down_revision = ("214_ben_is_aso", "215_schedule_rotation_engine")
branch_labels = None
depends_on = None


# (table, column) pairs to widen to TEXT.
_WIDEN: list[tuple[str, str]] = [
    ("meta_ads_campaigns", "name"),
    ("meta_ads_ad_sets", "name"),
    ("meta_ads_ads", "name"),
    ("meta_ads_creatives", "name"),
    ("meta_ads_creatives", "link_destination_display_url"),
    ("meta_ads_images", "name"),
    ("meta_ads_videos", "title"),
]


def upgrade() -> None:
    bind = op.get_bind()
    # ALTER COLUMN TYPE is a no-op on SQLite (used by tests) and there is
    # no length constraint there to widen anyway. Skip cleanly.
    if bind.dialect.name == "sqlite":
        return

    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    for table, column in _WIDEN:
        if table not in existing_tables:
            continue
        columns = {c["name"] for c in inspector.get_columns(table)}
        if column not in columns:
            continue
        op.alter_column(
            table,
            column,
            existing_type=sa.String(length=255),
            type_=sa.Text(),
            existing_nullable=True,
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        return

    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    # Narrowing TEXT -> VARCHAR(255) will fail if any row already exceeds
    # 255 chars (which is exactly why we widened). USING substr() truncates
    # so downgrade succeeds; data loss is acceptable on a manual rollback.
    for table, column in reversed(_WIDEN):
        if table not in existing_tables:
            continue
        columns = {c["name"] for c in inspector.get_columns(table)}
        if column not in columns:
            continue
        op.execute(
            f'ALTER TABLE {table} '
            f'ALTER COLUMN {column} TYPE VARCHAR(255) '
            f'USING substr({column}, 1, 255)'
        )
