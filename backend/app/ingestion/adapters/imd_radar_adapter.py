"""Read rain from IMD Doppler radar images (the public "latest" MAX_Z GIFs).

Why images: IMD publishes radar only as images (no data API), and only the
latest one, so LUVIA reads them at ingest time and stores the numbers.

What is read, for the standard 880x720 "IMD-B" layout only:

* **Radar panel** - the square at the bottom-left. Its width is found from the
  solid black line that closes it (519 px for most stations, about 597 px for some).
  The radar is at the centre and the panel spans 250 km in each direction.
* **Colour legend** - a vertical scale at x=790, y=375 (60 dBZ) to y=615
  (20 dBZ). It is read from every image, because stations use different colours.
* **Timestamp** - "HH:MM:SSZ" in a bitmap font, matched exactly against
  templates (``TIME_GLYPHS``). Images are NOT trusted by HTTP time: the server
  sends the same Last-Modified for every station, while some images are weeks
  old (on 2026-11-28 Goa showed 5 Nov and Delhi 26 Nov).
* **Date** - the "28 NOV 2026" line is compared between stations; a station whose
  date line differs from the majority is stale.

Anything unreadable means "no evidence", never a guess.
"""

from __future__ import annotations

import io
import logging
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from math import cos, radians, sqrt
from urllib.error import URLError
from urllib.request import Request, urlopen

from backend.app.ingestion.radar_stations import BY_CODE, distance_km

logger = logging.getLogger(__name__)

LAYOUT_SIZE = (880, 720)
MAX_RANGE_KM = 250.0
TEXT_X = (721, 875)          # inside the timestamp box (its borders are at 720 and 876)
TIME_ROWS = (223, 243)
DATE_ROWS = (248, 261)
LEGEND_X = 790
LEGEND_Y = (375, 615)        # top = 60 dBZ, bottom = 20 dBZ, linear
CLUTTER_KM = 4.0             # ignore echoes this close to the radar (ground clutter, site marker)
MAX_AGE = timedelta(minutes=60)

USER_AGENT = "Mozilla/5.0 (compatible; LUVIA weather verification)"


@dataclass
class RadarImage:
    code: str
    width: int
    height: int
    pixels: object = field(repr=False)          # PIL PixelAccess
    panel_px: int = 0
    palette: dict = field(default_factory=dict, repr=False)
    time_of_day: tuple | None = None
    date_key: tuple | None = field(default=None, repr=False)
    image_time: datetime | None = None
    problem: str | None = None

    @property
    def usable(self) -> bool:
        return self.problem is None and self.image_time is not None

    @property
    def centre(self) -> tuple[float, float]:
        half = self.panel_px / 2
        return half, self.height - half

    @property
    def px_per_km(self) -> float:
        return (self.panel_px / 2) / MAX_RANGE_KM


# --------------------------------------------------------------------------
# image parsing
# --------------------------------------------------------------------------
def _dark(rgb) -> bool:
    return sum(rgb) < 300


def _glyphs(pixels, rows: tuple[int, int]) -> list[tuple[str, ...]]:
    """Split one text line into glyph bitmaps, separated by empty columns."""
    y0, y1 = rows
    x0, x1 = TEXT_X
    cols = [any(_dark(pixels[x, y]) for y in range(y0, y1)) for x in range(x0, x1)]
    out, start = [], None
    for i, has_ink in enumerate(cols + [False]):
        if has_ink and start is None:
            start = i
        elif not has_ink and start is not None:
            out.append(tuple(
                "".join("#" if _dark(pixels[x0 + x, y]) else "." for x in range(start, i))
                for y in range(y0, y1)
            ))
            start = None
    return out


def read_time(pixels) -> tuple[int, int, int] | None:
    """The image's UTC time of day, or None if any glyph is unknown."""
    text = ""
    for glyph in _glyphs(pixels, TIME_ROWS):
        ch = TIME_GLYPHS.get(glyph)
        if ch is None:
            logger.info("Radar timestamp has an unknown glyph:\n%s", "\n".join(glyph))
            return None
        text += ch
    if len(text) != 9 or text[2] != ":" or text[5] != ":" or text[8] != "Z":
        return None
    h, m, s = int(text[0:2]), int(text[3:5]), int(text[6:8])
    return (h, m, s) if h < 24 and m < 60 and s < 60 else None


def _panel_width(pixels, width: int, height: int) -> int | None:
    """x of the solid black line that closes the radar panel on the right.

    (The map itself can contain the side panel's tan colour, so the border line
    is the reliable marker.)
    """
    rows = range(height - 400, height - 5)
    for x in range(480, min(width, 660)):
        black = sum(1 for y in rows if sum(pixels[x, y]) < 60)
        if black >= 0.95 * len(rows):
            return x
    return None


def _read_palette(pixels) -> dict:
    """Legend colour -> dBZ. Greys/white are skipped (they also occur in the map)."""
    top, bottom = LEGEND_Y
    palette = {}
    for y in range(top, bottom + 1):
        rgb = pixels[LEGEND_X, y]
        if max(rgb) - min(rgb) < 40:
            continue
        palette.setdefault(rgb, 20.0 + 40.0 * (bottom - y) / (bottom - top))
    return palette


