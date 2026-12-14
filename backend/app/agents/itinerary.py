"""Itinerary Agent (Phase 4 §4.5, architecture.md §4.3).

Deterministic day-by-day packer (pure-function rule pipeline, heavily
testable in isolation) followed by one LLM call per 2-3 days that turns each
day's machine-readable `reasons[]` into warm rationale prose + a day theme.
The narrate step is never allowed to choose *what* happened on a day -- only
to explain it, and to weave in story capsules the DAL already attached.
"""

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from astral import LocationInfo
from astral.sun import sun
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.schemas import ItineraryNarrateResult
from app.dal import attractions as attractions_dal
from app.dal import stories as stories_dal
from app.dal.scoring import Dials, hybrid_rank, rating_quality
from app.dal.taste import tags_for
from app.db.models import City
from app.llm.client import LLMGateway
from app.llm.types import ModelTier
from app.models.kb import EntityEnvelope
from app.models.plan import Activity, Day
from app.models.traveller import PaceLevel, TravellerProfile

_DEFAULT_RAJASTHAN_LATLON = (26.9124, 75.7873)  # Jaipur -- fallback anchor when a city has no geo data

_PACE_MAJOR_CAP = {PaceLevel.relaxed: 2, PaceLevel.balanced: 3, PaceLevel.packed: 5}
_HEAT_MONTHS = {4, 5, 6}
_FATIGUE_RECOVERY_THRESHOLD = 6.5  # hours-equivalent; a day above this triggers next-day recovery

_NORMAL_SLOTS = (("morning", "08:00"), ("afternoon", "14:00"), ("evening", "17:30"))
_HEAT_SLOTS = (("morning", "06:30"), ("midday_indoor", "12:30"), ("evening", "17:30"))


@dataclass
class PackedActivity:
    entity_id: str
    name: str
    time_block: str
    start_time: str
    duration_minutes: int
    category: str
    reasons: list[str] = field(default_factory=list)
    golden_hour: bool = False
    is_free_block: bool = False
    # Phase 5: a relaxed-pace / post-fatigue recovery reservation is
    # `protected=True` (never fillable); a slot merely left empty because
    # ranked candidates ran out is `protected=False` (the Experiences Agent
    # may fill it). Both are `is_free_block=True`.
    protected: bool = False
    # Grounding for the narrator: the KB description (trimmed) and the Google
    # rating/review count when the row has them. Empty for free blocks.
    facts: dict[str, Any] = field(default_factory=dict)


def _activity_facts(entity: EntityEnvelope) -> dict[str, Any]:
    extra = entity.extra or {}
    facts: dict[str, Any] = {}
    if entity.description:
        facts["description"] = entity.description[:300]
    for key in ("google_rating", "google_reviews"):
        if key in extra:
            facts[key] = extra[key]
    return facts


@dataclass
class PackedDay:
    day_number: int
    city_id: str
    city_name: str
    the_date: date
    activities: list[PackedActivity] = field(default_factory=list)
    fatigue_score: float = 0.0
    is_recovery: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "day_number": self.day_number,
            "city_id": self.city_id,
            "city_name": self.city_name,
            "date": self.the_date.isoformat(),
            "is_recovery": self.is_recovery,
            "fatigue_score": self.fatigue_score,
            "activities": [
                {
                    "entity_id": a.entity_id,
                    "name": a.name,
                    "time_block": a.time_block,
                    "start_time": a.start_time,
                    "duration_minutes": a.duration_minutes,
                    "category": a.category,
                    "reasons": a.reasons,
                    "golden_hour": a.golden_hour,
                    "is_free_block": a.is_free_block,
                    "protected": a.protected,
                    **({"facts": a.facts} if a.facts else {}),
                }
                for a in self.activities
            ],
        }


def _classify_category(entity: EntityEnvelope) -> str:
    subtype = str((entity.extra or {}).get("subtype", "")).lower()
    name = entity.name.lower()
    if subtype:
        return subtype
    for keyword in ("fort", "palace", "temple", "stepwell", "haveli", "lake", "garden", "market"):
        if keyword in name:
            return keyword
    return entity.kind or "other"


