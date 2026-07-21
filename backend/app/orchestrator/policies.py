from dataclasses import dataclass


@dataclass(frozen=True)
class FailurePolicy:
    """Per-state failure handling, encoded as data (not scattered try/except)."""

    wall_clock_budget_s: float = 20.0
    max_retries: int = 3
    backoff_base_s: float = 1.0
    on_provider_down: str = "fail"  # "fail" | "degrade" | "pause"
    on_timeout: str = "fail"  # "fail" | "degrade"
    degrade_to: str | None = None
    degrade_note: str | None = None


DEFAULT_POLICY = FailurePolicy()

# Per architecture.md §4.2: Groq 429 -> budgeter queue + "still thinking" status
# (handled by TokenBudgeter.acquire blocking, surfaced via agent_status on retry);
# provider down -> 3x backoff then degrade; state wall-clock overrun -> degrade or FAILED.
#
# EC-F-02's pre/post-PROFILE_FREEZE split: states before the freeze boundary
# either degrade gracefully (CLARIFY) or "pause" -- stay in place, trip saved,
# friendly notice, resumable once the provider recovers (INTAKE). States after
# the freeze boundary degrade forward to COMPOSE so the trip still finishes
# deterministically (with whatever sections did complete), the plan is
# produced in "degraded" mode, and CRITIC_LOOP/VERIFY skips are labelled
# unreviewed/unverified respectively.
STATE_POLICIES: dict[str, FailurePolicy] = {
    # INTAKE/CLARIFY: 45s, not 15 -- same lesson COMPOSE's comment records
    # below. Each is one LLM call, and on the Groq free tier that call's
    # latency is not ours to control: seen live at 11-13.3s per `intent`
    # call (2026-07-21), which plus TPM pacing + checkpoint round trips
    # blew a 15s budget on EVERY attempt -- the call would complete on the
    # wire and then be cancelled before parse/checkpoint, so the trip
    # stayed paused at INTAKE forever while each stream-triggered resume
    # burned another ~3-4K tokens of real daily quota for nothing.
    "INTAKE": FailurePolicy(
        wall_clock_budget_s=45.0,
        max_retries=3,
        on_provider_down="pause",
        on_timeout="pause",
        degrade_note="we couldn't reach the planning service -- please try again soon; your message is saved",
    ),
    "CLARIFY": FailurePolicy(
        wall_clock_budget_s=45.0,
        max_retries=3,
        on_provider_down="degrade",
        on_timeout="degrade",
        degrade_to="PROFILE_FREEZE",
        degrade_note="clarification skipped; proceeding with what we know",
    ),
    "ROUTE_SEARCH": FailurePolicy(
        wall_clock_budget_s=20.0,
        max_retries=3,
        on_provider_down="degrade",
        on_timeout="degrade",
        degrade_to="COMPOSE",
        degrade_note="degraded",
    ),
    "SECTION_BUILD": FailurePolicy(
        wall_clock_budget_s=20.0,
        max_retries=3,
        on_provider_down="degrade",
        on_timeout="degrade",
        degrade_to="COMPOSE",
        degrade_note="degraded",
    ),
    "BUDGET_RECONCILE": FailurePolicy(
        wall_clock_budget_s=20.0,
        max_retries=3,
        on_provider_down="degrade",
        on_timeout="degrade",
        degrade_to="COMPOSE",
        degrade_note="degraded",
    ),
    "CRITIC_LOOP": FailurePolicy(
        wall_clock_budget_s=30.0,
        max_retries=3,
        on_provider_down="degrade",
        on_timeout="degrade",
        degrade_to="VERIFY",
        degrade_note="unreviewed",
    ),
    # VERIFY's own link-check pool enforces a 15s internal wall-clock budget
    # (app/agents/verify.py::WALL_CLOCK_BUDGET_S) and then still needs a
    # moment to classify stragglers `unverified` and stamp coverage. The
    # outer budget must exceed the inner one, or the engine cancels the
    # handler right as it's finishing and the partial-coverage result
    # (EC-G-04's whole point) is lost.
    "VERIFY": FailurePolicy(
        wall_clock_budget_s=25.0,
        max_retries=1,
        on_provider_down="degrade",
        on_timeout="degrade",
        degrade_to="COMPOSE",
        degrade_note="unverified",
    ),
    # Phase 4: COMPOSE now does real work (one LLM polish call over the full
    # route/day-theme payload, then the hallucination gate's DB scan across
    # every entity referenced in the plan). For a token-heavy trip (many
    # itinerary/narrate calls earlier in the same run), the token budgeter's
    # 60s TPM sliding window (architecture.md §4.4: 11K TPM soft cap) can
    # itself make acquire() block for close to a full minute before this
    # call is even sent -- budgeted generously so that pacing (expected,
    # not a bug) doesn't read as a timeout failure.
    "COMPOSE": FailurePolicy(
        wall_clock_budget_s=75.0,
        max_retries=3,
    ),
}


def policy_for(state: str) -> FailurePolicy:
    return STATE_POLICIES.get(state, DEFAULT_POLICY)