def parse_image(code: str, data: bytes) -> RadarImage:
    from PIL import Image  # imported lazily so the API can start without Pillow

    image = Image.open(io.BytesIO(data)).convert("RGB")
    width, height = image.size
    radar = RadarImage(code=code, width=width, height=height, pixels=image.load())
    if image.size != LAYOUT_SIZE:
        radar.problem = f"unsupported layout {width}x{height}"
        return radar

    radar.panel_px = _panel_width(radar.pixels, width, height) or 0
    if not 480 <= radar.panel_px <= 640:
        radar.problem = "radar panel not found"
        return radar

    radar.palette = _read_palette(radar.pixels)
    if len(radar.palette) < 8:
        radar.problem = "colour legend not found"
        return radar

    radar.time_of_day = read_time(radar.pixels)
    if radar.time_of_day is None:
        radar.problem = "timestamp unreadable"
        return radar
    radar.date_key = tuple(_glyphs(radar.pixels, DATE_ROWS))
    return radar


def resolve_times(images: list[RadarImage], now: datetime | None = None) -> None:
    """Give each readable image a UTC time and reject stale ones.

    The date line is compared with the other stations: most radars are live,
    so the most common date line is today's. Time of day is then checked
    against ``now`` (images older than ``MAX_AGE`` are not used).
    """
    now = now or datetime.now(timezone.utc)
    readable = [r for r in images if r.problem is None and r.date_key]
    counts = Counter(r.date_key for r in readable)
    majority, votes = counts.most_common(1)[0] if counts else (None, 0)

    for radar in readable:
        if votes < 2 or radar.date_key != majority:
            radar.problem = "image date differs from the other stations (stale image)"
            continue
        h, m, s = radar.time_of_day
        taken = now.replace(hour=h, minute=m, second=s, microsecond=0)
        if taken > now + timedelta(minutes=10):
            taken -= timedelta(days=1)
        if now - taken > MAX_AGE:
            radar.problem = f"image is {int((now - taken).total_seconds() // 60)} minutes old"
            continue
        radar.image_time = taken


# --------------------------------------------------------------------------
# rain at a place
# --------------------------------------------------------------------------
def rain_at(radar: RadarImage, lat: float, lon: float, radius_km: float = 10.0) -> dict | None:
    """Echo statistics in a circle around (lat, lon), or None if out of range."""
    station = BY_CODE[radar.code]
    dist = distance_km(station["latitude"], station["longitude"], lat, lon)
    if dist + radius_km > MAX_RANGE_KM:
        return None

    mean_lat = radians((lat + station["latitude"]) / 2)
    dx_km = (lon - station["longitude"]) * 111.32 * cos(mean_lat)
    dy_km = (lat - station["latitude"]) * 110.57
    cx, cy = radar.centre
    ppk = radar.px_per_km
    px, py = cx + dx_km * ppk, cy - dy_km * ppk
    r_px = radius_km * ppk

    clutter_px = CLUTTER_KM * ppk
    top = radar.height - radar.panel_px

    def inside(x, y):
        return 0 <= x < radar.panel_px and top <= y < radar.height

    # Legend-coloured pixels in (and just around) the circle.
    echo_px = {}
    for y in range(int(py - r_px) - 1, int(py + r_px) + 2):
        for x in range(int(px - r_px) - 1, int(px + r_px) + 2):
            if inside(x, y):
                dbz = radar.palette.get(radar.pixels[x, y])
                if dbz is not None:
                    echo_px[(x, y)] = dbz

    total = echoes = 0
    values = []
    for y in range(int(py - r_px), int(py + r_px) + 1):
        for x in range(int(px - r_px), int(px + r_px) + 1):
            if not inside(x, y) or sqrt((x - px) ** 2 + (y - py) ** 2) > r_px:
                continue
            if sqrt((x - cx) ** 2 + (y - cy) ** 2) < clutter_px:
                continue  # ground clutter / site marker at the radar itself
            total += 1
            dbz = echo_px.get((x, y))
            if dbz is None:
                continue
            # Real rain forms patches; single pixels, icons and 1-px interference lines do not.
            neighbours = sum((x + i, y + j) in echo_px for i in (-1, 0, 1) for j in (-1, 0, 1)) - 1
            if neighbours >= 3:
                echoes += 1
                values.append(dbz)

    if not total:
        return None
    values.sort()
    return {
        "max_dbz": round(values[-1], 1) if values else None,
        "p90_dbz": round(values[int(0.9 * (len(values) - 1))], 1) if values else None,
        "echo_fraction": round(echoes / total, 3),
        "distance_km": round(dist, 1),
        "radius_km": radius_km,
    }


def classify_rain(stats: dict | None) -> str:
    """'none' / 'isolated' / 'light' / 'moderate' / 'heavy' / 'intense'.

    Thin interference spikes and single pixels must not count as rain, so at
    least 5 % of the circle must show echoes before intensity is judged.
    """
    if not stats or not stats.get("max_dbz") or stats["max_dbz"] < 20 or stats["echo_fraction"] < 0.02:
        return "none"
    if stats["echo_fraction"] < 0.05:
        return "isolated"
    level = stats["p90_dbz"] or stats["max_dbz"]
    if level < 30:
        return "light"
    if level < 40:
        return "moderate"
    if level < 50:
        return "heavy"
    return "intense"


