"""Live ingestion pipeline: fetch -> normalise -> validate -> assess -> persist.

One function per source, each returning a summary dict, so the same code runs
from the scheduler (``services/ingestion_scheduler.py``) and the CLI
(``ingestion/run_live.py``).

Assessment uses ``backend.app.ai.severity.decide`` with the official IMD Day-1
district warning for the city, so every stored event carries a real
severity, verification status, confidence and human-readable reasons.
"""

from __future__ import annotations

import logging

from sqlalchemy import text

from backend.app.ai.severity import SEVERITY_RANK, decide
from backend.app.database import engine
from backend.app.ingestion.adapters.air_quality_adapter import fetch_air_quality
from backend.app.services.air_quality_persistence import save_air_quality
from backend.app.ingestion.adapters.imd_radar_adapter import classify_rain, fetch_radar_images, rain_at
from backend.app.ingestion.adapters.imd_station_adapter import fetch_imd_station_observations
from backend.app.ingestion.adapters.imd_warning_adapter import fetch_imd_district_warnings
from backend.app.ingestion.adapters.metar_adapter import fetch_metar_observations
from backend.app.ingestion.adapters.open_meteo_adapter import fetch_india_weather
from backend.app.ingestion.adapters.sachet_adapter import fetch_sachet_alerts
from backend.app.ingestion.locations import INDIAN_LOCATIONS, find_location
from backend.app.ingestion.radar_stations import nearest_radar
from backend.app.ingestion.normalizer import normalize_weather_event
from backend.app.ingestion.validator import validate_weather_event
from backend.app.services.event_persistence import (
    attach_source, find_event_near, find_existing, reassess_event, save_event, update_assessment,
)
from backend.app.services.imd_matching import find_alert, load_imd_index_from_db
from backend.app.services.imd_warning_persistence import save_imd_warnings
from backend.app.services.official_alert_persistence import (
    known_identifiers, save_official_alerts,
)

logger = logging.getLogger(__name__)

# Worst hazard family -> event_type shown in the dashboard's type filter.
HAZARD_EVENT_TYPES = {
    "rain": "heavy_rainfall",
    "heat": "heat",
    "cold": "cold_wave",
    "wind": "strong_wind",
    "thunder": "thunderstorm",
    "snow": "snow",
    "fog": "fog",
}
HAZARD_TITLES = {
    "fog": "Fog / low visibility",
    "heavy_rainfall": "Heavy rainfall",
    "heat": "High temperature",
    "cold_wave": "Cold conditions",
    "strong_wind": "Strong wind",
    "thunderstorm": "Thunderstorm",
    "snow": "Snowfall",
}
# "rejected" is only ever set by a human reviewer ("false alarm"); nothing automatic overrides it.
STATUS_RANK = {"unverified": 0, "corroborated": 0, "needs_review": 1, "verified": 2, "rejected": 3}


def _summary(source, fetched=0, failures=(), **counts):
    return {"source": source, "fetched": fetched, "failures": list(failures), **counts}


def _load_imd_index():
    """IMD alerts from the database; ingestion continues without them if unavailable."""
    try:
        with engine.connect() as connection:
            return load_imd_index_from_db(connection)
    except Exception:
        logger.exception("Could not load IMD warnings; continuing without IMD corroboration.")
        return {}


def assess(row: dict, imd_index: dict) -> dict:
    """Normalise one raw observation and attach the severity/verification decision."""
    event = normalize_weather_event(row)
    event["readings"] = row.get("readings") or {}
    event["raw"] = row.get("raw")

    location = event["location"]
    registry = find_location(location["name"]) or {}
    alert = find_alert(
        imd_index, location["name"], location.get("state"), registry.get("imd_district")
    )
    decision = decide(event["readings"], alert)

    worst = max(decision.hazards, key=lambda h: SEVERITY_RANK[h.severity], default=None)
    event_type = HAZARD_EVENT_TYPES.get(worst.family) if worst else None

    station = row.get("station")
    label = f"{location['name']} ({station})" if station else location["name"]

    event.update({
        "event_type": event_type or "weather_observation",
        "title": f"{HAZARD_TITLES.get(event_type, 'Weather observation')} — {label}",
        "severity": decision.severity,
        "verification_status": decision.status,
        "credibility_score": decision.confidence,
        "risk_reasons": decision.reasons,
        "hazard_families": sorted({h.family for h in decision.hazards}),
        # Measurement-only reasons (no IMD text), used when merging sources.
        "hazard_reasons": [h.reason for h in decision.hazards],
    })
    return event


