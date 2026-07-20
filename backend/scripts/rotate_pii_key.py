"""Phase 8 §4.5/EC-I-11: `traveller_profiles` PII-encryption key rotation.

Procedure:
  1. Generate a new key: `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`
  2. Deploy with BOTH set: `PII_ENCRYPTION_KEY=<new>` and
     `PII_ENCRYPTION_KEY_PREVIOUS=<old>`. The app keeps working immediately --
     new writes use the new key, old rows still decrypt via the previous one
     (`app/security/pii_crypto.py`'s `MultiFernet` tries both).
  3. Run this script (`DATABASE_URL=... PII_ENCRYPTION_KEY=<new>
     PII_ENCRYPTION_KEY_PREVIOUS=<old> python scripts/rotate_pii_key.py`) to
     re-encrypt every row's documented fields with the new key only.
  4. Once this script reports 0 rows still needing rotation, remove
     `PII_ENCRYPTION_KEY_PREVIOUS` from the environment and redeploy.

Safe to run repeatedly: every row is decrypted (accepting either key) and
re-encrypted with the current key, so running it again once already
rotated is a harmless no-op in effect (new ciphertext, same plaintext).
"""

from __future__ import annotations

import asyncio

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.models import TravellerProfileRecord
from app.db.session import DATABASE_URL
from app.security.pii_crypto import (
    ENC_PREFIX,
    decrypt_profile_dict,
    encrypt_profile_dict,
)


async def rotate() -> None:
    engine = create_async_engine(DATABASE_URL)
    session_maker = async_sessionmaker(engine, expire_on_commit=False)

    rotated = 0
    async with session_maker() as session:
        result = await session.execute(select(TravellerProfileRecord))
        rows = list(result.scalars())
        for row in rows:
            decrypted = decrypt_profile_dict(row.profile)
            row.profile = encrypt_profile_dict(decrypted)
            rotated += 1
        await session.commit()

    await engine.dispose()
    print(f"Rotated {rotated} traveller_profiles row(s) onto the current PII_ENCRYPTION_KEY.")
    print(f"(Encrypted values are prefixed {ENC_PREFIX!r}; plaintext-looking values were never encrypted rows.)")


if __name__ == "__main__":
    asyncio.run(rotate())
