"""EV-P3-14 / EC-A-06: a 2,000+ word essay input must be deterministically
pre-truncated to a token cap with head+tail retention -- the call stays within
its allowance, nothing crashes, and the truncation is visible (not silent).
"""

import pytest

from app.llm.tokens import TRUNCATION_MARKER, estimate_tokens, truncate_to_token_cap


@pytest.mark.phase3
@pytest.mark.ec("EC-A-06")
def test_p3_15_short_text_passes_through_unchanged():
    text = "Plan me a 5-day trip to Udaipur."
    result, truncated = truncate_to_token_cap(text, max_tokens=6000)
    assert result == text
    assert truncated is False


@pytest.mark.phase3
@pytest.mark.ec("EC-A-06")
def test_p3_15_long_essay_truncated_to_cap_with_head_and_tail_retained():
    head_sentence = "I want a romantic honeymoon trip to Rajasthan in December. "
    tail_sentence = "Please make sure to include a camel safari at sunset in Jaisalmer."
    filler = "We also enjoy museums and long walks and quiet cafes. " * 600  # ~2000+ words
    essay = head_sentence + filler + tail_sentence

    assert estimate_tokens(essay) > 6000  # confirm this fixture actually needs truncating

    result, truncated = truncate_to_token_cap(essay, max_tokens=500)

    assert truncated is True
    assert TRUNCATION_MARKER in result
    # Both the stated intent (head) and its conclusion (tail) survive.
    assert "romantic honeymoon" in result
    assert "camel safari at sunset in Jaisalmer" in result
    # Stays within the declared allowance (a little slack for the marker's own tokens).
    assert estimate_tokens(result) <= 500 + 5


@pytest.mark.phase3
@pytest.mark.ec("EC-A-06")
def test_p3_15_truncation_never_crashes_on_pathological_small_caps():
    text = "word " * 1000
    result, truncated = truncate_to_token_cap(text, max_tokens=1)
    assert truncated is True
    assert isinstance(result, str)
