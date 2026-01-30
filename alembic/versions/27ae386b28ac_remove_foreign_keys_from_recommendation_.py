"""remove_foreign_keys_from_recommendation_feedback

Revision ID: 27ae386b28ac
Revises: 002_recommendation_feedback
Create Date: 2025-11-19 12:30:34.107573

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '27ae386b28ac'
down_revision: Union[str, None] = '002_recommendation_feedback'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Drop foreign key constraints that cause cross-DB issues
    # Note: conversation_id and message_id FKs may not exist if 002 was run without them
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    fks = [fk['name'] for fk in inspector.get_foreign_keys('recommendation_feedback')]

    if 'recommendation_feedback_user_id_fkey' in fks:
        op.drop_constraint('recommendation_feedback_user_id_fkey', 'recommendation_feedback', type_='foreignkey')
    if 'recommendation_feedback_conversation_id_fkey' in fks:
        op.drop_constraint('recommendation_feedback_conversation_id_fkey', 'recommendation_feedback', type_='foreignkey')
    if 'recommendation_feedback_message_id_fkey' in fks:
        op.drop_constraint('recommendation_feedback_message_id_fkey', 'recommendation_feedback', type_='foreignkey')


def downgrade() -> None:
    # Re-add foreign keys if needed (but not recommended due to cross-DB issues)
    pass
