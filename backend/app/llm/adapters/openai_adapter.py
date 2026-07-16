import openai

from app.llm.adapters.base import AdapterResult
from app.llm.types import LLMLengthError, LLMProviderError


class OpenAIAdapter:
    def __init__(self, api_key: str) -> None:
        self._client = openai.AsyncOpenAI(api_key=api_key)

    async def complete(
        self, *, system: str | None, user: str, model: str, max_tokens: int
    ) -> AdapterResult:
        messages: list[dict[str, str]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": user})
        try:
            resp = await self._client.chat.completions.create(
                model=model,
                messages=messages,  # type: ignore[call-overload]
                max_tokens=max_tokens,
                response_format={"type": "json_object"},
                temperature=0.0,
            )
        except openai.OpenAIError as e:
            raise LLMProviderError(f"openai call failed: {e}") from e

        choice = resp.choices[0]
        if choice.finish_reason == "length":
            raise LLMLengthError(
                f"openai response truncated for length (model={model}, max_tokens={max_tokens})"
            )
        usage = resp.usage
        return AdapterResult(
            text=choice.message.content or "",
            prompt_tokens=usage.prompt_tokens if usage else 0,
            completion_tokens=usage.completion_tokens if usage else 0,
        )
