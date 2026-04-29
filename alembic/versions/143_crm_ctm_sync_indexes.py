"""CTM sync indexes + VOB queue indexes + VOB file attachment column.

- Composite index on (contact_phone_hash, organization_id) for fast CTM dedup
- Composite index on (organization_id, status, created_at) for VOB queue queries
- Add vob_record_id column to crm_lead_files for VOB-specific file attachments

Revision ID: 143_crm_ctm_sync_indexes
Revises: 142_crm_lead_insurance
"""

from alembic import op
import sqlalchemy as sa

revision = '143_crm_ctm_sync_indexes'
down_revision = '142_crm_lead_insurance'
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    inspector = sa.inspect(conn)

    # Index for CTM lead sync phone dedup
    conn.execute(sa.text(
        "CREATE INDEX IF NOT EXISTS ix_crm_enhancement_phone_hash_org "
        "ON crm_enhancement (contact_phone_hash, organization_id)"
    ))

    # Index for VOB queue dashboard queries
    conn.execute(sa.text(
        "CREATE INDEX IF NOT EXISTS ix_crm_vob_records_org_status "
        "ON crm_vob_records (organization_id, status, created_at)"
    ))

    # Add vob_record_id column to crm_lead_files for VOB-level file attachments
    if 'crm_lead_files' in inspector.get_table_names():
        existing_cols = [c['name'] for c in inspector.get_columns('crm_lead_files')]
        if 'vob_record_id' not in existing_cols:
            op.add_column('crm_lead_files', sa.Column(
                'vob_record_id', sa.String(36),
                sa.ForeignKey('crm_vob_records.id', ondelete='CASCADE'),
                nullable=True,
            ))
            conn.execute(sa.text(
                "CREATE INDEX IF NOT EXISTS ix_crm_lead_files_vob "
                "ON crm_lead_files (vob_record_id)"
            ))


def downgrade():
    conn = op.get_bind()
    inspector = sa.inspect(conn)

    conn.execute(sa.text("DROP INDEX IF EXISTS ix_crm_enhancement_phone_hash_org"))
    conn.execute(sa.text("DROP INDEX IF EXISTS ix_crm_vob_records_org_status"))
    conn.execute(sa.text("DROP INDEX IF EXISTS ix_crm_lead_files_vob"))

    if 'crm_lead_files' in inspector.get_table_names():
        existing_cols = [c['name'] for c in inspector.get_columns('crm_lead_files')]
        if 'vob_record_id' in existing_cols:
            op.drop_column('crm_lead_files', 'vob_record_id')
