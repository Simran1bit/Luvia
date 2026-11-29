"""Store and read city air quality (table ``air_quality``, see database/04_air_quality.sql)."""

from sqlalchemy import text

from backend.app.database import engine

COLUMNS = ("city", "state", "latitude", "longitude", "observed_at", "aqi", "category", "dominant",
           "pm2_5", "pm10", "no2", "so2", "o3", "co", "pm2_5_now", "pm10_now", "source")


def save_air_quality(rows: list[dict]) -> dict:
    """Insert new hourly values; a re-fetch of the same hour refreshes it."""
    query = text(f"""
        INSERT INTO air_quality ({', '.join(COLUMNS)})
        VALUES ({', '.join(':' + c for c in COLUMNS)})
        ON CONFLICT (city, observed_at) DO UPDATE SET
            {', '.join(f'{c} = EXCLUDED.{c}' for c in COLUMNS if c not in ('city', 'observed_at'))},
            fetched_at = CURRENT_TIMESTAMP
    """)
    with engine.begin() as connection:
        for row in rows:
            connection.execute(query, {c: row.get(c) for c in COLUMNS})
    return {"saved": len(rows)}


def latest_air_quality(connection, places: list[str] | None = None, max_age_hours: int = 6) -> list[dict]:
    """Newest air-quality row per city (optionally only some cities), at most ``max_age_hours`` old."""
    params = {"hours": max_age_hours}
    where = ""
    if places:
        params["places"] = [p.lower() for p in places]
        where = "AND (LOWER(city) = ANY(:places) OR LOWER(state) = ANY(:places))"
    rows = connection.execute(text(f"""
        SELECT DISTINCT ON (city)
               city, state, latitude, longitude, observed_at, aqi, category, dominant,
               pm2_5, pm10, no2, so2, o3, co, pm2_5_now, pm10_now, source
        FROM air_quality
        WHERE observed_at > NOW() - make_interval(hours => :hours) {where}
        ORDER BY city, observed_at DESC
    """), params).mappings().all()
    out = []
    for r in rows:
        item = dict(r)
        for key in ("pm2_5", "pm10", "no2", "so2", "o3", "co", "pm2_5_now", "pm10_now"):
            item[key] = float(item[key]) if item[key] is not None else None
        out.append(item)
    return out
