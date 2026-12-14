"""Hallucination gate (Phase 4 §4.7, cross-cutting). Runs before COMPOSE
completes: walks the PlanDocument and (a) mechanically verifies every entity
reference (`kb_ids`) resolves to a real KB row, and (b) scans LLM-authored
free text for proper-noun-shaped mentions of hotel/palace/fort/restaurant-
style names that aren't among the entities actually on the plan -- the
concrete shape of "an LLM invented a hotel name" (INV-1). Any violation:
the offending text is discarded and replaced with a deterministic fallback,
and the incident is logged (never silently).
"""

import logging
import re

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    Attraction,
    CultureElement,
    Experience,
    FilmLocation,
    Market,
    OffbeatSite,
    Restaurant,
    RoyalExperience,
    Stay,
    Viewpoint,
    WildlifePark,
)
from app.models.plan import PlanDocument
from app.orchestrator.blackboard import Blackboard

logger = logging.getLogger(__name__)

_ENTITY_TABLES = (
    Attraction, Stay, Restaurant, Experience, Viewpoint,
    OffbeatSite, WildlifePark, RoyalExperience, CultureElement, Market, FilmLocation,
)

_ENTITY_SUFFIX_WORDS = (
    "hotel", "palace", "haveli", "resort", "fort", "restaurant", "camp", "lodge", "mahal", "villa", "temple",
)
_PROPER_NOUN_RE = re.compile(r"\b([A-Z][a-zA-Z']+(?:\s+[A-Z][a-zA-Z']+){0,4})\b")


async def _resolve_kb_ids(session: AsyncSession, kb_ids: set[str]) -> set[str]:
    """One query per entity table (IN-list over every referenced id), not one
    query per (id, table) pair -- a 9-day plan can reference 25+ ids, and
    checking each sequentially against 11 tables was slow enough on a live
    DB round-trip to risk blowing COMPOSE's wall-clock budget."""
    if not kb_ids:
        return set()
    found: set[str] = set()
    for model in _ENTITY_TABLES:
        result = await session.execute(select(model.id).where(model.id.in_(kb_ids)))
        found.update(result.scalars().all())
        if found == kb_ids:
            break  # every id already resolved -- no need to check remaining tables
    return found


def _candidate_mentions(text: str) -> list[str]:
    return [
        m.group(1)
        for m in _PROPER_NOUN_RE.finditer(text)
        if any(w in m.group(1).lower() for w in _ENTITY_SUFFIX_WORDS)
    ]


def _known_names(plan: PlanDocument) -> set[str]:
    """Every entity name legitimately ON this plan. Must include stays and
    meal picks, not just activities -- otherwise prose that (correctly)
    mentions the plan's own hotel or restaurant gets falsely stripped as a
    hallucination."""
    names = {c.lower() for c in plan.at_a_glance.city_sequence}
    for day in plan.days:
        for activity in day.activities:
            names.add(activity.name.lower())
        for meal in day.meals:
            names.add(meal.restaurant_name.lower())
    for stay in plan.stays:
        for name in (stay.primary_stay, stay.runner_up, stay.cheaper_alternative, stay.splurge_alternative):
            if name:
                names.add(name.lower())
    return names


def _scan_and_clean(text: str | None, known_names: set[str], fallback: str) -> tuple[str | None, list[str]]:
    if not text:
        return text, []
    flagged = [
        mention
        for mention in _candidate_mentions(text)
        if not any(mention.lower() in known or known in mention.lower() for known in known_names)
    ]
    if flagged:
        return fallback, flagged
    return text, []


async def run_hallucination_gate(  # noqa: C901 -- known debt, one check per claim type
    session: AsyncSession, plan: PlanDocument, bb: Blackboard
) -> PlanDocument:
    """Mutates and returns `plan`; appends every strip to `bb.gate_incidents`
    (INV-3: no silent degradation -- this IS the visible artifact for this
    specific gate). Never raises -- a gate violation degrades the plan, it
    never fails the trip."""
    known_names = _known_names(plan)
    all_referenced_ids = {kid for day in plan.days for activity in day.activities for kid in activity.kb_ids}
    resolved_ids = await _resolve_kb_ids(session, all_referenced_ids)

    def _log_incident(location: str, field: str, flagged: list[str], original: str | None) -> None:
        incident = {"location": location, "field": field, "flagged_mentions": flagged, "original_text": original}
        bb.gate_incidents.append(incident)
        logger.warning(
            "hallucination_gate_violation trip_id=%s location=%s field=%s flagged=%r",
            bb.trip_id, location, field, flagged,
        )

    # (a) mechanical: every activity kb_id must resolve to a real KB row.
    for day in plan.days:
        clean_activities = []
        for activity in day.activities:
            bad_ids = [kid for kid in activity.kb_ids if kid not in resolved_ids]
            if bad_ids:
                _log_incident(f"day-{day.day_number}", f"activity:{activity.name}", bad_ids, activity.name)
                # Deterministic fallback: drop the unresolved entity reference
                # rather than the whole day -- keep the slot, strip the claim.
                activity.kb_ids = [kid for kid in activity.kb_ids if kid not in bad_ids]
                activity.name = "Unverified activity (removed)"
                activity.rationale = "This item referenced a place we couldn't verify in our knowledge base, so it was removed."
            clean_activities.append(activity)
        day.activities = clean_activities

    # (b) free-text scan: LLM-authored prose naming a hotel/palace/fort/etc.
    # not among the entities actually on this plan.
    for day in plan.days:
        cleaned, flagged = _scan_and_clean(
            day.rationale, known_names, f"See Day {day.day_number}'s schedule above for details."
        )
        if flagged:
            _log_incident(f"day-{day.day_number}", "rationale", flagged, day.rationale)
        day.rationale = cleaned

        for activity in day.activities:
            cleaned_a, flagged_a = _scan_and_clean(activity.rationale, known_names, "Scheduled per your preferences.")
            if flagged_a:
                _log_incident(f"day-{day.day_number}", f"activity_rationale:{activity.name}", flagged_a, activity.rationale)
            activity.rationale = cleaned_a

    cleaned_theme, flagged_theme = _scan_and_clean(plan.at_a_glance.trip_theme, known_names, "A personalized Rajasthan journey.")
    if flagged_theme:
        _log_incident("at_a_glance", "trip_theme", flagged_theme, plan.at_a_glance.trip_theme)
    plan.at_a_glance.trip_theme = cleaned_theme

    cleaned_rationale, flagged_rationale = _scan_and_clean(
        plan.reasoning.city_sequence_rationale, known_names, "See the route above for the full reasoning."
    )
    if flagged_rationale:
        _log_incident("reasoning", "city_sequence_rationale", flagged_rationale, plan.reasoning.city_sequence_rationale)
    plan.reasoning.city_sequence_rationale = cleaned_rationale

    return plan
