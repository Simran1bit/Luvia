"""Fetch measured airport observations (METAR) for Indian cities.

Source: NOAA Aviation Weather Center Data API (free, no key)
    https://aviationweather.gov/api/data/metar?ids=VIDP,VABB&format=json&hours=2

METARs are real instrument readings taken every 30-60 minutes at airports, so
they are independent of Open-Meteo's model-based values and can corroborate
them. METARs do not report a rainfall amount, only present-weather codes such
as ``+RA`` (heavy rain) or ``TSRA`` (thunderstorm with rain); those are mapped
onto WMO weather codes so ``severity.classify_readings`` can use them.
"""

import json
import math
from math import asin, cos, radians, sin, sqrt
from datetime import datetime, timezone
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from backend.app.ingestion.locations import INDIAN_LOCATIONS

METAR_URL = "https://aviationweather.gov/api/data/metar"
USER_AGENT = "LUVIA-Weather-Intelligence/1.0"
KNOTS_TO_KMH = 1.852


def relative_humidity(temp_c, dewpoint_c):
    """Relative humidity (%) from air temperature and dewpoint (Magnus formula)."""
    if temp_c is None or dewpoint_c is None:
        return None

    def vapour(t):
        return math.exp(17.625 * t / (243.04 + t))

    return round(max(0.0, min(100.0, 100 * vapour(dewpoint_c) / vapour(temp_c))), 1)


def weather_code_from_wx(wx: str | None) -> int | None:
    """Map a METAR present-weather string to the closest WMO weather code.

    Only significant weather is mapped; haze, smoke, mist and similar
    obscurations return None because they are not weather hazards here.
    """
    if not wx:
        return None

    tokens = wx.upper().split()

    def has(fragment):
        return any(fragment in token for token in tokens)

    def heavy(fragment):
        return any(token.startswith("+") and fragment in token for token in tokens)

    if has("TS"):
        return 96 if (has("GR") or has("GS")) else 95
    if heavy("SHRA"):
        return 82
    if has("SHRA"):
        return 81
    if heavy("RA"):
        return 65
    if has("RA"):
        return 63
    if heavy("SN"):
        return 75
    if has("SN"):
        return 73
    if has("DZ"):
        return 53
    if has("FG"):
        return 45
    return None


PRECIP = ("RA", "DZ", "SN", "SH", "TS", "GR", "GS", "PL", "SG")
OBSCURATION = (("FG", "fog"), ("BR", "mist"), ("HZ", "haze"), ("FU", "smoke"), ("DU", "dust"), ("SA", "sand"))


def visibility_m(report: dict) -> float | None:
    """Prevailing visibility in metres.

    Indian METARs report metres as a 4-digit group ("0500", "9999" = 10 km or
    more); that exact value is read from the raw report. Otherwise the JSON
    ``visib`` field (statute miles, "6+" = 10 km or more) is converted.
    """
    raw = str(report.get("rawOb") or "")
    if " CAVOK" in raw:
        return 10000.0
    tokens = raw.split()
    for token in tokens[2:8]:  # station, time, wind, then visibility
        if len(token) == 4 and token.isdigit():
            return 10000.0 if token == "9999" else float(token)
    visib = report.get("visib")
    if visib is None:
        return None
    text = str(visib).strip()
    try:
        miles = float(text.rstrip("+"))
    except ValueError:
        return None
    return 10000.0 if text.endswith("+") else round(miles * 1609.34)


def fog_reading(report: dict) -> tuple[float | None, str | None]:
    """Visibility for the fog check, and its cause - or (None, None) when rain or snow is falling."""
    wx = str(report.get("wxString") or "").upper()
    if any(code in wx for code in PRECIP):
        return None, None
    vis = visibility_m(report)
    if vis is None:
        return None, None
    cause = next((word for code, word in OBSCURATION if code in wx), "low visibility")
    if "FG" in wx:
        cause = "patches of fog" if "BCFG" in wx else "shallow fog" if "MIFG" in wx else "fog"
    return vis, cause


def distance_km(lat1, lon1, lat2, lon2) -> float:
    """Great-circle distance in km."""
    p1, p2 = radians(lat1), radians(lat2)
    a = sin((p2 - p1) / 2) ** 2 + cos(p1) * cos(p2) * sin(radians(lon2 - lon1) / 2) ** 2
    return 6371.0 * 2 * asin(sqrt(a))


