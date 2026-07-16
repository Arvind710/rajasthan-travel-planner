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

TERMINAL_STATES = ("DONE", "FAILED")

SECTION_BUILD_DOMAINS = ("itinerary", "stays", "transport", "food", "experiences")


class ConversationTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class Question(BaseModel):
    id: str
    text: str
    quick_options: list[str] = []


class Blackboard(BaseModel):
    """The single shared, typed, checkpointable state for one trip's plan generation."""

    trip_id: str
    profile: TravellerProfile = TravellerProfile()
    conversation: list[ConversationTurn] = []

    candidates: dict[str, list[Any]] = {}
    route: dict[str, Any] | None = None
    draft_plan: PlanDocument | None = None
    ledger: dict[str, Any] | None = None
    critic_findings: list[dict[str, Any]] = []
    verification: dict[str, Any] | None = None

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

    def spend(self, tier: str, tokens: int) -> None:
        self.token_spend[tier] = self.token_spend.get(tier, 0) + tokens
