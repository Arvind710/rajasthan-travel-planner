"""add cities.is_gateway (item #2: origin gateway cities)

Revision ID: a1b2c3d4e5f6
Revises: fcd16569cfa8
Create Date: 2026-07-21 20:30:00.000000

A gateway city (Delhi, Mumbai, ...) is an entry point to Rajasthan used only
as the origin endpoint of the arrival leg, never a destination. Existing rows
default to False (all current cities are destinations).
"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'a1b2c3d4e5f6'
down_revision: Union[str, Sequence[str], None] = 'fcd16569cfa8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'cities',
        sa.Column('is_gateway', sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column('cities', 'is_gateway')