def _is_outdoor(entity: EntityEnvelope) -> bool:
    indoor = (entity.extra or {}).get("indoor")
    return not bool(indoor)  # unknown -> treated as outdoor (heat-safe default)


def _is_crowd_flagged(entity: EntityEnvelope) -> bool:
    return str((entity.extra or {}).get("crowd_class", "normal")).lower() in ("iconic", "high")


def _is_golden_hour_tagged(entity: EntityEnvelope) -> bool:
    return bool((entity.extra or {}).get("photo_golden_hour"))


def _visit_duration(entity: EntityEnvelope) -> int:
    raw = (entity.extra or {}).get("visit_duration_minutes")
    return int(raw) if isinstance(raw, int | float) else 90


def _is_wheelchair_accessible(entity: EntityEnvelope) -> bool | None:
    val = (entity.extra or {}).get("wheelchair_accessible")
    return bool(val) if val is not None else None


_CHILD_KEYWORDS = ("child", "kid", "toddler", "infant")


def youngest_child_age(group_composition: str | None) -> int | None:
    """EC-J-14: best-effort youngest-child age from the free-text
    `PartyProfile.group_composition` slot (e.g. "2 adults, 1 senior (68), 1
    child (10)" or "kids aged 2 and 4"). `None` when no child/toddler/infant
    is mentioned -- never guessed when the party is plainly adults-only."""
    if not group_composition:
        return None
    lowered = group_composition.lower()
    if not any(k in lowered for k in _CHILD_KEYWORDS):
        return None
    # "1 child (10)" -- a number in parens immediately after a child keyword
    # (excludes "1 senior (68)", since "senior" isn't a child keyword).
    paren_ages = [int(n) for n in re.findall(r"(?:child|kid|toddler|infant)[^()\d]{0,20}\((\d{1,2})\)", lowered)]
    if paren_ages:
        return min(paren_ages)
    # "kids aged 2 and 4" -- every bare number from the last child-keyword
    # mention onward.
    idx = max(lowered.rfind(k) for k in _CHILD_KEYWORDS if k in lowered)
    bare_ages = [int(n) for n in re.findall(r"\b(\d{1,2})\b", lowered[idx:])]
    if bare_ages:
        return min(bare_ages)
    if "toddler" in lowered or "infant" in lowered:
        return 2  # named but no explicit age -- a conservative default
    return None


def _min_age(entity: EntityEnvelope) -> int | None:
    raw = (entity.extra or {}).get("min_age")
    try:
        return int(raw) if raw is not None else None
    except (TypeError, ValueError):
        return None


def age_gate_ok(entity: EntityEnvelope, youngest_age: int | None) -> bool:
    """EC-J-14: an activity with a KB-stated `min_age` is excluded outright
    when the party's youngest child is below it -- never scheduled and never
    silently relaxed. No stated `min_age` on the entity means no restriction
    is invented (same "absence never means excluded" convention accessibility
    uses in reverse)."""
    if youngest_age is None:
        return True
    min_age = _min_age(entity)
    if min_age is None:
        return True
    return youngest_age >= min_age


def _apply_hard_constraint_filters(
    candidates: list[EntityEnvelope], used_ids: set[str], accessibility_required: bool, youngest_age: int | None
) -> list[EntityEnvelope]:
    """§4.5 rule order step 1: hard constraints, applied before anything
    else ever ranks/schedules a candidate. Split out of `pack_days` purely
    to keep that function's branching manageable."""
    out = [c for c in candidates if c.id not in used_ids]
    if accessibility_required:
        out = [c for c in out if _is_wheelchair_accessible(c) is True]
    if youngest_age is not None:
        out = [c for c in out if age_gate_ok(c, youngest_age)]
    return out


def _slots_for(heat_active: bool) -> tuple[tuple[str, str], ...]:
    return _HEAT_SLOTS if heat_active else _NORMAL_SLOTS


