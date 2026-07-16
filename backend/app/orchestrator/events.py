from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, Field


class AgentStatusEvent(BaseModel):
    type: Literal["agent_status"] = "agent_status"
    agent: str
    city: str | None = None
    message: str


class QuestionItem(BaseModel):
    id: str
    text: str
    quick_options: list[str] = []


class QuestionEvent(BaseModel):
    type: Literal["question"] = "question"
    round: int
    questions: list[QuestionItem]


class SectionReadyEvent(BaseModel):
    type: Literal["section_ready"] = "section_ready"
    path: str
    content: Any


class PlanDeltaEvent(BaseModel):
    type: Literal["plan_delta"] = "plan_delta"
    json_patch: list[dict[str, Any]]


class DoneEvent(BaseModel):
    type: Literal["done"] = "done"
    plan_version: int


class ErrorEvent(BaseModel):
    type: Literal["error"] = "error"
    code: str
    message: str
    recoverable: bool


class NoticeEvent(BaseModel):
    """A non-error, non-terminal heads-up to the client -- e.g. a daily budget
    ceiling paused generation and it will resume on its own once quota resets."""

    type: Literal["notice"] = "notice"
    code: str
    message: str
    resume_at: str | None = None  # ISO-8601 UTC timestamp, when known


Event = Annotated[
    Union[
        AgentStatusEvent,
        QuestionEvent,
        SectionReadyEvent,
        PlanDeltaEvent,
        DoneEvent,
        ErrorEvent,
        NoticeEvent,
    ],
    Field(discriminator="type"),
]

EVENT_TYPES: dict[str, type[BaseModel]] = {
    "agent_status": AgentStatusEvent,
    "question": QuestionEvent,
    "section_ready": SectionReadyEvent,
    "plan_delta": PlanDeltaEvent,
    "done": DoneEvent,
    "error": ErrorEvent,
    "notice": NoticeEvent,
}


def parse_event(type_: str, payload: dict[str, Any]) -> BaseModel:
    return EVENT_TYPES[type_].model_validate(payload)
