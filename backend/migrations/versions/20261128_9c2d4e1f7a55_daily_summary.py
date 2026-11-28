"""daily summary settings on users

Revision ID: 9c2d4e1f7a55
Revises: 5b1e7c2d9a40
Create Date: 2026-11-28 13:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '9c2d4e1f7a55'
down_revision: Union[str, Sequence[str], None] = '5b1e7c2d9a40'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.add_column(sa.Column('summary_enabled', sa.Boolean(), server_default='1', nullable=False))
        batch_op.add_column(sa.Column('last_summary_on', sa.Date(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_column('last_summary_on')
        batch_op.drop_column('summary_enabled')