async def _sun_times(city: City | None, on_date: date) -> tuple[datetime | None, datetime | None]:
    lat, lon = (city.geo_lat, city.geo_lon) if city and city.geo_lat and city.geo_lon else _DEFAULT_RAJASTHAN_LATLON
    try:
        loc = LocationInfo("city", "India", "Asia/Kolkata", lat, lon)
        s = sun(loc.observer, date=on_date, tzinfo="Asia/Kolkata")
        return s["sunrise"], s["sunset"]
    except Exception:  # pragma: no cover - astral can fail near poles; never crash scheduling over it
        return None, None


async def _rank_candidates(
    session: AsyncSession,
    candidates: list[EntityEnvelope],
    taste_vector: dict[str, float],
    dials: Dials,
) -> list[EntityEnvelope]:
    if not candidates:
        return []
    tags = await tags_for(session, "attractions", [c.id for c in candidates])
    scored = hybrid_rank(
        [{"id": c.id, "entity": c, "embedding": None, "taste_tags": tags.get(c.id, {}), "base_quality": rating_quality(c.extra, c.confidence)} for c in candidates],
        None,
        taste_vector,
        dials,
    )
    return [s.entity for s in scored]


async def pack_days(  # noqa: C901 -- known debt; output feeds LLM payloads, refactor needs a fixture re-record
    session: AsyncSession,
    *,
    city_sequence: list[tuple[str, str, int]],  # (city_id, city_name, nights)
    start_date: date,
    profile_frozen: TravellerProfile,
    taste_vector: dict[str, float],
    dials: Dials,
    hard_constraints: dict[str, Any],
) -> list[PackedDay]:
    """The deterministic packer. Rule order matches §4.5 exactly: hard
    constraints -> heat rule -> crowd curve -> golden hour -> pace caps ->
    diversity/narrative arc -> protected free blocks -> fatigue/recovery."""
    pace = profile_frozen.taste.pace.value or PaceLevel.balanced
    crowd_tolerance = profile_frozen.taste.crowd_tolerance.value
    crowd_tolerance = crowd_tolerance if crowd_tolerance is not None else 5
    accessibility_required = bool(hard_constraints.get("accessibility_required"))
    youngest_age = youngest_child_age(profile_frozen.party.group_composition.value)
    max_major = _PACE_MAJOR_CAP.get(pace, 3)

    days: list[PackedDay] = []
    used_ids: set[str] = set()
    prev_day_category: str | None = None
    day_number = 0
    current_date = start_date

    for city_id, city_name, nights in city_sequence:
        city = await session.get(City, city_id)
        for _ in range(max(nights, 1)):
            day_number += 1
            is_recovery = bool(days and days[-1].fatigue_score > _FATIGUE_RECOVERY_THRESHOLD)
            day_max_major = 1 if is_recovery else max_major

            heat_active = current_date.month in _HEAT_MONTHS
            slots = _slots_for(heat_active)
            sunrise, sunset = await _sun_times(city, current_date)

            raw_candidates = await attractions_dal.open_on(session, city_id, current_date)
            raw_candidates = _apply_hard_constraint_filters(raw_candidates, used_ids, accessibility_required, youngest_age)

            ranked = await _rank_candidates(session, raw_candidates, taste_vector, dials)

            day = PackedDay(day_number=day_number, city_id=city_id, city_name=city_name, the_date=current_date, is_recovery=is_recovery)
            major_count = 0
            slot_i = 0
            categories_today: list[str] = []

            # Relaxed pace and recovery mornings always reserve their last
            # slot for a protected free block up front, rather than filling
            # every slot and then trying to bolt one on afterward (which
            # would double-book that slot -- see the free-block placement
            # below, which relies on this reservation to never collide).
            reserve_free_slot = pace == PaceLevel.relaxed or is_recovery
            usable_slot_count = max(len(slots) - 1, 1) if reserve_free_slot else len(slots)

            # Rule order per §4.5: crowd curve -> golden hour -> diversity.
            # Diversity is applied LAST (a stable sort) so it always has final
            # say -- a golden-hour promotion earlier in the pipeline can still
            # be pushed back down if it would create a 2nd consecutive
            # fort-dominated day.
            if crowd_tolerance <= 3:
                ranked.sort(key=lambda e: 0 if _is_crowd_flagged(e) else 1)

            # Golden hour: a plain rank-order fill would only trigger the
            # sunrise/sunset override by chance (it only fires for whichever
            # slot happens to be "morning"/"evening"), so explicitly reserve
            # the first usable slot for the best golden-hour-tagged candidate
            # (sunrise) and, if a second distinct one exists, the last usable
            # slot (sunset) -- without disturbing the rest of the rank order.
            golden_candidates = [e for e in ranked if _is_golden_hour_tagged(e) and (sunrise or sunset)]
            if golden_candidates and usable_slot_count >= 1:
                first_pick = golden_candidates[0]
                rest = [e for e in ranked if e.id != first_pick.id]
                if len(golden_candidates) >= 2 and usable_slot_count >= 2:
                    last_pick = golden_candidates[1]
                    rest = [e for e in rest if e.id != last_pick.id]
                    cut = usable_slot_count - 1
                    ranked = [first_pick, *rest[:cut], last_pick, *rest[cut:]]
                else:
                    ranked = [first_pick, *rest]

            if prev_day_category is not None:
                # narrative arc / diversity: don't let two consecutive days both
                # be dominated by the same heavy category (e.g. fort-marathon).
                ranked.sort(key=lambda e: 1 if _classify_category(e) == prev_day_category else 0)

            for entity in ranked:
                if slot_i >= usable_slot_count or major_count >= day_max_major:
                    break
                time_block, start_time = slots[slot_i]
                reasons: list[str] = []
                outdoor = _is_outdoor(entity)

                if heat_active:
                    if time_block == "midday_indoor" and outdoor:
                        continue  # heat rule: outdoor never scheduled 12:00-16:00 in Apr-Jun
                    reasons.append(f"heat_rule:{'indoor_midday_ok' if not outdoor else 'outdoor_morning_or_evening'}")

                if crowd_tolerance <= 3 and _is_crowd_flagged(entity) and time_block == "morning":
                    reasons.append("crowd_averse:scheduled_at_opening")

                golden = False
                if _is_golden_hour_tagged(entity) and (sunrise or sunset):
                    if time_block == "morning" and sunrise:
                        start_time = (sunrise + timedelta(minutes=20)).strftime("%H:%M")
                        golden = True
                        reasons.append("golden_hour:sunrise")
                    elif time_block == "evening" and sunset:
                        start_time = (sunset - timedelta(minutes=45)).strftime("%H:%M")
                        golden = True
                        reasons.append("golden_hour:sunset")

                category = _classify_category(entity)
                duration = _visit_duration(entity)
                if duration >= 90:
                    reasons.append(f"pace_cap:{pace.value}:major_slot")
                    major_count += 1

                day.activities.append(
                    PackedActivity(
                        entity_id=entity.id,
                        name=entity.name,
                        time_block=time_block,
                        start_time=start_time,
                        duration_minutes=duration,
                        category=category,
                        reasons=reasons or ["scheduled"],
                        golden_hour=golden,
                        facts=_activity_facts(entity),
                    )
                )
                used_ids.add(entity.id)
                categories_today.append(category)
                slot_i += 1

            # Protected free block: relaxed pace and recovery mornings always
            # keep the slot reserved above; any other day that didn't fill
            # every slot (candidates ran out) gets one too, explicitly
            # labelled rather than left a silent gap. Phase 5 (Experiences
            # Agent, app/agents/experiences.py) needs to tell these two cases
            # apart -- only the latter (a genuine content gap, not a
            # deliberate rest reservation) is ever fillable.
            if slot_i < len(slots):
                free_slot = slots[slot_i]
                is_reserved_slot = reserve_free_slot and slot_i == usable_slot_count
                if is_reserved_slot:
                    reason = "recovery_morning:prior_day_fatigue" if is_recovery else "protected_free_block:intentional"
                else:
                    reason = "unfilled_slot:insufficient_candidates"
                day.activities.append(
                    PackedActivity(
                        entity_id="",
                        name="Free time",
                        time_block=free_slot[0],
                        start_time=free_slot[1],
                        duration_minutes=0,
                        category="free",
                        reasons=[reason],
                        is_free_block=True,
                        protected=is_reserved_slot,
                    )
                )

            # Daily fatigue: activity hours + a flat intra-city transfer
            # overhead per extra stop (real drive-hour modelling is Phase 5's
            # Transport Agent; this is a deliberately simple proxy).
            activity_hours = sum(a.duration_minutes for a in day.activities if not a.is_free_block) / 60.0
            transfer_overhead = max(0, len([a for a in day.activities if not a.is_free_block]) - 1) * 0.25
            day.fatigue_score = round(activity_hours + transfer_overhead, 2)

            days.append(day)
            # INV-4: `set()` iteration order depends on Python's per-process
            # string hash seed, so `max(set(...), key=count)` picked a
            # different category on ties across separate process runs (self-
            # consistent within one process, silently different across two)
            # -- deterministic tie-break instead: the first-scheduled
            # activity's category among those tied for the day's highest count.
            if categories_today:
                counts = Counter(categories_today)
                top_count = max(counts.values())
                prev_day_category = next(c for c in categories_today if counts[c] == top_count)
            else:
                prev_day_category = None
            current_date += timedelta(days=1)

    return days


