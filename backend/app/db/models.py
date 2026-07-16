import uuid
from datetime import datetime, timezone
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class EntityEnvelopeMixin:
    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    name: Mapped[str] = mapped_column(String, nullable=False)
    slug: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    geo_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    geo_lon: Mapped[float | None] = mapped_column(Float, nullable=True)
    city_id: Mapped[str | None] = mapped_column(String, nullable=True)
    region_id: Mapped[str | None] = mapped_column(String, nullable=True)
    description: Mapped[str | None] = mapped_column(String, nullable=True)
    media: Mapped[list[str]] = mapped_column(JSONB, default=list)
    provenance: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    source_url: Mapped[str] = mapped_column(String, nullable=False)
    source_tier: Mapped[int | None] = mapped_column(Integer, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    embedding: Mapped[Any | None] = mapped_column(Vector(384), nullable=True)
    embedding_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    search_text: Mapped[str | None] = mapped_column(String, nullable=True)
    defunct: Mapped[bool] = mapped_column(Boolean, default=False)
    quarantined: Mapped[bool] = mapped_column(Boolean, default=False)


class Region(EntityEnvelopeMixin, Base):
    __tablename__ = "regions"


class City(EntityEnvelopeMixin, Base):
    __tablename__ = "cities"
    ideal_nights: Mapped[int | None] = mapped_column(Integer, nullable=True)
    seasonality_notes: Mapped[str | None] = mapped_column(String, nullable=True)


class Attraction(EntityEnvelopeMixin, Base):
    __tablename__ = "attractions"
    kind: Mapped[str] = mapped_column(String, nullable=False)
    kind_data: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)


class Stay(EntityEnvelopeMixin, Base):
    __tablename__ = "stays"
    tier: Mapped[str | None] = mapped_column(String, nullable=True)
    price_band: Mapped[str | None] = mapped_column(String, nullable=True)
    amenities: Mapped[list[str]] = mapped_column(JSONB, default=list)


class RoyalExperience(EntityEnvelopeMixin, Base):
    __tablename__ = "royal_experiences"


class Restaurant(EntityEnvelopeMixin, Base):
    __tablename__ = "restaurants"
    cuisine: Mapped[str | None] = mapped_column(String, nullable=True)
    price_band: Mapped[str | None] = mapped_column(String, nullable=True)


class Dish(EntityEnvelopeMixin, Base):
    __tablename__ = "dishes"


class Experience(EntityEnvelopeMixin, Base):
    __tablename__ = "experiences"
    ethics_tags: Mapped[list[str]] = mapped_column(JSONB, default=list)
    booking_window_days: Mapped[int | None] = mapped_column(Integer, nullable=True)


class WildlifePark(EntityEnvelopeMixin, Base):
    __tablename__ = "wildlife_parks"


class ParkZone(EntityEnvelopeMixin, Base):
    __tablename__ = "park_zones"
    park_id: Mapped[str] = mapped_column(String, ForeignKey("wildlife_parks.id"))


class TransportLeg(EntityEnvelopeMixin, Base):
    __tablename__ = "transport_legs"
    origin_city_id: Mapped[str | None] = mapped_column(String, nullable=True)
    destination_city_id: Mapped[str | None] = mapped_column(String, nullable=True)
    mode: Mapped[str | None] = mapped_column(String, nullable=True)


class RoadMatrix(Base):
    __tablename__ = "road_matrix"
    origin_city_id: Mapped[str] = mapped_column(String, primary_key=True)
    destination_city_id: Mapped[str] = mapped_column(String, primary_key=True)
    road_hours: Mapped[float] = mapped_column(Float, nullable=False)
    road_quality: Mapped[str | None] = mapped_column(String, nullable=True)
    scenic_rating: Mapped[float | None] = mapped_column(Float, nullable=True)


class ScenicRoute(EntityEnvelopeMixin, Base):
    __tablename__ = "scenic_routes"
    ordered_stops: Mapped[list[str]] = mapped_column(JSONB, default=list)


class ModeRule(Base):
    __tablename__ = "mode_rules"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    leg_pattern: Mapped[str] = mapped_column(String, nullable=False)
    months: Mapped[list[int]] = mapped_column(JSONB, nullable=False)
    profile_predicates: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    recommended_mode: Mapped[str | None] = mapped_column(String, nullable=True)
    veto_modes: Mapped[list[str]] = mapped_column(JSONB, default=list)
    reasoning_text: Mapped[str | None] = mapped_column(String, nullable=True)


class Rental(EntityEnvelopeMixin, Base):
    __tablename__ = "rentals"


class Event(EntityEnvelopeMixin, Base):
    __tablename__ = "events"
    is_fixed_date: Mapped[bool] = mapped_column(Boolean, default=False)
    fixed_date: Mapped[str | None] = mapped_column(String, nullable=True)


