import openai

from app.llm.adapters.base import AdapterResult
from app.llm.types import LLMLengthError, LLMProviderError

# Google AI Studio's OpenAI-compatible endpoint -- lets Gemini ride the same
# openai SDK + chat-completions shape as the other adapters instead of
# pulling in google-generativeai as a new dependency.
_GEMINI_OPENAI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"


class GeminiAdapter:
    def __init__(self, api_key: str) -> None:
        self._client = openai.AsyncOpenAI(api_key=api_key, base_url=_GEMINI_OPENAI_BASE_URL)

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
            raise LLMProviderError(f"gemini call failed: {e}") from e

        choice = resp.choices[0]
        if choice.finish_reason == "length":
            raise LLMLengthError(
                f"gemini response truncated for length (model={model}, max_tokens={max_tokens})"
            )
        usage = resp.usage
        return AdapterResult(
            text=choice.message.content or "",
            prompt_tokens=usage.prompt_tokens if usage else 0,
            completion_tokens=usage.completion_tokens if usage else 0,
        )
