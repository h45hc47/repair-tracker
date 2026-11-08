"""visit arrival and departure times

Revision ID: 0002
Revises: 0001
"""
import sqlalchemy as sa
from alembic import op

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('visits', schema=None) as batch_op:
        batch_op.add_column(sa.Column('arrived_at', sa.Time(), nullable=True))
        batch_op.add_column(sa.Column('left_at', sa.Time(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('visits', schema=None) as batch_op:
        batch_op.drop_column('left_at')
        batch_op.drop_column('arrived_at')
