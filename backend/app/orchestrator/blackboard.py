from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.models.plan import PlanDocument
from app.models.traveller import TravellerProfile

# Exact state list per architecture.md §4.2 / phase-3 §4.3.
STATES = (
    "INTAKE",
    "CLARIFY",
    "PROFILE_FREEZE",
    "ROUTE_SEARCH",
    "SECTION_BUILD",
    "BUDGET_RECONCILE",
    "CRITIC_LOOP",
    "VERIFY",
    "COMPOSE",
    "DONE",
    "FAILED",
)

TERMINAL_STATES = ("DONE", "FAILED", "CANCELLED")

SECTION_BUILD_DOMAINS = ("local_intel", "itinerary", "stays", "transport", "food", "experiences")

# Shared with app/orchestrator/engine.py (structural enforcement) and
# states.py's ClarifyHandler/CriticLoopHandler (so a handler never bothers
# making an LLM call for a round the engine will discard anyway). Defined
# here, not in engine.py, since states.py cannot import engine.py without a
# circular import (engine.py already imports from states.py).
CLARIFY_MAX_ROUNDS = 2
CRITIC_MAX_ROUNDS = 2


class ConversationTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class Question(BaseModel):
    id: str
    text: str
    quick_options: list[str] = []
    # Phase 4 §4.2: dotted TravellerProfile path this question targets (e.g.
    # "fundamentals.travel_dates"), and which downstream decisions its answer
    # would change -- both are what "only ask if it would materially change
    # pruning/scoring" means mechanically, and what lets an answer withdraw
    # exactly the questions it resolves (EC-B-05).
    slot_path: str | None = None
    impacts: list[str] = []


class Tension(BaseModel):
    """Phase 4 §4.1: a contradiction between two extracted slots (e.g.
    "backpacker budget" + "only palace hotels"), surfaced to Clarification as
    one question rather than silently auto-resolved."""

    id: str
    slots: list[str]
    description: str
    resolved: bool = False


class DefaultApplied(BaseModel):
    """A "you decide" answer resolved via the persona-defaults table
    (problem-statement §4) instead of a real user answer -- disclosed in the
    plan's reasoning layer, never silently assumed."""

    slot_path: str
    value: Any
    reason: str


class RejectedCity(BaseModel):
    city: str
    reason: str


class RouteCandidateAudit(BaseModel):
    """Phase 4 §4.4: full numeric audit trail for one enumerated circuit."""

    candidate_id: str
    city_sequence: list[str]
    nights_per_city: dict[str, int]
    total_road_hours: float
    taste_fit_score: float
    festival_bonus: float
    backtrack_penalty: float
    fatigue_penalty: float
    total_score: float
    open_jaw: bool = False
    rejected_cities: list[RejectedCity] = []


