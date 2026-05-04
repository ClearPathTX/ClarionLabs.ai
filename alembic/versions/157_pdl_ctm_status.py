"""Add per-lead CTM forwarding status columns to power_dialer_leads.

Revision ID: 157_pdl_ctm_status
Revises: 156_add_crm_import_jobs
"""

from alembic import op
import sqlalchemy as sa

revision = '157_pdl_ctm_status'
down_revision = '156_add_crm_import_jobs'
branch_labels = None
depends_on = None


_NEW_COLUMNS = (
    ('ctm_forward_status', sa.Column('ctm_forward_status', sa.String(20), nullable=True)),
    ('ctm_forwarded_at', sa.Column('ctm_forwarded_at', sa.DateTime(timezone=True), nullable=True)),
    ('ctm_last_error', sa.Column('ctm_last_error', sa.String(2000), nullable=True)),
    ('ctm_last_status_code', sa.Column('ctm_last_status_code', sa.Integer, nullable=True)),
    ('ctm_attempt_count', sa.Column('ctm_attempt_count', sa.Integer, nullable=False, server_default='0')),
    ('ctm_last_attempt_at', sa.Column('ctm_last_attempt_at', sa.DateTime(timezone=True), nullable=True)),
)


def upgrade():
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_cols = {c['name'] for c in inspector.get_columns('power_dialer_leads')}
    existing_indexes = {ix['name'] for ix in inspector.get_indexes('power_dialer_leads')}

    for name, column in _NEW_COLUMNS:
        if name not in existing_cols:
            op.add_column('power_dialer_leads', column)

    if 'ix_pdl_form_status_created' not in existing_indexes:
        op.create_index(
            'ix_pdl_form_status_created',
            'power_dialer_leads',
            ['organization_id', 'form_id', 'ctm_forward_status', 'created_at'],
        )

    if 'ix_pdl_form_forwarded_at' not in existing_indexes:
        op.create_index(
            'ix_pdl_form_forwarded_at',
            'power_dialer_leads',
            ['form_id', 'ctm_forwarded_at'],
        )


def downgrade():
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_indexes = {ix['name'] for ix in inspector.get_indexes('power_dialer_leads')}
    existing_cols = {c['name'] for c in inspector.get_columns('power_dialer_leads')}

    for name in ('ix_pdl_form_forwarded_at', 'ix_pdl_form_status_created'):
        if name in existing_indexes:
            op.drop_index(name, table_name='power_dialer_leads')

    for name, _ in reversed(_NEW_COLUMNS):
        if name in existing_cols:
            op.drop_column('power_dialer_leads', name)