# --------------------------------------------------------------------------
# fetching
# --------------------------------------------------------------------------
def fetch_image(code: str, timeout: int = 20) -> bytes:
    request = Request(BY_CODE[code]["image_url"], headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=timeout) as response:
        return response.read()


def fetch_radar_images(codes=None, now: datetime | None = None):
    """Download, parse and time-check radar images. Returns ``(images, failures)``."""
    codes = codes or [c for c, s in BY_CODE.items() if s["auto"]]
    images, failures = [], []
    for code in codes:
        try:
            images.append(parse_image(code, fetch_image(code)))
        except (URLError, OSError, ValueError) as exc:
            failures.append({"station": code, "error": str(exc)})
    resolve_times(images, now)
    for radar in images:
        if not radar.usable:
            failures.append({"station": radar.code, "error": radar.problem})
    return {r.code: r for r in images if r.usable}, failures



# --------------------------------------------------------------------------
# timestamp font
# --------------------------------------------------------------------------
# Generated from labelled IMD radar images (see CHANGELOG). Rows of "#" = dark pixel.
TIME_GLYPHS = {
    ('.....######.....', '...##########...', '..############..', '..####....#####.', '.####......####.', '.####......####.', '####........####', '####........####', '####........####', '####........####', '####........####', '####........####', '####........####', '####........####', '.####......####.', '.####......####.', '.#####....####..', '..############..', '...##########...', '.....######.....'): '0',
    ('....#####', '...######', '..#######', '#########', '####.####', '###..####', '#....####', '.....####', '.....####', '.....####', '.....####', '.....####', '.....####', '.....####', '.....####', '.....####', '.....####', '.....####', '.....####', '.....####'): '1',
    ('....#######....', '...#########...', '..###########..', '.#####...#####.', '.####.....####.', '.####.....####.', '..........####.', '.........#####.', '.........####..', '........#####..', '.......#####...', '......#####....', '.....#####.....', '....#####......', '..#####........', '.#####.........', '#####..........', '###############', '###############', '###############'): '2',
    ('....#######....', '..###########..', '.#############.', '#####.....#####', '####.......####', '...........####', '...........####', '.........#####.', '......#######..', '......#####....', '......#######..', '.........#####.', '...........####', '...........####', '####.......####', '####.......####', '#####.....#####', '.#############.', '..###########..', '....#######....'): '3',
    ('........#####....', '.......######....', '......#######....', '......#######....', '.....###.####....', '....####.####....', '...####..####....', '...###...####....', '..####...####....', '.####....####....', '.###.....####....', '####.....####....', '#################', '#################', '#################', '.........####....', '.........####....', '.........####....', '.........####....', '.........####....'): '4',
    ('##############.', '##############.', '##############.', '###............', '###............', '###............', '###............', '###..######....', '#############..', '##############.', '#####....#####.', '####.......####', '...........####', '...........####', '...........####', '####......#####', '#####....#####.', '.############..', '..##########...', '....#######....'): '5',
    ('.....#######...', '...##########..', '..############.', '..####....#####', '.####......####', '.####..........', '#####..........', '####...#####...', '####.########..', '##############.', '######....####.', '#####......####', '#####......####', '#####......####', '#####......####', '.####......####', '.#####...#####.', '..###########..', '...#########...', '.....######....'): '6',
    ('###############', '###############', '###############', '...........####', '..........####.', '..........####.', '.........####..', '.........####..', '........#####..', '........####...', '........####...', '.......####....', '.......####....', '......####.....', '......####.....', '.....#####.....', '.....####......', '....#####......', '....####.......', '...#####.......'): '7',
    ('....########....', '..############..', '.##############.', '#####......#####', '####........####', '####........####', '####........####', '.#####....#####.', '..############..', '....########....', '..############..', '.#####....#####.', '#####.......####', '####........####', '####........####', '####........####', '.#####....#####.', '.##############.', '..############..', '....########....'): '8',
    ('....', '....', '....', '....', '....', '....', '####', '####', '####', '####', '....', '....', '....', '....', '....', '....', '####', '####', '####', '####'): ':',
    ('.##############', '.##############', '.##############', '..........#####', '.........#####.', '.........#####.', '........#####..', '.......#####...', '......#####....', '......####.....', '.....#####.....', '....#####......', '...#####.......', '..#####........', '..####.........', '.#####.........', '#####..........', '###############', '###############', '###############'): 'Z',
    # "9" was never seen in a sample; this is "6" rotated 180 degrees (true for this font family).
    ('....######.....', '...#########...', '..###########..', '.#####...#####.', '####......####.', '####......#####', '####......#####', '####......#####', '####......#####', '.####....######', '.##############', '..########.####', '...#####...####', '..........#####', '..........####.', '####......####.', '#####....####..', '.############..', '..##########...', '...#######.....'): "9",
}
