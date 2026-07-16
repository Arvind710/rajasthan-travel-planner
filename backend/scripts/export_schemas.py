import json
from pathlib import Path

from pydantic import BaseModel

from app.models.plan import PlanDocument
from app.models.traveller import TravellerProfile
from app.orchestrator.events import Event


class _EventEnvelope(BaseModel):
    event: Event


def export_schemas():
    project_root = Path(__file__).resolve().parent.parent.parent
    output_dir = project_root / "shared" / "schemas"
    output_dir.mkdir(parents=True, exist_ok=True)

    traveller_schema = TravellerProfile.model_json_schema()
    plan_schema = PlanDocument.model_json_schema()
    events_schema = _EventEnvelope.model_json_schema()

    with open(output_dir / "TravellerProfile.schema.json", "w") as f:
        json.dump(traveller_schema, f, indent=2)

    with open(output_dir / "PlanDocument.schema.json", "w") as f:
        json.dump(plan_schema, f, indent=2)

    with open(output_dir / "events.schema.json", "w") as f:
        json.dump(events_schema, f, indent=2)

    print(f"Schemas exported successfully to {output_dir}")

if __name__ == "__main__":
    export_schemas()
