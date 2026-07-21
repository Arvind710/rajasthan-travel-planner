"""LLM output schemas shared by the Phase 4 real agents (one dotted path per
prompt's `output_schema` frontmatter key -- app/llm/prompts.py resolves it)."""

from pydantic import BaseModel


class PhrasedQuestion(BaseModel):
    slot_path: str  # dotted TravellerProfile path, or "tension:<id>"
    text: str
    quick_options: list[str] = []


class ClarifyPhraseResult(BaseModel):
    questions: list[PhrasedQuestion]


class RoutingJustifyResult(BaseModel):
    chosen_candidate_id: str
    why: str
    rejected: list[str] = []  # "<rejected candidate id or city>: <quantified reason>" lines


class DayNarration(BaseModel):
    day_number: int
    theme: str
    rationale: str
    activity_rationales: dict[str, str] = {}  # activity name -> short rationale prose


class ItineraryNarrateResult(BaseModel):
    days: list[DayNarration]


class ComposerPolishResult(BaseModel):
    trip_theme: str
    best_single_decision: str
    reasoning_intro: str


# --- Phase 5 -----------------------------------------------------------------


class CityStayJustification(BaseModel):
    city: str
    why_this_beat_runner_up: str
    room_type_advice: str
    neighbourhood_note: str


class StaysJustifyResult(BaseModel):
    cities: list[CityStayJustification]


class RankedCandidate(BaseModel):
    id: str
    reason: str = ""  # one short grounded line on why this ranks where it does


class RerankGroupResult(BaseModel):
    key: str  # echoes an input group key (e.g. a city name); unknown keys are dropped
    ranking: list[RankedCandidate]


class RerankResult(BaseModel):
    """Output of the confidence-gated reranker (app/agents/rerank.py). The
    model only REORDERS candidate ids it was given -- grounding code drops any
    id/key it did not recognise, so it can never introduce a fact."""

    groups: list[RerankGroupResult]


class LegTradeoff(BaseModel):
    leg: str  # "<origin> -> <destination>"
    tradeoff_prose: str


class TransportTradeoffsResult(BaseModel):
    legs: list[LegTradeoff]


class RestaurantCuration(BaseModel):
    restaurant_id: str
    curation_note: str
    dish_descriptions: dict[str, str] = {}  # dish name -> short description


class FoodCurateResult(BaseModel):
    restaurants: list[RestaurantCuration]


class BudgetPhraseResult(BaseModel):
    summary: str
    levers: list[str] = []


class CriticFinding(BaseModel):
    dimension: str
    score: int
    issue: str
    severity: str  # blocker | major | minor
    target_path: str
    suggested_fix: str


class CriticReviewResult(BaseModel):
    findings: list[CriticFinding] = []


class RevisionClassifyResult(BaseModel):
    intent: str  # swap_activity | change_hotel | adjust_pace | change_budget | add_city | remove_city | date_shift | unknown
    target_day: int | None = None
    target_city: str | None = None
    notes: str = ""
