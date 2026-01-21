"""Add facilities and facility_reps tables

Revision ID: 020_add_facilities_tables
Revises: 019_add_facility_transfer_number
Create Date: 2026-01-16

Creates the modern facility management tables:
- facilities: Master facility entities with NPI and transfer numbers
- facility_reps: Junction table linking reps to facilities
"""
from alembic import op
import sqlalchemy as sa
from datetime import datetime


# revision identifiers, used by Alembic.
revision = '020_add_facilities_tables'
down_revision = '019_add_facility_transfer_number'
branch_labels = None
depends_on = None


def upgrade():
    # Create facilities table
    op.create_table(
        'facilities',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('name', sa.String(255), nullable=False, unique=True),
        sa.Column('transfer_number', sa.String(20), nullable=True),
        sa.Column('npi', sa.String(10), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default='true'),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.Column('created_by', sa.Integer(), nullable=True),
    )

    # Create indexes for facilities
    op.create_index('ix_facilities_name', 'facilities', ['name'])
    op.create_index('ix_facilities_is_active', 'facilities', ['is_active'])
    op.create_index('ix_facilities_active_name', 'facilities', ['is_active', 'name'])

    # Create facility_reps table (junction table)
    op.create_table(
        'facility_reps',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('facility_id', sa.String(36), sa.ForeignKey('facilities.id', ondelete='CASCADE'), nullable=False),
        sa.Column('rep_id', sa.Integer(), nullable=False),
        sa.Column('assigned_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column('assigned_by', sa.Integer(), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default='true'),
    )

    # Create indexes for facility_reps
    op.create_index('ix_facility_reps_facility_id', 'facility_reps', ['facility_id'])
    op.create_index('ix_facility_reps_rep_id', 'facility_reps', ['rep_id'])
    op.create_index('ix_facility_reps_active', 'facility_reps', ['facility_id', 'is_active'])
    op.create_index('ix_facility_reps_rep_active', 'facility_reps', ['rep_id', 'is_active'])

    # Create unique constraint
    op.create_unique_constraint('uq_facility_rep', 'facility_reps', ['facility_id', 'rep_id'])


def downgrade():
    op.drop_table('facility_reps')
    op.drop_table('facilities')
