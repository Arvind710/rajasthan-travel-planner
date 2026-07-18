from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Story
from app.models.kb import EntityEnvelope


async def attached_to(session: AsyncSession, entity_id: str) -> list[EntityEnvelope]:
    """
    Finds legends/history capsules attached to an entity.
    """
    # INV-4: unordered SELECTs have no guaranteed row order across executions;
    # callers take found[:1], so which capsule ships would otherwise be
    # nondeterministic run to run.
    stmt = select(Story).where(Story.entity_ref_id == entity_id).order_by(Story.id)
    result = await session.execute(stmt)
    stories = result.scalars().all()

    return [
        EntityEnvelope(
            id=s.id,
            name=s.name,
            description=s.description,
            source_url=s.source_url,
            confidence=s.confidence
        ) for s in stories
    ]
