import uuid
from datetime import datetime, timezone
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    false,
)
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
    # Item #2: a gateway is an entry point to Rajasthan (Delhi, Mumbai, ...),
    # not a destination. It is a valid leg endpoint for the arrival hop from
    # the traveller's home origin, but must never enter destination routing /
    # circuit enumeration (see dal.discover.list_cities).
    is_gateway: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=false())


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
    # Phase 8 §4.3: guest-first auth. `guest_id` is the anonymous UUID minted
    # into the signed httpOnly cookie at first visit -- it's how a later
    # login knows which pre-login trips to adopt. `owner_id` is the Supabase
    # user id once claimed (null forever for a trip nobody ever logs in for).
    guest_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    owner_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    # Phase 8 §4.5/EC-I-07: set the instant `DELETE /me` (or the guest
    # equivalent) asks to cancel a trip whose generation is still running --
    # the engine's state loop checks this at the next state boundary and
    # stops there rather than mid-state, before the row itself is deleted.
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class TravellerProfileRecord(Base):
    __tablename__ = "traveller_profiles"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    trip_id: Mapped[str] = mapped_column(String, ForeignKey("trips.id", ondelete="CASCADE"))
    profile: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    schema_version: Mapped[str] = mapped_column(String, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class PlanRecord(Base):
    __tablename__ = "plans"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    trip_id: Mapped[str] = mapped_column(String, ForeignKey("trips.id", ondelete="CASCADE"))
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    document: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    blackboard_checkpoint: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    # Phase 8 §4.1: PDF is cached per plan_version (rendering a WeasyPrint
    # doc is not free) -- keyed off this row since it's already versioned
    # per-plan. NULL until the first PDF request for this version.
    pdf_cache: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    pdf_cached_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Phase 8 §4.9 (nightly link re-check for saved plans, EC-G-07/EC-E-05
    # ops side): set when a scheduled job finds a tombstoned/dead entity in
    # an already-DONE plan -- surfaced as an in-app notice on next load, with
    # a one-tap "re-run stays for this city" affordance.
    stale_entity_flags: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)


class AgentTrace(Base):
    __tablename__ = "agent_traces"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trip_id: Mapped[str] = mapped_column(String, ForeignKey("trips.id", ondelete="CASCADE"))
    agent_name: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False)
    payload: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class LLMCall(Base):
    __tablename__ = "llm_calls"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trip_id: Mapped[str | None] = mapped_column(String, ForeignKey("trips.id", ondelete="CASCADE"), nullable=True)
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


# Phase 8 tables


class ShareToken(Base):
    """§4.2: `POST /trips/{id}/share` mints one of these (32-byte urlsafe
    token); `GET /shared/{token}` resolves it. `revoked_at` makes revocation
    immediate (checked on every read, not cached); `expires_at` is optional
    (None = no expiry)."""

    __tablename__ = "share_tokens"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    trip_id: Mapped[str] = mapped_column(String, ForeignKey("trips.id", ondelete="CASCADE"), index=True)
    token: Mapped[str] = mapped_column(String, nullable=False, unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Feedback(Base):
    """§4.4 admin panel's "plan-quality telemetry hooks": one row per
    thumbs-up/down a user gives a plan section, via `POST /feedback`."""

    __tablename__ = "feedback"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trip_id: Mapped[str] = mapped_column(String, ForeignKey("trips.id", ondelete="CASCADE"), index=True)
    section: Mapped[str] = mapped_column(String, nullable=False)
    rating: Mapped[str] = mapped_column(String, nullable=False)  # "up" | "down"
    comment: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


# Phase 9 tables


class ProductEvent(Base):
    """Problem-statement §12 success-metrics instrumentation, via a
    lightweight `POST /events` -- first-party only, no third-party
    analytics SaaS (privacy posture). One row per event; `section_thumbs`
    reuses the existing `Feedback` table above rather than duplicating it,
    and "edit depth" is computed by counting `regeneration_requested` rows
    per trip rather than stored as its own event. `trip_id` is nullable
    (some events -- felt_personal_survey, return_visit -- are meaningful
    without one still tying to owner_id) but has no FK/CASCADE: an event
    row is an append-only fact log, and must survive a trip's deletion
    (EC-I-07 cascade) so aggregate metrics stay accurate across the
    lifetime of the product, not just currently-live trips."""

    __tablename__ = "product_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String, nullable=False, index=True)
    trip_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    owner_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    guest_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    properties: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, index=True)
