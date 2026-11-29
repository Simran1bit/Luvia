"""Cross-check the independent sources attached to one event.

Source roles
------------
model   : OPEN_METEO   - weather-model estimate for the city centre
station : METAR / IMD_STATION - instruments at an airport / weather station
radar   : IMD_RADAR    - rain seen by an IMD Doppler radar (see imd_radar_adapter)

Checks (only when both sides have a value)
------------------------------------------
temperature  model vs station   agree within 2.5 C
humidity     model vs station   agree within 15 % (METAR humidity from dew point)
wind         model vs station   agree within 10 km/h
rain         every pair of model / station / radar: wet vs dry must match.
             "uncertain" readings (drizzle-level model rain, isolated radar
             echoes) are not compared.
Pressure is NOT compared: airports report QNH, the model sea-level pressure,
and they differ legitimately at high-altitude stations (e.g. Leh).

Status rules (``apply_rules``) - layered on top of severity.decide()
--------------------------------------------------------------------
verified      kept if already verified (IMD rule or a human reviewer), or:
              - measured rain/thunderstorm hazard of medium+ AND radar shows heavy
                rain AND nothing disagrees, or
              - measured hazard of medium+ that TWO independent measurements (the
                model and an airport station) each show on their own, by LUVIA's
                thresholds, and they do not disagree on the value behind it
                (e.g. Leh: model -0.2 C and airport VILH 0.0 C, both cold-wave range).
corroborated  otherwise-unverified reading, >= 2 independent source roles and
              >= 2 comparable checks, all agreeing.
needs_review  medium+ severity where the sources disagree.
unverified    everything else (disagreements are still written as reasons).
"""

from __future__ import annotations

import json
from math import exp

from backend.app.ai.severity import classify_readings

TOLERANCE = {"temperature": 2.5, "humidity": 15.0, "wind": 10.0}
UNITS = {"temperature": "°C", "humidity": "%", "wind": "km/h"}
ROLE_OF = {"OPEN_METEO": "model", "METAR": "station", "IMD_STATION": "station", "IMD_RADAR": "radar"}
RAIN_CODES = set(range(51, 68)) | set(range(80, 83)) | {95, 96, 99}
REASON_PREFIX = "Cross-check: "
SEVERITY_RANK = {"unknown": 0, "low": 1, "medium": 2, "high": 3, "critical": 4}
RAIN_EVENT_TYPES = {"heavy_rainfall", "thunderstorm"}
# Event type -> hazard family (see live_pipeline.HAZARD_EVENT_TYPES), and the check
# that compares the value behind that hazard between sources.
EVENT_FAMILY = {"cold_wave": "cold", "heat": "heat", "strong_wind": "wind", "heavy_rainfall": "rain",
                "thunderstorm": "thunder", "snow": "snow", "fog": "fog"}
FAMILY_CHECK = {"cold": "temperature", "heat": "temperature", "wind": "wind", "rain": "rain", "thunder": "rain"}
FAMILY_WORD = {"cold": "cold-wave temperatures", "heat": "heat-wave temperatures", "wind": "strong wind",
               "rain": "heavy rain", "thunder": "a thunderstorm", "snow": "snow", "fog": "fog"}


def _hazards(readings: dict) -> set[str]:
    """Hazard families these readings show on their own (LUVIA's thresholds)."""
    try:
        return {h.family for h in classify_readings(readings or {})}
    except Exception:
        return set()


def _num(value):
    try:
        return None if value is None or value == "" else float(value)
    except (TypeError, ValueError):
        return None


def _humidity(temp, dewpoint):
    if temp is None or dewpoint is None:
        return None
    vapour = lambda t: exp(17.625 * t / (243.04 + t))  # noqa: E731
    return max(0.0, min(100.0, 100 * vapour(dewpoint) / vapour(temp)))


def _parse(raw_content):
    if isinstance(raw_content, dict):
        return raw_content
    try:
        return json.loads(raw_content) if raw_content else {}
    except (TypeError, ValueError):
        return {}


def read_source(source: dict) -> dict | None:
    """Comparable values from one ``sources`` row, or None for unknown sources."""
    name = str(source.get("source_name") or "").upper()
    role = ROLE_OF.get(name)
    if role is None:
        return None
    data = _parse(source.get("raw_content"))
    readings, raw = data.get("readings") or {}, data.get("raw") or {}

    if role == "model":
        cur = raw.get("current") or {}
        rain = _num(raw.get("rain_1h_mm", readings.get("rain_1h_mm")))
        code = _num(cur.get("weather_code", readings.get("weather_code")))
        wet = None
        if (rain is not None and rain >= 0.5) or (code is not None and int(code) in RAIN_CODES):
            wet = True
        elif rain is not None and rain < 0.1:
            wet = False
        return {
            "role": role, "label": "Open-Meteo model",
            "temperature": _num(cur.get("temperature_2m", readings.get("temp_c"))),
            "humidity": _num(cur.get("relative_humidity_2m")),
            "wind": _num(cur.get("wind_speed_10m")),
            "wet": wet, "rain_text": f"{rain:.1f} mm in the last hour" if rain is not None else None,
            "hazards": _hazards(readings),
        }

    if role == "station":
        temp = _num(readings.get("temp_c", raw.get("temperature")))
        wx = str(raw.get("wx") or "")
        label = f"airport {raw['icao']}" if raw.get("icao") else "weather station"
        wet = any(code in wx for code in ("RA", "DZ", "TS", "SH")) if name == "METAR" else None
        return {
            "role": role, "label": label,
            "temperature": temp,
            "humidity": _humidity(temp, _num(raw.get("dewpoint_c"))),
            "wind": _num(raw.get("wind_kmh")),
            "wet": wet, "rain_text": (wx or "no precipitation reported") if name == "METAR" else None,
            "hazards": _hazards(readings),
        }

    # radar
    intensity = raw.get("rain")
    wet = {"none": False, "light": True, "moderate": True, "heavy": True, "intense": True}.get(intensity)
    return {
        "role": role, "label": f"radar {raw.get('station_name') or raw.get('station') or ''}".strip(),
        "temperature": None, "humidity": None, "wind": None,
        "wet": wet, "rain_text": f"{intensity} (max {raw.get('max_dbz') or 0} dBZ)" if intensity else None,
        "heavy": intensity in ("heavy", "intense"),
    }


