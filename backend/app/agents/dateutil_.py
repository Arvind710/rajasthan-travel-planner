"""Tiny shared helper -- `resolve_start_date` is needed by both
`app/orchestrator/states.py` (SECTION_BUILD/BUDGET_RECONCILE handlers) and
`app/agents/composer.py` (Composer v2's month-dependent practical/
contingencies content), and by `app/orchestrator/revise.py`'s budget
revision path. Pulled out on its own so none of those need to import each
other just for this."""

from datetime import date, timedelta
from typing import Any

import dateparser


def resolve_start_date(hard_constraints: dict[str, Any]) -> date:
    raw = hard_constraints.get("travel_dates")
    if raw:
        parsed = dateparser.parse(str(raw), settings={"PREFER_DATES_FROM": "future"})
        if parsed is not None:
            return parsed.date()
    return date.today() + timedelta(days=60)
