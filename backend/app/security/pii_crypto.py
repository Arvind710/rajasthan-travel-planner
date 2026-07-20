"""Phase 8 §4.5 / EC-I-08 / EC-I-11: application-layer (Fernet) encryption
for the documented sensitive fields of `traveller_profiles.profile`.

Deliberately narrow: this module only knows how to encrypt/decrypt the exact
dotted Slot-paths in `ENCRYPTED_PROFILE_FIELD_PATHS` (each a `Slot[str]`, so
`.value` is always a plain string or `None`) -- it never touches the rest of
the profile JSONB, `plans.blackboard_checkpoint`, or any other table.
"""

from __future__ import annotations

import copy
from typing import Any

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from app.settings import settings


class MissingEncryptionKeyError(RuntimeError):
    """EC-I-11: boot fails fast on an absent key -- there is no plaintext
    fallback, by design. Also raised if a row is encrypted with a key that
    isn't in the current key set (rotation not yet applied everywhere)."""


ENC_PREFIX = "enc:v1:"

# The one place to look when adding a new sensitive field. Per phase-8 §4.5:
# "nationality/passport-adjacent, party composition, dates".
ENCRYPTED_PROFILE_FIELD_PATHS: tuple[str, ...] = (
    "fundamentals.travel_dates",
    "fundamentals.origin",
    "party.group_composition",
    "party.nationality",
    "party.health",
    "party.special_occasion",
)


def _fernet() -> MultiFernet:
    raw_keys = [k for k in (settings.PII_ENCRYPTION_KEY, settings.PII_ENCRYPTION_KEY_PREVIOUS) if k]
    if not raw_keys:
        raise MissingEncryptionKeyError(
            "PII_ENCRYPTION_KEY is not set -- refusing to read/write traveller_profiles "
            "(no plaintext fallback exists, by design; see EC-I-11)."
        )
    return MultiFernet([Fernet(k.encode()) for k in raw_keys])


def encrypt_str(plaintext: str) -> str:
    token = _fernet().encrypt(plaintext.encode()).decode()
    return f"{ENC_PREFIX}{token}"


def decrypt_str(value: str) -> str:
    if not value.startswith(ENC_PREFIX):
        return value
    token = value[len(ENC_PREFIX) :]
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken as e:
        raise MissingEncryptionKeyError(
            "a traveller_profiles value is encrypted with a key not present in "
            "PII_ENCRYPTION_KEY / PII_ENCRYPTION_KEY_PREVIOUS -- rotation may be incomplete."
        ) from e


def _get_slot(d: dict[str, Any], path: str) -> dict[str, Any] | None:
    node: Any = d
    parts = path.split(".")
    for part in parts[:-1]:
        if not isinstance(node, dict):
            return None
        node = node.get(part)
    if not isinstance(node, dict):
        return None
    slot = node.get(parts[-1])
    return slot if isinstance(slot, dict) else None


def encrypt_profile_dict(profile: dict[str, Any]) -> dict[str, Any]:
    """Deep-copies `profile` (a `TravellerProfile.model_dump(mode="json")`
    dict) with every documented field's `Slot.value` encrypted in place.
    Idempotent -- an already-encrypted value (ENC_PREFIX present) is left
    alone rather than double-encrypted."""
    out = copy.deepcopy(profile)
    for path in ENCRYPTED_PROFILE_FIELD_PATHS:
        slot = _get_slot(out, path)
        if slot is None:
            continue
        value = slot.get("value")
        if isinstance(value, str) and not value.startswith(ENC_PREFIX):
            slot["value"] = encrypt_str(value)
    return out


def decrypt_profile_dict(profile: dict[str, Any]) -> dict[str, Any]:
    """Inverse of `encrypt_profile_dict` -- call only in "profile agent
    context" (Phase 8 §4.5), i.e. wherever code needs the real value back."""
    out = copy.deepcopy(profile)
    for path in ENCRYPTED_PROFILE_FIELD_PATHS:
        slot = _get_slot(out, path)
        if slot is None:
            continue
        value = slot.get("value")
        if isinstance(value, str) and value.startswith(ENC_PREFIX):
            slot["value"] = decrypt_str(value)
    return out
