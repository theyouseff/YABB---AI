"""pre-generated next plan variant

Revision ID: f7a2c9d1b3e5
Revises: e3f1a6b8c2d4
Create Date: 2026-11-28 17:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'f7a2c9d1b3e5'
down_revision: Union[str, Sequence[str], None] = 'e3f1a6b8c2d4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('meal_plans', schema=None) as batch_op:
        batch_op.add_column(sa.Column('next_menu_json', sa.Text(), nullable=True))
        batch_op.add_column(sa.Column('next_provider', sa.String(length=32), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('meal_plans', schema=None) as batch_op:
        batch_op.drop_column('next_provider')
        batch_op.drop_column('next_menu_json')