class EventDate(Base):
    __tablename__ = "event_dates"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String, ForeignKey("events.id"))
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    start_date: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    end_date: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class Story(EntityEnvelopeMixin, Base):
    __tablename__ = "stories"
    kind: Mapped[str] = mapped_column(String, nullable=False)
    entity_ref_table: Mapped[str | None] = mapped_column(String, nullable=True)
    entity_ref_id: Mapped[str | None] = mapped_column(String, nullable=True)
    tell_when: Mapped[str | None] = mapped_column(String, nullable=True)


class CultureElement(EntityEnvelopeMixin, Base):
    __tablename__ = "culture_elements"


class Viewpoint(EntityEnvelopeMixin, Base):
    __tablename__ = "viewpoints"
    subject: Mapped[str | None] = mapped_column(String, nullable=True)
    best_time: Mapped[str | None] = mapped_column(String, nullable=True)
    best_months: Mapped[list[int] | None] = mapped_column(JSONB, nullable=True)
    drone_allowed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)


class Market(EntityEnvelopeMixin, Base):
    __tablename__ = "markets"


class FilmLocation(EntityEnvelopeMixin, Base):
    __tablename__ = "film_locations"


class OffbeatSite(EntityEnvelopeMixin, Base):
    __tablename__ = "offbeat_sites"
    access_rules: Mapped[str | None] = mapped_column(String, nullable=True)
    permit_required: Mapped[bool | None] = mapped_column(Boolean, nullable=True)


class ClimateMonthly(Base):
    __tablename__ = "climate_monthly"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    city_id: Mapped[str] = mapped_column(String, ForeignKey("cities.id"))
    month: Mapped[int] = mapped_column(Integer, nullable=False)
    temp_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    temp_max: Mapped[float | None] = mapped_column(Float, nullable=True)
    rain_mm: Mapped[float | None] = mapped_column(Float, nullable=True)
    sunrise_time: Mapped[str | None] = mapped_column(String, nullable=True)
    sunset_time: Mapped[str | None] = mapped_column(String, nullable=True)


class PracticalIntel(EntityEnvelopeMixin, Base):
    __tablename__ = "practical_intel"


class ScamPattern(EntityEnvelopeMixin, Base):
    __tablename__ = "scam_patterns"


class TagVocab(Base):
    __tablename__ = "tag_vocab"
    tag: Mapped[str] = mapped_column(String, primary_key=True)
    description: Mapped[str | None] = mapped_column(String, nullable=True)


class TasteTag(Base):
    __tablename__ = "taste_tags"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entity_table: Mapped[str] = mapped_column(String, nullable=False)
    entity_id: Mapped[str] = mapped_column(String, nullable=False)
    tag: Mapped[str] = mapped_column(String, ForeignKey("tag_vocab.tag"), nullable=False)
    weight: Mapped[float] = mapped_column(Float, nullable=False)


# App Tables

class Trip(Base):
    __tablename__ = "trips"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class TravellerProfileRecord(Base):
    __tablename__ = "traveller_profiles"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    trip_id: Mapped[str] = mapped_column(String, ForeignKey("trips.id"))
    profile: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    schema_version: Mapped[str] = mapped_column(String, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class PlanRecord(Base):
    __tablename__ = "plans"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    trip_id: Mapped[str] = mapped_column(String, ForeignKey("trips.id"))
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    document: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    blackboard_checkpoint: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class AgentTrace(Base):
    __tablename__ = "agent_traces"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trip_id: Mapped[str] = mapped_column(String, ForeignKey("trips.id"))
    agent_name: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False)
    payload: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class LLMCall(Base):
    __tablename__ = "llm_calls"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trip_id: Mapped[str | None] = mapped_column(String, ForeignKey("trips.id"), nullable=True)
    agent_name: Mapped[str] = mapped_column(String, nullable=False)
    prompt_id: Mapped[str | None] = mapped_column(String, nullable=True)
    prompt_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tier: Mapped[str | None] = mapped_column(String, nullable=True)
    prompt_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    completion_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cost: Mapped[float | None] = mapped_column(Float, nullable=True)
    model: Mapped[str | None] = mapped_column(String, nullable=True)
    fixture_hit: Mapped[bool] = mapped_column(Boolean, default=False)
    error: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class LLMBudgetCounter(Base):
    __tablename__ = "llm_budget_counters"
    provider: Mapped[str] = mapped_column(String, primary_key=True)
    date: Mapped[str] = mapped_column(String, primary_key=True)
    requests_used: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    tokens_used: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class VerificationResultRecord(Base):
    __tablename__ = "verification_results"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    url: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class IngestionLog(Base):
    __tablename__ = "ingestion_logs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source: Mapped[str] = mapped_column(String, nullable=False)
    records_added: Mapped[int] = mapped_column(Integer, default=0)
    records_updated: Mapped[int] = mapped_column(Integer, default=0)
    failures: Mapped[int] = mapped_column(Integer, default=0)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    message: Mapped[str | None] = mapped_column(String, nullable=True)
