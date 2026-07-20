"""Problem-statement §12 success-metrics instrumentation (Phase 9 §4.2).

First-party only (no analytics SaaS): every event is one row in
`product_events` (see `app/db/models.py`'s docstring on that table for why
`section_thumbs` isn't duplicated here and "edit depth" isn't its own
stored event). `record_event` is the single write path every emission site
below calls through, so the event-name vocabulary stays centrally
enforced -- an unrecognized name is a bug at the call site, not something
silently written and never queried.
"""

from __future__ import annotations

from typing import Any

from app.db.models import ProductEvent
from app.orchestrator.persistence import SessionFactory

EVENT_NAMES = frozenset(
    {
        "plan_generated",
        "plan_saved",
        "plan_exported",
        "regeneration_requested",
        "clarify_questions_shown",
        "clarify_questions_answered",
        "clarify_questions_abandoned",
        "link_clicked",
        "felt_personal_survey",
        "return_visit",
    }
)


async def record_event(
    session_factory: SessionFactory,
    name: str,
    *,
    trip_id: str | None = None,
    owner_id: str | None = None,
    guest_id: str | None = None,
    properties: dict[str, Any] | None = None,
) -> None:
    if name not in EVENT_NAMES:
        raise ValueError(f"unknown product event name {name!r} -- add it to app.metrics.EVENT_NAMES first")
    async with session_factory() as session:
        session.add(
            ProductEvent(
                name=name, trip_id=trip_id, owner_id=owner_id, guest_id=guest_id, properties=properties or {}
            )
        )
        await session.commit()