class Blackboard(BaseModel):
    """The single shared, typed, checkpointable state for one trip's plan generation."""

    trip_id: str
    profile: TravellerProfile = TravellerProfile()
    conversation: list[ConversationTurn] = []

    # Phase 4: contradictions detected during intake, resolved (one question
    # each) during CLARIFY.
    tensions: list[Tension] = []
    defaults_applied: list[DefaultApplied] = []

    # Phase 4.3: frozen profile + derived taste vector / hard constraints.
    # Once set, ProfileFreezeHandler refuses to run again for this trip
    # (mutate-after-freeze raises -- see app/agents/profile.py::freeze).
    profile_frozen: TravellerProfile | None = None
    taste_vector: dict[str, float] = {}
    hard_constraints: dict[str, Any] = {}

    candidates: dict[str, list[Any]] = {}
    route: dict[str, Any] | None = None
    route_candidates: list[RouteCandidateAudit] = []
    chosen_route_id: str | None = None
    # Phase 4.5: per-day working state (deterministic packer output) keyed by
    # day number, each activity carrying machine-readable reasons[] (rule ids
    # + values) -- the raw material the narrate LLM step turns into prose.
    # Kept loose (dicts) since the rule set is intentionally free-form/growing;
    # the typed, LLM-narrated result lands in draft_plan.days (app/models/plan.py).
    itinerary_working: list[dict[str, Any]] = []
    draft_plan: PlanDocument | None = None
    ledger: dict[str, Any] | None = None
    # Phase 5.5: Local Intelligence Agent output (events/climate/park
    # closures/scam patterns/solo-female notes for the exact routed cities +
    # travel window) -- consumed by itinerary/transport/composer per
    # phase-5-full-agent-roster.md §4.5.
    local_context: dict[str, Any] | None = None
    # Phase 5.2: intra-city transport default per city name (metro/auto/Uber
    # availability etc.) -- Composer folds this into LogisticsDossier.
    transport_intracity_defaults: dict[str, str] = {}
    # Phase 5.2/5.4: shared, deadline-ordered booking checklist -- Transport
    # contributes leg/train/permit-window estimates, Experiences later
    # refines/adds entries once it actually schedules a specific activity
    # (same kb_id de-dupes in favour of the more precise entry). Composer
    # sorts this into LogisticsDossier.booking_checklist.
    booking_checklist: list[dict[str, Any]] = []
    critic_findings: list[dict[str, Any]] = []
    # Phase 5.7: cumulative OpenAI $ spend for this trip's critic rounds
    # (EC-F-12's $0.05/plan hard stop) and blocker/major findings that
    # survived every re-run attempt -- shipped visibly on the plan
    # (EC-F-11), never silently dropped.
    critic_spend_usd: float = 0.0
    quality_flags: list[str] = []
    verification: dict[str, Any] | None = None
    # Phase 4.7: hallucination-gate incidents (offending LLM text discarded,
    # deterministic fallback substituted) -- INV-3's "no silent degradation"
    # visible artifact for this specific gate.
    gate_incidents: list[dict[str, Any]] = []

    # Phase 4.2 CLARIFY bookkeeping: cumulative slot paths already asked
    # (never re-ask across rounds) and the paths asked in the round just
    # answered (engine.py clears `pending_questions` before re-entering
    # CLARIFY on resume, so this is what lets the handler know which slots
    # a "you decide" reply applies to).
    clarify_asked_paths: list[str] = []
    clarify_last_round_slots: list[str] = []
    # Deterministic, factual notices already surfaced (e.g. seasonal heat
    # warnings) -- avoids re-publishing the same NoticeEvent every round.
    contextual_warnings: list[str] = []

    state: str = "INTAKE"
    state_history: list[str] = []
    token_spend: dict[str, int] = {}

    # Bookkeeping needed for wait-states / bounded loops (not in the spec's
    # headline field list, but required to implement CLARIFY ≤2 rounds and
    # CRITIC_LOOP ≤2 rounds as a resumable wait-state machine).
    clarify_round: int = 0
    critic_round: int = 0
    pending_questions: list[Question] | None = None
    section_build_progress: list[str] = []
    error: dict[str, Any] | None = None

    # EC-B-03: wall-clock timestamp of the last checkpoint, used on resume() to
    # detect a long gap (e.g. user abandons at CLARIFY, returns days later) and
    # trigger date revalidation. Not monotonic/fake-clock-driven -- this is
    # real wall time, independent of the LLM budgeter's injectable Clock.
    checkpoint_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    # EC-F-08/EC-I-10: idempotency keys of messages already applied to this
    # trip, so a duplicate delivery (double-tap, at-least-once retry) is a
    # no-op instead of a second execution / second token charge.
    processed_message_keys: dict[str, str] = {}

    def record_transition(self, new_state: str) -> None:
        self.state_history.append(self.state)
        self.state = new_state

    def reset_for_reentry(self) -> None:
        """Clears per-run derived state before re-entering the pipeline from
        a terminal state (wide revision -> ROUTE_SEARCH/SECTION_BUILD, or a
        message to a FAILED trip). Without this, `section_build_progress`
        still lists every domain and SECTION_BUILD skips them all -- the
        "rebuilt" plan would silently keep every stale section -- and
        accumulator fields (booking_checklist) would double up. Kept:
        profile_frozen/taste_vector/hard_constraints (the contract),
        draft_plan (plan_version bump base), conversation/tensions/
        defaults_applied/contextual_warnings/gate_incidents (history),
        critic_spend_usd (the $ cap is per-plan across its whole life)."""
        self.section_build_progress = []
        self.candidates = {}
        self.itinerary_working = []
        self.booking_checklist = []
        self.transport_intracity_defaults = {}
        self.local_context = None
        self.ledger = None
        self.verification = None
        self.quality_flags = []
        self.critic_round = 0
        self.error = None

    def spend(self, tier: str, tokens: int) -> None:
        self.token_spend[tier] = self.token_spend.get(tier, 0) + tokens
