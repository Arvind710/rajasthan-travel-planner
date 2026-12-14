"""Destination & Routing Agent (Phase 4 §4.4, architecture.md §4.3).

Deterministic circuit enumeration + scoring over the real road-hours matrix
(never straight-line distance), then one LLM call to pick among the top 3
audited candidates and write the "why"/"rejected because" prose -- the model
never invents a circuit, it only narrates one we already computed.
"""

import itertools
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.schemas import RoutingJustifyResult
from app.dal.discover import list_cities
from app.dal.routing import RoadLeg
from app.dal.scoring import Dials, taste_score
from app.dal.taste import tags_for
from app.llm.client import LLMGateway
from app.llm.types import ModelTier
from app.models.traveller import PaceLevel
from app.orchestrator.blackboard import RejectedCity, RouteCandidateAudit

MAX_CITIES_PER_CIRCUIT = 6
# Path count is factorial in the candidate pool: sum(P(n,k) for k<=6) is
# ~29k paths at n=8 but ~1.2B at n=35 -- the enriched production KB's 35
# cities OOM-killed the 1GB Railway container inside ROUTE_SEARCH (and the
# stream-triggered resume() re-entered the same state, crash-looping the
# service). Only the top cities by taste fit are worth permuting anyway;
# everything cut here still gets its quantified "rejected because" line via
# annotate_rejected_cities, which sees the full scored pool. 8 also keeps
# the dense-matrix worst case under ~2s of (event-loop-blocking) CPU.
MAX_CANDIDATE_CITIES = 8
TOP_N_CANDIDATES = 3
# The circuit score is `taste x nights` minus road penalties. `taste_fit` is
# a normalized 0..1 value that in practice lands tiny (~0.02-0.16 for a vague
# prompt), so the raw-hours penalties below used to dwarf it by an order of
# magnitude -- a single packed city (zero road hours) beat EVERY multi-city
# circuit no matter how well it fit, the long-standing "always one city for a
# whole week" bug. Two coupled changes fix the scale mismatch:
#   1. `_TASTE_WEIGHT` lifts the taste term out of the sub-decimal noise floor
#      so it's the dominant signal, not a rounding error next to the penalties.
#   2. The penalties are taken as a FRACTION of the trip's own drive budget
#      (nights x daily cap), not raw hours -- so they sit in ~[0,1], act as a
#      genuine tiebreaker between comparably-tasty circuits, and self-scale
#      with trip length (a week tolerates more total driving before the
#      penalty bites than a weekend does). The diminishing-returns cap on
#      per-city nights (below) already stops one city from hoarding a long
#      trip's taste, so a good multi-city circuit now legitimately wins.
_TASTE_WEIGHT = 10.0
_BACKTRACK_PENALTY_WEIGHT = 0.8
_FATIGUE_PENALTY_WEIGHT = 1.2
_MIN_SCHEDULABLE_UNITS_PER_NIGHT = 2  # EC-C-09 coverage floor
# A city is an overnight stop only if the KB has somewhere to sleep there:
# at least this many selectable stays (non-defunct, non-quarantined, priced --
# the same rows dal.stays.search can return). Measured 2026-12: 11 of 35
# cities have 0-1 such stays; routing them as overnights produced plans with
# no hotel for those nights.
MIN_STAYS_FOR_OVERNIGHT = 2


@dataclass
class CityCandidate:
    id: str
    name: str
    ideal_nights: int
    taste_fit: float  # 0..1 normalized
    schedulable_units: int = 0  # count of KB attractions/experiences/viewpoints, for coverage pruning
    # Selectable stays in the KB; None = not counted (unit tests that build
    # candidates by hand), which never prunes.
    stays_count: int | None = None


