"""Initial schema

Revision ID: 9b1fce25bc37
Revises:
Create Date: 2026-07-15 23:06:31.534299

"""
from typing import Sequence, Union

import pgvector.sqlalchemy
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '9b1fce25bc37'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute('CREATE EXTENSION IF NOT EXISTS vector;')
    op.execute('CREATE EXTENSION IF NOT EXISTS pg_trgm;')
    op.create_table('attractions',
        sa.Column('kind', sa.String(), nullable=False),
        sa.Column('kind_data', postgresql.JSONB(astext_type=sa.Text())),
        sa.Column('id', sa.String(), primary_key=True, nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('slug', sa.String(), nullable=False),
        sa.Column('geo_lat', sa.Float()),
        sa.Column('geo_lon', sa.Float()),
        sa.Column('city_id', sa.String()),
        sa.Column('region_id', sa.String()),
        sa.Column('description', sa.String()),
        sa.Column('media', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('source_url', sa.String(), nullable=False),
        sa.Column('source_tier', sa.Integer()),
        sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('confidence', sa.Float()),
        sa.Column('verified_at', sa.DateTime(timezone=True)),
        sa.Column('embedding', pgvector.sqlalchemy.Vector(384)),
        sa.Column('search_text', sa.String())
    )
    op.create_table('cities',
        sa.Column('ideal_nights', sa.Integer()),
        sa.Column('seasonality_notes', sa.String()),
        sa.Column('id', sa.String(), primary_key=True, nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('slug', sa.String(), nullable=False),
        sa.Column('geo_lat', sa.Float()),
        sa.Column('geo_lon', sa.Float()),
        sa.Column('city_id', sa.String()),
        sa.Column('region_id', sa.String()),
        sa.Column('description', sa.String()),
        sa.Column('media', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('source_url', sa.String(), nullable=False),
        sa.Column('source_tier', sa.Integer()),
        sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('confidence', sa.Float()),
        sa.Column('verified_at', sa.DateTime(timezone=True)),
        sa.Column('embedding', pgvector.sqlalchemy.Vector(384)),
        sa.Column('search_text', sa.String())
    )
    op.create_table('culture_elements',
        sa.Column('id', sa.String(), primary_key=True, nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('slug', sa.String(), nullable=False),
        sa.Column('geo_lat', sa.Float()),
        sa.Column('geo_lon', sa.Float()),
        sa.Column('city_id', sa.String()),
        sa.Column('region_id', sa.String()),
        sa.Column('description', sa.String()),
        sa.Column('media', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('source_url', sa.String(), nullable=False),
        sa.Column('source_tier', sa.Integer()),
        sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('confidence', sa.Float()),
        sa.Column('verified_at', sa.DateTime(timezone=True)),
        sa.Column('embedding', pgvector.sqlalchemy.Vector(384)),
        sa.Column('search_text', sa.String())
    )
    op.create_table('dishes',
        sa.Column('id', sa.String(), primary_key=True, nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('slug', sa.String(), nullable=False),
        sa.Column('geo_lat', sa.Float()),
        sa.Column('geo_lon', sa.Float()),
        sa.Column('city_id', sa.String()),
        sa.Column('region_id', sa.String()),
        sa.Column('description', sa.String()),
        sa.Column('media', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('source_url', sa.String(), nullable=False),
        sa.Column('source_tier', sa.Integer()),
        sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('confidence', sa.Float()),
        sa.Column('verified_at', sa.DateTime(timezone=True)),
        sa.Column('embedding', pgvector.sqlalchemy.Vector(384)),
        sa.Column('search_text', sa.String())
    )
    op.create_table('events',
        sa.Column('is_fixed_date', sa.Boolean(), nullable=False),
        sa.Column('fixed_date', sa.String()),
        sa.Column('id', sa.String(), primary_key=True, nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('slug', sa.String(), nullable=False),
        sa.Column('geo_lat', sa.Float()),
        sa.Column('geo_lon', sa.Float()),
        sa.Column('city_id', sa.String()),
        sa.Column('region_id', sa.String()),
        sa.Column('description', sa.String()),
        sa.Column('media', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('source_url', sa.String(), nullable=False),
        sa.Column('source_tier', sa.Integer()),
        sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('confidence', sa.Float()),
        sa.Column('verified_at', sa.DateTime(timezone=True)),
        sa.Column('embedding', pgvector.sqlalchemy.Vector(384)),
        sa.Column('search_text', sa.String())
    )
    op.create_table('experiences',
        sa.Column('ethics_tags', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('booking_window_days', sa.Integer()),
        sa.Column('id', sa.String(), primary_key=True, nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('slug', sa.String(), nullable=False),
        sa.Column('geo_lat', sa.Float()),
        sa.Column('geo_lon', sa.Float()),
        sa.Column('city_id', sa.String()),
        sa.Column('region_id', sa.String()),
        sa.Column('description', sa.String()),
        sa.Column('media', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('source_url', sa.String(), nullable=False),
        sa.Column('source_tier', sa.Integer()),
        sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('confidence', sa.Float()),
        sa.Column('verified_at', sa.DateTime(timezone=True)),
        sa.Column('embedding', pgvector.sqlalchemy.Vector(384)),
        sa.Column('search_text', sa.String())
    )
    op.create_table('film_locations',
        sa.Column('id', sa.String(), primary_key=True, nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('slug', sa.String(), nullable=False),
        sa.Column('geo_lat', sa.Float()),
        sa.Column('geo_lon', sa.Float()),
        sa.Column('city_id', sa.String()),
        sa.Column('region_id', sa.String()),
        sa.Column('description', sa.String()),
        sa.Column('media', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('source_url', sa.String(), nullable=False),
        sa.Column('source_tier', sa.Integer()),
        sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('confidence', sa.Float()),
        sa.Column('verified_at', sa.DateTime(timezone=True)),
        sa.Column('embedding', pgvector.sqlalchemy.Vector(384)),
        sa.Column('search_text', sa.String())
    )
    op.create_table('ingestion_logs',
        sa.Column('id', sa.Integer(), primary_key=True, nullable=False),
        sa.Column('source', sa.String(), nullable=False),
        sa.Column('records_added', sa.Integer(), nullable=False),
        sa.Column('records_updated', sa.Integer(), nullable=False),
        sa.Column('failures', sa.Integer(), nullable=False),
        sa.Column('timestamp', sa.DateTime(timezone=True), nullable=False)
    )
    op.create_table('markets',
        sa.Column('id', sa.String(), primary_key=True, nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('slug', sa.String(), nullable=False),
        sa.Column('geo_lat', sa.Float()),
        sa.Column('geo_lon', sa.Float()),
        sa.Column('city_id', sa.String()),
        sa.Column('region_id', sa.String()),
        sa.Column('description', sa.String()),
        sa.Column('media', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('source_url', sa.String(), nullable=False),
        sa.Column('source_tier', sa.Integer()),
        sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('confidence', sa.Float()),
        sa.Column('verified_at', sa.DateTime(timezone=True)),
        sa.Column('embedding', pgvector.sqlalchemy.Vector(384)),
        sa.Column('search_text', sa.String())
    )
    op.create_table('mode_rules',
        sa.Column('id', sa.Integer(), primary_key=True, nullable=False),
        sa.Column('leg_pattern', sa.String(), nullable=False),
        sa.Column('months', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('profile_predicates', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('recommended_mode', sa.String()),
        sa.Column('veto_modes', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('reasoning_text', sa.String())
    )
    op.create_table('offbeat_sites',
        sa.Column('access_rules', sa.String()),
        sa.Column('permit_required', sa.Boolean()),
        sa.Column('id', sa.String(), primary_key=True, nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('slug', sa.String(), nullable=False),
        sa.Column('geo_lat', sa.Float()),
        sa.Column('geo_lon', sa.Float()),
        sa.Column('city_id', sa.String()),
        sa.Column('region_id', sa.String()),
        sa.Column('description', sa.String()),
        sa.Column('media', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('source_url', sa.String(), nullable=False),
        sa.Column('source_tier', sa.Integer()),
        sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('confidence', sa.Float()),
        sa.Column('verified_at', sa.DateTime(timezone=True)),
        sa.Column('embedding', pgvector.sqlalchemy.Vector(384)),
        sa.Column('search_text', sa.String())
    )
    op.create_table('practical_intel',
        sa.Column('id', sa.String(), primary_key=True, nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('slug', sa.String(), nullable=False),
        sa.Column('geo_lat', sa.Float()),
        sa.Column('geo_lon', sa.Float()),
        sa.Column('city_id', sa.String()),
        sa.Column('region_id', sa.String()),
        sa.Column('description', sa.String()),
        sa.Column('media', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('source_url', sa.String(), nullable=False),
        sa.Column('source_tier', sa.Integer()),
        sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('confidence', sa.Float()),
        sa.Column('verified_at', sa.DateTime(timezone=True)),
        sa.Column('embedding', pgvector.sqlalchemy.Vector(384)),
        sa.Column('search_text', sa.String())
    )
    op.create_table('regions',
        sa.Column('id', sa.String(), primary_key=True, nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('slug', sa.String(), nullable=False),
        sa.Column('geo_lat', sa.Float()),
        sa.Column('geo_lon', sa.Float()),
        sa.Column('city_id', sa.String()),
        sa.Column('region_id', sa.String()),
        sa.Column('description', sa.String()),
        sa.Column('media', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('source_url', sa.String(), nullable=False),
        sa.Column('source_tier', sa.Integer()),
        sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('confidence', sa.Float()),
        sa.Column('verified_at', sa.DateTime(timezone=True)),
        sa.Column('embedding', pgvector.sqlalchemy.Vector(384)),
        sa.Column('search_text', sa.String())
    )
    op.create_table('rentals',
        sa.Column('id', sa.String(), primary_key=True, nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('slug', sa.String(), nullable=False),
        sa.Column('geo_lat', sa.Float()),
        sa.Column('geo_lon', sa.Float()),
        sa.Column('city_id', sa.String()),
        sa.Column('region_id', sa.String()),
        sa.Column('description', sa.String()),
        sa.Column('media', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('source_url', sa.String(), nullable=False),
        sa.Column('source_tier', sa.Integer()),
        sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('confidence', sa.Float()),
        sa.Column('verified_at', sa.DateTime(timezone=True)),
        sa.Column('embedding', pgvector.sqlalchemy.Vector(384)),
        sa.Column('search_text', sa.String())
    )
    op.create_table('restaurants',
        sa.Column('cuisine', sa.String()),
        sa.Column('price_band', sa.String()),
        sa.Column('id', sa.String(), primary_key=True, nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('slug', sa.String(), nullable=False),
        sa.Column('geo_lat', sa.Float()),
        sa.Column('geo_lon', sa.Float()),
        sa.Column('city_id', sa.String()),
        sa.Column('region_id', sa.String()),
        sa.Column('description', sa.String()),
        sa.Column('media', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('source_url', sa.String(), nullable=False),
        sa.Column('source_tier', sa.Integer()),
        sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('confidence', sa.Float()),
        sa.Column('verified_at', sa.DateTime(timezone=True)),
        sa.Column('embedding', pgvector.sqlalchemy.Vector(384)),
        sa.Column('search_text', sa.String())
    )
    op.create_table('road_matrix',
        sa.Column('origin_city_id', sa.String(), primary_key=True, nullable=False),
        sa.Column('destination_city_id', sa.String(), primary_key=True, nullable=False),
        sa.Column('road_hours', sa.Float(), nullable=False),
        sa.Column('road_quality', sa.String()),
        sa.Column('scenic_rating', sa.Float())
    )
    op.create_table('royal_experiences',
        sa.Column('id', sa.String(), primary_key=True, nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('slug', sa.String(), nullable=False),
        sa.Column('geo_lat', sa.Float()),
        sa.Column('geo_lon', sa.Float()),
        sa.Column('city_id', sa.String()),
        sa.Column('region_id', sa.String()),
        sa.Column('description', sa.String()),
        sa.Column('media', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('source_url', sa.String(), nullable=False),
        sa.Column('source_tier', sa.Integer()),
        sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('confidence', sa.Float()),
        sa.Column('verified_at', sa.DateTime(timezone=True)),
        sa.Column('embedding', pgvector.sqlalchemy.Vector(384)),
        sa.Column('search_text', sa.String())
    )
    op.create_table('scam_patterns',
        sa.Column('id', sa.String(), primary_key=True, nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('slug', sa.String(), nullable=False),
        sa.Column('geo_lat', sa.Float()),
        sa.Column('geo_lon', sa.Float()),
        sa.Column('city_id', sa.String()),
        sa.Column('region_id', sa.String()),
        sa.Column('description', sa.String()),
        sa.Column('media', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('source_url', sa.String(), nullable=False),
        sa.Column('source_tier', sa.Integer()),
        sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('confidence', sa.Float()),
        sa.Column('verified_at', sa.DateTime(timezone=True)),
        sa.Column('embedding', pgvector.sqlalchemy.Vector(384)),
        sa.Column('search_text', sa.String())
    )
    op.create_table('scenic_routes',
        sa.Column('ordered_stops', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('id', sa.String(), primary_key=True, nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('slug', sa.String(), nullable=False),
        sa.Column('geo_lat', sa.Float()),
        sa.Column('geo_lon', sa.Float()),
        sa.Column('city_id', sa.String()),
        sa.Column('region_id', sa.String()),
        sa.Column('description', sa.String()),
        sa.Column('media', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('source_url', sa.String(), nullable=False),
        sa.Column('source_tier', sa.Integer()),
        sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('confidence', sa.Float()),
        sa.Column('verified_at', sa.DateTime(timezone=True)),
        sa.Column('embedding', pgvector.sqlalchemy.Vector(384)),
        sa.Column('search_text', sa.String())
    )
    op.create_table('stays',
        sa.Column('tier', sa.String()),
        sa.Column('price_band', sa.String()),
        sa.Column('amenities', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('id', sa.String(), primary_key=True, nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('slug', sa.String(), nullable=False),
        sa.Column('geo_lat', sa.Float()),
        sa.Column('geo_lon', sa.Float()),
        sa.Column('city_id', sa.String()),
        sa.Column('region_id', sa.String()),
        sa.Column('description', sa.String()),
        sa.Column('media', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('source_url', sa.String(), nullable=False),
        sa.Column('source_tier', sa.Integer()),
        sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('confidence', sa.Float()),
        sa.Column('verified_at', sa.DateTime(timezone=True)),
        sa.Column('embedding', pgvector.sqlalchemy.Vector(384)),
        sa.Column('search_text', sa.String())
    )
    op.create_table('stories',
        sa.Column('kind', sa.String(), nullable=False),
        sa.Column('entity_ref_table', sa.String()),
        sa.Column('entity_ref_id', sa.String()),
        sa.Column('tell_when', sa.String()),
        sa.Column('id', sa.String(), primary_key=True, nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('slug', sa.String(), nullable=False),
        sa.Column('geo_lat', sa.Float()),
        sa.Column('geo_lon', sa.Float()),
        sa.Column('city_id', sa.String()),
        sa.Column('region_id', sa.String()),
        sa.Column('description', sa.String()),
        sa.Column('media', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('source_url', sa.String(), nullable=False),
        sa.Column('source_tier', sa.Integer()),
        sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('confidence', sa.Float()),
        sa.Column('verified_at', sa.DateTime(timezone=True)),
        sa.Column('embedding', pgvector.sqlalchemy.Vector(384)),
        sa.Column('search_text', sa.String())
    )
    op.create_table('tag_vocab',
        sa.Column('tag', sa.String(), primary_key=True, nullable=False),
        sa.Column('description', sa.String())
    )
    op.create_table('transport_legs',
        sa.Column('origin_city_id', sa.String()),
        sa.Column('destination_city_id', sa.String()),
        sa.Column('mode', sa.String()),
        sa.Column('id', sa.String(), primary_key=True, nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('slug', sa.String(), nullable=False),
        sa.Column('geo_lat', sa.Float()),
        sa.Column('geo_lon', sa.Float()),
        sa.Column('city_id', sa.String()),
        sa.Column('region_id', sa.String()),
        sa.Column('description', sa.String()),
        sa.Column('media', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('source_url', sa.String(), nullable=False),
        sa.Column('source_tier', sa.Integer()),
        sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('confidence', sa.Float()),
        sa.Column('verified_at', sa.DateTime(timezone=True)),
        sa.Column('embedding', pgvector.sqlalchemy.Vector(384)),
        sa.Column('search_text', sa.String())
    )
    op.create_table('trips',
        sa.Column('id', sa.String(), primary_key=True, nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False)
    )
    op.create_table('verification_results',
        sa.Column('id', sa.Integer(), primary_key=True, nullable=False),
        sa.Column('url', sa.String(), nullable=False),
        sa.Column('status', sa.String(), nullable=False),
        sa.Column('checked_at', sa.DateTime(timezone=True), nullable=False)
    )
    op.create_table('viewpoints',
        sa.Column('subject', sa.String()),
        sa.Column('best_time', sa.String()),
        sa.Column('best_months', postgresql.JSONB(astext_type=sa.Text())),
        sa.Column('drone_allowed', sa.Boolean()),
        sa.Column('id', sa.String(), primary_key=True, nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('slug', sa.String(), nullable=False),
        sa.Column('geo_lat', sa.Float()),
        sa.Column('geo_lon', sa.Float()),
        sa.Column('city_id', sa.String()),
        sa.Column('region_id', sa.String()),
        sa.Column('description', sa.String()),
        sa.Column('media', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('source_url', sa.String(), nullable=False),
        sa.Column('source_tier', sa.Integer()),
        sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('confidence', sa.Float()),
        sa.Column('verified_at', sa.DateTime(timezone=True)),
        sa.Column('embedding', pgvector.sqlalchemy.Vector(384)),
        sa.Column('search_text', sa.String())
    )
    op.create_table('wildlife_parks',
        sa.Column('id', sa.String(), primary_key=True, nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('slug', sa.String(), nullable=False),
        sa.Column('geo_lat', sa.Float()),
        sa.Column('geo_lon', sa.Float()),
        sa.Column('city_id', sa.String()),
        sa.Column('region_id', sa.String()),
        sa.Column('description', sa.String()),
        sa.Column('media', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('source_url', sa.String(), nullable=False),
        sa.Column('source_tier', sa.Integer()),
        sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('confidence', sa.Float()),
        sa.Column('verified_at', sa.DateTime(timezone=True)),
        sa.Column('embedding', pgvector.sqlalchemy.Vector(384)),
        sa.Column('search_text', sa.String())
    )
    op.create_table('agent_traces',
        sa.Column('id', sa.Integer(), primary_key=True, nullable=False),
        sa.Column('trip_id', sa.String(), nullable=False),
        sa.Column('agent_name', sa.String(), nullable=False),
        sa.Column('status', sa.String(), nullable=False),
        sa.Column('payload', postgresql.JSONB(astext_type=sa.Text())),
        sa.Column('timestamp', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['trip_id'], ['trips.id'])
    )
    op.create_table('climate_monthly',
        sa.Column('id', sa.Integer(), primary_key=True, nullable=False),
        sa.Column('city_id', sa.String(), nullable=False),
        sa.Column('month', sa.Integer(), nullable=False),
        sa.Column('temp_min', sa.Float()),
        sa.Column('temp_max', sa.Float()),
        sa.Column('rain_mm', sa.Float()),
        sa.ForeignKeyConstraint(['city_id'], ['cities.id'])
    )
    op.create_table('event_dates',
        sa.Column('id', sa.Integer(), primary_key=True, nullable=False),
        sa.Column('event_id', sa.String(), nullable=False),
        sa.Column('year', sa.Integer(), nullable=False),
        sa.Column('start_date', sa.DateTime(), nullable=False),
        sa.Column('end_date', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['event_id'], ['events.id'])
    )
    op.create_table('llm_calls',
        sa.Column('id', sa.Integer(), primary_key=True, nullable=False),
        sa.Column('trip_id', sa.String(), nullable=False),
        sa.Column('agent_name', sa.String(), nullable=False),
        sa.Column('prompt_tokens', sa.Integer()),
        sa.Column('completion_tokens', sa.Integer()),
        sa.Column('latency_ms', sa.Integer()),
        sa.Column('cost', sa.Float()),
        sa.Column('model', sa.String()),
        sa.ForeignKeyConstraint(['trip_id'], ['trips.id'])
    )
    op.create_table('park_zones',
        sa.Column('park_id', sa.String(), nullable=False),
        sa.Column('id', sa.String(), primary_key=True, nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('slug', sa.String(), nullable=False),
        sa.Column('geo_lat', sa.Float()),
        sa.Column('geo_lon', sa.Float()),
        sa.Column('city_id', sa.String()),
        sa.Column('region_id', sa.String()),
        sa.Column('description', sa.String()),
        sa.Column('media', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('source_url', sa.String(), nullable=False),
        sa.Column('source_tier', sa.Integer()),
        sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('confidence', sa.Float()),
        sa.Column('verified_at', sa.DateTime(timezone=True)),
        sa.Column('embedding', pgvector.sqlalchemy.Vector(384)),
        sa.Column('search_text', sa.String()),
        sa.ForeignKeyConstraint(['park_id'], ['wildlife_parks.id'])
    )
    op.create_table('plans',
        sa.Column('id', sa.String(), primary_key=True, nullable=False),
        sa.Column('trip_id', sa.String(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('document', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('blackboard_checkpoint', postgresql.JSONB(astext_type=sa.Text())),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['trip_id'], ['trips.id'])
    )
    op.create_table('taste_tags',
        sa.Column('id', sa.Integer(), primary_key=True, nullable=False),
        sa.Column('entity_table', sa.String(), nullable=False),
        sa.Column('entity_id', sa.String(), nullable=False),
        sa.Column('tag', sa.String(), nullable=False),
        sa.Column('weight', sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(['tag'], ['tag_vocab.tag'])
    )
    op.create_table('traveller_profiles',
        sa.Column('id', sa.String(), primary_key=True, nullable=False),
        sa.Column('trip_id', sa.String(), nullable=False),
        sa.Column('profile', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('schema_version', sa.String(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['trip_id'], ['trips.id'])
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_attractions_embedding ON attractions USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);")
    op.execute("CREATE INDEX IF NOT EXISTS ix_cities_embedding ON cities USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);")
    op.execute("CREATE INDEX IF NOT EXISTS ix_culture_elements_embedding ON culture_elements USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);")
    op.execute("CREATE INDEX IF NOT EXISTS ix_dishes_embedding ON dishes USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);")
    op.execute("CREATE INDEX IF NOT EXISTS ix_events_embedding ON events USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);")
    op.execute("CREATE INDEX IF NOT EXISTS ix_experiences_embedding ON experiences USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);")
    op.execute("CREATE INDEX IF NOT EXISTS ix_film_locations_embedding ON film_locations USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);")
    op.execute("CREATE INDEX IF NOT EXISTS ix_markets_embedding ON markets USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);")
    op.execute("CREATE INDEX IF NOT EXISTS ix_offbeat_sites_embedding ON offbeat_sites USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);")
    op.execute("CREATE INDEX IF NOT EXISTS ix_practical_intel_embedding ON practical_intel USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);")
    op.execute("CREATE INDEX IF NOT EXISTS ix_regions_embedding ON regions USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);")
    op.execute("CREATE INDEX IF NOT EXISTS ix_rentals_embedding ON rentals USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);")
    op.execute("CREATE INDEX IF NOT EXISTS ix_restaurants_embedding ON restaurants USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);")
    op.execute("CREATE INDEX IF NOT EXISTS ix_royal_experiences_embedding ON royal_experiences USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);")
    op.execute("CREATE INDEX IF NOT EXISTS ix_scam_patterns_embedding ON scam_patterns USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);")
    op.execute("CREATE INDEX IF NOT EXISTS ix_scenic_routes_embedding ON scenic_routes USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);")
    op.execute("CREATE INDEX IF NOT EXISTS ix_stays_embedding ON stays USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);")
    op.execute("CREATE INDEX IF NOT EXISTS ix_stories_embedding ON stories USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);")
    op.execute("CREATE INDEX IF NOT EXISTS ix_transport_legs_embedding ON transport_legs USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);")
    op.execute("CREATE INDEX IF NOT EXISTS ix_viewpoints_embedding ON viewpoints USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);")
    op.execute("CREATE INDEX IF NOT EXISTS ix_wildlife_parks_embedding ON wildlife_parks USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);")
    op.execute("CREATE INDEX IF NOT EXISTS ix_park_zones_embedding ON park_zones USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);")
    op.execute("CREATE INDEX IF NOT EXISTS ix_taste_tags_tag ON taste_tags USING gin (tag gin_trgm_ops);")


def downgrade() -> None:
    """Downgrade schema."""
    op.execute('DROP INDEX IF EXISTS ix_taste_tags_tag;')
    op.execute('DROP INDEX IF EXISTS ix_park_zones_embedding;')
    op.execute('DROP INDEX IF EXISTS ix_wildlife_parks_embedding;')
    op.execute('DROP INDEX IF EXISTS ix_viewpoints_embedding;')
    op.execute('DROP INDEX IF EXISTS ix_transport_legs_embedding;')
    op.execute('DROP INDEX IF EXISTS ix_stories_embedding;')
    op.execute('DROP INDEX IF EXISTS ix_stays_embedding;')
    op.execute('DROP INDEX IF EXISTS ix_scenic_routes_embedding;')
    op.execute('DROP INDEX IF EXISTS ix_scam_patterns_embedding;')
    op.execute('DROP INDEX IF EXISTS ix_royal_experiences_embedding;')
    op.execute('DROP INDEX IF EXISTS ix_restaurants_embedding;')
    op.execute('DROP INDEX IF EXISTS ix_rentals_embedding;')
    op.execute('DROP INDEX IF EXISTS ix_regions_embedding;')
    op.execute('DROP INDEX IF EXISTS ix_practical_intel_embedding;')
    op.execute('DROP INDEX IF EXISTS ix_offbeat_sites_embedding;')
    op.execute('DROP INDEX IF EXISTS ix_markets_embedding;')
    op.execute('DROP INDEX IF EXISTS ix_film_locations_embedding;')
    op.execute('DROP INDEX IF EXISTS ix_experiences_embedding;')
    op.execute('DROP INDEX IF EXISTS ix_events_embedding;')
    op.execute('DROP INDEX IF EXISTS ix_dishes_embedding;')
    op.execute('DROP INDEX IF EXISTS ix_culture_elements_embedding;')
    op.execute('DROP INDEX IF EXISTS ix_cities_embedding;')
    op.execute('DROP INDEX IF EXISTS ix_attractions_embedding;')
    op.drop_table('traveller_profiles')
    op.drop_table('taste_tags')
    op.drop_table('plans')
    op.drop_table('park_zones')
    op.drop_table('llm_calls')
    op.drop_table('event_dates')
    op.drop_table('climate_monthly')
    op.drop_table('agent_traces')
    op.drop_table('wildlife_parks')
    op.drop_table('viewpoints')
    op.drop_table('verification_results')
    op.drop_table('trips')
    op.drop_table('transport_legs')
    op.drop_table('tag_vocab')
    op.drop_table('stories')
    op.drop_table('stays')
    op.drop_table('scenic_routes')
    op.drop_table('scam_patterns')
    op.drop_table('royal_experiences')
    op.drop_table('road_matrix')
    op.drop_table('restaurants')
    op.drop_table('rentals')
    op.drop_table('regions')
    op.drop_table('practical_intel')
    op.drop_table('offbeat_sites')
    op.drop_table('mode_rules')
    op.drop_table('markets')
    op.drop_table('ingestion_logs')
    op.drop_table('film_locations')
    op.drop_table('experiences')
    op.drop_table('events')
    op.drop_table('dishes')
    op.drop_table('culture_elements')
    op.drop_table('cities')
    op.drop_table('attractions')
