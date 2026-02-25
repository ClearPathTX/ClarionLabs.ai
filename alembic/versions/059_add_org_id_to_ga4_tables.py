"""Add organization_id to GA4 data tables

Adds organization_id (VARCHAR(36), FK -> organizations.id) to 22 GA4-related
tables for multi-tenant data isolation. Updates unique constraints/indexes
to include organization_id for proper tenant-scoped uniqueness.

Tables 1-3 (mapping/config): nullable=True
Tables 4-22 (daily data): nullable=False when table is empty, stays nullable
    if existing data needs backfill first

Revision ID: 059_add_org_id_to_ga4_tables
Revises: 058_merge_all_heads
Create Date: 2026-02-24
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, text

revision = '059_add_org_id_to_ga4_tables'
down_revision = '058_merge_all_heads'
branch_labels = None
depends_on = None

# ─────────────────────────────────────────────────────────────────────
# Table definitions
# ─────────────────────────────────────────────────────────────────────

NULLABLE_TABLES = [
    'ga4_property_mapping',
    'google_ads_customer_accounts',
    'ga4_sync_log',
]

NOT_NULL_TABLES = [
    'ga4_summary_daily',
    'ga4_traffic_daily',
    'ga4_pages_daily',
    'ga4_geo_daily',
    'ga4_devices_daily',
    'ga4_events_daily',
    'ga4_acquisition_daily',
    'ga4_user_types_daily',
    'ga4_hourly_patterns_daily',
    'ga4_google_ads_daily',
    'ga4_site_search_daily',
    'ga4_scroll_depth_daily',
    'ga4_file_downloads_daily',
    'ga4_outbound_clicks_daily',
    'ga4_video_engagement_daily',
    'ga4_landing_pages_extended_daily',
    'ga4_content_groups_daily',
    'ga4_languages_daily',
    'ga4_referrers_daily',
]

ALL_TABLES = NULLABLE_TABLES + NOT_NULL_TABLES

# Composite indexes: table -> (index_name, columns)
COMPOSITE_INDEXES = {
    'ga4_sync_log': ('idx_ga4_sync_log_user_column', ['organization_id', 'sync_date']),
    'ga4_summary_daily': ('idx_ga4_summary_daily_user_column', ['organization_id', 'date']),
    'ga4_traffic_daily': ('idx_ga4_traffic_daily_user_column', ['organization_id', 'date']),
    'ga4_pages_daily': ('idx_ga4_pages_daily_user_column', ['organization_id', 'date']),
    'ga4_geo_daily': ('idx_ga4_geo_daily_user_column', ['organization_id', 'date']),
    'ga4_devices_daily': ('idx_ga4_devices_daily_user_column', ['organization_id', 'date']),
    'ga4_events_daily': ('idx_ga4_events_daily_user_column', ['organization_id', 'date']),
    'ga4_acquisition_daily': ('idx_ga4_acquisition_daily_user_column', ['organization_id', 'date']),
    'ga4_user_types_daily': ('idx_ga4_user_types_daily_user_column', ['organization_id', 'date']),
    'ga4_hourly_patterns_daily': ('idx_ga4_hourly_patterns_daily_user_column', ['organization_id', 'date']),
    'ga4_google_ads_daily': ('idx_ga4_google_ads_daily_user_column', ['organization_id', 'date']),
    'ga4_site_search_daily': ('idx_ga4_site_search_daily_user_column', ['organization_id', 'date']),
    'ga4_scroll_depth_daily': ('idx_ga4_scroll_depth_daily_user_column', ['organization_id', 'date']),
    'ga4_file_downloads_daily': ('idx_ga4_file_downloads_daily_user_column', ['organization_id', 'date']),
    'ga4_outbound_clicks_daily': ('idx_ga4_outbound_clicks_daily_user_column', ['organization_id', 'date']),
    'ga4_video_engagement_daily': ('idx_ga4_video_engagement_daily_user_column', ['organization_id', 'date']),
    'ga4_landing_pages_extended_daily': ('idx_ga4_landing_pages_extended_daily_user_column', ['organization_id', 'date']),
    'ga4_content_groups_daily': ('idx_ga4_content_groups_daily_user_column', ['organization_id', 'date']),
    'ga4_languages_daily': ('idx_ga4_languages_daily_user_column', ['organization_id', 'date']),
    'ga4_referrers_daily': ('idx_ga4_referrers_daily_user_column', ['organization_id', 'date']),
}

# UniqueConstraints (tables using SQLAlchemy UniqueConstraint)
# table -> (constraint_name, columns_with_org_id)
UNIQUE_CONSTRAINTS = {
    'ga4_summary_daily': (
        'uk_summary_property_date',
        ['property_mapping_id', 'date', 'organization_id']
    ),
    'ga4_traffic_daily': (
        'uk_traffic_property_date_source_detail',
        ['property_mapping_id', 'date', 'session_default_channel',
         'session_source', 'session_medium', 'session_campaign', 'organization_id']
    ),
    'ga4_pages_daily': (
        'uk_pages_property_date_path',
        ['property_mapping_id', 'date', 'page_path', 'organization_id']
    ),
    'ga4_geo_daily': (
        'uk_geo_property_date_location',
        ['property_mapping_id', 'organization_id', 'date', 'country', 'region', 'city']
    ),
    'ga4_devices_daily': (
        'uk_devices_property_date_device',
        ['property_mapping_id', 'organization_id', 'date', 'device_category',
         'browser', 'operating_system']
    ),
    'ga4_events_daily': (
        'uk_events_property_date_event_key',
        ['property_mapping_id', 'organization_id', 'date', 'is_key_event', 'event_name']
    ),
    'ga4_acquisition_daily': (
        'uk_acquisition_property_date_source_detail',
        ['property_mapping_id', 'organization_id', 'date', 'first_user_source',
         'first_user_medium', 'first_user_campaign']
    ),
    'ga4_user_types_daily': (
        'uk_usertypes_property_date_type',
        ['property_mapping_id', 'organization_id', 'date', 'new_vs_returning']
    ),
    'ga4_hourly_patterns_daily': (
        'uk_hourly_property_date_hour',
        ['property_mapping_id', 'organization_id', 'date', 'hour', 'day_of_week_name']
    ),
    'ga4_site_search_daily': (
        'uk_sitesearch_property_date_term',
        ['property_mapping_id', 'organization_id', 'date', 'search_term']
    ),
    'ga4_content_groups_daily': (
        'uk_content_property_date_group',
        ['property_mapping_id', 'organization_id', 'date', 'content_group', 'content_type']
    ),
    'ga4_languages_daily': (
        'uk_lang_property_date_code',
        ['property_mapping_id', 'date', 'organization_id', 'language_code']
    ),
}

# Unique indexes using raw SQL (need postgresql_ops)
# table -> {name, create_sql}
UNIQUE_INDEXES_SQL = {
    'ga4_google_ads_daily': {
        'name': 'idx_gads_unique',
        'create': (
            "CREATE UNIQUE INDEX idx_gads_unique ON ga4_google_ads_daily "
            "(property_mapping_id, organization_id, date, google_ads_campaign_id, "
            "google_ads_ad_group_id, google_ads_keyword_text)"
        ),
        'create_old': (
            "CREATE UNIQUE INDEX idx_gads_unique ON ga4_google_ads_daily "
            "(property_mapping_id, date, google_ads_campaign_id, "
            "google_ads_ad_group_id, google_ads_keyword_text)"
        ),
    },
    'ga4_scroll_depth_daily': {
        'name': 'idx_scroll_unique',
        'create': (
            "CREATE UNIQUE INDEX idx_scroll_unique ON ga4_scroll_depth_daily "
            "(property_mapping_id, organization_id, date, "
            "page_path text_pattern_ops, percent_scrolled)"
        ),
        'create_old': (
            "CREATE UNIQUE INDEX idx_scroll_unique ON ga4_scroll_depth_daily "
            "(property_mapping_id, date, page_path text_pattern_ops, percent_scrolled)"
        ),
    },
    'ga4_file_downloads_daily': {
        'name': 'idx_downloads_unique',
        'create': (
            "CREATE UNIQUE INDEX idx_downloads_unique ON ga4_file_downloads_daily "
            "(property_mapping_id, organization_id, date, "
            "file_name text_pattern_ops, page_path text_pattern_ops)"
        ),
        'create_old': (
            "CREATE UNIQUE INDEX idx_downloads_unique ON ga4_file_downloads_daily "
            "(property_mapping_id, date, file_name text_pattern_ops, "
            "page_path text_pattern_ops)"
        ),
    },
    'ga4_outbound_clicks_daily': {
        'name': 'idx_outbound_unique',
        'create': (
            "CREATE UNIQUE INDEX idx_outbound_unique ON ga4_outbound_clicks_daily "
            "(property_mapping_id, organization_id, date, "
            "link_domain, page_path text_pattern_ops)"
        ),
        'create_old': (
            "CREATE UNIQUE INDEX idx_outbound_unique ON ga4_outbound_clicks_daily "
            "(property_mapping_id, date, link_domain, page_path text_pattern_ops)"
        ),
    },
    'ga4_video_engagement_daily': {
        'name': 'idx_video_unique',
        'create': (
            "CREATE UNIQUE INDEX idx_video_unique ON ga4_video_engagement_daily "
            "(property_mapping_id, organization_id, date, "
            "video_title text_pattern_ops, page_path text_pattern_ops)"
        ),
        'create_old': (
            "CREATE UNIQUE INDEX idx_video_unique ON ga4_video_engagement_daily "
            "(property_mapping_id, date, video_title text_pattern_ops, "
            "page_path text_pattern_ops)"
        ),
    },
    'ga4_landing_pages_extended_daily': {
        'name': 'idx_landing_unique',
        'create': (
            "CREATE UNIQUE INDEX idx_landing_unique ON ga4_landing_pages_extended_daily "
            "(property_mapping_id, date, landing_page text_pattern_ops, "
            "page_referrer text_pattern_ops, organization_id)"
        ),
        'create_old': (
            "CREATE UNIQUE INDEX idx_landing_unique ON ga4_landing_pages_extended_daily "
            "(property_mapping_id, date, landing_page text_pattern_ops, "
            "page_referrer text_pattern_ops)"
        ),
    },
    'ga4_referrers_daily': {
        'name': 'idx_referrers_unique',
        'create': (
            "CREATE UNIQUE INDEX idx_referrers_unique ON ga4_referrers_daily "
            "(property_mapping_id, organization_id, date, "
            "page_referrer text_pattern_ops)"
        ),
        'create_old': (
            "CREATE UNIQUE INDEX idx_referrers_unique ON ga4_referrers_daily "
            "(property_mapping_id, date, page_referrer text_pattern_ops)"
        ),
    },
}


def upgrade() -> None:
    conn = op.get_bind()
    insp = inspect(conn)
    existing_tables = set(insp.get_table_names())

    # ── Snapshot initial state ───────────────────────────────────────
    state = {}
    for table in ALL_TABLES:
        if table not in existing_tables:
            continue
        cols = {}
        for c in insp.get_columns(table):
            cols[c['name']] = c.get('nullable', True)
        fk_cols = set()
        for fk in insp.get_foreign_keys(table):
            fk_cols.update(fk['constrained_columns'])
        indexes = {i['name']: set(i['column_names']) for i in insp.get_indexes(table)}
        ucs = {c['name']: set(c['column_names'])
               for c in insp.get_unique_constraints(table)}
        state[table] = {
            'cols': cols,
            'fk_cols': fk_cols,
            'indexes': indexes,
            'ucs': ucs,
        }

    # ── Step 1: Add organization_id column ───────────────────────────
    for table in ALL_TABLES:
        if table not in state:
            continue
        if 'organization_id' in state[table]['cols']:
            continue
        op.add_column(table, sa.Column('organization_id', sa.String(36), nullable=True))

    # ── Step 2: Add FK constraints ───────────────────────────────────
    for table in ALL_TABLES:
        if table not in state:
            continue
        if 'organization_id' in state[table]['fk_cols']:
            continue
        op.create_foreign_key(
            f'{table}_organization_id_fkey',
            table, 'organizations',
            ['organization_id'], ['id']
        )

    # ── Step 3: Add single-column indexes on organization_id ─────────
    for table in ALL_TABLES:
        if table not in state:
            continue
        idx_name = f'ix_{table}_organization_id'
        if idx_name in state[table].get('indexes', {}):
            continue
        op.create_index(idx_name, table, ['organization_id'])

    # ── Step 4: Add composite indexes (organization_id, date) ────────
    for table, (idx_name, cols) in COMPOSITE_INDEXES.items():
        if table not in state:
            continue
        existing_idx = state[table]['indexes'].get(idx_name)
        if existing_idx is not None:
            if 'organization_id' in existing_idx:
                continue  # Already has org_id
            op.drop_index(idx_name, table_name=table)
        op.create_index(idx_name, table, cols)

    # ── Step 5: Update UniqueConstraints ─────────────────────────────
    for table, (uc_name, cols) in UNIQUE_CONSTRAINTS.items():
        if table not in state:
            continue
        existing_uc = state[table]['ucs'].get(uc_name)
        if existing_uc is not None:
            if 'organization_id' in existing_uc:
                continue  # Already has org_id
            op.drop_constraint(uc_name, table, type_='unique')
        op.create_unique_constraint(uc_name, table, cols)

    # ── Step 6: Update unique indexes (raw SQL for postgresql_ops) ───
    for table, info in UNIQUE_INDEXES_SQL.items():
        if table not in state:
            continue
        idx_name = info['name']
        existing_idx = state[table]['indexes'].get(idx_name)
        if existing_idx is not None:
            if 'organization_id' in existing_idx:
                continue  # Already has org_id
            op.drop_index(idx_name, table_name=table)
        op.execute(text(info['create']))

    # ── Step 7: Set NOT NULL on daily tables where possible ──────────
    for table in NOT_NULL_TABLES:
        if table not in state:
            continue
        # Check if already NOT NULL from initial snapshot
        if 'organization_id' in state[table]['cols']:
            if not state[table]['cols']['organization_id']:
                continue  # nullable=False means already NOT NULL
        # Check if any NULLs exist (safe for empty tables)
        null_count = conn.execute(
            text(f'SELECT COUNT(*) FROM "{table}" WHERE organization_id IS NULL')
        ).scalar()
        if null_count == 0:
            op.alter_column(table, 'organization_id', nullable=False)


def downgrade() -> None:
    conn = op.get_bind()
    insp = inspect(conn)
    existing_tables = set(insp.get_table_names())

    def col_exists(table, col):
        return col in {c['name'] for c in insp.get_columns(table)}

    def idx_exists(table, name):
        return name in {i['name'] for i in insp.get_indexes(table)}

    def uc_exists(table, name):
        return name in {c['name'] for c in insp.get_unique_constraints(table)}

    def get_fk_name(table):
        for fk in insp.get_foreign_keys(table):
            if 'organization_id' in fk['constrained_columns']:
                return fk['name']
        return None

    # ── Drop unique indexes and recreate without org_id ──────────────
    for table, info in UNIQUE_INDEXES_SQL.items():
        if table not in existing_tables:
            continue
        if idx_exists(table, info['name']):
            op.drop_index(info['name'], table_name=table)
        if info.get('create_old'):
            op.execute(text(info['create_old']))

    # ── Drop unique constraints and recreate without org_id ──────────
    for table, (uc_name, cols) in UNIQUE_CONSTRAINTS.items():
        if table not in existing_tables:
            continue
        if uc_exists(table, uc_name):
            op.drop_constraint(uc_name, table, type_='unique')
        old_cols = [c for c in cols if c != 'organization_id']
        op.create_unique_constraint(uc_name, table, old_cols)

    # ── Drop composite indexes ───────────────────────────────────────
    for table, (idx_name, _) in COMPOSITE_INDEXES.items():
        if table not in existing_tables:
            continue
        if idx_exists(table, idx_name):
            op.drop_index(idx_name, table_name=table)

    # ── Drop column indexes, FK constraints, and column ──────────────
    for table in ALL_TABLES:
        if table not in existing_tables:
            continue
        if not col_exists(table, 'organization_id'):
            continue

        # Drop column index
        idx_name = f'ix_{table}_organization_id'
        if idx_exists(table, idx_name):
            op.drop_index(idx_name, table_name=table)

        # Drop FK constraint
        fk_name = get_fk_name(table)
        if fk_name:
            op.drop_constraint(fk_name, table, type_='foreignkey')

        # Drop column
        op.drop_column(table, 'organization_id')
