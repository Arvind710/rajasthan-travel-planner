"""Phase 8 §4.5: keeps `traveller_profiles` -- previously a dead schema
table nothing ever wrote to -- in sync with the blackboard's current
best-known profile, with the documented sensitive fields encrypted at rest.
Called from `persistence.save_checkpoint` so every checkpoint write keeps
this table current without every call-site having to remember to.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import TravellerProfileRecord
from app.orchestrator.blackboard import Blackboard
from app.security.pii_crypto import decrypt_profile_dict, encrypt_profile_dict

SessionFactory = Callable[[], AsyncSession]


async def sync_profile_record(session_factory: SessionFactory, bb: Blackboard) -> None:
    # The frozen profile is the contract once it exists; before that, the
    # still-being-negotiated intake profile is the best-known state.
    profile = bb.profile_frozen or bb.profile
    profile_dict = encrypt_profile_dict(profile.model_dump(mode="json"))
    async with session_factory() as session:
        result = await session.execute(
            select(TravellerProfileRecord).where(TravellerProfileRecord.trip_id == bb.trip_id)
        )
        row = result.scalars().first()
        if row is None:
            session.add(
                TravellerProfileRecord(
                    trip_id=bb.trip_id, profile=profile_dict, schema_version=profile.schema_version
                )
            )
        else:
            row.profile = profile_dict
            row.schema_version = profile.schema_version
        await session.commit()


async def load_decrypted_profile(session_factory: SessionFactory, trip_id: str) -> dict[str, Any] | None:
    """"Profile agent context" read path -- the only place these fields are
    ever decrypted back to plaintext."""
    async with session_factory() as session:
        result = await session.execute(
            select(TravellerProfileRecord).where(TravellerProfileRecord.trip_id == trip_id)
        )
        row = result.scalars().first()
        if row is None:
            return None
        return decrypt_profile_dict(row.profile)