def corroborate(sources: list[dict]) -> dict:
    """Compare the sources of one event; see the module docstring for the rules."""
    readers = [r for r in (read_source(s) for s in sources) if r]
    by_role = {}
    for reader in readers:
        by_role.setdefault(reader["role"], reader)  # first source of each role

    checks = []
    model, station, radar = by_role.get("model"), by_role.get("station"), by_role.get("radar")
    if model and station:
        for key, tol in TOLERANCE.items():
            a, b = station[key], model[key]
            if a is None or b is None:
                continue
            checks.append({
                "check": key, "a": station["label"], "b": model["label"],
                "a_value": round(a, 1), "b_value": round(b, 1), "unit": UNITS[key],
                "agree": abs(a - b) <= tol,
            })

    roles = [r for r in (model, station, radar) if r and r["wet"] is not None]
    for i, first in enumerate(roles):
        for second in roles[i + 1:]:
            checks.append({
                "check": "rain", "a": first["label"], "b": second["label"],
                "a_value": first["rain_text"], "b_value": second["rain_text"], "unit": "",
                "agree": first["wet"] == second["wet"],
            })

    # A hazard family that both the model and a station measure on their own.
    both = (model["hazards"] & station["hazards"]) if model and station else set()

    return {
        "confirmed_hazards": sorted(both),
        "roles": sorted(by_role),
        "labels": [r["label"] for r in (station, model, radar) if r],
        "checks": checks,
        "agree": [c for c in checks if c["agree"]],
        "disagree": [c for c in checks if not c["agree"]],
        "radar_heavy_rain": bool(radar and radar.get("heavy")),
    }


def _describe(check: dict) -> str:
    unit = f" {check['unit']}" if check["unit"] else ""
    if check["check"] == "rain":
        return f"rain — {check['a']}: {check['a_value']}; {check['b']}: {check['b_value']}"
    return f"{check['check']} — {check['a']} {check['a_value']}{unit} vs {check['b']} {check['b_value']}{unit}"


def apply_rules(status: str, severity: str, event_type: str | None, confidence, result: dict):
    """New ``(status, confidence, reasons)`` for an event given its cross-check result."""
    base = "unverified" if status in ("corroborated", None, "") else status
    rank = SEVERITY_RANK.get(str(severity or "").lower(), 0)
    confidence = float(confidence) if confidence is not None else None
    reasons = []

    if result["disagree"]:
        reasons += [f"{REASON_PREFIX}sources disagree on {_describe(c)}" for c in result["disagree"]]
    if result["agree"]:
        names = sorted({c["check"] for c in result["agree"]})
        reasons.append(
            f"{REASON_PREFIX}{', '.join(result['labels'])} agree on {', '.join(names)}"
        )

    if base in ("verified", "rejected"):  # IMD rule or a human reviewer already decided
        return base, confidence, reasons

    if (event_type in RAIN_EVENT_TYPES and rank >= 2 and result["radar_heavy_rain"]
            and not result["disagree"]):
        reasons.append(f"{REASON_PREFIX}radar confirms the measured rain (two independent sources)")
        return "verified", max(confidence or 0, 0.85), reasons

    family = EVENT_FAMILY.get(event_type or "")
    disagreed = {c["check"] for c in result["disagree"]}
    if (rank >= 2 and family in result.get("confirmed_hazards", [])
            and FAMILY_CHECK.get(family) not in disagreed):
        reasons.append(
            f"{REASON_PREFIX}{' and '.join(result['labels'][:2])} each measured {FAMILY_WORD.get(family, family)} "
            "on their own (two independent measurements)"
        )
        return "verified", max(confidence or 0, 0.85), reasons

    if result["disagree"]:
        if rank >= 2 and base == "unverified":
            return "needs_review", confidence, reasons
        return base, confidence, reasons

    if base == "unverified" and len(result["roles"]) >= 2 and len(result["agree"]) >= 2:
        return "corroborated", max(confidence or 0, 0.7), reasons

    return base, confidence, reasons


def strip_cross_check(reasons) -> list[str]:
    """Remove earlier cross-check reasons so re-running is idempotent."""
    return [r for r in (reasons or []) if not str(r).startswith(REASON_PREFIX)]