async def score_cities(
    session: AsyncSession, taste_vector: dict[str, float], dials: Dials
) -> list[CityCandidate]:
    cities = await list_cities(session)
    if not cities:
        return []
    tags_by_city = await tags_for(session, "cities", [c.id for c in cities])

    candidates = []
    for city in cities:
        raw_score = taste_score(tags_by_city.get(city.id, {}), taste_vector, dials)
        taste_fit = min(1.0, raw_score / 100.0) if raw_score > 0 else 0.05  # never exactly 0: every KB city is a legitimate option
        candidates.append(
            CityCandidate(
                id=city.id,
                name=city.name,
                ideal_nights=city.ideal_nights or 2,
                taste_fit=taste_fit,
            )
        )
    return candidates


async def annotate_schedulable_units(session: AsyncSession, candidates: list[CityCandidate]) -> None:
    """EC-C-09: a KB-sparse city (few attractions/experiences/viewpoints)
    can't sustain the nights it would otherwise be allocated. Mutates
    `candidates` in place with a coarse content count.

    One grouped COUNT per domain table, NOT one per city: the per-city
    version was 3 x n sequential round trips, which at the enriched KB's 35
    cities (~105 queries) single-handedly blew ROUTE_SEARCH's 20s wall-clock
    budget against a cross-region database -- the handler degraded to
    COMPOSE with no route and every production plan came out 0 days."""
    from sqlalchemy import func, select

    from app.db.models import Attraction, Experience, Stay, Viewpoint

    if not candidates:
        return
    city_ids = [c.id for c in candidates]
    totals = dict.fromkeys(city_ids, 0)
    for model in (Attraction, Experience, Viewpoint):
        result = await session.execute(
            select(model.city_id, func.count())
            .where(model.city_id.in_(city_ids), model.defunct.is_(False))
            .group_by(model.city_id)
        )
        for city_id, count in result.all():
            totals[city_id] += count
    stays = dict.fromkeys(city_ids, 0)
    result = await session.execute(
        select(Stay.city_id, func.count())
        .where(
            Stay.city_id.in_(city_ids),
            Stay.defunct.is_(False),
            Stay.quarantined.is_(False),
            Stay.price_band.is_not(None),
        )
        .group_by(Stay.city_id)
    )
    for city_id, count in result.all():
        stays[city_id] = count
    for c in candidates:
        c.schedulable_units = totals[c.id]
        c.stays_count = stays[c.id]


def _can_host_overnight(c: CityCandidate) -> bool:
    return c.stays_count is None or c.stays_count >= MIN_STAYS_FOR_OVERNIGHT


async def drop_festival_conflicted_cities(
    session: AsyncSession,
    candidates: list[CityCandidate],
    *,
    start_date: Any,
    end_date: Any,
    crowd_tolerance: int,
) -> tuple[list[CityCandidate], list[RejectedCity]]:
    """EC-C-13: a crowd-averse traveller (crowd_tolerance <= 3) whose fixed
    dates hit a major fair in a candidate city gets that city dropped from
    consideration entirely, with the reason recorded -- never silently
    routed through a festival crush the profile explicitly doesn't want.
    Crowd-tolerant travellers are unaffected (a festival can be the whole
    point of the trip for them)."""
    from app.dal.events import overlapping_events_by_city

    if crowd_tolerance > 3 or start_date is None or end_date is None:
        return candidates, []

    events_by_city = await overlapping_events_by_city(
        session, [c.id for c in candidates], start_date, end_date
    )
    kept: list[CityCandidate] = []
    dropped: list[RejectedCity] = []
    for c in candidates:
        events = events_by_city.get(c.id, [])
        if events:
            names = ", ".join(e.name for e in events)
            dropped.append(
                RejectedCity(
                    city=c.name,
                    reason=f"your dates overlap {names}; dropped for a crowd-averse traveller (crowd_tolerance={crowd_tolerance})",
                )
            )
        else:
            kept.append(c)
    return kept, dropped


