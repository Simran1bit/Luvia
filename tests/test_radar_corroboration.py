"""Offline tests for IMD radar reading and cross-source corroboration.

Radar fixtures in tests/fixtures/radar/ are real IMD images from 2026-11-28:
Nagpur (standard layout, dry), Hyderabad (wider panel variant, dry) and Goa
(an image from 5 Nov still being served - must be rejected as stale).
"""

import json
from datetime import datetime, timezone
from math import cos, radians
from pathlib import Path

import pytest

from backend.app.ai.corroboration import apply_rules, corroborate, strip_cross_check
from backend.app.ingestion.adapters.imd_radar_adapter import (
    classify_rain, parse_image, rain_at, resolve_times,
)
from backend.app.services import retention

RADAR = Path(__file__).parent / "fixtures" / "radar"
NOW = datetime(2026, 11, 28, 15, 55, tzinfo=timezone.utc)


def load(code, name):
    return parse_image(code, (RADAR / name).read_bytes())


@pytest.fixture()
def radars():
    images = [
        load("ngp", "ngp_2026-11-28T1532Z_dry.gif"),
        load("hyd", "hyd_2026-11-28T1532Z_dry.gif"),
        load("goa", "goa_stale_2026-11-05.gif"),
    ]
    resolve_times(images, NOW)
    return {r.code: r for r in images}


# --------------------------------------------------------------------- radar
def test_reads_layout_legend_and_timestamp(radars):
    ngp, hyd = radars["ngp"], radars["hyd"]
    assert ngp.panel_px == 519 and hyd.panel_px == 597
    assert len(ngp.palette) > 100 and len(hyd.palette) >= 10
    assert ngp.time_of_day == (15, 32, 20)
    assert ngp.image_time == datetime(2026, 11, 28, 15, 32, 20, tzinfo=timezone.utc)


def test_stale_image_is_rejected(radars):
    goa = radars["goa"]
    assert goa.time_of_day == (4, 12, 35)
    assert not goa.usable and "stale" in goa.problem


def test_old_image_is_rejected():
    images = [load("ngp", "ngp_2026-11-28T1532Z_dry.gif"), load("hyd", "hyd_2026-11-28T1532Z_dry.gif")]
    resolve_times(images, datetime(2026, 11, 28, 17, 30, tzinfo=timezone.utc))
    assert all(not r.usable and "minutes old" in r.problem for r in images)


def test_dry_city_reads_no_rain(radars):
    # Nagpur city is ~6 km from the radar; ground clutter at the site is ignored.
    stats = rain_at(radars["ngp"], 21.15, 79.09)
    assert classify_rain(stats) == "none"
    assert classify_rain(rain_at(radars["hyd"], 17.385, 78.4867)) == "none"


def test_painted_rain_is_detected(radars):
    ngp = radars["ngp"]
    colour = next(c for c, dbz in ngp.palette.items() if 44 <= dbz <= 47)
    lat, lon = 20.74, 78.60  # Wardha, ~60 km from the radar
    cx, cy = ngp.centre
    ppk = ngp.px_per_km
    x = cx + (lon - 79.05) * 111.32 * cos(radians(20.9)) * ppk
    y = cy - (lat - 21.10) * 110.57 * ppk
    for yy in range(int(y - 7), int(y + 7)):
        for xx in range(int(x - 7), int(x + 7)):
            ngp.pixels[xx, yy] = colour
    stats = rain_at(ngp, lat, lon)
    assert stats["max_dbz"] >= 44
    assert classify_rain(stats) == "heavy"


def test_out_of_range_returns_none(radars):
    assert rain_at(radars["ngp"], 28.6, 77.2) is None  # Delhi is ~830 km away


# -------------------------------------------------------------- corroboration
def model(temp=22.0, hum=45, wind=8, rain=0.0, code=0):
    raw = {"current": {"temperature_2m": temp, "relative_humidity_2m": hum, "wind_speed_10m": wind,
                       "weather_code": code}, "rain_1h_mm": rain}
    return {"source_name": "OPEN_METEO", "raw_content": json.dumps({"readings": {}, "raw": raw})}


def metar(temp=21.0, dew=9.0, wind=10, wx=None):
    raw = {"icao": "VANP", "dewpoint_c": dew, "wind_kmh": wind, "wx": wx}
    return {"source_name": "METAR", "raw_content": json.dumps({"readings": {"temp_c": temp}, "raw": raw})}


def radar(rain="none", dbz=None):
    raw = {"station": "ngp", "station_name": "Nagpur", "rain": rain, "max_dbz": dbz}
    return {"source_name": "IMD_RADAR", "raw_content": json.dumps({"readings": {}, "raw": raw})}


def test_agreeing_sources_corroborate():
    result = corroborate([model(), metar(), radar()])
    assert not result["disagree"]
    assert {c["check"] for c in result["agree"]} == {"temperature", "humidity", "wind", "rain"}
    status, confidence, reasons = apply_rules("unverified", "low", "weather_observation", None, result)
    assert status == "corroborated" and confidence == 0.7
    assert reasons[-1].startswith("Cross-check: airport VANP")


def test_humidity_disagreement_stays_unverified():
    result = corroborate([model(hum=17), metar(dew=-12, temp=0), radar()])
    status, _, reasons = apply_rules("unverified", "low", "weather_observation", None, result)
    assert status == "unverified"
    assert any("disagree on humidity" in r for r in reasons)


def test_disagreement_on_medium_event_needs_review():
    result = corroborate([model(rain=12, code=65), metar(wx=None), radar("none")])
    status, _, _ = apply_rules("unverified", "medium", "heavy_rainfall", 0.35, result)
    assert status == "needs_review"


def test_radar_confirms_heavy_rain_verified():
    result = corroborate([model(rain=18, code=65, hum=95), metar(wx="+RA", dew=20.5), radar("heavy", 46.8)])
    status, confidence, reasons = apply_rules("unverified", "medium", "heavy_rainfall", 0.35, result)
    assert status == "verified" and confidence == 0.85
    assert any("radar confirms" in r for r in reasons)


def test_single_source_is_not_corroborated():
    status, _, _ = apply_rules("unverified", "low", "weather_observation", None, corroborate([model()]))
    assert status == "unverified"


def test_rerun_is_idempotent_and_never_downgrades_verified():
    result = corroborate([model(), metar(), radar()])
    status, _, reasons = apply_rules("corroborated", "low", None, 0.7, result)
    assert status == "corroborated"
    assert strip_cross_check(reasons + ["IMD orange for X"]) == ["IMD orange for X"]
    assert apply_rules("verified", "high", "heavy_rainfall", 0.9, result)[0] == "verified"


def test_corroborated_readings_are_routine_for_retention():
    assert "'corroborated'" in retention.NOTABLE
