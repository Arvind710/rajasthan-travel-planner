from functools import lru_cache

import tiktoken


@lru_cache(maxsize=1)
def _encoding() -> tiktoken.Encoding:
    return tiktoken.get_encoding("cl100k_base")


def estimate_tokens(text: str) -> int:
    """A tiktoken-style estimate. Not exact for llama tokenizers, but close
    enough to pace the budgeter conservatively."""
    return len(_encoding().encode(text))


TRUNCATION_MARKER = "\n\n...[truncated -- input exceeded the model's context allowance]...\n\n"


def truncate_to_token_cap(text: str, max_tokens: int) -> tuple[str, bool]:
    """Deterministic head+tail retention truncation (EC-A-06): if `text` is
    under the cap, returned unchanged. Otherwise keeps roughly the first and
    last halves (each token-budgeted, minus the marker's own cost) and splices
    in `TRUNCATION_MARKER` so both the request's intent and its conclusion
    survive, and the caller can tell truncation happened."""
    enc = _encoding()
    tokens = enc.encode(text)
    if len(tokens) <= max_tokens:
        return text, False

    marker_tokens = len(enc.encode(TRUNCATION_MARKER))
    budget = max(max_tokens - marker_tokens, 0)
    head_budget = budget // 2
    tail_budget = budget - head_budget

    head = enc.decode(tokens[:head_budget]) if head_budget else ""
    tail = enc.decode(tokens[-tail_budget:]) if tail_budget else ""
    return head + TRUNCATION_MARKER + tail, True