def _greedy_lower_bound(city_ids: list[str], road_hours: dict[tuple[str, str], RoadLeg]) -> float:
    """Nearest-neighbour lower-bound estimate for visiting this exact city
    set in *some* order -- the yardstick `backtrack_penalty` measures the
    actual chosen ordering against."""
    if len(city_ids) <= 1:
        return 0.0
    remaining = set(city_ids[1:])
    current = city_ids[0]
    total = 0.0
    while remaining:
        # INV-4: iterate a sorted view -- `remaining` is a set, and on
        # equal-hours ties min() keeps whichever came first in iteration
        # order, which varies with the per-process string hash seed.
        best_leg = min(
            (road_hours.get((current, nxt)) for nxt in sorted(remaining) if (current, nxt) in road_hours),
            key=lambda leg: leg.hours if leg else float("inf"),
            default=None,
        )
        if best_leg is None:
            return total  # KB gap -- lower bound is only as good as available data
        total += best_leg.hours
        remaining.discard(best_leg.destination)
        current = best_leg.destination
    return total


def allocate_nights(cities: list[CityCandidate], total_nights: int, pace: PaceLevel | None) -> dict[str, int]:
    """§4.4: proportional to taste-fit x ideal-nights, integer-rounded with a
    pace guard (relaxed wants >=2 nights/city when the budget allows it)."""
    if not cities or total_nights <= 0:
        return {}
    min_nights = 1
    if pace == PaceLevel.relaxed and total_nights >= 2 * len(cities):
        min_nights = 2

    weights = {c.id: max(c.taste_fit, 0.01) * max(c.ideal_nights, 1) for c in cities}
    total_weight = sum(weights.values())
    raw = {cid: (w / total_weight) * total_nights for cid, w in weights.items()}
    floors = {cid: max(min_nights, int(raw[cid])) for cid in raw}

    remainder = total_nights - sum(floors.values())
    by_frac = sorted(raw.keys(), key=lambda cid: raw[cid] - int(raw[cid]), reverse=True)
    i = 0
    while remainder > 0 and by_frac:
        floors[by_frac[i % len(by_frac)]] += 1
        remainder -= 1
        i += 1
    while remainder < 0:
        trimmable = [cid for cid in floors if floors[cid] > min_nights]
        if not trimmable:
            break
        cid = max(trimmable, key=lambda c: floors[c])
        floors[cid] -= 1
        remainder += 1
    return floors


def _enumerate_paths(
    cities: list[CityCandidate],
    road_hours: dict[tuple[str, str], RoadLeg],
    max_total_hours: float,
    max_cities: int,
) -> Iterator[list[CityCandidate]]:
    """DFS with incremental pruning (EC-C-10: bounded, not a blind
    permutation blow-up) -- abandons a partial path the moment its
    accumulated road hours exceed the trip's total drive-hour budget.
    Yields each path as it is discovered (same deterministic DFS pre-order
    as before): materializing the whole permutation space into a list is
    what blew a 1GB container at 35 candidate cities."""
    by_id = {c.id: c for c in cities}

    def dfs(path: list[str], hours_so_far: float, visited: set[str]) -> Iterator[list[CityCandidate]]:
        if len(path) >= 1:
            yield [by_id[cid] for cid in path]
        if len(path) >= max_cities:
            return
        for city in cities:
            if city.id in visited:
                continue
            if path:
                leg = road_hours.get((path[-1], city.id))
                if leg is None:
                    continue  # no KB data for this leg -- never invent hours (INV-1)
                new_hours = hours_so_far + leg.hours
                if new_hours > max_total_hours:
                    continue  # pruned: exceeds drive budget
            else:
                new_hours = hours_so_far
            visited.add(city.id)
            path.append(city.id)
            yield from dfs(path, new_hours, visited)
            path.pop()
            visited.discard(city.id)

    for start in cities:
        yield from dfs([start.id], 0.0, {start.id})


def _path_road_hours(path: list[CityCandidate], road_hours: dict[tuple[str, str], RoadLeg]) -> float:
    total = 0.0
    for a, b in itertools.pairwise(c.id for c in path):
        leg = road_hours.get((a, b))
        if leg is not None:
            total += leg.hours
    return total


