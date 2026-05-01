"""Add crm_import_jobs table for persistent import job tracking.

Revision ID: 156_add_crm_import_jobs
Revises: 155_email_bounce_handling
"""

from alembic import op
import sqlalchemy as sa

revision = '156_add_crm_import_jobs'
down_revision = '155_email_bounce_handling'
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_tables = inspector.get_table_names()

    if 'crm_import_jobs' not in existing_tables:
        op.create_table(
            'crm_import_jobs',
            sa.Column('id', sa.String(36), primary_key=True),
            sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False),
            sa.Column('created_by_user_id', sa.Integer, sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
            sa.Column('status', sa.String(20), nullable=False, server_default='queued'),
            sa.Column('current_object', sa.String(50), nullable=True),
            sa.Column('rows_processed', sa.Integer, server_default='0'),
            sa.Column('rows_total', sa.Integer, server_default='0'),
            sa.Column('objects_completed', sa.JSON, nullable=True),
            sa.Column('error_message', sa.Text, nullable=True),
            sa.Column('results', sa.JSON, nullable=True),
            sa.Column('source_crm', sa.String(50), nullable=True),
            sa.Column('original_filename', sa.String(500), nullable=True),
            sa.Column('started_at', sa.DateTime, nullable=True),
            sa.Column('completed_at', sa.DateTime, nullable=True),
            sa.Column('created_at', sa.DateTime, nullable=False, server_default=sa.func.now()),
        )
        op.create_index('ix_crm_import_jobs_org_created', 'crm_import_jobs', ['organization_id', 'created_at'])
        op.create_index('ix_crm_import_jobs_status', 'crm_import_jobs', ['status'])
        op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON crm_import_jobs TO app_user")


def downgrade():
    op.drop_index('ix_crm_import_jobs_status', table_name='crm_import_jobs')
    op.drop_index('ix_crm_import_jobs_org_created', table_name='crm_import_jobs')
    op.drop_table('crm_import_jobs')
