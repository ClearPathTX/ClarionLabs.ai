"""Add tasks and task_tags tables for Task Management System

Revision ID: 010_add_tasks_tables
Revises: 009_add_change_events_table
Create Date: 2024-12-14

This migration creates the task management system tables in clearpath_app_db:
- tasks: Main task storage with inbox-first workflow
- task_tags: Optional flat tags for tasks

Designed for future Fireflies.ai integration.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = '010_add_tasks_tables'
down_revision = '009_add_change_events'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Create tasks table
    op.create_table(
        'tasks',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),

        # Core task data
        sa.Column('task_text', sa.Text(), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),

        # Status: inbox, active, done
        sa.Column('status', sa.String(20), nullable=False, server_default='inbox'),

        # Bucket: today, upcoming, someday
        sa.Column('bucket', sa.String(20), nullable=False, server_default='today'),

        # Optional priority: low, medium, high
        sa.Column('priority', sa.String(20), nullable=True),

        # Due date (optional)
        sa.Column('due_date', sa.Date(), nullable=True),

        # Timestamps
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.text('NOW()')),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.Column('completed_at', sa.DateTime(), nullable=True),

        # Source tracking (for future Fireflies integration)
        sa.Column('source', sa.String(50), nullable=False, server_default='manual'),
        sa.Column('source_id', sa.String(255), nullable=True),
        sa.Column('source_context', sa.Text(), nullable=True),

        # AI confidence score
        sa.Column('confidence_score', sa.Float(), nullable=True),

        # Assignee (for team tasks)
        sa.Column('assignee_id', sa.Integer(), nullable=True),

        # Recurring task support
        sa.Column('is_recurring', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('recurrence_rule', sa.String(100), nullable=True),
        sa.Column('parent_task_id', sa.Integer(), nullable=True),

        # Soft delete
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('deleted_at', sa.DateTime(), nullable=True),

        # Primary key and foreign keys
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['assignee_id'], ['users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['parent_task_id'], ['tasks.id'], ondelete='SET NULL'),
    )

    # Create indexes for tasks table
    op.create_index('ix_tasks_id', 'tasks', ['id'])
    op.create_index('ix_tasks_user_id', 'tasks', ['user_id'])
    op.create_index('ix_tasks_status', 'tasks', ['status'])
    op.create_index('ix_tasks_bucket', 'tasks', ['bucket'])
    op.create_index('ix_tasks_priority', 'tasks', ['priority'])
    op.create_index('ix_tasks_due_date', 'tasks', ['due_date'])
    op.create_index('ix_tasks_created_at', 'tasks', ['created_at'])
    op.create_index('ix_tasks_completed_at', 'tasks', ['completed_at'])
    op.create_index('ix_tasks_source', 'tasks', ['source'])
    op.create_index('ix_tasks_assignee_id', 'tasks', ['assignee_id'])
    op.create_index('ix_tasks_is_deleted', 'tasks', ['is_deleted'])

    # Composite indexes for common queries
    op.create_index('ix_task_user_status', 'tasks', ['user_id', 'status', 'is_deleted'])
    op.create_index('ix_task_user_bucket', 'tasks', ['user_id', 'bucket', 'is_deleted'])
    op.create_index('ix_task_due_date_status', 'tasks', ['due_date', 'status'])
    op.create_index('ix_task_source_created', 'tasks', ['source', 'created_at'])

    # Create task_tags table
    op.create_table(
        'task_tags',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('task_id', sa.Integer(), nullable=False),
        sa.Column('tag_name', sa.String(100), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.text('NOW()')),

        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['task_id'], ['tasks.id'], ondelete='CASCADE'),
        sa.UniqueConstraint('task_id', 'tag_name', name='uq_task_tag'),
    )

    # Create indexes for task_tags table
    op.create_index('ix_task_tags_id', 'task_tags', ['id'])
    op.create_index('ix_task_tags_task_id', 'task_tags', ['task_id'])
    op.create_index('ix_task_tags_tag_name', 'task_tags', ['tag_name'])


def downgrade() -> None:
    # Drop task_tags table first (depends on tasks)
    op.drop_index('ix_task_tags_tag_name', table_name='task_tags')
    op.drop_index('ix_task_tags_task_id', table_name='task_tags')
    op.drop_index('ix_task_tags_id', table_name='task_tags')
    op.drop_table('task_tags')

    # Drop tasks table
    op.drop_index('ix_task_source_created', table_name='tasks')
    op.drop_index('ix_task_due_date_status', table_name='tasks')
    op.drop_index('ix_task_user_bucket', table_name='tasks')
    op.drop_index('ix_task_user_status', table_name='tasks')
    op.drop_index('ix_tasks_is_deleted', table_name='tasks')
    op.drop_index('ix_tasks_assignee_id', table_name='tasks')
    op.drop_index('ix_tasks_source', table_name='tasks')
    op.drop_index('ix_tasks_completed_at', table_name='tasks')
    op.drop_index('ix_tasks_created_at', table_name='tasks')
    op.drop_index('ix_tasks_due_date', table_name='tasks')
    op.drop_index('ix_tasks_priority', table_name='tasks')
    op.drop_index('ix_tasks_bucket', table_name='tasks')
    op.drop_index('ix_tasks_status', table_name='tasks')
    op.drop_index('ix_tasks_user_id', table_name='tasks')
    op.drop_index('ix_tasks_id', table_name='tasks')
    op.drop_table('tasks')
