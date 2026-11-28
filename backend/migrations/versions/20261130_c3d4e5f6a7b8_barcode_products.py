"""barcode products cache

Revision ID: c3d4e5f6a7b8
Revises: b7c8d9e0f1a2
Create Date: 2026-11-30 12:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa



revision: str = 'c3d4e5f6a7b8'
down_revision: Union[str, Sequence[str], None] = 'b7c8d9e0f1a2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'barcode_products',
        sa.Column('code', sa.String(length=14), nullable=False),
        sa.Column('source', sa.String(length=8), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('brand', sa.String(length=100), nullable=True),
        sa.Column('kcal_100g', sa.Float(), nullable=False),
        sa.Column('protein_100g', sa.Float(), nullable=False),
        sa.Column('fat_100g', sa.Float(), nullable=False),
        sa.Column('carbs_100g', sa.Float(), nullable=False),
        sa.Column('package_g', sa.Float(), nullable=True),
        sa.Column('serving_g', sa.Float(), nullable=True),
        sa.Column('image_url', sa.String(length=300), nullable=True),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('code'),
    )


def downgrade() -> None:
    op.drop_table('barcode_products')
