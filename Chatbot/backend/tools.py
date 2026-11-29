"""Tools the LUVIA assistant can call. Read-only.

Every tool returns a small JSON-able dict:

    {"found": bool,          # did LUVIA have data that answers this?
     "source": str,          # where it came from (shown to the user)
     ...tool-specific fields}

Database tools read the same tables the dashboard uses, through the backend's
shared SQLAlchemy engine (no per-request engines, no table discovery):

    imd_district_warnings  -> get_imd_warnings
    official_alerts        -> get_disaster_alerts   (NDMA SACHET)
    events (+ sources)     -> get_luvia_readings, get_recent_hazards

get_weather_forecast calls Open-Meteo live (any place in the world).
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import requests
from sqlalchemy import text

from backend.app.database import engine
from backend.app.ingestion.locations import INDIAN_LOCATIONS
from backend.app.services.imd_matching import (
    IMD_CODE_NAME, district_matches_city, feed_color_to_level, norm_city, norm_state,
)
from .config import GEOCODING_URL, OPEN_METEO_URL, REQUEST_TIMEOUT

IST = ZoneInfo("Asia/Kolkata")
DB_SOURCE = "LUVIA database"
LEVEL_NAME = {1: "green (no warning)", 2: "yellow (watch)", 3: "orange (alert)", 4: "red (warning)"}
LIVE_SOURCES = ["OPEN_METEO", "METAR", "IMD_STATION"]


def _ist(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return value
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(IST).strftime("%d %b %Y, %I:%M %p IST")


def _blank(place) -> bool:
    return not place or norm_city(place) in ("", "india", "all india", "country", "all")


def _registry_matches(place: str) -> list[dict]:
    """Registry cities named ``place``, or every city of a state named ``place``."""
    key_city, key_state = norm_city(place), norm_state(place)
    cities = [loc for loc in INDIAN_LOCATIONS if norm_city(loc["location_name"]) == key_city]
    return cities or [loc for loc in INDIAN_LOCATIONS if norm_state(loc["state"]) == key_state]


# ---------------------------------------------------------------- IMD warnings
def get_imd_warnings(place: str | None = None) -> dict:
    """Official IMD district warnings (today + 4 days) from the newest stored issue."""
    with engine.connect() as connection:
        rows = connection.execute(text("""
            SELECT district, issue_date, days FROM imd_district_warnings
            WHERE issue_date = (SELECT MAX(issue_date) FROM imd_district_warnings)
        """)).mappings().all()
    if not rows:
        return {"found": False, "source": DB_SOURCE, "note": "No IMD warnings are stored."}

    def describe(row):
        days = []
        for d in row["days"] or []:
            level = feed_color_to_level(d.get("color_code")) or 1
            codes = [int(c) for c in str(d.get("warning_code") or "").replace(" ", "").split(",") if c.isdigit() and c != "1"]
            days.append({
                "day": d.get("day"),
                "level": LEVEL_NAME[level],
                "warnings": [IMD_CODE_NAME.get(c, f"code {c}") for c in codes] or ["none"],
            })
        return {"district": row["district"].title(), "days": days}

    def compact(row):
        """Only the days that have a warning (keeps the model's input small)."""
        d = describe(row)
        warned = [f"day {x['day']}: {x['level']} - {', '.join(x['warnings'])}" for x in d["days"] if x["level"][0] != "g"]
        return {"district": d["district"], "warnings": warned or ["no warning on any of the 5 days"]}

    issued = str(rows[0]["issue_date"])
    if _blank(place):
        severe = []
        for row in rows:
            today = describe(row)["days"][:1]
            if today and today[0]["level"].startswith(("orange", "red")):
                severe.append({"district": row["district"].title(), "today": today[0]})
        severe.sort(key=lambda x: x["today"]["level"].startswith("red"), reverse=True)
        return {
            "found": True, "source": DB_SOURCE + " (IMD district warnings)", "issue_date": issued,
            "districts_total": len(rows), "orange_or_red_today": len(severe), "examples": severe[:20],
        }

    wanted = {norm_city(loc["imd_district"]) for loc in _registry_matches(place)}
    place_norm = norm_city(place)
    matched = [
        compact(row) for row in rows
        if norm_city(row["district"]) in wanted or district_matches_city(norm_city(row["district"]), place_norm)
    ]
    if not matched:
        return {"found": False, "source": DB_SOURCE, "issue_date": issued,
                "note": f"No IMD district named like '{place}' in the stored warnings."}
    return {"found": True, "source": DB_SOURCE + " (IMD district warnings)", "issue_date": issued,
            "day_meaning": "day 1 = today, day 2 = tomorrow, ...", "districts": matched[:12]}


# ----------------------------------------------------------- disaster alerts
def get_disaster_alerts(place: str | None = None, limit: int = 8) -> dict:
    """Active official CAP alerts (IMD, CWC, INCOIS, state authorities) via NDMA SACHET."""
    conditions = ["source = 'SACHET'",
                  "(expires_at > NOW() OR (expires_at IS NULL AND published_at > NOW() - INTERVAL '24 hours'))"]
    params = {"limit": limit}
    names = []
    if not _blank(place):
        names = list(dict.fromkeys([place] + sorted({loc["state"] for loc in _registry_matches(place)})))
        ors = []
        for i, name in enumerate(names):
            params[f"n{i}"] = f"%{name}%"
            ors.append(f"(area ILIKE :n{i} OR headline ILIKE :n{i} OR sender ILIKE :n{i})")
        conditions.append(f"({' OR '.join(ors)})")

    with engine.connect() as connection:
        total_active = connection.execute(text(f"SELECT COUNT(*) FROM official_alerts WHERE {conditions[0]} AND {conditions[1]}")).scalar()
        rows = connection.execute(text(f"""
            SELECT event, severity, urgency, area, sender, COALESCE(headline, title) AS headline,
                   instruction, expires_at, link
            FROM official_alerts WHERE {' AND '.join(conditions)}
            ORDER BY CASE severity WHEN 'critical' THEN 4 WHEN 'high' THEN 3 WHEN 'medium' THEN 2 ELSE 1 END DESC,
                     published_at DESC NULLS LAST
            LIMIT :limit
        """), params).mappings().all()

    alerts = [{
        "event": r["event"], "severity": r["severity"], "area": r["area"], "issued_by": r["sender"],
        "headline": r["headline"], "advice": (r["instruction"] or "")[:300] or None,
        "valid_until": _ist(r["expires_at"]), "link": r["link"],
    } for r in rows]
    return {
        # The alert table is checked live, so "no alert for this place" is itself an answer.
        "found": total_active is not None,
        "source": DB_SOURCE + " (NDMA SACHET official alerts)",
        "searched_for": names or "all of India",
        "active_alerts_in_india": total_active,
        "matching_alerts": alerts,
    }


# ------------------------------------------------------------ LUVIA readings
def _sources_summary(raw_rows) -> list[str]:
    out = []
    for name, raw in raw_rows:
        try:
            data = json.loads(raw) if isinstance(raw, str) else (raw or {})
        except ValueError:
            data = {}
        r = data.get("raw") or {}
        if name == "METAR" and r.get("icao"):
            out.append(f"airport {r['icao']}: {r.get('wx') or 'no significant weather'}")
        elif name == "IMD_RADAR" and r.get("rain"):
            out.append(f"IMD radar {r.get('station_name', '')}: rain class '{r['rain']}'")
        elif name == "OPEN_METEO":
            cur = r.get("current") or {}
            out.append(f"Open-Meteo model: cloud cover {cur.get('cloud_cover')}%, "
                       f"rain last hour {r.get('rain_1h_mm')} mm, last 24 h {r.get('rain_24h_mm')} mm")
    return out


def get_luvia_readings(place: str | None = None) -> dict:
    """LUVIA's newest live reading per city (last 6 h), with severity, trust status and reasons."""
    params = {"live": LIVE_SOURCES}
    where = ""
    if not _blank(place):
        cities = [loc["location_name"] for loc in _registry_matches(place)] or [place]
        params["cities"] = [c.lower() for c in cities]
        params["like"] = f"%{place}%"
        where = "AND (LOWER(e.city) = ANY(:cities) OR e.city ILIKE :like OR e.state ILIKE :like)"
    else:
        where = ("AND (LOWER(e.severity) IN ('high','critical') "
                 "OR e.verification_status IN ('verified','needs_review'))")

    with engine.connect() as connection:
        rows = connection.execute(text(f"""
            SELECT DISTINCT ON (LOWER(e.city))
                   e.event_id, e.city, e.state, e.title, e.description, e.event_timestamp,
                   e.severity, e.verification_status, e.credibility_score, e.risk_reasons
            FROM events e
            WHERE e.event_timestamp > NOW() - INTERVAL '6 hours'
              AND EXISTS (SELECT 1 FROM sources s WHERE s.event_id = e.event_id AND s.source_name = ANY(:live))
              {where}
            ORDER BY LOWER(e.city), e.event_timestamp DESC
            LIMIT 25
        """), params).mappings().all()
        src = {}
        if rows:
            for r in connection.execute(text(
                "SELECT event_id, source_name, raw_content FROM sources WHERE event_id = ANY(:ids) ORDER BY source_id"
            ), {"ids": [r["event_id"] for r in rows]}):
                src.setdefault(r.event_id, []).append((r.source_name, r.raw_content))

    readings = [{
        "city": r["city"], "state": r["state"], "title": r["title"], "measured": r["description"],
        "time": _ist(r["event_timestamp"]), "severity": r["severity"],
        "trust_status": r["verification_status"], "confidence": float(r["credibility_score"]) if r["credibility_score"] is not None else None,
        "reasons": (r["risk_reasons"] or [])[:6], "evidence": _sources_summary(src.get(r["event_id"], [])),
    } for r in rows]
    if not readings:
        note = (f"LUVIA has no live reading for '{place}' in the last 6 hours. LUVIA covers 58 major Indian cities."
                if not _blank(place) else "No high-severity or flagged places right now.")
        # "Nothing flagged in India" is an answer; "no data for this town" is not.
        return {"found": _blank(place), "source": DB_SOURCE, "note": note, "readings": []}
    return {"found": True, "source": DB_SOURCE + " (live readings)", "readings": readings}


def get_recent_hazards(place: str | None = None, days: int = 7, hazard: str | None = None) -> dict:
    """Hazard events LUVIA measured (heavy rain, thunderstorm, heat, cold, wind, snow) in the last N days."""
    days = max(1, min(int(days or 7), 365))
    params = {"days": days, "live": LIVE_SOURCES}
    conditions = ["e.event_type <> 'weather_observation'",
                  "e.event_timestamp > NOW() - make_interval(days => :days)",
                  "EXISTS (SELECT 1 FROM sources s WHERE s.event_id = e.event_id AND s.source_name = ANY(:live))"]
    if not _blank(place):
        params["like"] = f"%{place}%"
        conditions.append("(e.city ILIKE :like OR e.state ILIKE :like)")
    if hazard:
        params["hz"] = f"%{hazard.replace(' ', '_')}%"
        conditions.append("e.event_type ILIKE :hz")

    with engine.connect() as connection:
        rows = connection.execute(text(f"""
            SELECT e.city, e.state, e.event_type,
                   (ARRAY['low','medium','high','critical'])[MAX(CASE LOWER(e.severity)
                        WHEN 'critical' THEN 4 WHEN 'high' THEN 3 WHEN 'medium' THEN 2 ELSE 1 END)] AS worst_severity,
                   COUNT(*) AS readings, MIN(e.event_timestamp) AS first_seen, MAX(e.event_timestamp) AS last_seen
            FROM events e WHERE {' AND '.join(conditions)}
            GROUP BY e.city, e.state, e.event_type
            ORDER BY MAX(e.event_timestamp) DESC
            LIMIT 30
        """), params).mappings().all()
    items = [{"city": r["city"], "state": r["state"], "hazard": r["event_type"].replace("_", " "),
              "worst_severity": r["worst_severity"], "readings": r["readings"], "first_seen": _ist(r["first_seen"]), "last_seen": _ist(r["last_seen"])}
             for r in rows]
    return {
        "found": bool(items), "source": DB_SOURCE + " (measured hazards)", "period_days": days,
        "note": None if items else "LUVIA measured no such hazard in that period (it covers 58 cities; floods, cyclones and landslides are only in official alerts).",
        "hazards": items,
    }


# ------------------------------------------------------------- live weather
def _geocode(place: str) -> dict | None:
    for extra in ({"countryCode": "IN"}, {}):  # prefer Indian places
        response = requests.get(GEOCODING_URL, params={"name": place, "count": 1, "language": "en", "format": "json", **extra},
                                timeout=REQUEST_TIMEOUT)
        response.raise_for_status()
        results = response.json().get("results") or []
        if results:
            return results[0]
    return None


def get_weather_forecast(place: str, days: int = 3) -> dict:
    """Current weather and a daily forecast for any place, live from Open-Meteo."""
    source = "Open-Meteo (live weather service)"
    try:
        geo = _geocode(place)
        if not geo:
            return {"found": False, "source": source, "note": f"Could not find a place called '{place}'."}
        response = requests.get(OPEN_METEO_URL, params={
            "latitude": geo["latitude"], "longitude": geo["longitude"],
            "current": "temperature_2m,relative_humidity_2m,apparent_temperature,precipitation,weather_code,cloud_cover,wind_speed_10m,wind_gusts_10m",
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum,precipitation_probability_max,weather_code,wind_gusts_10m_max",
            "forecast_days": max(1, min(int(days or 3), 7)), "timezone": "auto",
        }, timeout=REQUEST_TIMEOUT)
        response.raise_for_status()
        data = response.json()
    except requests.RequestException as exc:
        return {"found": False, "source": source, "note": f"Live weather could not be retrieved ({type(exc).__name__})."}
    return {
        "found": True, "source": source,
        "place": ", ".join(x for x in (geo.get("name"), geo.get("admin1"), geo.get("country")) if x),
        "weather_code_meaning": "0 clear, 1-3 partly cloudy/overcast, 45/48 fog, 51-57 drizzle, 61-67 rain, 71-77 snow, 80-82 showers, 95-99 thunderstorm",
        "current": data.get("current"), "daily": data.get("daily"),
    }


# --------------------------------------------------------------- air quality
def get_air_quality(place: str | None = None) -> dict:
    """India's CPCB AQI per city (Open-Meteo / CAMS model), newest hourly values."""
    from backend.app.services.air_quality_persistence import latest_air_quality

    names = None
    if not _blank(place):
        names = [loc["location_name"] for loc in _registry_matches(place)] or [place]
    with engine.connect() as connection:
        rows = latest_air_quality(connection, names)
    source = DB_SOURCE + " (air quality: CPCB AQI from the Open-Meteo/CAMS model)"
    if not rows:
        return {"found": False, "source": source,
                "note": f"LUVIA has no air-quality data for '{place}'. It covers 58 major Indian cities." if names
                else "No recent air-quality data is stored."}
    rows.sort(key=lambda r: -(r["aqi"] or 0))
    cities = [{
        "city": r["city"], "state": r["state"], "aqi": r["aqi"], "category": r["category"],
        "main_pollutant": r["dominant"], "pm2_5_24h_avg_ugm3": r["pm2_5"], "pm10_24h_avg_ugm3": r["pm10"],
        "time": _ist(r["observed_at"]),
    } for r in rows[:15 if names is None else 10]]
    return {
        "found": True, "source": source,
        "scale": "CPCB: 0-50 Good, 51-100 Satisfactory, 101-200 Moderate, 201-300 Poor, 301-400 Very Poor, 401-500 Severe",
        "note": "Model estimate (about 40 km grid), not a ground station; good for trends and comparing cities.",
        "cities": cities if names else {"worst_15": cities, "cities_total": len(rows)},
    }


# --------------------------------------------------------------- LUVIA guide
LUVIA_GUIDE = """\
LUVIA watches the weather in 58 major Indian cities and checks it against independent sources.
Sources: Open-Meteo weather model (every 15 min, an estimate), airport METAR reports (real instruments),
IMD Doppler radar images (LUVIA reads rain within 10 km of a city), IMD district warnings (official, every 30 min),
NDMA SACHET disaster alerts (official, every 10 min), and hourly air quality (CPCB AQI from the Open-Meteo/CAMS model,
shown separately: it does not change weather severity).
Severity (official IMD thresholds): rain 24 h >= 64.5 mm medium, >= 115.6 high, >= 204.5 critical; heat >= 40 C medium,
>= 45 high, >= 47 critical; cold <= 4 C medium, <= 2 C high; wind gusts >= 62 km/h medium, >= 89 high, >= 118 critical;
fog (airport visibility): <= 500 m medium, < 200 m high, < 50 m critical (IMD moderate / dense / very dense fog).
An IMD orange/red warning raises a reading to high/critical; yellow raises it to medium.
Trust status (label on the site in brackets): unverified ("Not confirmed") = only one source, or sources that differ on something minor
(not bad); corroborated ("Sources agree") = a routine reading that 2+ independent sources (airport, model, radar) agree on;
verified ("Confirmed danger") = a real hazard confirmed by two independent sources (IMD orange/red warning + matching measurement, or radar
heavy rain + measured rain) or by a human reviewer; needs review = something serious not confirmed, or sources disagree;
rejected ("False alarm") = a human reviewer marked it as not real. Anyone can press "Re-check now" on an incident to fetch
fresh data from every source and compare again.
IMD colours: green no warning, yellow watch (be aware), orange alert (be prepared), red warning (take action).
Day 1 of IMD warnings = today. LUVIA is not an official warning service; follow IMD and local authorities."""


def get_luvia_guide(topic: str | None = None) -> dict:
    """How LUVIA works: its sources, severity rules, trust labels and IMD colours."""
    return {"found": True, "source": "LUVIA documentation", "guide": LUVIA_GUIDE}


# ------------------------------------------------------------------ registry
TOOLS = {
    "get_luvia_guide": get_luvia_guide,
    "get_air_quality": get_air_quality,
    "get_imd_warnings": get_imd_warnings,
    "get_disaster_alerts": get_disaster_alerts,
    "get_luvia_readings": get_luvia_readings,
    "get_recent_hazards": get_recent_hazards,
    "get_weather_forecast": get_weather_forecast,
}

_PLACE = {"type": "string", "description": "City, district or state in India, e.g. 'Delhi', 'Kerala'. Omit for all of India."}
TOOL_SCHEMAS = [
    {"type": "function", "function": {
        "name": "get_luvia_guide",
        "description": "How LUVIA itself works: its data sources, severity thresholds, what verified / corroborated / needs review / unverified mean, IMD colour levels.",
        "parameters": {"type": "object", "properties": {"topic": {"type": "string"}}}}},
    {"type": "function", "function": {
        "name": "get_air_quality",
        "description": "Air quality (India's CPCB AQI, PM2.5, PM10, main pollutant) for a city or state, or the most polluted cities in India. Use for AQI, pollution, smog or 'is the air safe' questions.",
        "parameters": {"type": "object", "properties": {"place": _PLACE}}}},
    {"type": "function", "function": {
        "name": "get_imd_warnings",
        "description": "Official IMD district warnings (green/yellow/orange/red, with type such as heavy rain, fog, cold wave) for today and the next 4 days, from LUVIA's database. Use for any question about IMD warnings or weather warnings for a place.",
        "parameters": {"type": "object", "properties": {"place": _PLACE}}}},
    {"type": "function", "function": {
        "name": "get_disaster_alerts",
        "description": "Active official disaster alerts from NDMA SACHET (IMD, CWC floods, INCOIS ocean, state disaster authorities: floods, cyclones, forest fire, thunderstorms...) stored in LUVIA's database.",
        "parameters": {"type": "object", "properties": {"place": _PLACE}}}},
    {"type": "function", "function": {
        "name": "get_luvia_readings",
        "description": "LUVIA's own newest measured reading for a city (temperature, humidity, rain, severity, trust status such as verified/corroborated, and the reasons). Without a place: the places flagged high-severity or needing review right now.",
        "parameters": {"type": "object", "properties": {"place": _PLACE}}}},
    {"type": "function", "function": {
        "name": "get_recent_hazards",
        "description": "Hazards LUVIA measured recently (heavy rainfall, thunderstorm, heat, cold wave, strong wind, snow, fog / low visibility) in its 58 cities, for the last N days.",
        "parameters": {"type": "object", "properties": {
            "place": _PLACE,
            "days": {"type": "integer", "description": "How many days back (1-365). Default 7."},
            "hazard": {"type": "string", "description": "Optional: heavy_rainfall, thunderstorm, heat, cold_wave, strong_wind, snow or fog."}}}}},
    {"type": "function", "function": {
        "name": "get_weather_forecast",
        "description": "Current weather and daily forecast (up to 7 days) for any place, live from Open-Meteo. Use for 'weather now', 'temperature', 'will it rain tomorrow'.",
        "parameters": {"type": "object", "properties": {
            "place": {"type": "string", "description": "Place name, e.g. 'Pune' or 'Shimla'."},
            "days": {"type": "integer", "description": "Forecast days, 1-7. Default 3."}},
            "required": ["place"]}}},
]


def run_tool(name: str, arguments: dict) -> dict:
    """Run one tool by name; errors become a result the model can read."""
    func = TOOLS.get(name)
    if func is None:
        return {"found": False, "source": "", "error": f"Unknown tool {name}."}
    try:
        return func(**{k: v for k, v in (arguments or {}).items() if v not in (None, "")})
    except TypeError as exc:
        return {"found": False, "source": "", "error": f"Bad arguments for {name}: {exc}"}
    except Exception as exc:  # database down, etc.
        return {"found": False, "source": "", "error": f"{name} failed: {type(exc).__name__}: {exc}"}