def enumerate_circuits(
    cities: list[CityCandidate],
    road_hours: dict[tuple[str, str], RoadLeg],
    *,
    total_nights: int,
    max_drive_hours_per_day: float,
    pace: PaceLevel | None,
    open_jaw_allowed: bool,
    max_cities: int = MAX_CITIES_PER_CIRCUIT,
) -> list[RouteCandidateAudit]:
    """Returns every feasible circuit's full audit trail, sorted by score
    descending (caller keeps the top N). A circuit is feasible only if:
    total road hours <= nights x daily cap, its hotel-change rhythm respects
    "<=1 change per 2 nights unless pace=packed", and every included city
    clears the min-nights-per-city pace guard."""
    # Every city in a circuit gets at least one night, so a city with nowhere
    # to stay can't be in one (it shows up in `rejected` with that reason).
    cities = [c for c in cities if _can_host_overnight(c)]
    if not cities or total_nights <= 0:
        return []

    if len(cities) > MAX_CANDIDATE_CITIES:
        # Deterministic top-K (INV-4: taste fit, then content depth, then id)
        # keeping the survivors in their original relative order so the DFS
        # enumeration order -- and therefore which ordering first claims a
        # city set below -- stays a pure function of the candidate list.
        keep = {
            c.id
            for c in sorted(cities, key=lambda c: (-c.taste_fit, -c.schedulable_units, c.id))[:MAX_CANDIDATE_CITIES]
        }
        cities = [c for c in cities if c.id in keep]

    max_cities = min(max_cities, len(cities))
    drive_budget = total_nights * max_drive_hours_per_day
    paths = _enumerate_paths(cities, road_hours, drive_budget, max_cities)

    audits: list[RouteCandidateAudit] = []
    seen_city_sets: set[frozenset[str]] = set()
    for path in paths:
        if len(path) < 1:
            continue
        city_set = frozenset(c.id for c in path)
        # One audit per city set: the first ordering (in deterministic DFS
        # order) to pass every feasibility filter below claims the set, so a
        # set already claimed can be skipped before any scoring work. An
        # ordering that FAILS a filter never claims -- a later ordering of
        # the same cities still gets its chance.
        if city_set in seen_city_sets:
            continue
        forward_hours = _path_road_hours(path, road_hours)
        return_leg = road_hours.get((path[-1].id, path[0].id)) if not open_jaw_allowed and len(path) > 1 else None
        total_hours = forward_hours + (return_leg.hours if return_leg else 0.0)
        if total_hours > drive_budget:
            continue

        # Cheap length-based check first: with a dense road matrix most long
        # paths die here, and running it before allocate_nights (which is
        # the loop's expensive step) is what keeps the worst case fast. The
        # filters are independent, so the surviving set is unchanged.
        hotel_changes = len(path) - 1
        if pace != PaceLevel.packed and hotel_changes > 0 and (total_nights / max(hotel_changes, 1)) < 2:
            continue  # violates "<=1 hotel change per 2 nights" unless packed

        nights_alloc = allocate_nights(path, total_nights, pace)
        if not nights_alloc:
            continue

        # Coverage pruning (EC-C-09): drop cities with too little schedulable
        # content for the nights they'd receive, rather than shipping a
        # hollow day. If that guts the circuit to nothing, skip it.
        if any(
            c.schedulable_units > 0 and c.schedulable_units < _MIN_SCHEDULABLE_UNITS_PER_NIGHT * nights_alloc.get(c.id, 1)
            for c in path
        ):
            continue

        seen_city_sets.add(city_set)

        # Diminishing returns past ~1.5x a city's ideal_nights: rewards depth
        # up to a point, but stops a single high-fit city from soaking up an
        # entire long trip's nights instead of the "depth vs breadth"
        # trade-off problem-statement §5.4 calls for. `_TASTE_WEIGHT` scales
        # the whole term above the penalty noise floor (see the constant's
        # comment above).
        taste_fit_score = _TASTE_WEIGHT * sum(
            c.taste_fit * min(nights_alloc.get(c.id, 0), max(c.ideal_nights, 1) * 1.5) for c in path
        )
        lower_bound = _greedy_lower_bound([c.id for c in path], road_hours)
        # Penalties as a fraction of this trip's own drive budget, not raw
        # hours (see the weight constants' comment). `drive_budget` is the
        # nights x daily-cap ceiling already computed above; guard the 0-night
        # edge so this never divides by zero.
        budget_ref = drive_budget if drive_budget > 0 else 1.0
        backtrack_penalty = (max(0.0, forward_hours - lower_bound) / budget_ref) * _BACKTRACK_PENALTY_WEIGHT
        fatigue_penalty = (total_hours / budget_ref) * _FATIGUE_PENALTY_WEIGHT
        festival_bonus = 0.0  # Phase 5: event-date overlap scoring (needs resolved event_dates + parsed travel window)
        total_score = taste_fit_score + festival_bonus - backtrack_penalty - fatigue_penalty

        audits.append(
            RouteCandidateAudit(
                candidate_id=f"route-{'-'.join(c.id for c in path)}",
                city_sequence=[c.name for c in path],
                nights_per_city={c.name: nights_alloc.get(c.id, 0) for c in path},
                total_road_hours=round(total_hours, 2),
                taste_fit_score=round(taste_fit_score, 4),
                festival_bonus=festival_bonus,
                backtrack_penalty=round(backtrack_penalty, 4),
                fatigue_penalty=round(fatigue_penalty, 4),
                total_score=round(total_score, 4),
                open_jaw=open_jaw_allowed and len(path) > 1,
            )
        )

    audits.sort(key=lambda a: a.total_score, reverse=True)
    return audits


