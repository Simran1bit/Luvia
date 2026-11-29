"""Expose city air quality (CPCB AQI from the Open-Meteo / CAMS model)."""

from fastapi import APIRouter, Query

from backend.app.database import engine
from backend.app.services.air_quality_persistence import latest_air_quality

router = APIRouter(prefix="/air-quality", tags=["Air Quality"])

CPCB_SCALE = [
    {"category": "Good", "max": 50, "impact": "Minimal impact"},
    {"category": "Satisfactory", "max": 100, "impact": "Minor breathing discomfort for sensitive people"},
    {"category": "Moderate", "max": 200, "impact": "Breathing discomfort for people with lung or heart disease, children and older adults"},
    {"category": "Poor", "max": 300, "impact": "Breathing discomfort for most people on prolonged exposure"},
    {"category": "Very Poor", "max": 400, "impact": "Respiratory illness on prolonged exposure"},
    {"category": "Severe", "max": 500, "impact": "Affects healthy people; serious impact on those with existing diseases"},
]


@router.get("")
def get_air_quality(
    place: str | None = Query(default=None, description="City or state; omit for all cities"),
    max_age_hours: int = Query(default=6, ge=1, le=72),
):
    """Newest AQI per city."""
    with engine.connect() as connection:
        rows = latest_air_quality(connection, [place] if place else None, max_age_hours)
    return {
        "source": "Open-Meteo Air Quality API (CAMS model estimate)",
        "source_url": "https://open-meteo.com/en/docs/air-quality-api",
        "index": "India National AQI (CPCB)",
        "scale": CPCB_SCALE,
        "count": len(rows),
        "cities": sorted(rows, key=lambda r: -(r["aqi"] or 0)),
    }
