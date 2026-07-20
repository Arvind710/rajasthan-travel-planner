"""Phase 8 §4.1/EC-I-05: `.ics` calendar export.

One VEVENT per activity/meal/transport leg, pinned `TZID=Asia/Kolkata`
(activity times are local-to-Rajasthan truths regardless of the importing
client's own timezone -- EC-I-05), plus a VALARM on every booking-checklist
deadline.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from icalendar import Alarm, Calendar, Event

from app.agents.dateutil_ import resolve_start_date
from app.models.plan import Day, PlanDocument
from app.orchestrator.blackboard import Blackboard

IST = ZoneInfo("Asia/Kolkata")

_HOURS_RE = re.compile(r"(\d+(?:\.\d+)?)\s*h")
_MINUTES_RE = re.compile(r"(\d+)\s*min")
_TIME_RE = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)\b")

_MEAL_DEFAULT_TIMES: dict[str, tuple[int, int]] = {
    "breakfast": (8, 0),
    "lunch": (13, 0),
    "street_food": (17, 0),
    "dinner": (19, 30),
}
_DEFAULT_ACTIVITY_MINUTES = 90
_DEFAULT_MEAL_MINUTES = 60
_DEFAULT_LEG_MINUTES = 180


def _parse_activity_start(day_date: date, time_block: str) -> datetime:
    """`Activity.time_block` is a free-text slot label with an embedded
    "HH:MM" (e.g. "morning 09:00", app/agents/itinerary.py's
    `f"{time_block} {start_time}"`) -- extracted, not schema-guaranteed, so a
    9am fallback covers the rare unparseable case rather than crashing
    export over one activity."""
    m = _TIME_RE.search(time_block or "")
    hour, minute = (int(m.group(1)), int(m.group(2))) if m else (9, 0)
    return datetime(day_date.year, day_date.month, day_date.day, hour, minute, tzinfo=IST)


def _parse_minutes(duration: str | None, *, default: int, hours_first: bool = False) -> int:
    if not duration:
        return default
    patterns = (_HOURS_RE, _MINUTES_RE) if hours_first else (_MINUTES_RE, _HOURS_RE)
    for pattern in patterns:
        m = pattern.search(duration)
        if m:
            value = float(m.group(1))
            return round(value * 60) if pattern is _HOURS_RE else int(value)
    return default


def _add_event(
    cal: Calendar,
    *,
    uid: str,
    summary: str,
    start: datetime,
    minutes: int,
    description: str = "",
    location: str = "",
    alarm_before: timedelta | None = None,
) -> None:
    event = Event()
    event.add("uid", uid)
    event.add("summary", summary)
    event.add("dtstart", start)
    event.add("dtend", start + timedelta(minutes=minutes))
    event.add("dtstamp", datetime.now(IST))
    if description:
        event.add("description", description)
    if location:
        event.add("location", location)
    if alarm_before is not None:
        alarm = Alarm()
        alarm.add("action", "DISPLAY")
        alarm.add("description", summary)
        alarm.add("trigger", -alarm_before)
        event.add_component(alarm)
    cal.add_component(event)


def _add_activity_events(cal: Calendar, day: Day, day_date: date) -> None:
    for i, activity in enumerate(day.activities):
        if activity.is_free_block:
            continue
        start = _parse_activity_start(day_date, activity.time_block)
        minutes = _parse_minutes(activity.duration, default=_DEFAULT_ACTIVITY_MINUTES)
        description_parts = [p for p in [activity.rationale] if p]
        if activity.ticket_price:
            description_parts.append(f"Ticket: {activity.ticket_price}")
        description_parts += [f"{link.label}: {link.url}" for link in activity.links]
        _add_event(
            cal,
            uid=f"activity-{day.day_number}-{i}@rajasthan-planner",
            summary=activity.name,
            start=start,
            minutes=minutes,
            description="\n".join(description_parts),
            location=day.city_id or "",
        )


def _add_meal_events(cal: Calendar, day: Day, day_date: date) -> None:
    for j, meal in enumerate(day.meals):
        hour, minute = _MEAL_DEFAULT_TIMES.get(meal.meal_slot, (13, 0))
        start = datetime(day_date.year, day_date.month, day_date.day, hour, minute, tzinfo=IST)
        description_parts = [p for p in [meal.rationale] if p]
        if meal.signature_dishes:
            description_parts.append("Try: " + ", ".join(meal.signature_dishes))
        description_parts += [f"{link.label}: {link.url}" for link in meal.links]
        _add_event(
            cal,
            uid=f"meal-{day.day_number}-{j}@rajasthan-planner",
            summary=f"{meal.meal_slot.replace('_', ' ').title()}: {meal.restaurant_name}",
            start=start,
            minutes=_DEFAULT_MEAL_MINUTES,
            description="\n".join(description_parts),
            location=day.city_id or "",
        )


def _inter_city_transition_dates(plan: PlanDocument, day_dates: dict[int, date]) -> list[date]:
    """Transport legs carry no day/date field in the plan schema (see
    app/agents/transport.py::build_leg_document) -- each leg is pinned to
    the calendar date of the Nth inter-city transition (the day the city
    sequence actually changes)."""
    transitions: list[date] = []
    prev_city = None
    for day in plan.days:
        if prev_city is not None and day.city_id != prev_city:
            transitions.append(day_dates[day.day_number])
        prev_city = day.city_id
    return transitions


def _add_transport_events(cal: Calendar, plan: PlanDocument, day_dates: dict[int, date], start_date: date) -> None:
    transitions = _inter_city_transition_dates(plan, day_dates)
    for k, leg in enumerate(plan.logistics.legs):
        # Any leftover leg (more legs than detected transitions) falls back
        # to the trip's first day rather than being silently dropped.
        leg_date = transitions[k] if k < len(transitions) else (day_dates.get(1) or start_date)
        start = datetime(leg_date.year, leg_date.month, leg_date.day, 9, 0, tzinfo=IST)
        description_parts = [p for p in [leg.rationale, leg.booking_window_warning] if p]
        description_parts += [f"{link.label}: {link.url}" for link in leg.links]
        _add_event(
            cal,
            uid=f"transport-{k}@rajasthan-planner",
            summary=f"Transport: {leg.mode or 'transfer'}" + (f" ({leg.operator})" if leg.operator else ""),
            start=start,
            minutes=_parse_minutes(leg.duration, default=_DEFAULT_LEG_MINUTES, hours_first=True),
            description="\n".join(description_parts),
        )


def _add_checklist_deadline_events(cal: Calendar, plan: PlanDocument) -> None:
    for n, item in enumerate(plan.logistics.booking_checklist):
        if item.deadline is None:
            continue
        deadline = item.deadline if item.deadline.tzinfo else item.deadline.replace(tzinfo=IST)
        _add_event(
            cal,
            uid=f"checklist-{n}@rajasthan-planner",
            summary=f"Booking deadline: {item.task}",
            start=deadline,
            minutes=30,
            description=item.rationale or "",
            alarm_before=timedelta(days=1),
        )


def build_ics(bb: Blackboard) -> bytes:
    plan = bb.draft_plan
    if plan is None:
        raise ValueError("no plan to export")

    cal = Calendar()
    cal.add("prodid", "-//Rajasthan Travel Planner//plan export//EN")
    cal.add("version", "2.0")
    cal.add("calscale", "GREGORIAN")
    cal.add("x-wr-timezone", "Asia/Kolkata")

    start_date = resolve_start_date(bb.hard_constraints)
    day_dates: dict[int, date] = {}

    for day in plan.days:
        day_date = start_date + timedelta(days=day.day_number - 1)
        day_dates[day.day_number] = day_date
        _add_activity_events(cal, day, day_date)
        _add_meal_events(cal, day, day_date)

    _add_transport_events(cal, plan, day_dates, start_date)
    _add_checklist_deadline_events(cal, plan)

    return cal.to_ical()
