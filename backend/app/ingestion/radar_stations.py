"""IMD Doppler weather radar stations and their public "latest image" codes.

Images: ``https://mausam.imd.gov.in/Radar/caz_<code>.gif`` (MAX_Z composite).
Every code below returned an image when checked on 2026-11-28; ``mpt``
(Machilipatnam) returned a web page instead, so it is not listed.

``auto`` = the image uses the standard 880x720 IMD-B layout whose radar panel,
colour legend and timestamp LUVIA can read automatically (see
``adapters/imd_radar_adapter.py``). The other stations use 15 different layouts;
the dashboard still shows their images, but they are not analysed.

Coordinates are the radar sites (approximate, about +-2 km); the radar sits at
the centre of its image.
"""

from __future__ import annotations

from math import asin, cos, radians, sin, sqrt

IMAGE_URL = "https://mausam.imd.gov.in/Radar/caz_{code}.gif"

RADAR_STATIONS = [
    # code, name, latitude, longitude, auto
    ("agt", "Agartala", 23.89, 91.25, True),
    ("bhp", "Bhopal", 23.24, 77.42, True),
    ("delhi", "Delhi", 28.59, 77.22, True),
    ("goa", "Goa", 15.49, 73.83, True),
    ("hyd", "Hyderabad", 17.45, 78.47, True),
    ("jpr", "Jaipur", 26.82, 75.81, True),
    ("kkl", "Karaikal", 10.91, 79.84, True),
    ("mbr", "Mohanbari", 27.48, 95.02, True),
    ("ngp", "Nagpur", 21.10, 79.05, True),
    ("pdp", "Paradip", 20.26, 86.67, True),
    ("ptl", "Patiala", 30.34, 76.39, False),
    ("ptn", "Patna", 25.60, 85.09, False),
    ("mum", "Mumbai", 18.90, 72.81, False),
    ("vrv", "Mumbai (Veravali)", 19.13, 72.85, False),
    ("kol", "Kolkata", 22.57, 88.35, False),
    ("lkn", "Lucknow", 26.76, 80.88, False),
    ("bhj", "Bhuj", 23.24, 69.67, False),
    ("koc", "Kochi", 9.95, 76.27, False),
    ("tvm", "Thiruvananthapuram", 8.53, 76.87, False),
    ("vsk", "Visakhapatnam", 17.72, 83.32, False),
    ("shr", "Sriharikota", 13.66, 80.23, False),
    ("gop", "Gopalpur", 19.27, 84.88, False),
    ("cpj", "Sohra (Cherrapunji)", 25.27, 91.73, False),
    ("srn", "Srinagar", 34.08, 74.80, False),
    ("jmu", "Jammu", 32.69, 74.84, False),
    ("kuf", "Kufri", 31.10, 77.27, False),
    ("mur", "Murari Devi", 31.62, 76.90, False),
    ("jot", "Jot", 32.48, 76.06, False),
    ("mks", "Mukteshwar", 29.47, 79.65, False),
    ("sur", "Surkanda Devi", 30.41, 78.29, False),
    ("bnh", "Banihal", 33.43, 75.19, False),
]

STATIONS = [
    {"code": c, "name": n, "latitude": lat, "longitude": lon, "auto": auto,
     "image_url": IMAGE_URL.format(code=c)}
    for c, n, lat, lon, auto in RADAR_STATIONS
]
BY_CODE = {s["code"]: s for s in STATIONS}


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance (haversine)."""
    p1, p2 = radians(lat1), radians(lat2)
    a = sin((p2 - p1) / 2) ** 2 + cos(p1) * cos(p2) * sin(radians(lon2 - lon1) / 2) ** 2
    return 6371.0 * 2 * asin(sqrt(a))


def nearest_radar(lat: float, lon: float, max_km: float = 200.0, auto_only: bool = False):
    """Closest station within ``max_km`` as ``(station, distance_km)``, or ``None``."""
    best = None
    for station in STATIONS:
        if auto_only and not station["auto"]:
            continue
        d = distance_km(lat, lon, station["latitude"], station["longitude"])
        if d <= max_km and (best is None or d < best[1]):
            best = (station, d)
    return best
