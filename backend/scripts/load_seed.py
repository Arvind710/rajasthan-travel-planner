import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import asyncio
import json
from datetime import datetime

from app.db.models import (
    Attraction,
    City,
    ClimateMonthly,
    Event,
    Experience,
    ModeRule,
    Restaurant,
    RoadMatrix,
    Stay,
    Story,
    TagVocab,
    TasteTag,
    Viewpoint,
)
from app.db.session import async_session_maker


async def load_seed(file_path: str):
    with open(file_path, "r") as f:
        data = json.load(f)

    async with async_session_maker() as session:
        # Clear tables (assuming empty or resetting) in reverse order of deps if needed
        # We'll just insert what we have.

        # Insert Cities
        for item in data.get("cities", []):
            item["fetched_at"] = datetime.fromisoformat(item["fetched_at"].replace("Z", "+00:00"))
            session.add(City(**item))

        # Insert Attractions
        for item in data.get("attractions", []):
            item["fetched_at"] = datetime.fromisoformat(item["fetched_at"].replace("Z", "+00:00"))
            session.add(Attraction(**item))

        # Insert Stays
        for item in data.get("stays", []):
            item["fetched_at"] = datetime.fromisoformat(item["fetched_at"].replace("Z", "+00:00"))
            session.add(Stay(**item))

        # Insert Restaurants
        for item in data.get("restaurants", []):
            item["fetched_at"] = datetime.fromisoformat(item["fetched_at"].replace("Z", "+00:00"))
            session.add(Restaurant(**item))

        # Insert Experiences
        for item in data.get("experiences", []):
            item["fetched_at"] = datetime.fromisoformat(item["fetched_at"].replace("Z", "+00:00"))
            session.add(Experience(**item))

        # Insert Viewpoints
        for item in data.get("viewpoints", []):
            item["fetched_at"] = datetime.fromisoformat(item["fetched_at"].replace("Z", "+00:00"))
            session.add(Viewpoint(**item))

        # Insert Stories
        for item in data.get("stories", []):
            item["fetched_at"] = datetime.fromisoformat(item["fetched_at"].replace("Z", "+00:00"))
            session.add(Story(**item))

        # Insert Events
        for item in data.get("events", []):
            item["fetched_at"] = datetime.fromisoformat(item["fetched_at"].replace("Z", "+00:00"))
            session.add(Event(**item))

        # Insert RoadMatrix
        for item in data.get("road_matrix", []):
            session.add(RoadMatrix(**item))

        # Insert ModeRules
        for item in data.get("mode_rules", []):
            session.add(ModeRule(**item))

        # Insert ClimateMonthly
        for item in data.get("climate_monthly", []):
            session.add(ClimateMonthly(**item))

        # Insert TagVocab
        for item in data.get("tag_vocab", []):
            session.add(TagVocab(**item))

        # Insert TasteTag
        for item in data.get("taste_tags", []):
            session.add(TasteTag(**item))

        await session.commit()
        print(f"Seed data from {file_path} loaded successfully.")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python load_seed.py <path_to_json>")
        sys.exit(1)

    asyncio.run(load_seed(sys.argv[1]))
