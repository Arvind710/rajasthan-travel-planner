from pydantic import BaseModel


class StubEchoResult(BaseModel):
    """Trivial output schema used by Phase 3 stub-agent prompts.

    Real agents (Phase 4-5) get their own typed schemas; this only exists to
    exercise the gateway/budgeter/fixture machinery end-to-end.
    """

    note: str
    ok: bool = True
