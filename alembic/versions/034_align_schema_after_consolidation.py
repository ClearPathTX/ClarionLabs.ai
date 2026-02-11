"""Align schema after database consolidation

Revision ID: 034_align_schema
Revises: 033_add_organization_models
Create Date: 2026-02-09

Fixes schema mismatches discovered during consolidation testing:
1. ben_eligibility_checks.assigned_to: VARCHAR(36) → INTEGER (FK to users.id)
2. ben_check_notes.user_id: VARCHAR(36) → INTEGER (FK to users.id)
3. Duplicate index cleanup on dialer_call_attempts

These columns previously held UUID strings but since users.id is Integer,
the FK constraints could never be enforced. Converting to Integer and adding
proper FK constraints now that everything is in one database.

Existing data in these columns will be set to NULL during conversion since
VARCHAR UUIDs cannot be cast to Integer. This is acceptable because:
- assigned_to is rarely populated (workflow feature not yet live)
- ben_check_notes.user_id is rarely populated (team notes feature not yet live)
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, text

revision = '034_align_schema'
down_revision = '033_add_organization_models'
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = set(inspector.get_table_names())

    # ========================================================================
    # 1. Fix ben_eligibility_checks.assigned_to: VARCHAR(36) → INTEGER
    # ========================================================================
    if 'ben_eligibility_checks' in existing_tables:
        columns = {c['name']: c for c in inspector.get_columns('ben_eligibility_checks')}
        if 'assigned_to' in columns:
            col_type = str(columns['assigned_to']['type'])
            if 'VARCHAR' in col_type or 'TEXT' in col_type:
                print("  Fixing ben_eligibility_checks.assigned_to: VARCHAR → INTEGER")

                # Drop existing FK constraint if any
                fks = inspector.get_foreign_keys('ben_eligibility_checks')
                for fk in fks:
                    if 'assigned_to' in fk.get('constrained_columns', []):
                        op.drop_constraint(fk['name'], 'ben_eligibility_checks', type_='foreignkey')

                # Drop existing index if any
                indexes = inspector.get_indexes('ben_eligibility_checks')
                for idx in indexes:
                    if idx['column_names'] == ['assigned_to']:
                        op.drop_index(idx['name'], table_name='ben_eligibility_checks')

                # Convert column type (NULL out any existing string data)
                op.execute(text(
                    "ALTER TABLE ben_eligibility_checks "
                    "ALTER COLUMN assigned_to DROP DEFAULT"
                ))
                op.execute(text(
                    "UPDATE ben_eligibility_checks SET assigned_to = NULL "
                    "WHERE assigned_to IS NOT NULL"
                ))
                op.execute(text(
                    "ALTER TABLE ben_eligibility_checks "
                    "ALTER COLUMN assigned_to TYPE INTEGER USING assigned_to::INTEGER"
                ))

                # Add FK constraint
                op.create_foreign_key(
                    'fk_ben_eligibility_checks_assigned_to',
                    'ben_eligibility_checks', 'users',
                    ['assigned_to'], ['id'],
                    ondelete='SET NULL'
                )

                # Re-add index
                op.create_index(
                    'ix_ben_eligibility_checks_assigned_to',
                    'ben_eligibility_checks', ['assigned_to']
                )
            else:
                print("  ben_eligibility_checks.assigned_to already INTEGER — skipping")

    # ========================================================================
    # 2. Fix ben_check_notes.user_id: VARCHAR(36) → INTEGER
    # ========================================================================
    if 'ben_check_notes' in existing_tables:
        columns = {c['name']: c for c in inspector.get_columns('ben_check_notes')}
        if 'user_id' in columns:
            col_type = str(columns['user_id']['type'])
            if 'VARCHAR' in col_type or 'TEXT' in col_type:
                print("  Fixing ben_check_notes.user_id: VARCHAR → INTEGER")

                # Drop existing FK constraint if any
                fks = inspector.get_foreign_keys('ben_check_notes')
                for fk in fks:
                    if 'user_id' in fk.get('constrained_columns', []):
                        op.drop_constraint(fk['name'], 'ben_check_notes', type_='foreignkey')

                # Drop existing index if any
                indexes = inspector.get_indexes('ben_check_notes')
                for idx in indexes:
                    if idx['column_names'] == ['user_id']:
                        op.drop_index(idx['name'], table_name='ben_check_notes')

                # Convert column type
                op.execute(text(
                    "UPDATE ben_check_notes SET user_id = NULL "
                    "WHERE user_id IS NOT NULL"
                ))
                op.execute(text(
                    "ALTER TABLE ben_check_notes "
                    "ALTER COLUMN user_id TYPE INTEGER USING user_id::INTEGER"
                ))

                # Add FK constraint
                op.create_foreign_key(
                    'fk_ben_check_notes_user_id',
                    'ben_check_notes', 'users',
                    ['user_id'], ['id'],
                    ondelete='SET NULL'
                )

                # Re-add index
                op.create_index(
                    'ix_ben_check_notes_user_id',
                    'ben_check_notes', ['user_id']
                )
            else:
                print("  ben_check_notes.user_id already INTEGER — skipping")

    # ========================================================================
    # 3. Rename conflicting composite indexes on dialer_call_attempts
    # ========================================================================
    if 'dialer_call_attempts' in existing_tables:
        indexes = {idx['name']: idx for idx in inspector.get_indexes('dialer_call_attempts')}

        # Map of old names → new names for composite indexes
        # Only rename if old name exists AND new name doesn't
        renames = {
            'ix_dialer_call_attempts_rep_date': 'ix_dca_rep_started',
            'ix_dialer_call_attempts_outcome': 'ix_dca_outcome_started',
            'ix_dialer_call_attempts_status_outcome': 'ix_dca_status_outcome',
            'ix_dialer_call_attempts_rep_status': 'ix_dca_rep_status_started',
            'ix_dialer_call_attempts_rep_outcome': 'ix_dca_rep_outcome_started',
            'ix_dialer_call_attempts_facility_date': 'ix_dca_facility_started',
            'ix_dialer_call_attempts_lead_date': 'ix_dca_lead_started',
        }

        # Column definitions for recreating indexes
        index_columns = {
            'ix_dca_rep_started': ['rep_id', 'started_at'],
            'ix_dca_outcome_started': ['outcome', 'started_at'],
            'ix_dca_status_outcome': ['status', 'outcome'],
            'ix_dca_rep_status_started': ['rep_id', 'status', 'started_at'],
            'ix_dca_rep_outcome_started': ['rep_id', 'outcome', 'started_at'],
            'ix_dca_facility_started': ['facility_name', 'started_at'],
            'ix_dca_lead_started': ['lead_id', 'started_at'],
        }

        for old_name, new_name in renames.items():
            if old_name in indexes and new_name not in indexes:
                print(f"  Renaming index {old_name} → {new_name}")
                op.drop_index(old_name, table_name='dialer_call_attempts')
                op.create_index(
                    new_name, 'dialer_call_attempts',
                    index_columns[new_name]
                )

        # Also drop the duplicate ended_at index if both exist
        # (column-level index=True creates ix_dialer_call_attempts_ended_at,
        #  and __table_args__ previously had a duplicate)
        if 'ix_dialer_call_attempts_ended_at' in indexes:
            # Check if this is the composite vs column-level index
            # Column-level should be single-column, composite would be multi-column
            idx = indexes['ix_dialer_call_attempts_ended_at']
            if len(idx['column_names']) == 1:
                # This is the column-level index, keep it
                pass
            else:
                # This is the duplicate, drop it
                print("  Dropping duplicate ix_dialer_call_attempts_ended_at")
                op.drop_index('ix_dialer_call_attempts_ended_at', table_name='dialer_call_attempts')


def downgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = set(inspector.get_table_names())

    # Reverse index renames
    if 'dialer_call_attempts' in existing_tables:
        indexes = {idx['name']: idx for idx in inspector.get_indexes('dialer_call_attempts')}

        renames_reverse = {
            'ix_dca_rep_started': ('ix_dialer_call_attempts_rep_date', ['rep_id', 'started_at']),
            'ix_dca_outcome_started': ('ix_dialer_call_attempts_outcome', ['outcome', 'started_at']),
            'ix_dca_status_outcome': ('ix_dialer_call_attempts_status_outcome', ['status', 'outcome']),
            'ix_dca_rep_status_started': ('ix_dialer_call_attempts_rep_status', ['rep_id', 'status', 'started_at']),
            'ix_dca_rep_outcome_started': ('ix_dialer_call_attempts_rep_outcome', ['rep_id', 'outcome', 'started_at']),
            'ix_dca_facility_started': ('ix_dialer_call_attempts_facility_date', ['facility_name', 'started_at']),
            'ix_dca_lead_started': ('ix_dialer_call_attempts_lead_date', ['lead_id', 'started_at']),
        }

        for new_name, (old_name, cols) in renames_reverse.items():
            if new_name in indexes:
                op.drop_index(new_name, table_name='dialer_call_attempts')
                op.create_index(old_name, 'dialer_call_attempts', cols)

    # Note: We don't reverse the VARCHAR→INTEGER conversions because
    # the original data was NULLed out. Manual intervention needed for full rollback.
