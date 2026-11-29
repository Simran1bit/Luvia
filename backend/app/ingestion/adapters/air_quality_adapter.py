"""Air quality for every registered city: Open-Meteo Air Quality API + India's CPCB AQI.

Source: https://air-quality-api.open-meteo.com/v1/air-quality (free, no key).
It serves the CAMS (Copernicus Atmosphere Monitoring Service) global model, about
a 40 km grid, updated hourly. It is a MODEL ESTIMATE, not a ground station:
good for trends and for comparing cities, but it can be off for one spot.

The AQI is India's National AQI (CPCB), not the US AQI, using CPCB's averaging:
PM2.5, PM10, NO2 and SO2 as 24-hour averages; O3 and CO as the highest 8-hour
average in the last 24 hours. Each pollutant gets a sub-index from the CPCB
breakpoints; the AQI is the highest sub-index, and that pollutant is "dominant".
CPCB needs at least 3 pollutants, one of them PM2.5 or PM10.
"""
from __future__ import annotations

import json
from datetime import datetime
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from backend.app.ingestion.locations import INDIAN_LOCATIONS

AQ_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
USER_AGENT = "LUVIA-Weather-Intelligence/1.0"
BATCH_SIZE = 50
POLLUTANTS = ("pm2_5", "pm10", "nitrogen_dioxide", "sulphur_dioxide", "ozone", "carbon_monoxide")

# CPCB National AQI: (concentration upper bound, AQI upper bound) per category.
# Concentrations in ug/m3, CO in mg/m3. Category bounds: 50, 100, 200, 300, 400, 500.
CPCB_BREAKPOINTS = {
    "pm2_5": [(30, 50), (60, 100), (90, 200), (120, 300), (250, 400), (380, 500)],
    "pm10": [(50, 50), (100, 100), (250, 200), (350, 300), (430, 400), (510, 500)],
    "no2": [(40, 50), (80, 100), (180, 200), (280, 300), (400, 400), (520, 500)],
    "so2": [(40, 50), (80, 100), (380, 200), (800, 300), (1600, 400), (2400, 500)],
    "o3": [(50, 50), (100, 100), (168, 200), (208, 300), (748, 400), (1000, 500)],
    "co": [(1.0, 50), (2.0, 100), (10, 200), (17, 300), (34, 400), (50, 500)],
}
CATEGORIES = [(50, "Good"), (100, "Satisfactory"), (200, "Moderate"), (300, "Poor"), (400, "Very Poor"), (500, "Severe")]
POLLUTANT_NAMES = {"pm2_5": "PM2.5", "pm10": "PM10", "no2": "NO2", "so2": "SO2", "o3": "O3", "co": "CO"}


def sub_index(pollutant: str, value: float | None) -> int | None:
    """CPCB sub-index for one pollutant concentration (linear within each band)."""
    if value is None or value < 0:
        return None
    lo_c, lo_i = 0.0, 0
    for hi_c, hi_i in CPCB_BREAKPOINTS[pollutant]:
        if value <= hi_c:
            return round(lo_i + (hi_i - lo_i) * (value - lo_c) / (hi_c - lo_c))
        lo_c, lo_i = hi_c, hi_i
    return 500


def category(aqi: int | None) -> str | None:
    if aqi is None:
        return None
    return next(name for bound, name in CATEGORIES if aqi <= bound) if aqi <= 500 else "Severe"


def _mean(values):
    vals = [v for v in values if v is not None]
    return sum(vals) / len(vals) if len(vals) >= 16 else None  # CPCB: at least 16 of 24 hours


def _max_8h(values):
    vals = list(values)
    means = []
    for i in range(0, max(0, len(vals) - 7)):
        window = [v for v in vals[i:i + 8] if v is not None]
        if len(window) >= 6:
            means.append(sum(window) / len(window))
    return max(means) if means else None


