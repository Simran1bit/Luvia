"""Data retention: keep the live tables from growing without bound.

Live ingestion stores ~58 Open-Meteo readings every 15 minutes plus METARs
(~5,600 events/day, ~8 MB/day). Most of those are routine, nothing-happening
readings that are only useful at full resolution for the dashboard's recent
window. This module thins and expires them while keeping everything that
matters.

Policy (all values configurable through environment variables):

    Age                Routine live readings          Notable events
    -----------------  -----------------------------  ---------------
    0 - 48 h           all (15-minute resolution)     all
    48 h - 7 days      1 per city per hour            all
    7 - 30 days        1 per city per 6 hours         all
    > 30 days          deleted                        kept 365 days

"Notable" = a measured hazard (event_type other than weather_observation),
high/critical severity, any review/verification status other than
'unverified' or 'corroborated' (routine readings that sources agree on), or a manual /verify assessment. When thinning, the reading kept
in each bucket is the one with the most sources (e.g. Open-Meteo + METAR).

Only events whose sources are *all* live (OPEN_METEO, METAR, IMD_STATION) are
touched; mock, CSV and archive data are never deleted here. Deleting an event
cascades to its sources, locations, verification and model_predictions rows.

Also expires old official SACHET alerts, old IMD district-warning snapshots and old
hourly air-quality rows.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field

from sqlalchemy import text

from backend.app.database import engine

logger = logging.getLogger(__name__)

LIVE_SOURCES = ["OPEN_METEO", "METAR", "IMD_STATION"]

# Every source of the event is a live source (and it has at least one).
LIVE_ONLY = """
    EXISTS (SELECT 1 FROM sources s WHERE s.event_id = e.event_id)
    AND NOT EXISTS (
        SELECT 1 FROM sources s
        WHERE s.event_id = e.event_id AND NOT (s.source_name = ANY(:live_sources))
    )
"""

NOTABLE = """
    (
        COALESCE(e.event_type, '') <> 'weather_observation'
        OR LOWER(COALESCE(e.severity, '')) IN ('high', 'critical')
        OR LOWER(COALESCE(e.verification_status, 'unverified')) NOT IN ('unverified', 'corroborated', '')
        OR EXISTS (SELECT 1 FROM verification v WHERE v.event_id = e.event_id)
    )
