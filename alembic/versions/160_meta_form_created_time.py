"""Add meta_created_time column to meta_lead_forms.

Captures Meta's own `created_time` on the leadgen form (from Graph API),
distinct from our DB-row created_at. Populated by the discovery task on
the next hourly run; nullable until then.

Revision ID: 160_meta_form_created_time
Revises: 159_add_import_mapping_templates
"""

from alembic import op
import sqlalchemy as sa

revision = '160_meta_form_created_time'
down_revision = '159_add_import_mapping_templates'
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_cols = {c['name'] for c in inspector.get_columns('meta_lead_forms')}

    if 'meta_created_time' not in existing_cols:
        op.add_column(
            'meta_lead_forms',
            sa.Column('meta_created_time', sa.DateTime, nullable=True),
        )

    existing_indexes = {ix['name'] for ix in inspector.get_indexes('meta_lead_forms')}
    # Sortable index for the per-form lists in the UI (org + meta_created_time).
    # Smaller index than scanning the table; org filter is always present.
    if 'ix_meta_lead_forms_org_meta_created' not in existing_indexes:
        op.create_index(
            'ix_meta_lead_forms_org_meta_created',
            'meta_lead_forms',
            ['organization_id', 'meta_created_time'],
        )


def downgrade():
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_indexes = {ix['name'] for ix in inspector.get_indexes('meta_lead_forms')}
    existing_cols = {c['name'] for c in inspector.get_columns('meta_lead_forms')}

    if 'ix_meta_lead_forms_org_meta_created' in existing_indexes:
        op.drop_index('ix_meta_lead_forms_org_meta_created', table_name='meta_lead_forms')
    if 'meta_created_time' in existing_cols:
        op.drop_column('meta_lead_forms', 'meta_created_time')