def annotate_rejected_cities(
    winner: RouteCandidateAudit, all_cities: list[CityCandidate], max_drive_hours_per_day: float
) -> list[RejectedCity]:
    """Quantified "why not" for cities absent from the winning circuit
    (problem statement §8.2). Best-effort, deterministic -- no LLM guessing."""
    included = set(winner.city_sequence)
    rejected = []
    for c in all_cities:
        if c.name in included:
            continue
        if not _can_host_overnight(c):
            rejected.append(RejectedCity(city=c.name, reason=f"too few places to stay in our data ({c.stays_count}) for an overnight stop"))
        elif c.schedulable_units and c.schedulable_units < _MIN_SCHEDULABLE_UNITS_PER_NIGHT:
            rejected.append(RejectedCity(city=c.name, reason=f"too little bookable content ({c.schedulable_units} schedulable KB entries) to justify a night"))
        elif c.taste_fit < 0.15:
            rejected.append(RejectedCity(city=c.name, reason=f"low taste fit for this trip's weighted interests (fit={c.taste_fit:.2f})"))
        else:
            rejected.append(RejectedCity(city=c.name, reason="would add driving time beyond this trip's cap without enough taste-fit payoff to justify it"))
    return rejected


async def justify(
    gateway: LLMGateway,
    *,
    trip_id: str,
    candidates: list[RouteCandidateAudit],
    rejected_cities: list[RejectedCity],
) -> tuple[str, str, list[str], int]:
    """LLM step: picks among the provided candidate ids (never invents a new
    one -- enforced by app.orchestrator.whitelist.validate_candidate_id) and
    writes the why + rejected-because lines."""
    if not candidates:
        return "", "No feasible circuit found within your constraints.", [], 0

    payload: dict[str, Any] = {
        "candidates": [c.model_dump(mode="json") for c in candidates],
        "rejected_cities": [r.model_dump(mode="json") for r in rejected_cities],
    }
    result = await gateway.call(
        agent="route_search",
        prompt_id="justify",
        payload=payload,
        output_schema=RoutingJustifyResult,
        tier=ModelTier.GROQ_70B,
        max_output_tokens=1200,
        trip_id=trip_id,
    )

    from app.orchestrator.whitelist import validate_candidate_id

    whitelist = [c.candidate_id for c in candidates]
    chosen_id = validate_candidate_id(
        result.data.chosen_candidate_id, whitelist, deterministic_fallback=candidates[0].candidate_id,
        agent="route_search", trip_id=trip_id,
    )
    return chosen_id, result.data.why, result.data.rejected, result.prompt_tokens + result.completion_tokens
