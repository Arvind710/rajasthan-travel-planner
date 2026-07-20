from collections.abc import Callable
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import PlanRecord
from app.orchestrator.blackboard import Blackboard

SessionFactory = Callable[[], AsyncSession]


async def save_checkpoint(
    session_factory: SessionFactory, bb: Blackboard, *, touch_checkpoint_at: bool = True
) -> None:
    """`touch_checkpoint_at=False` is a test-only escape hatch (see
    test_p3_16_event_date_revalidation.py) for simulating a checkpoint that
    was actually written days ago, without which every save would stamp
    "now" and make a stale-checkpoint scenario unconstructable."""
    if touch_checkpoint_at:
        bb.checkpoint_at = datetime.now(timezone.utc)
    async with session_factory() as session:
        result = await session.execute(
            select(PlanRecord).where(PlanRecord.trip_id == bb.trip_id).order_by(PlanRecord.created_at.desc())
        )
        row = result.scalars().first()
        checkpoint = bb.model_dump(mode="json")
        if row is None:
            row = PlanRecord(
                trip_id=bb.trip_id,
                version=1 if bb.draft_plan else 0,
                document=bb.draft_plan.model_dump(mode="json") if bb.draft_plan else {},
                blackboard_checkpoint=checkpoint,
            )
            session.add(row)
        else:
            row.blackboard_checkpoint = checkpoint
            if bb.draft_plan is not None:
                row.document = bb.draft_plan.model_dump(mode="json")
                row.version = max(row.version, 1)
                # Phase 8 §4.1: the PDF cache is keyed to this row's
                # document -- any rewrite invalidates it rather than risk
                # serving a stale render for updated content.
                row.pdf_cache = None
                row.pdf_cached_at = None
        await session.commit()

    # Phase 8 §4.5: keep the at-rest-encrypted profile store current on
    # every checkpoint, not just at PROFILE_FREEZE -- a trip abandoned
    # mid-CLARIFY still has a profile worth protecting/deleting.
    from app.orchestrator.profile_store import sync_profile_record

    await sync_profile_record(session_factory, bb)


async def load_checkpoint(session_factory: SessionFactory, trip_id: str) -> Blackboard | None:
    async with session_factory() as session:
        result = await session.execute(
            select(PlanRecord).where(PlanRecord.trip_id == trip_id).order_by(PlanRecord.created_at.desc())
        )
        row = result.scalars().first()
        if row is None or row.blackboard_checkpoint is None:
            return None
        return Blackboard.model_validate(row.blackboard_checkpoint)
