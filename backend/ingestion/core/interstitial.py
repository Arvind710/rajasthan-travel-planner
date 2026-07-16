"""EC-E-13: a source can start serving a bot-detection interstitial (200
status, garbage/placeholder HTML) instead of real content. A parser that
just returns 0 records can't tell that apart from "genuinely nothing here
today" -- this classifies it as a fetch-failure instead, so it gets backed
off and alarmed rather than silently accepted as an empty-but-valid page."""


class BotInterstitialError(Exception):
    """Raised when a 200 response's body doesn't contain any of the markers
    a real page for this source is expected to have."""


def check_not_interstitial(
    html: str, *, found_expected_marker: bool, min_body_len: int = 500, source_name: str = "",
) -> None:
    """Raises BotInterstitialError if the body is long enough to plausibly be
    a real page (not a blank/error stub) but none of the expected structural
    markers for this source were found while parsing it."""
    if len(html) >= min_body_len and not found_expected_marker:
        raise BotInterstitialError(
            f"{source_name or 'source'}: 200 response ({len(html)} bytes) contained none of "
            "the expected content markers -- likely a bot-detection interstitial, not real content."
        )
