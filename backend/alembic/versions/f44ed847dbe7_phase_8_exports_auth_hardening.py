"""phase 8 exports auth hardening

Revision ID: f44ed847dbe7
Revises: c3642d78d9b6
Create Date: 2026-07-19 00:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'f44ed847dbe7'
down_revision: Union[str, Sequence[str], None] = 'c3642d78d9b6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('trips', sa.Column('guest_id', sa.String(), nullable=True))
    op.add_column('trips', sa.Column('owner_id', sa.String(), nullable=True))
    op.add_column('trips', sa.Column('cancelled_at', sa.DateTime(timezone=True), nullable=True))
    op.create_index('ix_trips_guest_id', 'trips', ['guest_id'])
    op.create_index('ix_trips_owner_id', 'trips', ['owner_id'])

    op.add_column('plans', sa.Column('pdf_cache', sa.LargeBinary(), nullable=True))
    op.add_column('plans', sa.Column('pdf_cached_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        'plans',
        sa.Column('stale_entity_flags', postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default='[]'),
    )

    # Trip-scoped rows must disappear when their trip does (DELETE /me
    # cascade, EC-I-07) -- the original migration created these FKs
    # unnamed/without ON DELETE, so Postgres's default RESTRICT would block
    # a plain `DELETE FROM trips`.
    for table, constraint in [
        ('agent_traces', 'agent_traces_trip_id_fkey'),
        ('llm_calls', 'llm_calls_trip_id_fkey'),
        ('plans', 'plans_trip_id_fkey'),
        ('traveller_profiles', 'traveller_profiles_trip_id_fkey'),
    ]:
        op.drop_constraint(constraint, table, type_='foreignkey')
        op.create_foreign_key(constraint, table, 'trips', ['trip_id'], ['id'], ondelete='CASCADE')

    op.create_table(
        'share_tokens',
        sa.Column('id', sa.String(), nullable=False),
        sa.Column('trip_id', sa.String(), nullable=False),
        sa.Column('token', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['trip_id'], ['trips.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_share_tokens_trip_id', 'share_tokens', ['trip_id'])
    op.create_index('ix_share_tokens_token', 'share_tokens', ['token'], unique=True)

    op.create_table(
        'feedback',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('trip_id', sa.String(), nullable=False),
        sa.Column('section', sa.String(), nullable=False),
        sa.Column('rating', sa.String(), nullable=False),
        sa.Column('comment', sa.String(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['trip_id'], ['trips.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_feedback_trip_id', 'feedback', ['trip_id'])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_feedback_trip_id', table_name='feedback')
    op.drop_table('feedback')
    op.drop_index('ix_share_tokens_token', table_name='share_tokens')
    op.drop_index('ix_share_tokens_trip_id', table_name='share_tokens')
    op.drop_table('share_tokens')

    for table, constraint in [
        ('agent_traces', 'agent_traces_trip_id_fkey'),
        ('llm_calls', 'llm_calls_trip_id_fkey'),
        ('plans', 'plans_trip_id_fkey'),
        ('traveller_profiles', 'traveller_profiles_trip_id_fkey'),
    ]:
        op.drop_constraint(constraint, table, type_='foreignkey')
        op.create_foreign_key(constraint, table, 'trips', ['trip_id'], ['id'])

    op.drop_column('plans', 'stale_entity_flags')
    op.drop_column('plans', 'pdf_cached_at')
    op.drop_column('plans', 'pdf_cache')

    op.drop_index('ix_trips_owner_id', table_name='trips')
    op.drop_index('ix_trips_guest_id', table_name='trips')
    op.drop_column('trips', 'cancelled_at')
    op.drop_column('trips', 'owner_id')
    op.drop_column('trips', 'guest_id')
