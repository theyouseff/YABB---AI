"""adaptive TDEE on users

Revision ID: b7c8d9e0f1a2
Revises: a1b2c3d4e5f6
Create Date: 2026-11-30 10:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'b7c8d9e0f1a2'
down_revision: Union[str, Sequence[str], None] = 'a1b2c3d4e5f6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.add_column(sa.Column('adaptive_enabled', sa.Boolean(), nullable=False, server_default=sa.true()))
        batch_op.add_column(sa.Column('adaptive_tdee', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('adaptive_weight', sa.Float(), nullable=True))
        batch_op.add_column(sa.Column('adaptive_updated_on', sa.Date(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_column('adaptive_updated_on')
        batch_op.drop_column('adaptive_weight')
        batch_op.drop_column('adaptive_tdee')
        batch_op.drop_column('adaptive_enabled')
