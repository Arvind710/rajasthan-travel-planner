from datetime import datetime, timedelta, timezone

from app.models.traveller import Provenance
from app.orchestrator.blackboard import Blackboard
from app.orchestrator.bus import EventBus
from app.orchestrator.events import NoticeEvent

# How long a trip can sit at a checkpointed wait-state before we no longer
# trust date-dependent inferences without asking again.
STALE_AFTER = timedelta(days=1)


async def revalidate_on_resume(bb: Blackboard, bus: EventBus) -> bool:
    """EC-B-03: a trip abandoned at the CLARIFY wait-state and picked up again
    days later may have stale event-date inferences (a festival window, a
    season-dependent recommendation). If enough wall-clock time has passed
    since the last checkpoint, reset the travel_dates slot back to `unknown`
    so the (future) clarify/intake logic re-confirms it rather than silently
    trusting a value that may no longer hold, and tell the client why.

    Returns True iff it actually fired (for tests / callers that want to know).
    """
    if bb.state != "CLARIFY":
        return False

    age = datetime.now(timezone.utc) - bb.checkpoint_at
    if age < STALE_AFTER:
        return False

    dates_slot = bb.profile.fundamentals.travel_dates
    if dates_slot.status == Provenance.unknown:
        return False  # nothing explicit/inferred to revalidate

    dates_slot.status = Provenance.unknown
    dates_slot.value = None
    dates_slot.confidence = None

    await bus.publish(
        bb.trip_id,
        NoticeEvent(
            code="DATES_REVALIDATION",
            message=(
                "It's been a few days since we last spoke -- let's reconfirm "
                "your travel dates in case anything's changed."
            ),
        ),
    )
    return True