def _ingest_observations(source, rows, failures, required, imd_index=None):
    """Shared path for sources that each produce their own event per city."""
    imd_index = _load_imd_index() if imd_index is None else imd_index
    saved = skipped = invalid = 0
    failures = list(failures)

    for row in rows:
        try:
            event = assess(row, imd_index)
            valid, errors = validate_weather_event(event, required=required)
            if not valid:
                invalid += 1
                failures.append({"location": row.get("location_name"), "error": "; ".join(errors)})
                continue

            location = event["location"]
            with engine.begin() as connection:
                if find_existing(connection, event["source"], event["timestamp"],
                                 location["latitude"], location["longitude"]):
                    skipped += 1
                    continue
                save_event(event, connection)
                saved += 1
        except Exception as exc:
            failures.append({"location": row.get("location_name"), "error": str(exc)})

    return _summary(source, len(rows), failures, saved=saved, skipped=skipped, invalid=invalid)


def ingest_open_meteo(locations=None):
    rows, failures = fetch_india_weather(locations)
    return _ingest_observations(
        "OPEN_METEO", rows, failures, required=("temperature", "humidity", "rainfall")
    )


def ingest_imd_stations():
    rows, failures = fetch_imd_station_observations()
    if not rows and not failures:
        return _summary("IMD_STATION", status="disabled")
    return _ingest_observations("IMD_STATION", rows, failures, required=("temperature",))


def _merge_into_event(connection, event_id: int, metar_event: dict) -> None:
    """Combine a METAR assessment with the Open-Meteo event it corroborates.

    Severity and status take the stronger of the two assessments. When both
    sources independently show the same hazard family, that agreement is
    recorded as a reason.
    """
    current = connection.execute(
        text("""
            SELECT event_type, severity, verification_status, credibility_score, risk_reasons
            FROM events WHERE event_id = :event_id
        """),
        {"event_id": event_id},
    ).mappings().one()

    severity = current["severity"]
    if SEVERITY_RANK.get(metar_event["severity"], 0) > SEVERITY_RANK.get(severity, 0):
        severity = metar_event["severity"]

    status = current["verification_status"]
    if STATUS_RANK.get(metar_event["verification_status"], 0) > STATUS_RANK.get(status, 0):
        status = metar_event["verification_status"]

    confidences = [c for c in (current["credibility_score"], metar_event["credibility_score"]) if c is not None]
    confidence = max((float(c) for c in confidences), default=None)

    station = (metar_event.get("raw") or {}).get("icao", "airport")
    reasons = list(current["risk_reasons"] or [])
    # The IMD part of the reasons is already on the event; add only what the airport measured.
    reasons += [f"METAR {station}: {reason}" for reason in metar_event["hazard_reasons"]]

    om_type = current["event_type"]
    metar_types = {HAZARD_EVENT_TYPES[f] for f in metar_event["hazard_families"] if f in HAZARD_EVENT_TYPES}
    if om_type in metar_types:
        reasons.append(
            f"Airport observation ({station}) independently shows the same hazard as the model data"
        )

    update_assessment(connection, event_id, severity, status, confidence, reasons)

    # A hazard only the airport can measure (e.g. fog: visibility) turns a routine
    # model reading into that hazard event, so it shows up as fog on the dashboard.
    metar_type = metar_event["event_type"]
    if om_type == "weather_observation" and metar_type != "weather_observation":
        city = metar_event["location"]["name"]
        connection.execute(
            text("UPDATE events SET event_type = :t, title = :title WHERE event_id = :id"),
            {"t": metar_type, "title": f"{HAZARD_TITLES.get(metar_type, 'Weather observation')} — {city}", "id": event_id},
        )


