import logging
from collections.abc import Collection

logger = logging.getLogger(__name__)


class WhitelistViolation(Exception):
    """An LLM response selected an id that isn't in the whitelist it was given.
    Raised for observability even though callers should prefer the returned
    fallback over propagating this -- see validate_candidate_id."""


def validate_candidate_id(
    candidate_id: str,
    whitelist: Collection[str],
    *,
    deterministic_fallback: str,
    agent: str,
    trip_id: str | None = None,
) -> str:
    """EC-F-03/INV-1's enforcement point: an LLM is allowed to reason freely,
    but it may never cause an entity that isn't in the KB-backed candidate set
    it was given to reach the plan. Treats an out-of-whitelist id as a schema
    violation: logs an incident (this IS the audit trail EC-A-07 traces read)
    and substitutes the deterministic top-ranked candidate instead of trusting
    the model's pick.

    Real agents (Phase 4-5) call this once per entity-selection decision, with
    `whitelist` being the exact candidate id set they handed the model and
    `deterministic_fallback` the top-ranked candidate by the non-LLM scoring
    pipeline (app/dal's scoring, Phase 1).
    """
    if candidate_id in whitelist:
        return candidate_id

    logger.warning(
        "whitelist_violation agent=%s trip_id=%s rejected_id=%r fallback=%r",
        agent,
        trip_id,
        candidate_id,
        deterministic_fallback,
    )
    return deterministic_fallback
