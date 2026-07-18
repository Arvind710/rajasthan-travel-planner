"""Budget Agent (Phase 5 §4.6, architecture.md §4.3). Pure code: ledger math
(§8.6 -- category table, contingency, per-day burn, cash-vs-card guidance),
splurge-philosophy-aware conflict arbitration when picks exceed the cap
(EC-D-04, max 2 iterations), currency conversion (EC-D-03), band-median
estimates for KB price gaps (EC-D-05), dual-priced-monument handling
(EC-D-06). One LLM step (`budget/phrase.v1`, ~600 tokens) phrases the ledger
summary + top cut/upgrade levers from structured numbers only -- it never
invents a number, only prose around ones already computed here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents import stays as stays_agent
from app.agents.intent import extract_currency_hints
from app.agents.schemas import BudgetPhraseResult
from app.dal.scoring import Dials
from app.llm.client import LLMGateway
from app.llm.types import ModelTier
from app.models.plan import BudgetCategory, BudgetLedger
from app.models.traveller import TravellerProfile

# --- band-median reference tables --------------------------------------------
# The KB's actual price vocabulary is a coarse band (budget/mid_range/
# premium/splurge -- see app/dal/stays.py's own documented gap), not a
# per-property number. These are stable, generic tier medians (a domain fact,
# like itinerary.py's _HEAT_MONTHS), never an invented specific price --
# EC-D-05's "band estimate from tier median, marked low confidence."
STAY_NIGHT_INR: dict[str, float] = {"budget": 1500.0, "mid_range": 4000.0, "premium": 8000.0, "splurge": 18000.0}
MEAL_INR: dict[str, float] = {"budget": 250.0, "mid_range": 700.0, "premium": 1500.0, "splurge": 3000.0}
ACTIVITY_DEFAULT_INR = 300.0
TRAIN_LEG_DEFAULT_INR = 800.0
CAR_DAY_DEFAULT_INR = 3000.0
FLIGHT_LEG_DEFAULT_INR = 5000.0
PALACE_ON_WHEELS_DEFAULT_INR = 25000.0

CONTINGENCY_RATE = 0.10
SHOPPING_BUFFER_RATE = 0.05
FESTIVAL_SURGE_MULTIPLIER = 1.3

BAND_DOWNGRADE: dict[str, str] = {"splurge": "premium", "premium": "mid_range", "mid_range": "budget", "budget": "budget"}
MAX_ARBITRATION_ITERATIONS = 2

# Static reference table -- no live FX feed dependency (no paid vendor, per
# architecture.md's governing principle), a documented gap like every other
# "no dedicated source" note in this codebase. A real deployment would
# refresh this from a scheduled job; EC-D-03 only requires the rate + date be
# shown, not that it be live-fetched.
FX_RATE_AS_OF = date(2026, 1, 1)
FX_TO_INR: dict[str, float] = {"INR": 1.0, "USD": 83.0, "EUR": 90.0, "GBP": 105.0, "NOK": 7.8}

_NO_CAP_PHRASES = ("no object", "unlimited", "doesn't matter", "does not matter", "no limit", "no budget limit")
_INR_IN_TEXT_RE = re.compile(r"₹\s*([\d,]+(?:\.\d+)?)")
_AMOUNT_SUFFIX_RE = re.compile(r"^([\d,]+(?:\.\d+)?)\s*([kKmM])?$")
_BAND_PREFIX_RE = re.compile(r"^(\w+) band")


# --- currency -----------------------------------------------------------------


@dataclass
class BudgetCap:
    amount: float
    currency: str
    amount_inr: float
    fx_rate: float | None  # None when already INR
    fx_as_of: date | None


def _parse_amount(amount_text: str) -> float | None:
    m = _AMOUNT_SUFFIX_RE.match(amount_text.strip())
    if not m:
        return None
    number = float(m.group(1).replace(",", ""))
    suffix = (m.group(2) or "").lower()
    if suffix == "k":
        number *= 1_000
    elif suffix == "m":
        number *= 1_000_000
    return number


_HEADLINE_CUE_RE = re.compile(r"\b(budget|total|cap|altogether|overall|all[- ]in|max)\b[^\d₹$€£]{0,30}$", re.IGNORECASE)


def _headline_hint(text: str, hints: list) -> Any:
    """Pick the amount that IS the trip budget. "flights are 20k, total
    budget 150k" must yield 150k, not whichever amount happened to come
    first -- prefer the hint whose preceding text carries a budget/total
    cue, falling back to the first amount stated."""
    for h in hints:
        pos = text.find(h.raw)
        if pos > 0 and _HEADLINE_CUE_RE.search(text[:pos]):
            return h
    return hints[0]


def parse_budget_cap(text: str | None) -> BudgetCap | None:
    """Best-effort headline trip-budget figure from the free-text
    `BudgetProfile.total_budget` slot. "Money no object"/"unlimited" ->
    `None` (a null cap, EC-A-10) -- the ledger is still produced, just never
    compared against a cap."""
    if not text:
        return None
    lowered = text.lower()
    if any(p in lowered for p in _NO_CAP_PHRASES):
        return None
    hints = extract_currency_hints(text)
    if not hints:
        return None
    hint = _headline_hint(text, hints)
    amount = _parse_amount(hint.amount_text)
    if amount is None:
        return None
    currency = hint.currency or "INR"
    rate = FX_TO_INR.get(currency, 1.0)
    return BudgetCap(
        amount=amount,
        currency=currency,
        amount_inr=amount * rate,
        fx_rate=rate if currency != "INR" else None,
        fx_as_of=FX_RATE_AS_OF if currency != "INR" else None,
    )


def dual_currency(amount_inr: float, cap: BudgetCap | None) -> str:
    """EC-D-03: every user-facing amount is dual-currency when the traveller
    stated a non-INR budget."""
    base = f"₹{amount_inr:,.0f}"
    if cap is None or cap.currency == "INR" or not cap.fx_rate:
        return base
    converted = amount_inr / cap.fx_rate
    return f"{base} (~{cap.currency} {converted:,.0f} at {cap.fx_rate:.2f}/INR, rate as of {cap.fx_as_of})"


# --- dual-priced monuments (EC-D-06) ------------------------------------------


def dual_price_note(kind_data: dict[str, Any], nationality: str | None) -> tuple[float, str] | None:
    """When an entity's `kind_data` carries both an Indian and a foreigner
    rate: nationality known -> the correct single rate; unknown -> both shown,
    ledger uses the conservative (higher) one. Returns None when the entity
    carries no dual-pricing data at all (the common case today -- a real,
    documented KB gap, not a bug: no seed attraction populates these fields
    yet, see PROGRESS.md)."""
    indian = kind_data.get("price_inr_indian")
    foreign = kind_data.get("price_inr_foreigner")
    if indian is None or foreign is None:
        return None
    if nationality is None:
        return max(indian, foreign), f"Nationality unknown -- using the conservative foreigner rate ₹{foreign:.0f} (Indian rate ₹{indian:.0f})."
    is_indian = nationality.strip().lower() in ("indian", "india", "nri")
    if is_indian:
        return indian, f"Indian-national rate ₹{indian:.0f} applied."
    return foreign, f"Foreign-national rate ₹{foreign:.0f} applied."


# --- category totals -----------------------------------------------------------


def _stay_band(rec: dict[str, Any]) -> str | None:
    nightly_rate = rec.get("nightly_rate")
    if not nightly_rate:
        return None
    m = _BAND_PREFIX_RE.match(nightly_rate)
    return m.group(1) if m else None


def stays_total(stays: list[dict[str, Any]], nights_per_city: dict[str, int]) -> tuple[float, list[str]]:
    total = 0.0
    notes: list[str] = []
    for s in stays:
        if not s.get("primary_stay") or "no stay found" in str(s.get("primary_stay", "")).lower():
            continue
        nights = max(nights_per_city.get(s.get("city", ""), 1), 1)
        band = _stay_band(s)
        rate = STAY_NIGHT_INR.get(band or "", None)
        if rate is None:
            rate = STAY_NIGHT_INR["mid_range"]
            notes.append(f"{s['primary_stay']} ({s.get('city')}): no confirmed price band -- estimated at the mid-range median, confirm at booking.")
        total += rate * nights
    return total, notes


def _transport_leg_amount(leg: dict[str, Any]) -> float:
    mode = leg.get("mode") or "car_with_driver"
    if mode == "train":
        return TRAIN_LEG_DEFAULT_INR
    if mode == "palace_on_wheels":
        return PALACE_ON_WHEELS_DEFAULT_INR
    if mode == "flight":
        return FLIGHT_LEG_DEFAULT_INR
    if mode in ("car_with_driver", "self_drive"):
        parsed = _INR_IN_TEXT_RE.search(leg.get("cost") or "")
        return float(parsed.group(1).replace(",", "")) if parsed else CAR_DAY_DEFAULT_INR
    return CAR_DAY_DEFAULT_INR


def transport_total(legs: list[dict[str, Any]]) -> float:
    return sum(_transport_leg_amount(leg) for leg in legs)


def _meal_band(meal: dict[str, Any]) -> str | None:
    return meal.get("price_band")


def food_total(meals: list[dict[str, Any]]) -> float:
    return sum(MEAL_INR.get(_meal_band(m) or "", MEAL_INR["mid_range"]) for m in meals)


def activities_total(itinerary_days: list[dict[str, Any]]) -> float:
    total = 0.0
    for day in itinerary_days:
        for act in day.get("activities", []):
            if act.get("is_free_block"):
                continue
            price_text = act.get("ticket_price")
            parsed = _INR_IN_TEXT_RE.search(price_text) if price_text else None
            total += float(parsed.group(1).replace(",", "")) if parsed else ACTIVITY_DEFAULT_INR
    return total


def festival_surge_adjustment(stays_amount: float, stays: list[dict[str, Any]], local_context: dict[str, Any] | None) -> tuple[float, list[str]]:
    """EC-D-08: a festival-week hotel surge (Local Intelligence's own
    "opportunity"/"conflict" alignment for a routed city) bumps that city's
    stay estimate and flags it -- never silently absorbed into the total."""
    if not local_context or not stays:
        return stays_amount, []
    surged_cities = {f["city"] for f in local_context.get("festivals", [])}
    if not surged_cities:
        return stays_amount, []
    notes: list[str] = []
    adjusted = 0.0
    per_stay = stays_amount / len(stays) if stays else 0.0
    for s in stays:
        base = per_stay
        if s.get("city") in surged_cities:
            adjusted += base * FESTIVAL_SURGE_MULTIPLIER
            notes.append(f"{s.get('city')}: festival-week surge applied to the stay estimate (+{int((FESTIVAL_SURGE_MULTIPLIER - 1) * 100)}%).")
        else:
            adjusted += base
    return adjusted, notes


def cash_vs_card_note(legs: list[dict[str, Any]]) -> str:
    rural_modes = {"car_with_driver", "self_drive"}
    has_rural_leg = any((leg.get("mode") or "") in rural_modes for leg in legs)
    if has_rural_leg:
        return (
            "Carry cash for rural/intercity car legs, roadside stops, and small vendors -- card/UPI acceptance "
            "drops off outside city centres. Cards and UPI are fine for hotels, restaurants, and shops in town."
        )
    return "Cards and UPI are widely accepted in the cities on this route; carry a small cash buffer (~₹2,000) for autos, tips, and small vendors."


# --- infeasibility / headroom offers -------------------------------------------


def infeasibility_offers(min_total_inr: float, cap: BudgetCap, city_sequence: list[str]) -> list[str]:
    """EC-D-01: honest infeasibility -- the minimum-viable composition shown,
    never a fake plan pretending to fit."""
    offers = [
        f"Even a minimum-viable version of this exact trip (hostel-tier stays, no splurges, bare-bones activities) "
        f"runs to about {dual_currency(min_total_inr, cap)} against your {dual_currency(cap.amount_inr, cap)} budget."
    ]
    if len(city_sequence) > 1:
        offers.append(f"Fewer cities (dropping to 1 base city instead of {len(city_sequence)}) would cut intercity transport costs substantially.")
    offers.append("A shorter trip (fewer nights) is the single biggest lever -- most category costs scale with nights.")
    offers.append("Hostel/dorm-tier stays throughout (already applied where the KB has one) keep the accommodation line as low as it goes.")
    return offers


def upgrade_levers(stays: list[dict[str, Any]], headroom_inr: float) -> list[str]:
    """EC-D-02: no forced spend-up -- these are suggestions with the surplus
    stated, never applied automatically."""
    levers: list[str] = []
    for s in stays:
        if s.get("splurge_alternative") and _stay_band(s) != "splurge":
            levers.append(f"Upgrade {s.get('city')} to the splurge pick ({s['splurge_alternative']}) for one memorable night.")
    levers.append("Add a private car-with-driver for the whole circuit instead of trains/buses, for door-to-door comfort.")
    levers.append("Add a royal-experience-class activity (private dinner, heritage reception) where the KB has one.")
    return levers[:3]


# --- conflict arbitration (EC-D-04, EC-D-07) -----------------------------------


@dataclass
class ArbitrationStep:
    iteration: int
    city: str
    from_band: str
    to_band: str
    savings_inr: float
    note: str


async def _repick_city_band(
    session: AsyncSession,
    *,
    city_id: str,
    city_name: str,
    new_band: str,
    profile_frozen: TravellerProfile,
    taste_vector: dict[str, float],
    dials: Dials,
    hard_constraints: dict[str, Any],
    month: int | None,
) -> dict[str, Any] | None:
    pick = await stays_agent.pick_for_city(
        session,
        city_id=city_id,
        city_name=city_name,
        profile_frozen=profile_frozen,
        taste_vector=taste_vector,
        dials=dials,
        hard_constraints=hard_constraints,
        month=month,
        forced_price_bands=[new_band],
    )
    if pick.top is None:
        return None
    rec = stays_agent._stay_recommendation(pick, None)
    rec.rationale = f"Re-picked to the {new_band.replace('_', ' ')} band during budget arbitration to help this trip fit your stated budget."
    return rec.model_dump(mode="json")


async def _cascading_repick(
    session: AsyncSession,
    *,
    city_id: str,
    city_name: str,
    from_band: str,
    profile_frozen: TravellerProfile,
    taste_vector: dict[str, float],
    dials: Dials,
    hard_constraints: dict[str, Any],
    month: int | None,
) -> tuple[dict[str, Any], str] | None:
    """Walks `BAND_DOWNGRADE` downward from `from_band` until a re-pick
    actually lands on a cheaper band, or bottoms out at "budget" with still
    no real change -- some intermediate bands (e.g. "premium") can be
    genuinely empty for a city even though the vocabulary exists (a real,
    documented KB-sparsity gap, see PROGRESS.md), so a single-step downgrade
    request can silently no-op via `_search_with_relaxation`'s own fallback.
    Cascading here means a splurge pick still gets downgraded all the way to
    budget when nothing in between exists, instead of the loop reporting
    fake progress or giving up prematurely."""
    band = from_band
    while True:
        next_band = BAND_DOWNGRADE[band]
        if next_band == band:
            return None  # bottomed out at "budget" -- nothing cheaper exists anywhere
        new_rec = await _repick_city_band(
            session, city_id=city_id, city_name=city_name, new_band=next_band,
            profile_frozen=profile_frozen, taste_vector=taste_vector, dials=dials,
            hard_constraints=hard_constraints, month=month,
        )
        if new_rec is None:
            return None
        actual_band = _stay_band(new_rec) or next_band
        if actual_band != from_band:
            return new_rec, actual_band
        band = next_band  # this band was empty too -- keep walking down


async def arbitrate_stays(
    session: AsyncSession,
    *,
    stays: list[dict[str, Any]],
    nights_per_city: dict[str, int],
    cap_inr: float,
    city_id_by_name: dict[str, str],
    profile_frozen: TravellerProfile,
    taste_vector: dict[str, float],
    dials: Dials,
    hard_constraints: dict[str, Any],
    month: int | None,
) -> tuple[list[dict[str, Any]], list[ArbitrationStep]]:
    """§4.6's "cheapest-swap analysis": while the ledger's stays total plus
    everything else exceeds the cap, downgrade the single most expensive
    (non-budget-band) stay pick's band and re-pick deterministically. Hard
    max 2 iterations (EC-D-04) -- on non-convergence, ships the least-over
    variant with the overage flagged, never oscillates forever."""
    current = [dict(s) for s in stays]
    steps: list[ArbitrationStep] = []

    for iteration in range(1, MAX_ARBITRATION_ITERATIONS + 1):
        total, _ = stays_total(current, nights_per_city)
        if total <= cap_inr:
            break
        candidates = [s for s in current if _stay_band(s) not in (None, "budget")]
        if not candidates:
            break
        target = max(candidates, key=lambda s: STAY_NIGHT_INR.get(_stay_band(s) or "mid_range", 0.0) * max(nights_per_city.get(s.get("city", ""), 1), 1))
        city_name = target["city"]
        city_id = city_id_by_name.get(city_name)
        from_band = _stay_band(target) or "mid_range"
        if city_id is None:
            break
        result = await _cascading_repick(
            session, city_id=city_id, city_name=city_name, from_band=from_band,
            profile_frozen=profile_frozen, taste_vector=taste_vector, dials=dials,
            hard_constraints=hard_constraints, month=month,
        )
        if result is None:
            # This city has nothing cheaper anywhere in the KB -- a genuine
            # dead end, not fake progress. Don't retry it forever; drop it
            # from further consideration this round by treating it as if it
            # were already at "budget" for the candidate-selection check.
            candidates_left = [s for s in current if s.get("city") != city_name and _stay_band(s) not in (None, "budget")]
            if not candidates_left:
                break
            continue
        new_rec, actual_new_band = result
        nights = max(nights_per_city.get(city_name, 1), 1)
        savings = (STAY_NIGHT_INR.get(from_band, 0.0) - STAY_NIGHT_INR.get(actual_new_band, 0.0)) * nights
        current = [new_rec if s.get("city") == city_name else s for s in current]
        steps.append(ArbitrationStep(
            iteration=iteration, city=city_name, from_band=from_band, to_band=actual_new_band, savings_inr=savings,
            note=f"Iteration {iteration}: dropped {city_name} from {from_band} to {actual_new_band} to save ~₹{savings:,.0f} and keep the trip within budget.",
        ))
    return current, steps


# --- the LLM phrase step -------------------------------------------------------


async def phrase_summary(
    gateway: LLMGateway, *, trip_id: str, categories: list[BudgetCategory], total_inr: float, cap: BudgetCap | None, levers: list[str]
) -> tuple[str, list[str], int]:
    """One call (~600 tokens): phrase the ledger summary + polish the top
    cut/upgrade levers already computed deterministically -- never asked to
    invent a number."""
    payload = {
        "categories": [{"category": c.category, "amount_inr": c.amount, "notes": c.notes} for c in categories],
        "total_inr": total_inr,
        "cap_inr": cap.amount_inr if cap else None,
        "levers": levers,
    }
    result = await gateway.call(
        agent="budget",
        prompt_id="phrase",
        payload=payload,
        output_schema=BudgetPhraseResult,
        tier=ModelTier.GROQ_70B,
        max_output_tokens=600,
        trip_id=trip_id,
    )
    return result.data.summary, result.data.levers[:3] or levers[:3], result.prompt_tokens + result.completion_tokens


# --- top-level orchestration ----------------------------------------------------


@dataclass
class BudgetResult:
    ledger: BudgetLedger
    stays_after_arbitration: list[dict[str, Any]]
    arbitration_log: list[ArbitrationStep]
    over_budget: bool
    infeasible: bool
    tokens: int


def _min_viable_total_inr(nights_per_city: dict[str, int], transport_amount: float, meal_count: int, activity_count: int) -> float:
    stays_min = sum(nights_per_city.values()) * STAY_NIGHT_INR["budget"]
    food_min = meal_count * MEAL_INR["budget"]
    activities_min = activity_count * ACTIVITY_DEFAULT_INR
    subtotal = stays_min + transport_amount + food_min + activities_min
    return subtotal * (1 + SHOPPING_BUFFER_RATE + CONTINGENCY_RATE)


async def build_budget_section(
    session: AsyncSession,
    gateway: LLMGateway,
    *,
    trip_id: str,
    stays: list[dict[str, Any]],
    transport_legs: list[dict[str, Any]],
    meals: list[dict[str, Any]],
    itinerary_days: list[dict[str, Any]],
    city_sequence: list[str],
    nights_per_city: dict[str, int],
    city_id_by_name: dict[str, str],
    profile_frozen: TravellerProfile,
    taste_vector: dict[str, float],
    dials: Dials,
    hard_constraints: dict[str, Any],
    month: int | None,
    local_context: dict[str, Any] | None,
) -> BudgetResult:
    """§4.6: ingests every other agent's already-made picks (never allocates
    up-front), produces the category ledger, arbitrates conflicts against a
    stated cap (EC-D-04/D-07), and phrases the summary + levers."""
    cap = parse_budget_cap(hard_constraints.get("budget_total"))

    stay_amount, stay_notes = stays_total(stays, nights_per_city)
    stay_amount, surge_notes = festival_surge_adjustment(stay_amount, stays, local_context)
    transport_amount = transport_total(transport_legs)
    food_amount = food_total(meals)
    activities_amount = activities_total(itinerary_days)

    arbitration_log: list[ArbitrationStep] = []
    over_budget = False
    infeasible = False
    current_stays = stays

    if cap is not None:
        other_total = transport_amount + food_amount + activities_amount
        # The final total is subtotal * (1 + buffer + contingency), so the
        # stays budget that actually fits under the cap is the cap DEFLATED
        # by that same factor, minus the other categories -- without the
        # division, arbitration stopped ~15% short of the cap and shipped
        # "arbitrated" plans that still ran over it.
        overhead = 1 + SHOPPING_BUFFER_RATE + CONTINGENCY_RATE
        stays_cap = max(cap.amount_inr / overhead - other_total, 0.0)
        if stay_amount > stays_cap:
            current_stays, arbitration_log = await arbitrate_stays(
                session, stays=stays, nights_per_city=nights_per_city, cap_inr=stays_cap,
                city_id_by_name=city_id_by_name, profile_frozen=profile_frozen, taste_vector=taste_vector,
                dials=dials, hard_constraints=hard_constraints, month=month,
            )
            stay_amount, stay_notes = stays_total(current_stays, nights_per_city)

    subtotal = stay_amount + transport_amount + food_amount + activities_amount
    shopping_buffer = subtotal * SHOPPING_BUFFER_RATE
    contingency = subtotal * CONTINGENCY_RATE
    total = subtotal + shopping_buffer + contingency

    meal_count = len(meals)
    activity_count = sum(1 for d in itinerary_days for a in d.get("activities", []) if not a.get("is_free_block"))

    if cap is not None and total > cap.amount_inr:
        over_budget = True
        min_total = _min_viable_total_inr(nights_per_city, transport_amount, meal_count, activity_count)
        infeasible = min_total > cap.amount_inr

    degraded_notes = stay_notes + surge_notes
    categories = [
        BudgetCategory(category="Stay", amount=round(stay_amount, 2), notes="; ".join(stay_notes + surge_notes) or None),
        BudgetCategory(category="Transport", amount=round(transport_amount, 2)),
        BudgetCategory(category="Food", amount=round(food_amount, 2)),
        BudgetCategory(category="Activities", amount=round(activities_amount, 2)),
        BudgetCategory(category="Shopping buffer", amount=round(shopping_buffer, 2)),
        BudgetCategory(category="Contingency (10%)", amount=round(contingency, 2)),
    ]

    levers = infeasibility_offers(min_total, cap, city_sequence) if infeasible and cap else []
    if not levers and cap is not None and total < cap.amount_inr * 0.5:
        levers = upgrade_levers(current_stays, cap.amount_inr - total)
    if not levers:
        levers = [step.note for step in arbitration_log] or ["No changes needed -- the plan already sits comfortably within a sensible range."]

    summary, phrased_levers, tokens = await phrase_summary(
        gateway, trip_id=trip_id, categories=categories, total_inr=total, cap=cap, levers=levers
    )

    rationale_parts = [summary]
    if cap is not None:
        rationale_parts.append(
            f"Estimated total: {dual_currency(total, cap)} against a stated budget of {dual_currency(cap.amount_inr, cap)}."
        )
    else:
        rationale_parts.append(f"Estimated total: {dual_currency(total, None)} (no fixed cap stated).")
    if infeasible:
        rationale_parts.append(
            "This budget is below what this exact trip can honestly cost -- see the levers below for real ways to close the gap; "
            "we never silently pretend a plan fits."
        )
    elif over_budget:
        rationale_parts.append(f"This is the least-over variant after {len(arbitration_log)} round(s) of budget arbitration; still over your stated cap -- see levers below.")
    rationale_parts.extend(step.note for step in arbitration_log)

    ledger = BudgetLedger(
        categories=categories,
        total_estimated=round(total, 2),
        cash_vs_card_guidance=cash_vs_card_note(transport_legs),
        levers_to_cut_or_upgrade=phrased_levers,
        rationale=" ".join(rationale_parts),
        confidence=0.6 if degraded_notes else 0.85,
    )
    return BudgetResult(
        ledger=ledger, stays_after_arbitration=current_stays, arbitration_log=arbitration_log,
        over_budget=over_budget, infeasible=infeasible, tokens=tokens,
    )