def ingest_metar(locations=None):
    """Attach METARs to the matching Open-Meteo event, or store them on their own."""
    rows, failures = fetch_metar_observations(locations)
    imd_index = _load_imd_index()
    attached = standalone = skipped = invalid = 0
    failures = list(failures)

    for row in rows:
        try:
            event = assess(row, imd_index)
            valid, errors = validate_weather_event(event, required=("temperature",))
            if not valid:
                invalid += 1
                failures.append({"location": row.get("location_name"), "error": "; ".join(errors)})
                continue

            location = event["location"]
            with engine.begin() as connection:
                if find_existing(connection, "METAR", event["timestamp"],
                                 location["latitude"], location["longitude"], city=location["name"]):
                    skipped += 1
                    continue

                near = find_event_near(connection, location["name"], event["timestamp"])
                if near:
                    attach_source(connection, near, event)
                    _merge_into_event(connection, near, event)
                    reassess_event(connection, near)
                    attached += 1
                else:
                    save_event(event, connection)
                    standalone += 1
        except Exception as exc:
            failures.append({"location": row.get("location_name"), "error": str(exc)})

    return _summary(
        "METAR", len(rows), failures,
        attached=attached, standalone=standalone, skipped=skipped, invalid=invalid,
    )


def ingest_radar(locations=None):
    """Read rain from IMD radar images and attach it to each city's current event.

    Only stations whose image layout and timestamp can be read automatically
    are used (see radar_stations.py); stale or unreadable images are skipped.
    The images are not stored - only the numbers, as an ``IMD_RADAR`` source.
    """
    locations = locations or INDIAN_LOCATIONS
    codes = None
    if locations is not INDIAN_LOCATIONS:  # only the radars these places need
        codes = sorted({n[0]["code"] for loc in locations
                        if (n := nearest_radar(loc["latitude"], loc["longitude"], auto_only=True))})
        if not codes:
            return _summary("IMD_RADAR", 0, [], attached=0, already_attached=0, no_matching_event=0, out_of_range=0)
    images, failures = fetch_radar_images(codes)
    attached = already = no_event = out_of_range = 0

    for location in locations:
        lat, lon = location["latitude"], location["longitude"]
        near = nearest_radar(lat, lon, auto_only=True)
        radar = images.get(near[0]["code"]) if near else None
        if radar is None:
            continue
        stats = rain_at(radar, lat, lon)
        if stats is None:
            out_of_range += 1
            continue

        station = near[0]
        taken = radar.image_time.isoformat()
        try:
            with engine.begin() as connection:
                event_id = find_event_near(connection, location["location_name"], taken, window_minutes=30)
                if not event_id:
                    no_event += 1
                    continue
                if connection.execute(
                    text("SELECT 1 FROM sources WHERE event_id = :e AND source_name = 'IMD_RADAR'"),
                    {"e": event_id},
                ).first():
                    already += 1
                    continue
                attach_source(connection, event_id, {
                    "source": "IMD_RADAR",
                    "timestamp": taken,
                    # Where it was measured from: the radar site.
                    "location": {"latitude": station["latitude"], "longitude": station["longitude"]},
                    "raw": {
                        "station": station["code"],
                        "station_name": station["name"],
                        "image_time": taken,
                        "image_url": station["image_url"],
                        "rain": classify_rain(stats),
                        **stats,
                    },
                })
                reassess_event(connection, event_id)
                attached += 1
        except Exception as exc:
            failures.append({"location": location["location_name"], "error": str(exc)})

    return _summary(
        "IMD_RADAR", len(images), failures,
        attached=attached, already_attached=already, no_matching_event=no_event, out_of_range=out_of_range,
    )


def ingest_imd_warnings():
    records = fetch_imd_district_warnings()
    result = save_imd_warnings(records)
    return _summary("IMD_WARNINGS", len(records), **result)


def ingest_sachet():
    with engine.connect() as connection:
        known = known_identifiers(connection)
    alerts, failures = fetch_sachet_alerts(known_identifiers=known)
    result = save_official_alerts(alerts) if alerts else {"saved": 0}
    return _summary("SACHET", len(alerts), failures, already_stored=len(known), **result)


def ingest_air_quality():
    """Hourly CPCB AQI per city from the Open-Meteo air-quality model (table air_quality)."""
    rows, failures = fetch_air_quality()
    result = save_air_quality(rows) if rows else {"saved": 0}
    return _summary("AIR_QUALITY", len(rows), failures, **result)


