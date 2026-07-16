from typing import NamedTuple, Protocol


class AdapterResult(NamedTuple):
    text: str
    prompt_tokens: int
    completion_tokens: int


class Adapter(Protocol):
    async def complete(
        self, *, system: str | None, user: str, model: str, max_tokens: int
    ) -> AdapterResult: ...
