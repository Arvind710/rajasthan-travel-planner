from fastapi import FastAPI

from app.api.trips import router as trips_router

app = FastAPI(
    title="Travel Planner API",
    description="Backend for AI-Powered Multi-Agent Travel Planner for Rajasthan",
    version="0.1.0",
)

app.include_router(trips_router)

@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {
        "status": "ok",
        "version": app.version,
        "git_sha": "unknown"
    }