def compute_aqi(hourly: dict, now: str) -> dict:
    """CPCB AQI from the last 24 hourly values up to ``now`` (ISO time, same zone as ``hourly``)."""
    times = hourly.get("time") or []
    cutoff = datetime.fromisoformat(now)
    idx = [i for i, t in enumerate(times) if datetime.fromisoformat(t) <= cutoff][-24:]

    def series(key):
        values = hourly.get(key) or []
        return [values[i] if i < len(values) else None for i in idx]

    co = series("carbon_monoxide")
    conc = {
        "pm2_5": _mean(series("pm2_5")),
        "pm10": _mean(series("pm10")),
        "no2": _mean(series("nitrogen_dioxide")),
        "so2": _mean(series("sulphur_dioxide")),
        "o3": _max_8h(series("ozone")),
        "co": _max_8h([v / 1000 if v is not None else None for v in co]),  # ug/m3 -> mg/m3
    }
    subs = {p: sub_index(p, v) for p, v in conc.items()}
    valid = {p: s for p, s in subs.items() if s is not None}
    if len(valid) < 3 or not ({"pm2_5", "pm10"} & valid.keys()):
        return {"aqi": None, "category": None, "dominant": None, "concentrations": conc, "sub_indices": subs}
    dominant = max(valid, key=valid.get)
    aqi = valid[dominant]
    return {"aqi": aqi, "category": category(aqi), "dominant": POLLUTANT_NAMES[dominant],
            "concentrations": conc, "sub_indices": subs}


def parse_location(location: dict, payload: dict) -> dict:
    current = payload.get("current") or {}
    now = current.get("time")
    if not now:
        raise ValueError(f"No current air quality for {location['location_name']}.")
    result = compute_aqi(payload.get("hourly") or {}, now)
    conc = result["concentrations"]
    r = lambda v, n=1: round(v, n) if v is not None else None  # noqa: E731
    return {
        "city": location["location_name"],
        "state": location.get("state"),
        "latitude": location["latitude"],
        "longitude": location["longitude"],
        "observed_at": f"{now}+00:00",  # requested with timezone=GMT
        "aqi": result["aqi"],
        "category": result["category"],
        "dominant": result["dominant"],
        "pm2_5": r(conc["pm2_5"]), "pm10": r(conc["pm10"]), "no2": r(conc["no2"]),
        "so2": r(conc["so2"]), "o3": r(conc["o3"]), "co": r(conc["co"], 2),
        "pm2_5_now": current.get("pm2_5"), "pm10_now": current.get("pm10"),
        "source": "OPEN_METEO_AQ",
    }


def fetch_air_quality(locations=None):
    """Air quality for every location. Returns ``(rows, failures)``."""
    locations = list(locations or INDIAN_LOCATIONS)
    rows, failures = [], []
    for start in range(0, len(locations), BATCH_SIZE):
        batch = locations[start:start + BATCH_SIZE]
        params = {
            "latitude": ",".join(str(loc["latitude"]) for loc in batch),
            "longitude": ",".join(str(loc["longitude"]) for loc in batch),
            "current": "pm2_5,pm10",
            "hourly": ",".join(POLLUTANTS),
            "past_hours": 24,
            "forecast_hours": 1,
            "timezone": "GMT",
        }
        try:
            request = Request(f"{AQ_URL}?{urlencode(params)}", headers={"User-Agent": USER_AGENT})
            with urlopen(request, timeout=30) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except Exception as exc:
            failures.extend({"location": loc["location_name"], "error": str(exc)} for loc in batch)
            continue
        results = payload if isinstance(payload, list) else [payload]
        for location, result in zip(batch, results):
            try:
                rows.append(parse_location(location, result))
            except Exception as exc:
                failures.append({"location": location["location_name"], "error": str(exc)})
    return rows, failures


if __name__ == "__main__":
    data, problems = fetch_air_quality()
    print(f"Air quality rows: {len(data)}  failures: {len(problems)}")
    for row in sorted(data, key=lambda x: -(x["aqi"] or 0))[:8]:
        print(row["city"], row["aqi"], row["category"], row["dominant"], "PM2.5", row["pm2_5"], "PM10", row["pm10"])
