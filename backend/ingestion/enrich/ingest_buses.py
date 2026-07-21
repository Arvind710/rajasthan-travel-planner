"""Add BUS as an inter-city mode -- the budget backbone of Rajasthan travel
(RSRTC + private Volvo/sleeper operators connect every district HQ), which the
KB and Transport agent were missing entirely.

Buses run on the road network, so a bus leg is derived from `road_matrix` for
traveller-relevant pairs (both cities have lodging, drive <= 8h -- the range a
bus is actually sensible). Mode AVAILABILITY + realistic duration + how to
book, not fabricated schedules. Also seeds a mode_rule so budget travellers on
shorter legs get bus recommended.
"""
import asyncio
import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select

from app.db.models import City, ModeRule, RoadMatrix, Stay
from app.db.models import TransportLeg as TransportLegRow
from app.db.session import async_session_maker

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

MAX_BUS_HOURS = 8.0


async def main() -> None:
    now = datetime.now(timezone.utc)
    async with async_session_maker() as session:
        names = {c.id: c.name for c in (await session.execute(select(City))).scalars().all()}
        # traveller-relevant cities = those with at least one stay
        with_stays = {
            cid for (cid,) in (await session.execute(
                select(Stay.city_id).where(Stay.city_id.is_not(None)).group_by(Stay.city_id)
                .having(func.count() > 0)
            )).all()
        }
        legs = (await session.execute(select(RoadMatrix))).scalars().all()

        # clear prior bus legs (idempotent)
        for e in (await session.execute(
            select(TransportLegRow).where(TransportLegRow.mode == "bus")
        )).scalars().all():
            await session.delete(e)

        n = 0
        for row in legs:
            o, d, hours = row.origin_city_id, row.destination_city_id, row.road_hours
            if o not in with_stays or d not in with_stays or hours is None or hours > MAX_BUS_HOURS:
                continue
            session.add(TransportLegRow(
                id=str(uuid.uuid4()), name=f"Bus {names[o]} to {names[d]}", slug=f"bus-{o}-{d}",
                origin_city_id=o, destination_city_id=d, mode="bus", city_id=o,
                description=(f"RSRTC and private (Volvo/sleeper) buses connect {names[o]} and {names[d]} "
                            f"(~{hours:.1f}h by road); frequent departures, book via RSRTC online or "
                            f"redBus/AbhiBus. The budget-friendly inter-city option."),
                source_url="https://rsrtc.rajasthan.gov.in/", source_tier=2, fetched_at=now,
            ))
            n += 1
        await session.commit()  # commit bus legs before touching mode_rules

        # mode_rule: budget travellers on shorter legs -> bus.
        exists = (await session.execute(
            select(ModeRule).where(ModeRule.leg_pattern == "any", ModeRule.recommended_mode == "bus")
        )).scalars().first()
        if not exists:
            from sqlalchemy import text
            # the autoincrement sequence lags behind COPY-loaded rows -- realign it.
            await session.execute(text(
                "SELECT setval(pg_get_serial_sequence('mode_rules','id'), "
                "COALESCE((SELECT MAX(id) FROM mode_rules), 1))"
            ))
            session.add(ModeRule(
                leg_pattern="any", months=[], profile_predicates={"budget": "backpacker"},
                recommended_mode="bus", veto_modes=[],
                reasoning_text="RSRTC/private buses are the cheapest way between cities and run frequently on the main routes.",
            ))
            await session.commit()
        logger.info("bus legs created: %d (across %d traveller cities)", n, len(with_stays))


if __name__ == "__main__":
    asyncio.run(main())