"""


def _env_number(name: str, default: float) -> float:
    try:
        value = float(os.getenv(name, default))
        return value if value > 0 else default
    except ValueError:
        return default


@dataclass
class RetentionPolicy:
    full_resolution_hours: float = 48
    hourly_until_days: float = 7
    six_hourly_until_days: float = 30          # routine readings deleted after this
    notable_days: float = 365
    alert_days: float = 30                     # after expiry
    imd_warning_days: float = 30               # by issue date
    air_quality_days: float = 30               # hourly city AQI rows, by observation time
    batch_size: int = 1000
    # (younger bound in hours, older bound in hours, bucket size in hours)
    tiers: list[tuple[float, float, float]] = field(default_factory=list)

    def __post_init__(self):
        if not self.tiers:
            self.tiers = [
                (self.full_resolution_hours, self.hourly_until_days * 24, 1),
                (self.hourly_until_days * 24, self.six_hourly_until_days * 24, 6),
            ]

    @classmethod
    def from_env(cls) -> "RetentionPolicy":
        return cls(
            full_resolution_hours=_env_number("LUVIA_RETAIN_FULL_HOURS", 48),
            hourly_until_days=_env_number("LUVIA_RETAIN_HOURLY_DAYS", 7),
            six_hourly_until_days=_env_number("LUVIA_RETAIN_ROUTINE_DAYS", 30),
            notable_days=_env_number("LUVIA_RETAIN_NOTABLE_DAYS", 365),
            alert_days=_env_number("LUVIA_RETAIN_ALERT_DAYS", 30),
            imd_warning_days=_env_number("LUVIA_RETAIN_IMD_DAYS", 30),
            air_quality_days=_env_number("LUVIA_RETAIN_AQ_DAYS", 30),
        )


def _thinning_candidates(connection, younger_h, older_h, bucket_h) -> list[int]:
    """Routine live events in [older_h, younger_h) ago, all but one per city per bucket."""
    return list(connection.execute(
        text(f"""
            SELECT event_id FROM (
                SELECT
                    e.event_id,
                    ROW_NUMBER() OVER (
                        PARTITION BY
                            LOWER(COALESCE(e.city, '')),
                            FLOOR(EXTRACT(EPOCH FROM e.event_timestamp) / (:bucket_h * 3600))
                        ORDER BY
                            (SELECT COUNT(*) FROM sources s WHERE s.event_id = e.event_id) DESC,
                            e.event_timestamp DESC,
                            e.event_id DESC
                    ) AS rn
                FROM events e
                WHERE e.event_timestamp < NOW() - make_interval(secs => :younger_h * 3600)
                  AND e.event_timestamp >= NOW() - make_interval(secs => :older_h * 3600)
                  AND {LIVE_ONLY}
                  AND NOT {NOTABLE}
            ) ranked
            WHERE rn > 1
        """),
        {"younger_h": younger_h, "older_h": older_h, "bucket_h": bucket_h,
         "live_sources": LIVE_SOURCES},
    ).scalars())


def _expired_candidates(connection, days: float, notable: bool) -> list[int]:
    """Live events older than ``days`` that are (or are not) notable."""
    return list(connection.execute(
        text(f"""
            SELECT e.event_id
            FROM events e
            WHERE e.event_timestamp < NOW() - make_interval(secs => :days * 86400)
              AND {LIVE_ONLY}
              AND {'' if notable else 'NOT'} {NOTABLE}
        """),
        {"days": days, "live_sources": LIVE_SOURCES},
    ).scalars())


def _delete_events(event_ids: list[int], batch_size: int) -> int:
    """Delete in small transactions so locks stay short; cascades to child tables."""
    deleted = 0
    for start in range(0, len(event_ids), batch_size):
        batch = event_ids[start:start + batch_size]
        with engine.begin() as connection:
            deleted += connection.execute(
                text("DELETE FROM events WHERE event_id = ANY(:ids)"), {"ids": batch}
            ).rowcount
    return deleted


def storage_report(connection) -> dict:
    """Row counts and on-disk sizes of the tables retention manages."""
    rows = connection.execute(text("""
        SELECT relname, n_live_tup, pg_total_relation_size(relid) AS bytes
        FROM pg_stat_user_tables
        WHERE relname IN ('events', 'sources', 'locations', 'official_alerts',
                          'imd_district_warnings', 'model_predictions', 'verification')
        ORDER BY bytes DESC
    """)).mappings().all()
    return {
        "database_bytes": connection.execute(
            text("SELECT pg_database_size(current_database())")
        ).scalar(),
        "tables": {r["relname"]: {"rows": r["n_live_tup"], "bytes": r["bytes"]} for r in rows},
    }


def run_retention(apply: bool = False, policy: RetentionPolicy | None = None) -> dict:
    """Apply (or, by default, only report) the retention policy.

    Returns how many rows each rule matched and, when ``apply`` is True,
    how many were deleted.
    """
    policy = policy or RetentionPolicy.from_env()
    report = {"applied": apply, "steps": []}

    with engine.connect() as connection:
        event_steps = [
            (
                f"thin routine readings {younger:g}h-{older:g}h old to 1 per city per {bucket:g}h",
                _thinning_candidates(connection, younger, older, bucket),
            )
            for younger, older, bucket in policy.tiers
        ]
        event_steps.append((
            f"delete routine readings older than {policy.six_hourly_until_days:g} days",
            _expired_candidates(connection, policy.six_hourly_until_days, notable=False),
        ))
        event_steps.append((
            f"delete notable events older than {policy.notable_days:g} days",
            _expired_candidates(connection, policy.notable_days, notable=True),
        ))

        alert_count = connection.execute(text("""
            SELECT COUNT(*) FROM official_alerts
            WHERE COALESCE(expires_at, published_at, fetched_at)
                  < NOW() - make_interval(secs => :days * 86400)
        """), {"days": policy.alert_days}).scalar()

        imd_count = connection.execute(text("""
            SELECT COUNT(*) FROM imd_district_warnings
            WHERE issue_date < CURRENT_DATE - CAST(:days AS INTEGER)
        """), {"days": int(policy.imd_warning_days)}).scalar()

        aq_count = connection.execute(text("""
            SELECT COUNT(*) FROM air_quality
            WHERE observed_at < NOW() - make_interval(secs => :days * 86400)
        """), {"days": policy.air_quality_days}).scalar()

    for name, ids in event_steps:
        step = {"step": name, "matched": len(ids)}
        if apply and ids:
            step["deleted"] = _delete_events(ids, policy.batch_size)
        report["steps"].append(step)

    alert_step = {"step": f"delete SACHET alerts expired more than {policy.alert_days:g} days ago",
                  "matched": alert_count}
    imd_step = {"step": f"delete IMD warning snapshots issued more than {policy.imd_warning_days:g} days ago",
                "matched": imd_count}
    aq_step = {"step": f"delete air-quality rows older than {policy.air_quality_days:g} days",
               "matched": aq_count}

    if apply:
        with engine.begin() as connection:
            alert_step["deleted"] = connection.execute(text("""
                DELETE FROM official_alerts
                WHERE COALESCE(expires_at, published_at, fetched_at)
                      < NOW() - make_interval(secs => :days * 86400)
            """), {"days": policy.alert_days}).rowcount
            imd_step["deleted"] = connection.execute(text("""
                DELETE FROM imd_district_warnings
                WHERE issue_date < CURRENT_DATE - CAST(:days AS INTEGER)
            """), {"days": int(policy.imd_warning_days)}).rowcount
            aq_step["deleted"] = connection.execute(text("""
                DELETE FROM air_quality
                WHERE observed_at < NOW() - make_interval(secs => :days * 86400)
            """), {"days": policy.air_quality_days}).rowcount

    report["steps"] += [alert_step, imd_step, aq_step]
    return report
