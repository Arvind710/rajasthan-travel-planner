"""Local Intelligence Agent (Phase 5 §4.5, architecture.md §4.3).

Pure code -- no LLM step. For the exact routed cities and travel window:
festival alignment (an opportunity worth a price/crowd warning for a
crowd-tolerant traveller, or a reroute-worth conflict for a crowd-averse
one), climate normals + heat/monsoon/fog advisories, wildlife-park seasonal
closures, scam patterns per routed city, solo-female notes when flagged.
Writes the shared `bb.local_context` dict consumed by
itinerary/transport/composer, and re-derives clarify.py's intake-time hard
seasonal warning against the ACTUAL routed cities + resolved dates -- a
stronger, later-stage reinforcement of the raw-message heuristic CLARIFY
used before the circuit was even chosen.
"""

from datetime import date
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.dal import local_intel as local_intel_dal
from app.dal.events import overlapping_events
from app.models.kb import EntityEnvelope
from app.models.traveller import TravellerProfile

_HEAT_MONTHS = {4, 5, 6}
_MONSOON_MONTHS = {7, 8, 9}
_FOG_MONTHS = {12, 1}
# Matches app/agents/clarify.py's own _DESERT_KEYWORDS vocabulary so the two
# warnings never drift in what counts as a "desert leg".
_DESERT_CITY_KEYWORDS = ("jaisalmer", "bikaner", "sam", "khuri", "thar")


async def festival_alignment(
    session: AsyncSession, city_id: str, city_name: str, start: date, end: date, crowd_tolerance: int
) -> dict[str, Any] | None:
    events = await overlapping_events(session, city_id, start, end)
    if not events:
        return None
    names = [e.name for e in events]
    if crowd_tolerance >= 6:
        return {
            "city": city_name,
            "kind": "opportunity",
            "events": names,
            "note": (
                f"Your dates align with {', '.join(names)} in {city_name} -- a real highlight, but expect "
                "higher prices and crowds; book stays/transport earlier than usual."
            ),
        }
    return {
        "city": city_name,
        "kind": "conflict",
        "events": names,
        "note": (
            f"Your dates overlap {', '.join(names)} in {city_name}, which will mean heavy crowds -- consider "
            "shifting nights here or rerouting around the peak days if that matters to you."
        ),
    }


def climate_advisory(city_name: str, month: int, climate: dict[str, Any] | None) -> str | None:
    parts = []
    if month in _HEAT_MONTHS:
        parts.append("peak heat season (often 40-45C+ by midday)")
    if month in _MONSOON_MONTHS:
        parts.append("monsoon season (occasional heavy rain; some rural roads may be affected)")
    if month in _FOG_MONTHS:
        parts.append("winter fog season (early-morning train/flight delays are common)")
    if not parts:
        return None
    normals = ""
    if climate and climate.get("temp_max") is not None and climate.get("temp_min") is not None:
        normals = f" (KB normals: {climate['temp_min']}-{climate['temp_max']}C, {climate.get('rain_mm') or 0}mm rain)"
    return f"{city_name} in this month: {'; '.join(parts)}{normals}."


def solo_female_notes(profile_frozen: TravellerProfile, scam_patterns: list[EntityEnvelope]) -> list[str] | None:
    if not profile_frozen.party.solo_female_mode.value:
        return None
    notes = [
        "Stick to well-reviewed, centrally-located stays; share your live location with someone at home; "
        "prefer prepaid/registered taxis after dark."
    ]
    notes.extend(f"{p.name}: {p.description}" for p in scam_patterns if p.description)
    return notes


def border_zone_practical_note(access_rules: str | None, permit_required: bool | None) -> str:
    """EC-J-07: border-belt day-trip practicalities (Tanot Mata/Longewala-
    style). `OffbeatSite.access_rules`/`permit_required` (real schema
    columns, see PROGRESS.md's Phase 0-2 kb_audit entry) are surfaced
    honestly when present; when the KB has no verified permit rules yet, the
    trip is flagged "verify locally," never invented (INV-1). Standalone,
    directly tested against these two fields -- `OffbeatSite` rows aren't
    queried by any agent's candidate search yet (a real, documented gap;
    Experiences/Local Intelligence are attractions/experiences-table-scoped
    today), so this isn't yet reachable end-to-end from a live trip run."""
    if access_rules:
        return access_rules
    if permit_required:
        return "A permit is required for this border-zone site -- verified local rules aren't in our knowledge base yet; verify locally before you go."
    return "Border-zone practicalities (timings, ID checks, fuel -- no services for a long stretch) aren't verified in our knowledge base yet; verify locally before you go."


def reinforce_seasonal_warning(city_names: list[str], start: date | None) -> str | None:
    """EC-J-01-adjacent: a stronger, route-aware re-check of the same heat
    warning clarify.py raises during CLARIFY (app/agents/clarify.py's own
    seasonal_warnings) -- this one knows the ACTUAL chosen circuit, not just
    a raw-message keyword guess."""
    if start is None or start.month not in _HEAT_MONTHS:
        return None
    desert_routed = any(any(k in name.lower() for k in _DESERT_CITY_KEYWORDS) for name in city_names)
    if not desert_routed:
        return None
    return (
        f"Your routed circuit ({', '.join(city_names)}) includes desert legs during peak heat season "
        "(Apr-Jun, often 45C+) -- outdoor activity is capped to early morning/evening in your itinerary, "
        "but this will still be physically demanding."
    )


async def build_local_context(
    session: AsyncSession,
    *,
    city_sequence: list[tuple[str, str, date]],  # (city_id, city_name, arrival_date)
    trip_end: date,
    profile_frozen: TravellerProfile,
    crowd_tolerance: int,
) -> dict[str, Any]:
    festivals: list[dict[str, Any]] = []
    climate_advisories: dict[str, str] = {}
    park_closures: list[dict[str, Any]] = []
    scam_notes: dict[str, list[str]] = {}
    all_scam_patterns: list[EntityEnvelope] = []

    for city_id, city_name, arrival in city_sequence:
        alignment = await festival_alignment(session, city_id, city_name, arrival, trip_end, crowd_tolerance)
        if alignment:
            festivals.append(alignment)

        climate = await local_intel_dal.climate_for(session, city_id, arrival.month)
        advisory = climate_advisory(city_name, arrival.month, climate)
        if advisory:
            climate_advisories[city_name] = advisory

        closures = await local_intel_dal.park_closures_for(session, city_id, arrival, trip_end)
        park_closures.extend(closures)

        patterns = await local_intel_dal.scam_patterns_for(session, city_id)
        all_scam_patterns.extend(patterns)
        if patterns:
            scam_notes[city_name] = [p.description for p in patterns if p.description]

    solo_notes = solo_female_notes(profile_frozen, all_scam_patterns)
    first_arrival = city_sequence[0][2] if city_sequence else None
    seasonal_warning = reinforce_seasonal_warning([name for _cid, name, _d in city_sequence], first_arrival)

    return {
        "festivals": festivals,
        "climate_advisories": climate_advisories,
        "park_closures": park_closures,
        "scam_notes": scam_notes,
        "solo_female_notes": solo_notes,
        "seasonal_warning": seasonal_warning,
    }