# --- LLM step: narrate 2-3 days per call ------------------------------------

_DAYS_PER_NARRATE_CALL = 3


async def narrate_days(
    session: AsyncSession,
    gateway: LLMGateway,
    *,
    trip_id: str,
    packed_days: list[PackedDay],
) -> tuple[list[Day], int]:
    total_tokens = 0
    narrated: list[Day] = []

    for batch_start in range(0, len(packed_days), _DAYS_PER_NARRATE_CALL):
        batch = packed_days[batch_start : batch_start + _DAYS_PER_NARRATE_CALL]
        stories_by_day: dict[int, list[dict[str, str]]] = {}
        for pday in batch:
            day_stories: list[dict[str, str]] = []
            for act in pday.activities:
                if not act.entity_id:
                    continue
                found = await stories_dal.attached_to(session, act.entity_id)
                day_stories.extend({"attached_to": act.name, "title": s.name, "text": s.description or ""} for s in found[:1])
            stories_by_day[pday.day_number] = day_stories

        payload = {
            "days": [
                {
                    "day_number": d.day_number,
                    "city": d.city_name,
                    "date": d.the_date.isoformat(),
                    "is_recovery": d.is_recovery,
                    "fatigue_score": d.fatigue_score,
                    "activities": [
                        {
                            "name": a.name,
                            "time_block": a.time_block,
                            "start_time": a.start_time,
                            "reasons": a.reasons,
                            "is_free_block": a.is_free_block,
                            **({"facts": a.facts} if a.facts else {}),
                        }
                        for a in d.activities
                    ],
                    "story_capsules": stories_by_day[d.day_number],
                }
                for d in batch
            ]
        }
        result = await gateway.call(
            agent="itinerary",
            prompt_id="narrate",
            payload=payload,
            output_schema=ItineraryNarrateResult,
            tier=ModelTier.GROQ_70B,
            max_output_tokens=1500,
            trip_id=trip_id,
        )
        total_tokens += result.prompt_tokens + result.completion_tokens

        narration_by_day = {dn.day_number: dn for dn in result.data.days}
        for pday in batch:
            narration = narration_by_day.get(pday.day_number)
            activities = [
                Activity(
                    name=a.name,
                    time_block=f"{a.time_block} {a.start_time}",
                    duration=f"{a.duration_minutes} min" if a.duration_minutes else None,
                    rationale=(narration.activity_rationales.get(a.name) if narration else None) or "; ".join(a.reasons),
                    kb_ids=[a.entity_id] if a.entity_id else [],
                    is_free_block=a.is_free_block,
                    protected=a.protected,
                )
                for a in pday.activities
            ]
            narrated.append(
                Day(
                    day_number=pday.day_number,
                    city_id=pday.city_id,
                    theme=narration.theme if narration else f"Day {pday.day_number} in {pday.city_name}",
                    rationale=narration.rationale if narration else None,
                    activities=activities,
                    kb_ids=[a.entity_id for a in pday.activities if a.entity_id],
                )
            )

    return narrated, total_tokens


