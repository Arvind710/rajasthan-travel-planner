"""Output schema for the Phase 9 EV-P9-04 live-eval LLM judge
(`app/prompts/eval_judge/score_plan.v1.md`). Lives in `evals/`, not
`app/agents/schemas.py`, because this scorer is never part of the real
plan-generation pipeline -- only `evals/live_eval.py` calls it."""

from pydantic import BaseModel


class LiveJudgeScore(BaseModel):
    personalisation: int
    pacing_fatigue_realism: int
    narrative_arc: int
    constraint_compliance: int
    specificity: int
    budget_philosophy_fit: int
    taste_dial_consistency: int
    notes: str = ""

    def as_dict(self) -> dict[str, int]:
        return {
            "personalisation": self.personalisation,
            "pacing_fatigue_realism": self.pacing_fatigue_realism,
            "narrative_arc": self.narrative_arc,
            "constraint_compliance": self.constraint_compliance,
            "specificity": self.specificity,
            "budget_philosophy_fit": self.budget_philosophy_fit,
            "taste_dial_consistency": self.taste_dial_consistency,
        }
