"""Add mac_mini_commands table for remote command system

Revision ID: 046_add_mac_mini_commands
Revises: 045_merge_043_and_044
Create Date: 2026-02-16

Adds a command queue table so admins can remotely trigger actions
(restart Messages.app, reboot, run diagnostics) on Mac Mini fleet
devices via the agent polling system.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import text


revision = '046_add_mac_mini_commands'
down_revision = '045_merge_043_and_044'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()

    # Check if table already exists (idempotent)
    result = conn.execute(text(
        "SELECT EXISTS (SELECT 1 FROM information_schema.tables "
        "WHERE table_schema = 'public' AND table_name = 'mac_mini_commands')"
    ))
    if result.scalar():
        return

    op.create_table(
        'mac_mini_commands',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('device_id', sa.Integer(), sa.ForeignKey('mac_mini_devices.id', ondelete='CASCADE'), nullable=False),
        sa.Column('command_type', sa.String(50), nullable=False),
        sa.Column('payload', sa.JSON(), nullable=True),
        sa.Column('status', sa.String(20), nullable=False, server_default='pending'),
        sa.Column('result', sa.JSON(), nullable=True),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
    )

    op.create_index('ix_mac_mini_cmd_device_status', 'mac_mini_commands', ['device_id', 'status'])
    op.create_index('ix_mac_mini_cmd_status_created', 'mac_mini_commands', ['status', 'created_at'])


def downgrade() -> None:
    op.drop_index('ix_mac_mini_cmd_status_created', table_name='mac_mini_commands')
    op.drop_index('ix_mac_mini_cmd_device_status', table_name='mac_mini_commands')
    op.drop_table('mac_mini_commands')