def _to_kmh(knots):
    return round(float(knots) * KNOTS_TO_KMH, 1) if isinstance(knots, (int, float)) else None


def parse_metar(report: dict, location: dict) -> dict:
    """Convert one aviationweather.gov JSON METAR into a LUVIA raw observation row."""
    observed = datetime.fromtimestamp(int(report["obsTime"]), tz=timezone.utc)
    temp = report.get("temp")
    gust_kmh = _to_kmh(report.get("wgst"))
    code = weather_code_from_wx(report.get("wxString"))

    fog_vis, fog_cause = fog_reading(report)

    # Station position; some reports carry a placeholder (-99.99) instead.
    lat, lon = report.get("lat"), report.get("lon")
    if not (isinstance(lat, (int, float)) and isinstance(lon, (int, float)) and abs(lat) <= 90 and abs(lon) <= 180):
        lat, lon = location["latitude"], location["longitude"]
    distance = round(distance_km(lat, lon, location["latitude"], location["longitude"]), 1)
    readings = {"temp_c": temp, "gust_kmh": gust_kmh, "weather_code": code,
                "visibility_m": fog_vis, "visibility_cause": fog_cause}

    return {
        "timestamp": observed.isoformat(),
        "location_name": location["location_name"],
        "state": location.get("state"),
        # Station coordinates, not the city centre: this is where it was measured.
        "latitude": lat,
        "longitude": lon,
        "temperature": temp,
        "humidity": relative_humidity(temp, report.get("dewp")),
        "rainfall": None,  # METAR does not report a rainfall amount
        "source": "METAR",
        "station": report.get("icaoId"),
        "readings": {k: v for k, v in readings.items() if v is not None},
        "raw": {
            "icao": report.get("icaoId"),
            "station_name": report.get("name"),
            "distance_km": distance,  # from the city centre LUVIA reports for
            "raw_metar": report.get("rawOb"),
            "wx": report.get("wxString"),
            "wind_dir": report.get("wdir"),
            "wind_kmh": _to_kmh(report.get("wspd")),
            "gust_kmh": gust_kmh,
            "visibility_mi": report.get("visib"),
            "pressure_hpa": report.get("altim"),
            "dewpoint_c": report.get("dewp"),
        },
    }


def latest_by_station(reports: list[dict]) -> dict[str, dict]:
    """Keep only the newest report for each station."""
    latest = {}
    for report in reports:
        icao = report.get("icaoId")
        if not icao or report.get("obsTime") is None:
            continue
        if icao not in latest or report["obsTime"] > latest[icao]["obsTime"]:
            latest[icao] = report
    return latest


def fetch_metar_observations(locations=None, hours: int = 2):
    """Fetch the newest METAR for every location that has an airport.

    Returns ``(rows, failures)``.
    """
    locations = [loc for loc in (locations or INDIAN_LOCATIONS) if loc.get("metar_icao")]
    if not locations:
        return [], []

    params = {
        "ids": ",".join(loc["metar_icao"] for loc in locations),
        "format": "json",
        "hours": hours,
    }
    request = Request(f"{METAR_URL}?{urlencode(params)}", headers={"User-Agent": USER_AGENT})

    try:
        with urlopen(request, timeout=30) as response:
            body = response.read().decode("utf-8").strip()
        reports = json.loads(body) if body else []
    except Exception as exc:
        return [], [{"location": "all METAR stations", "error": str(exc)}]

    latest = latest_by_station(reports)
    rows, failures = [], []

    for location in locations:
        report = latest.get(location["metar_icao"])
        if report is None:
            failures.append({
                "location": location["location_name"],
                "error": f"no recent METAR from {location['metar_icao']}",
            })
            continue
        try:
            rows.append(parse_metar(report, location))
        except Exception as exc:
            failures.append({"location": location["location_name"], "error": str(exc)})

    return rows, failures


if __name__ == "__main__":
    observations, problems = fetch_metar_observations()
    print(f"METAR observations: {len(observations)}  failures: {len(problems)}")
    print(json.dumps(observations[:2], indent=2))