def recheck_city(city: str) -> dict:
    """Fetch fresh data for ONE city from every source and cross-check it again.

    Used by the "Re-check now" button: Open-Meteo, the city's airport (METAR) and
    the nearest IMD radar are asked again right now, the answers are stored like
    any scheduled run, and the city's best-checked reading of the last hour (most
    sources, then newest) is re-assessed.
    Returns ``{"event_id", "steps"}``; event_id is None if nothing could be fetched.
    """
    location = find_location(city)
    if location is None:
        raise ValueError(f"{city} is not one of LUVIA's cities")
    steps = []
    for name, step in (("OPEN_METEO", ingest_open_meteo), ("METAR", ingest_metar), ("IMD_RADAR", ingest_radar)):
        if name == "METAR" and not location.get("metar_icao"):
            steps.append(_summary(name, status="no airport near this city"))
            continue
        try:
            steps.append(step([location]))
        except Exception as exc:  # one source failing must not stop the others
            steps.append(_summary(name, failures=[{"location": city, "error": str(exc)}]))

    with engine.begin() as connection:
        # The best-checked reading of the last hour: airports report only every 30 min,
        # so the very newest 15-minute reading often has no airport report yet.
        event_id = connection.execute(
            text("""
                WITH city_events AS (
                    SELECT e.event_id, e.event_timestamp,
                           (SELECT COUNT(DISTINCT s.source_name) FROM sources s WHERE s.event_id = e.event_id) AS n
                    FROM events e
                    WHERE LOWER(e.city) = LOWER(:city)
                      AND EXISTS (SELECT 1 FROM sources s WHERE s.event_id = e.event_id AND s.source_name = 'OPEN_METEO')
                      AND e.event_timestamp > NOW() - INTERVAL '2 days'
                )
                SELECT event_id FROM city_events
                WHERE event_timestamp >= (SELECT MAX(event_timestamp) FROM city_events) - INTERVAL '60 minutes'
                ORDER BY n DESC, event_timestamp DESC, event_id DESC LIMIT 1
            """),
            {"city": location["location_name"]},
        ).scalar_one_or_none()
        if event_id is not None:
            reassess_event(connection, event_id)
    return {"event_id": event_id, "steps": steps}


def ingest_observations():
    """Open-Meteo, then METAR, then radar, in sequence, so each can attach to fresh model events.

    Running them as separate scheduled jobs let METAR start before the
    Open-Meteo rows were saved, which created duplicate standalone events.
    """
    om = ingest_open_meteo()
    metar = ingest_metar()
    radar = ingest_radar()
    parts = {"open_meteo": om, "metar": metar, "radar": radar}
    return _summary(
        "OBSERVATIONS",
        sum(p["fetched"] for p in parts.values()),
        [f for p in parts.values() for f in p["failures"]],
        **{name: {k: v for k, v in p.items() if k not in ("source", "failures")} for name, p in parts.items()},
    )


INGESTORS = {
    "imd_warnings": ingest_imd_warnings,
    "observations": ingest_observations,
    "openmeteo": ingest_open_meteo,
    "metar": ingest_metar,
    "radar": ingest_radar,
    "sachet": ingest_sachet,
    "imd_station": ingest_imd_stations,
    "air_quality": ingest_air_quality,
}

# Jobs that write the same tables share one lock. Every job that creates or
# updates events is in the "events" group.
LOCK_GROUP = {"imd_warnings": "imd_warnings", "sachet": "sachet", "air_quality": "air_quality"}


def run_ingestor(name: str) -> dict:
    """Run one ingestor while holding a database-wide lock for its group.

    The duplicate check in ``find_existing`` and the insert that follows are
    separate steps, so two processes ingesting at the same moment (a second
    server, a CLI run during a scheduled run) both pass the check and both
    insert. A Postgres advisory lock makes the second one skip instead.
    Needs a direct (not transaction-pooled) DATABASE_URL, which LUVIA uses.
    """
    group = LOCK_GROUP.get(name, "events")
    with engine.connect() as lock_connection:
        acquired = lock_connection.execute(
            text("SELECT pg_try_advisory_lock(hashtext(:key))"), {"key": f"luvia:ingest:{group}"}
        ).scalar()
        lock_connection.commit()
        if not acquired:
            return _summary(name.upper(), status="skipped: another process is already ingesting this group")
        try:
            return INGESTORS[name]()
        finally:
            lock_connection.execute(
                text("SELECT pg_advisory_unlock(hashtext(:key))"), {"key": f"luvia:ingest:{group}"}
            )
            lock_connection.commit()
