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
