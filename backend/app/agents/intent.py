"""Intent Extraction Agent (Phase 4 §4.1, architecture.md §4.3).

Deterministic pre-pass (language detect, date normalization, currency/number
extraction) hands compact hints to a single LLM step that fills a full
`TravellerProfile`. Every leaf the model fills must be `explicit` or
`inferred` (+confidence); everything else stays `unknown` -- enforced
structurally by `Slot`'s own validator (app/models/traveller.py), so a
response violating that contract fails schema validation and the gateway's
repair loop kicks in automatically. This module never invents facts; it only
extracts and structures what the user actually said.
"""

import re
from typing import Any

from langdetect import DetectorFactory, LangDetectException, detect
from pydantic import BaseModel

from app.llm.client import LLMGateway
from app.llm.types import ModelTier
from app.models.traveller import TravellerProfile
from app.orchestrator.blackboard import Tension

# langdetect's detection is otherwise non-deterministic across runs (it seeds
# from wall-clock by default) -- pin it so re-extraction is reproducible
# (INV-4) when replaying the same message text.
DetectorFactory.seed = 0

_DURATION_RE = re.compile(r"\b(\d{1,3})\s*[-\s]?(day|days|night|nights)\b", re.IGNORECASE)

_CURRENCY_RE = re.compile(
    # The amount group must START with a digit -- otherwise a stray comma
    # right after a currency code with no adjacent number (e.g. "budget in
    # NOK, say 5000 NOK") gets matched as a bogus zero-digit "amount".
    r"(₹|Rs\.?|INR|\$|USD|EUR|€|NOK|GBP|£)\s*(\d[\d,]*(?:\.\d+)?)\s*([kKmM])?"
    r"|(\d[\d,]*(?:\.\d+)?)\s*([kKmM])\b"
    # Suffix form: amount followed by a currency code (e.g. "5000 NOK").
    r"|(\d[\d,]*(?:\.\d+)?)\s*(INR|USD|EUR|NOK|GBP)\b",
    re.IGNORECASE,
)

_CURRENCY_SYMBOL_MAP = {
    "₹": "INR", "rs": "INR", "rs.": "INR", "inr": "INR",
    "$": "USD", "usd": "USD",
    "eur": "EUR", "€": "EUR",
    "nok": "NOK",
    "gbp": "GBP", "£": "GBP",
}


class CurrencyHint(BaseModel):
    raw: str
    currency: str | None
    amount_text: str


class PrePassHints(BaseModel):
    detected_language: str
    duration_days_hint: int | None = None
    date_phrases: list[str] = []
    currency_hints: list[CurrencyHint] = []


def detect_language(text: str) -> str:
    """Best-effort ISO-639-1 language code. Never raises -- EC-A-16 (gibberish/
    empty input) degrades to "en" rather than crashing the pre-pass."""
    stripped = text.strip()
    if not stripped:
        return "en"
    try:
        return detect(stripped)
    except LangDetectException:
        return "en"


def extract_duration_hint(text: str) -> int | None:
    """"8 days" / "5 nights" -> 8 / 5. First match wins (a message stating two
    different durations is exactly EC-A-03's contradiction case, left for the
    LLM step + tension detection, not resolved here)."""
    m = _DURATION_RE.search(text)
    if not m:
        return None
    return int(m.group(1))


_MONTH_NAMES = (
    "jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|january|february|march|april|"
    "june|july|august|september|october|november|december"
)
_DATE_SIGNAL_RE = re.compile(
    rf"\d|\b({_MONTH_NAMES})\b|\b(early|late|mid|spring|summer|monsoon|winter|autumn|fall)\b",
    re.IGNORECASE,
)


def extract_date_phrases(text: str) -> list[str]:
    """Free-text spans that look like date/season references ("late
    November", "8 December", "sometime in Feb"), via dateparser's search --
    used only as hints for the LLM, never as the final parsed value (the LLM
    reconciles ambiguity like "8 days" vs an actual date span)."""
    try:
        from dateparser.search import search_dates
    except ImportError:  # pragma: no cover - dependency always present in this repo
        return []

    found = search_dates(text, settings={"PREFER_DATES_FROM": "future", "STRICT_PARSING": False}) or []
    phrases = []
    for phrase, _dt in found:
        # Drop pure duration matches ("8 days in") -- extract_duration_hint
        # already owns those; keeping them here would double-count/confuse
        # the LLM about what's a date vs a length. Also drop noise matches
        # that carry no actual date signal (dateparser.search can flag bare
        # words like "We"/"30s" as candidates).
        if re.search(r"\b(day|days|night|nights)\b", phrase, re.IGNORECASE):
            continue
        if not _DATE_SIGNAL_RE.search(phrase):
            continue
        phrases.append(phrase.strip())
    return phrases


def extract_currency_hints(text: str) -> list[CurrencyHint]:
    hints: list[CurrencyHint] = []
    for m in _CURRENCY_RE.finditer(text):
        if m.group(1):  # symbol/code-prefixed form: "₹60,000" / "$1M"
            symbol = m.group(1).lower()
            currency = _CURRENCY_SYMBOL_MAP.get(symbol)
            amount_text = m.group(2) + (m.group(3) or "")
        elif m.group(4):  # bare "60k" -- currency unknown, left for the LLM to infer
            currency = None
            amount_text = m.group(4) + m.group(5)
        else:  # suffix form: "5000 NOK"
            currency = _CURRENCY_SYMBOL_MAP.get(m.group(7).lower())
            amount_text = m.group(6)
        hints.append(CurrencyHint(raw=m.group(0), currency=currency, amount_text=amount_text))
    return hints


