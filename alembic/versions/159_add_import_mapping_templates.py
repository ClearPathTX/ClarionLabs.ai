"""Add crm_import_mapping_templates table — saved field mapping configs for Import Wizard.

Revision ID: 159_add_import_mapping_templates
Revises: 158_add_crm_opportunities
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = '159_add_import_mapping_templates'
down_revision = '158_add_crm_opportunities'
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_tables = inspector.get_table_names()

    if 'crm_import_mapping_templates' not in existing_tables:
        op.create_table(
            'crm_import_mapping_templates',
            sa.Column('id', sa.String(36), primary_key=True),
            sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False),
            sa.Column('name', sa.String(255), nullable=False),
            sa.Column('source_crm', sa.String(50), nullable=True),
            sa.Column('mappings', JSONB, nullable=False, server_default='{}'),
            sa.Column('created_by_user_id', sa.Integer,
                      sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
            sa.Column('created_at', sa.DateTime, nullable=False, server_default=sa.func.now()),
            sa.Column('updated_at', sa.DateTime, nullable=True),
        )

        op.create_unique_constraint(
            'uq_crm_import_template_org_name',
            'crm_import_mapping_templates',
            ['organization_id', 'name'],
        )
        op.create_index('ix_crm_import_templates_org_id', 'crm_import_mapping_templates', ['organization_id'])

        op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON crm_import_mapping_templates TO app_user")


def downgrade():
    op.drop_index('ix_crm_import_templates_org_id', table_name='crm_import_mapping_templates')
    op.drop_constraint('uq_crm_import_template_org_name', 'crm_import_mapping_templates', type_='unique')
    op.drop_table('crm_import_mapping_templates')
