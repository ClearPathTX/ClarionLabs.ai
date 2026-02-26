"""Add parser_accuracy_logs table for SmartQueryParser accuracy tracking

Tracks every SmartQueryParser.parse() call so accuracy can be measured
over time in production. Enables detection of regressions after code changes
and surfaces which query types fail most.

Revision ID: 061_add_parser_accuracy_logs
Revises: 060_drop_legacy_saas_tables
Create Date: 2026-02-26
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = '061_add_parser_accuracy_logs'
down_revision = '060_drop_legacy_saas_tables'
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = inspector.get_table_names()

    if 'parser_accuracy_logs' not in existing_tables:
        op.create_table(
            'parser_accuracy_logs',
            sa.Column('id', sa.BigInteger, primary_key=True, autoincrement=True),
            sa.Column('parse_log_id', sa.String(36), nullable=False),
            sa.Column('user_id', sa.Integer, sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
            sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=True),
            sa.Column('raw_query', sa.Text, nullable=False),
            sa.Column('platform', sa.String(20), nullable=False),
            sa.Column('parse_method', sa.String(20), nullable=False),
            sa.Column('confidence', sa.Float, nullable=False),
            sa.Column('ambiguity', sa.String(30), nullable=True),
            sa.Column('intent', sa.String(30), nullable=True),
            sa.Column('facilities_count', sa.Integer, nullable=False, server_default='0'),
            sa.Column('accounts_matched', sa.Integer, nullable=False, server_default='0'),
            sa.Column('needs_clarification', sa.Boolean, nullable=False, server_default='false'),
            sa.Column('response_time_ms', sa.Integer, nullable=True),
            sa.Column('correction_received', sa.Boolean, nullable=False, server_default='false'),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False,
                      server_default=sa.text('NOW()')),
        )

        op.create_index('ix_parser_accuracy_logs_id', 'parser_accuracy_logs', ['id'])
        op.create_index('ix_parser_accuracy_logs_parse_log_id', 'parser_accuracy_logs', ['parse_log_id'], unique=True)
        op.create_index('ix_parser_accuracy_logs_user_id', 'parser_accuracy_logs', ['user_id'])
        op.create_index('ix_parser_accuracy_logs_organization_id', 'parser_accuracy_logs', ['organization_id'])
        op.create_index('ix_parser_accuracy_logs_created_at', 'parser_accuracy_logs', ['created_at'])
        op.create_index('ix_parser_accuracy_user_created', 'parser_accuracy_logs', ['user_id', 'created_at'])
        op.create_index('ix_parser_accuracy_org_created', 'parser_accuracy_logs', ['organization_id', 'created_at'])
        op.create_index('ix_parser_accuracy_method_created', 'parser_accuracy_logs', ['parse_method', 'created_at'])
        op.create_index('ix_parser_accuracy_platform_created', 'parser_accuracy_logs', ['platform', 'created_at'])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = inspector.get_table_names()

    if 'parser_accuracy_logs' in existing_tables:
        op.drop_index('ix_parser_accuracy_platform_created', table_name='parser_accuracy_logs')
        op.drop_index('ix_parser_accuracy_method_created', table_name='parser_accuracy_logs')
        op.drop_index('ix_parser_accuracy_org_created', table_name='parser_accuracy_logs')
        op.drop_index('ix_parser_accuracy_user_created', table_name='parser_accuracy_logs')
        op.drop_index('ix_parser_accuracy_logs_created_at', table_name='parser_accuracy_logs')
        op.drop_index('ix_parser_accuracy_logs_organization_id', table_name='parser_accuracy_logs')
        op.drop_index('ix_parser_accuracy_logs_user_id', table_name='parser_accuracy_logs')
        op.drop_index('ix_parser_accuracy_logs_parse_log_id', table_name='parser_accuracy_logs')
        op.drop_index('ix_parser_accuracy_logs_id', table_name='parser_accuracy_logs')
        op.drop_table('parser_accuracy_logs')