def run_prepass(text: str) -> PrePassHints:
    """The deterministic pre-pass: no LLM call, pure text processing."""
    return PrePassHints(
        detected_language=detect_language(text),
        duration_days_hint=extract_duration_hint(text),
        date_phrases=extract_date_phrases(text),
        currency_hints=extract_currency_hints(text),
    )


# --- Tension detection (deterministic, post-extraction) --------------------
# Phase 4 §4.1: "contradictions ... recorded on the blackboard as tensions[]
# for Clarification." Each rule below is a narrow, explainable check -- never
# a silent auto-resolution (INV-2/INV-3 spirit: surfaced, not guessed away).

def _budget_style_value(profile: TravellerProfile) -> str | None:
    slot = profile.budget.budget_style
    return slot.value.value if slot.value is not None else None


def detect_tensions(profile: TravellerProfile) -> list[Tension]:
    tensions: list[Tension] = []

    # "backpacker budget" + "only palace/heritage-owned stays"
    budget_style = _budget_style_value(profile)
    chars_slot = profile.accommodation.property_character
    chars = [c.value for c in (chars_slot.value or [])]
    if budget_style == "backpacker" and chars and set(chars) <= {"palace", "boutique"}:
        tensions.append(
            Tension(
                id="tension-budget-vs-stay-character",
                slots=["budget.budget_style", "accommodation.property_character"],
                description=(
                    "You mentioned a backpacker budget but only palace/boutique stays -- "
                    "those are usually the priciest tier. Splurge on stays and keep everything "
                    "else lean, or keep stays modest throughout?"
                ),
            )
        )

    # Explicit trip_duration vs a duration implied by an explicit travel_dates
    # range that doesn't match (EC-A-03) -- both slots explicit and disagree.
    dates_slot = profile.fundamentals.travel_dates
    duration_slot = profile.fundamentals.trip_duration
    if dates_slot.status.value == "explicit" and duration_slot.status.value == "explicit":
        implied = _implied_duration_days(dates_slot.value)
        if implied is not None and duration_slot.value is not None and abs(implied - duration_slot.value) > 1:
            tensions.append(
                Tension(
                    id="tension-dates-vs-duration",
                    slots=["fundamentals.travel_dates", "fundamentals.trip_duration"],
                    description=(
                        f"Your dates ({dates_slot.value}) imply about {implied} days, but you also said "
                        f"{duration_slot.value} days -- which is right?"
                    ),
                )
            )

    # Jain diet + street-food adventurousness maxed (Jain-reliable kitchens
    # are a distinct, narrower set than general street food -- worth a check,
    # not a silent downgrade of the dietary constraint, per EC-A-14's spirit).
    dietary_slot = profile.party.dietary
    adventurousness = profile.party.street_food_adventurousness
    diets = [d.value for d in (dietary_slot.value or [])]
    if "jain" in diets and adventurousness.value is not None and adventurousness.value >= 4:
        tensions.append(
            Tension(
                id="tension-jain-vs-street-food",
                slots=["party.dietary", "party.street_food_adventurousness"],
                description=(
                    "You're Jain but also keen on street food -- we'll stick to Jain-reliable "
                    "stalls/kitchens only, never a general street-food free-for-all. Sound right?"
                ),
            )
        )

    return tensions


_MONTH_MIDPOINT = {
    "jan": 15, "feb": 14, "mar": 15, "apr": 15, "may": 15, "jun": 15,
    "jul": 15, "aug": 15, "sep": 15, "oct": 15, "nov": 15, "dec": 15,
}


def _implied_duration_days(raw: str | None) -> int | None:
    """Best-effort day count implied by a free-text date range, e.g.
    "10-15 Dec" -> 5. Returns None when it can't confidently tell (never
    guesses a number that would silently overwrite a real value)."""
    if not raw:
        return None
    m = re.search(r"\b(\d{1,2})\s*(?:st|nd|rd|th)?\s*[-–to]+\s*(\d{1,2})\b", raw, re.IGNORECASE)
    if m:
        start, end = int(m.group(1)), int(m.group(2))
        if end >= start:
            return end - start + 1
    return None


# --- LLM step ---------------------------------------------------------------

async def extract_profile(
    gateway: LLMGateway,
    *,
    trip_id: str,
    message: str,
    known_profile: TravellerProfile | None = None,
) -> tuple[TravellerProfile, int]:
    """Runs the pre-pass, then the single `intent/extract.v1` LLM call.
    Returns (profile, tokens_spent). `known_profile` -- when re-extracting
    over a CLARIFY answer -- is given as context so the model doesn't have to
    re-derive already-known slots and can reconcile new info against them
    (EC-B-02: a newer explicit statement wins; merge precedence itself is
    Traveller Profile Agent's job, app/agents/profile.py)."""
    hints = run_prepass(message)
    payload: dict[str, Any] = {
        "message": message,
        "hints": hints.model_dump(mode="json"),
        "known_profile": (known_profile or TravellerProfile()).model_dump(mode="json"),
    }
    result = await gateway.call(
        agent="intent",
        prompt_id="extract",
        payload=payload,
        output_schema=TravellerProfile,
        tier=ModelTier.GROQ_70B,
        max_output_tokens=1800,
        trip_id=trip_id,
    )
    return result.data, result.prompt_tokens + result.completion_tokens
