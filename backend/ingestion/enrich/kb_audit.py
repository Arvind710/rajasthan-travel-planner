"""KB data audit (evals.md EV-P2-15): checks the specific, named-entity
accessibility/access-rule/drone/species/routing facts edgecase.md calls out
by id (EC-J-03, EC-J-07, EC-J-11, EC-J-13, EC-C-14). Returns a list of
human-readable issue strings; an empty list means the audit is clean."""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Attraction, OffbeatSite, RoadMatrix, Viewpoint

# The seed's canonical city set -- EC-C-14 requires road_matrix completeness
# across every pair of these, since a missing pair means ROUTE_SEARCH invents
# hours or fails loudly (never a silent gap).
SEED_CITIES = ["jaipur", "udaipur", "jodhpur", "jaisalmer", "pushkar", "bundi"]


@dataclass
class KbAuditReport:
    issues: list[str]

    @property
    def clean(self) -> bool:
        return not self.issues


async def _find_by_name(session: AsyncSession, model, needle: str):
    result = await session.execute(select(model).where(model.name.ilike(f"%{needle}%")))
    return result.scalars().all()


async def audit_accessibility(session: AsyncSession) -> list[str]:
    """EC-J-03: Mehrangarh (has a lift) vs Amber's upper sections (doesn't)
    must be distinguished truthfully -- never a blanket "forts are
    inaccessible" generalization in either direction."""
    issues = []

    mehrangarh = await _find_by_name(session, Attraction, "Mehrangarh")
    if not mehrangarh:
        issues.append("no Mehrangarh attraction row found")
    elif not any((a.kind_data or {}).get("lift") is True for a in mehrangarh):
        issues.append("Mehrangarh must have kind_data.lift == True")

    amber_upper = await _find_by_name(session, Attraction, "Amber")
    amber_upper = [a for a in amber_upper if "upper" in a.name.lower()]
    if not amber_upper:
        issues.append("no Amber Fort upper-section attraction row found")
    elif not any((a.kind_data or {}).get("wheelchair") is False for a in amber_upper):
        issues.append("Amber Fort's upper section must have kind_data.wheelchair == False")

    return issues


async def audit_border_belt_access(session: AsyncSession) -> list[str]:
    """EC-J-07: Tanot Mata / Longewala day-trip rows must carry access-rule
    fields (permit/ID notes) or an explicit `verify_locally` flag -- never
    invented permit rules."""
    issues = []
    for needle in ["Tanot", "Longewala"]:
        rows = await _find_by_name(session, OffbeatSite, needle)
        if not rows:
            issues.append(f"no OffbeatSite row found for {needle!r}")
            continue
        if not any(r.access_rules or r.permit_required is not None for r in rows):
            issues.append(f"{needle!r} row(s) carry no access-rule fields at all")
    return issues


async def audit_drone_rules(session: AsyncSession) -> list[str]:
    """EC-J-11: border-belt sites must carry an explicit drone_allowed flag
    (hard no-fly noted, not silently absent)."""
    issues = []
    border_sites = await _find_by_name(session, Viewpoint, "Longewala")
    if not border_sites:
        issues.append("no border-belt Viewpoint row found to carry a drone rule")
    elif any(v.drone_allowed is None for v in border_sites):
        issues.append("border-belt viewpoint(s) missing an explicit drone_allowed flag")
    return issues


async def audit_species_seasonality(session: AsyncSession) -> list[str]:
    """EC-J-13: Khichan cranes are present roughly Sep-Mar -- the recommend-
    ability window must be data, not assumed year-round."""
    issues = []
    khichan = await _find_by_name(session, Attraction, "Khichan")
    if not khichan:
        issues.append("no Khichan attraction row found")
    elif not any((a.kind_data or {}).get("species_window") for a in khichan):
        issues.append("Khichan must carry kind_data.species_window")
    return issues


async def audit_road_matrix_completeness(session: AsyncSession) -> list[str]:
    """EC-C-14: every seed city pair must have a road_matrix row -- a gap
    would otherwise force ROUTE_SEARCH to invent hours or fail silently."""
    result = await session.execute(select(RoadMatrix))
    rows = result.scalars().all()
    present = {frozenset((r.origin_city_id, r.destination_city_id)) for r in rows}

    missing = []
    for i, a in enumerate(SEED_CITIES):
        for b in SEED_CITIES[i + 1 :]:
            if frozenset((a, b)) not in present:
                missing.append(f"{a}<->{b}")

    return [f"road_matrix missing pairs: {', '.join(missing)}"] if missing else []


async def run_kb_audit(session: AsyncSession) -> KbAuditReport:
    issues: list[str] = []
    issues += await audit_accessibility(session)
    issues += await audit_border_belt_access(session)
    issues += await audit_drone_rules(session)
    issues += await audit_species_seasonality(session)
    issues += await audit_road_matrix_completeness(session)
    return KbAuditReport(issues=issues)
