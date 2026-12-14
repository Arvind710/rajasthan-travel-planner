"""Claude adapter (Anthropic Messages API).

Replaces the Groq free tier as the default provider. The gateway's tiers are
logical (large / small / verify); under `LLM_PROVIDER=anthropic` every tier is
served by one Claude model (`settings.CLAUDE_MODEL`, Haiku 5.5 by default), so
replay fixtures -- keyed by tier *name*, not model -- stay valid.

Notes for Claude Haiku 5.5:
- no sampling parameters (temperature/top_p/top_k return 400) and no assistant
  prefill; JSON is asked for in the prompt and validated by the gateway, which
  already runs one repair retry;
- thinking is adaptive and counts toward max_tokens, so the request adds
  headroom on top of the caller's output budget and keeps effort low;
- read text by block type: a response can start with (empty) thinking blocks.
"""

from typing import Any

import anthropic

from app.llm.adapters.base import AdapterResult
from app.llm.types import LLMLengthError, LLMProviderError

JSON_INSTRUCTION = (
    "Respond with ONLY a single valid JSON object that matches the schema described "
    "in the user message. No prose before or after it, no markdown fences."
)

# Thinking shares max_tokens with the answer; leave room so a correct answer
# isn't cut off after the model has thought.
THINKING_HEADROOM_TOKENS = 2048


def _strip_fences(text: str) -> str:
    t = text.strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1] if "\n" in t else ""
        if t.rstrip().endswith("```"):
            t = t.rstrip()[:-3]
    return t.strip()


class AnthropicAdapter:
    def __init__(self, api_key: str | None, effort: str = "low", timeout_s: float = 60.0) -> None:
        # api_key=None lets the SDK resolve credentials itself (ANTHROPIC_API_KEY,
        # or a local `ant auth login` profile during development).
        if api_key:
            self._client = anthropic.AsyncAnthropic(api_key=api_key, timeout=timeout_s, max_retries=2)
        else:
            self._client = anthropic.AsyncAnthropic(timeout=timeout_s, max_retries=2)
        self._effort = effort

    async def complete(
        self, *, system: str | None, user: str, model: str, max_tokens: int
    ) -> AdapterResult:
        system_text = f"{system}\n\n{JSON_INSTRUCTION}" if system else JSON_INSTRUCTION
        params: dict[str, Any] = {
            "model": model,
            "max_tokens": max_tokens + THINKING_HEADROOM_TOKENS,
            "system": [{"type": "text", "text": system_text, "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": user}],
            "output_config": {"effort": self._effort},
        }
        try:
            resp = await self._client.messages.create(**params)
        except anthropic.APIError as e:
            raise LLMProviderError(f"anthropic call failed: {e}") from e

        if resp.stop_reason == "refusal":
            raise LLMProviderError(f"anthropic refused the request (model={model})")
        if resp.stop_reason == "max_tokens":
            raise LLMLengthError(
                f"anthropic response truncated for length (model={model}, max_tokens={max_tokens})"
            )
        text = "".join(b.text for b in resp.content if getattr(b, "type", None) == "text")
        usage = resp.usage
        prompt_tokens = (
            (usage.input_tokens or 0)
            + (getattr(usage, "cache_read_input_tokens", 0) or 0)
            + (getattr(usage, "cache_creation_input_tokens", 0) or 0)
        )
        return AdapterResult(
            text=_strip_fences(text),
            prompt_tokens=prompt_tokens,
            completion_tokens=usage.output_tokens or 0,
        )
