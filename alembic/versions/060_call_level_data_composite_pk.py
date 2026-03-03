"""Change call_level_data primary key to composite (call_id, organization_id)

Allows multiple organizations to sync the same CTM account by using a
composite primary key instead of just call_id.

Revision ID: 060_call_level_data_composite_pk
Revises: 059_add_org_id_to_ga4_tables
Create Date: 2026-02-26
"""
from alembic import op
from sqlalchemy import inspect, text

revision = '060_call_level_data_composite_pk'
down_revision = '059_add_org_id_to_ga4_tables'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    insp = inspect(conn)

    if 'call_level_data' not in insp.get_table_names():
        return

    # Check current PK columns
    pk = insp.get_pk_constraint('call_level_data')
    pk_cols = set(pk.get('constrained_columns', []))

    if pk_cols == {'call_id', 'organization_id'}:
        return  # Already composite

    # Drop existing single-column PK
    op.drop_constraint('call_level_data_pkey', 'call_level_data', type_='primary')

    # Add composite PK
    op.create_primary_key(
        'call_level_data_pkey',
        'call_level_data',
        ['call_id', 'organization_id']
    )


def downgrade() -> None:
    conn = op.get_bind()
    insp = inspect(conn)

    if 'call_level_data' not in insp.get_table_names():
        return

    pk = insp.get_pk_constraint('call_level_data')
    pk_cols = set(pk.get('constrained_columns', []))

    if pk_cols == {'call_id'}:
        return  # Already single-column

    # Drop composite PK
    op.drop_constraint('call_level_data_pkey', 'call_level_data', type_='primary')

    # Restore single-column PK
    op.create_primary_key(
        'call_level_data_pkey',
        'call_level_data',
        ['call_id']
    )