# --- Taste Critic re-run path (Phase 5 §4.7) --------------------------------


def packed_day_from_dict(d: dict[str, Any]) -> PackedDay:
    """Reconstructs a `PackedDay` from `bb.itinerary_working`'s dict form
    (`PackedDay.to_dict()`'s inverse) -- the Taste Critic re-run path needs
    the original working state, not the already-narrated `Day` model."""
    return PackedDay(
        day_number=d["day_number"],
        city_id=d["city_id"],
        city_name=d["city_name"],
        the_date=date.fromisoformat(d["date"]),
        fatigue_score=d.get("fatigue_score", 0.0),
        is_recovery=d.get("is_recovery", False),
        activities=[
            PackedActivity(
                entity_id=a.get("entity_id") or "",
                name=a["name"],
                time_block=a["time_block"],
                start_time=a["start_time"],
                duration_minutes=a.get("duration_minutes", 0),
                category=a.get("category", ""),
                reasons=a.get("reasons", []),
                golden_hour=a.get("golden_hour", False),
                is_free_block=a.get("is_free_block", False),
                protected=a.get("protected", False),
                facts=a.get("facts", {}),
            )
            for a in d.get("activities", [])
        ],
    )


async def renarrate_day_with_feedback(
    session: AsyncSession, gateway: LLMGateway, *, trip_id: str, packed_day: PackedDay, feedback: str
) -> tuple[Day, int]:
    """Taste Critic re-run path: re-narrates ONE already-packed day with the
    critic's finding attached as extra grounding context. The day's activity
    SET never changes here (that's the deterministic packer's job, upstream
    and untouched by this call) -- only theme/rationale prose can improve,
    which is exactly why a critic-driven re-run can never violate a hard
    constraint (INV-2 over taste: constraints veto, critic only advises)."""
    story_capsules: list[dict[str, str]] = []
    for act in packed_day.activities:
        if not act.entity_id:
            continue
        found = await stories_dal.attached_to(session, act.entity_id)
        story_capsules.extend({"attached_to": act.name, "title": s.name, "text": s.description or ""} for s in found[:1])

    payload = {
        "days": [
            {
                "day_number": packed_day.day_number,
                "city": packed_day.city_name,
                "date": packed_day.the_date.isoformat(),
                "is_recovery": packed_day.is_recovery,
                "fatigue_score": packed_day.fatigue_score,
                "activities": [
                    {
                        "name": a.name, "time_block": a.time_block, "start_time": a.start_time,
                        "reasons": a.reasons, "is_free_block": a.is_free_block,
                        **({"facts": a.facts} if a.facts else {}),
                    }
                    for a in packed_day.activities
                ],
                "story_capsules": story_capsules,
                "critic_feedback": feedback,
            }
        ]
    }
    result = await gateway.call(
        agent="itinerary",
        prompt_id="narrate_with_feedback",
        payload=payload,
        output_schema=ItineraryNarrateResult,
        tier=ModelTier.GROQ_70B,
        max_output_tokens=1500,
        trip_id=trip_id,
    )
    narration = result.data.days[0] if result.data.days else None
    activities = [
        Activity(
            name=a.name,
            time_block=f"{a.time_block} {a.start_time}",
            duration=f"{a.duration_minutes} min" if a.duration_minutes else None,
            rationale=(narration.activity_rationales.get(a.name) if narration else None) or "; ".join(a.reasons),
            kb_ids=[a.entity_id] if a.entity_id else [],
            is_free_block=a.is_free_block,
            protected=a.protected,
        )
        for a in packed_day.activities
    ]
    day = Day(
        day_number=packed_day.day_number,
        city_id=packed_day.city_id,
        theme=narration.theme if narration else f"Day {packed_day.day_number} in {packed_day.city_name}",
        rationale=narration.rationale if narration else None,
        activities=activities,
        kb_ids=[a.entity_id for a in packed_day.activities if a.entity_id],
    )
    return day, result.prompt_tokens + result.completion_tokens
