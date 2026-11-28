# LUVIA — Change Log

A running record of what changed in LUVIA, why, and where the data comes from.
Newest entries first. Each entry says **what** changed, **why**, and **where in the code** it lives.

---

## 2026-11-28 — Live weather card (your location or any place)

### What

A **Live weather** card is now the first thing on the dashboard, above the filters and stat cards.

- **On load** it asks the browser for location access and shows the weather where the visitor is, labelled "Your location".
- **Any other place** can be chosen from the search box; matching Indian places are listed first. The chosen place is remembered in `localStorage`, and **My location** switches back to live location.
- **If location is blocked or unavailable** it shows New Delhi, with a note explaining why.
- **It shows:**
  - current temperature, condition, feels-like and today's high/low
  - humidity, wind (speed and direction), gusts, rain now and today, pressure, UV index, cloud cover, sunrise and sunset
  - a 12-hour strip with temperature, condition and chance of rain
- **For places in India** it also shows today's (Day 1) **IMD district warning**, matched by place and district name with the same matching logic as the rest of the dashboard.
- **Refresh:** the weather reloads every 10 minutes. Open-Meteo updates "current" values every 15 minutes.

### Where the data comes from, and why

These calls go **straight from the browser**, not through the LUVIA backend. Weather for an arbitrary place doesn't belong in the database, and doing it this way keeps the visitor's location off our server.

| Purpose | API | Why this one |
|---|---|---|
| Current, hourly and daily weather | Open-Meteo forecast API, `api.open-meteo.com/v1/forecast` (`timezone=auto`, so times are local to the place) | The provider the backend already uses. Free, no key, CORS-enabled, works for any coordinate in the world. |
| Place search (name → coordinates) | Open-Meteo geocoding API, `geocoding-api.open-meteo.com/v1/search` | Same provider, free, no key, returns district (`admin2`) and state (`admin1`) for IMD matching. |
| Place name for the browser's coordinates | BigDataCloud `reverse-geocode-client` | Open-Meteo has no reverse geocoding. This free, keyless endpoint is meant to be called from browsers. If it fails, the card just says "Your location". |
| IMD warning for the place | Already-loaded `/imd-warnings` data | No extra request. |

**Privacy:** the visitor's coordinates are sent only to Open-Meteo and BigDataCloud, and only after the visitor grants location access in the browser.

### Files

- `frontend/src/services/liveWeatherService.js` (new): API calls, WMO weather-code labels, and browser geolocation.
- `frontend/src/features/live-map/LiveWeatherCard.jsx` (new): the card.
- `frontend/src/services/riskService.js`: new `imdAlertForPlace(warnings, names)` export.
- `frontend/src/features/live-map/LiveMapPage.jsx`: renders the card at the top.
- `frontend/src/styles/risk-additions.css`: `.wx-*` styles, plus `isolation: isolate` on the map so Leaflet layers can't cover the search dropdown.

---

## 2026-11-28 — Data retention: stop unbounded database growth

### Why

Live ingestion stores 58 Open-Meteo readings every 15 minutes, plus METARs: about **5,600 events a day**. Each event also has a `sources` row and a `locations` row, about 1 KB in total, so the database grew by **roughly 8 MB a day, or about 250 MB a month**. Neon's free tier (0.5 GB) would have filled in about two months.

At the time of this change:

- the database was 28 MB
- `imd_district_warnings` was the largest data table (5.6 MB), growing by about 756 rows a day
- SACHET alerts averaged 3.4 KB per row

Most live readings are routine, nothing-happening values. They're only needed at full 15-minute detail for the dashboard's 48-hour window.

### Retention policy

| Age | Routine live readings | Notable events |
|---|---|---|
| 0 – 48 h | all (15-min resolution) | all |
| 48 h – 7 days | **1 per city per hour** | all |
| 7 – 30 days | **1 per city per 6 hours** | all |
| > 30 days | deleted | kept **365 days** |
| SACHET alerts | deleted 30 days after expiry | |
| IMD district-warning snapshots | deleted 30 days after issue date | |

- **Notable** means any of:
  - a measured hazard (`event_type` other than `weather_observation`)
  - high or critical severity
  - any verification status other than `unverified` (verified, needs_review, pending, probable, rejected)
  - a manual `/verify` assessment
- **Which reading is kept when thinning:** the one with the most sources, so a reading corroborated by a METAR wins over a plain Open-Meteo one. After that, the newest.
- **What is never touched:** only events whose sources are *all* live (`OPEN_METEO`, `METAR`, `IMD_STATION`) are considered. Mock, CSV and `OPEN_METEO_ARCHIVE` data are never deleted by retention.
- **Linked rows:** deleting an event also deletes its `sources`, `locations`, `verification` and `model_predictions` rows, through the existing `ON DELETE CASCADE` foreign keys.
- **Batches:** deletes run in batches of 1,000 in separate transactions, so the ingestion jobs aren't blocked.

**Expected steady-state size:** about 24,000 live events (~25 MB), plus IMD snapshots (~25 MB), plus alerts. That's roughly **60–80 MB in total, and flat**, instead of growing about 250 MB a month.

### When it runs

- **Automatically:** every night at **03:30 IST**, as a cron job in the ingestion scheduler (`backend/app/services/ingestion_scheduler.py`). Turn it off with `LUVIA_RETENTION_ENABLED=false`.
- **Manually:** see the commands below. The script is a dry run by default and prints table sizes before and after.

```bash
python -m backend.app.ingestion.run_retention          # dry run: shows what would be deleted
python -m backend.app.ingestion.run_retention --apply  # deletes
```

PostgreSQL reuses freed space straight away. The database file itself only shrinks after autovacuum or `VACUUM` runs; Neon handles this automatically.

### First dry run (2026-11-28)

| Rule | Matched |
|---|---|
| Thinning tiers | 0, since live data was under 48 h old |
| Routine readings older than 30 days | **31**: Open-Meteo snapshots from manual runs in October 2026 |
| IMD snapshots older than 30 days | **16** |
| Notable events and SACHET alerts | 0 |

These 47 rows are deleted at the first nightly run.

### Verification

- **Thinning and expiry SQL:** tested against the real PostgreSQL database by inserting synthetic events inside a transaction that was then **rolled back**, so nothing was kept. The check confirmed that:
  - 3 of 4 routine readings in the same city and hour are thinned, and the one with a METAR attached is kept.
  - hazard events, mock data and readings under 48 h are untouched.
  - only the routine reading older than 30 days expires; the old high-severity one stays.
- **`tests/test_retention.py`:** checks the policy settings, that a dry run never runs a `DELETE`, and that apply runs all three deletes.

### Other change

- **Smaller SACHET alert rows:** `official_alerts.raw` now stores only CAP fields that have no column of their own (`cap_identifier`, `msg_type`, `sent_at`, `district_codes`, `author`), instead of a copy of the whole alert. This shrinks new rows by roughly half.

### Configuration

| Variable | Default | Meaning |
|---|---|---|
| `LUVIA_RETENTION_ENABLED` | `true` | Run the nightly retention job |
| `LUVIA_RETAIN_FULL_HOURS` | `48` | Keep every 15-min reading this long |
| `LUVIA_RETAIN_HOURLY_DAYS` | `7` | Then 1 reading per city per hour until this age |
| `LUVIA_RETAIN_ROUTINE_DAYS` | `30` | Then 1 per city per 6 h; routine readings are deleted after this |
| `LUVIA_RETAIN_NOTABLE_DAYS` | `365` | How long notable events are kept |
| `LUVIA_RETAIN_ALERT_DAYS` | `30` | SACHET alerts, counted from expiry |
| `LUVIA_RETAIN_IMD_DAYS` | `30` | IMD snapshots, counted from issue date |

### Files

- **New:** `backend/app/services/retention.py`, `backend/app/ingestion/run_retention.py`, `tests/test_retention.py`
- **Modified:** `backend/app/services/ingestion_scheduler.py` (nightly job), `backend/app/services/official_alert_persistence.py` (smaller `raw`), `.env.example`

---

## 2026-11-28 — Switch from mock data to live Indian weather data

### Summary

Before this change, most of what the dashboard showed came from mock or old data:

- a synthetic CSV (`data/mock/weather_observations.csv`, about 2,000 rows)
- an Open-Meteo archive backfill
- a few one-off snapshots for 15 cities

LUVIA now ingests **live data on a schedule**:

- current weather for **58 Indian cities**
- measured airport observations
- official IMD district warnings
- official NDMA disaster alerts

Every new reading goes through the full pipeline (normalise → validate → classify severity → cross-check with IMD → store), and the dashboard shows only live data.

### Where the data comes from

| # | Source | Endpoint | What we get | Why we use it | Access | How often |
|---|---|---|---|---|---|---|
| 1 | **Open-Meteo** forecast API | `https://api.open-meteo.com/v1/forecast` | Current temperature, humidity, precipitation, rain, WMO weather code, wind, wind gusts, pressure, cloud cover, plus the last 24 h of hourly precipitation | Covers **any** lat/lon in India, so it is the primary measurement for all 58 cities. Many cities fit in one request. | Free, no API key | Every 15 min |
| 2 | **METAR** (NOAA Aviation Weather Center) | `https://aviationweather.gov/api/data/metar?ids=VIDP,VABB,…&format=json&hours=2` | **Real instrument readings** from Indian airports: temperature, dewpoint, wind, gusts, visibility, present weather (thunderstorm, heavy rain, fog…) | Open-Meteo values are model estimates. METAR is an **independent, measured** second source for the same city, so an event can be corroborated instead of only confirming its own data. | Free, no API key | Every 15 min (runs right after Open-Meteo) |
| 3 | **IMD district warnings** (India Meteorological Department) | `https://reactjs.imd.gov.in/geoserver/ows` (WFS layer `imd:district_warnings_india`) | Official day 1–5 warning type and colour for ~756 districts | The **official** reference. An event is "verified" only when a measurement and an IMD warning agree. | Public | Every 30 min |
| 4 | **NDMA SACHET** (National Disaster Management Authority) | RSS index: `https://sachet.ndma.gov.in/cap_public_website/rss/rss_india.xml`<br>Each alert: `…/FetchXMLFile?identifier=<id>` (CAP 1.2 XML) | Official CAP alerts from IMD, CWC (floods), INCOIS (ocean) and state disaster authorities: event, severity, urgency, area, valid-until | Covers hazards that IMD's weather codes don't: floods, forest fires, cyclones, landslides | Public RSS (not formally documented, so parsing is defensive) | Every 10 min |
| 5 | **IMD station API** | `https://api.imd.gov.in/api/v1/current_wx?id=<station>` | Official IMD station observations | The most authoritative Indian observation source | **Needs IP whitelisting by IMD** (see "Pending actions"). **Disabled** until approved. | Every 30 min once enabled |

**Sources considered and not used:**

- **ERA5 / Copernicus:** about a 5-day delay.
- **NASA POWER:** daily values only.
- **Meteostat:** delayed.
- **OpenWeatherMap, WeatherAPI, Tomorrow.io:** need API keys and quotas, and Open-Meteo plus METAR already cover the same ground for free.

### How the pipeline works

```mermaid
flowchart LR
    A[IMD district warnings] -->|every 30 min| DB[(PostgreSQL / Neon)]
    B[Open-Meteo] -->|every 15 min| P[Normalise + validate]
    C[METAR airports] -->|right after Open-Meteo| P
    E[IMD stations<br/>disabled] -.-> P
    P --> S["Severity engine<br/>severity.decide()"]
    DB -->|today's IMD alert<br/>for the city's district| S
    S --> DB
    F[NDMA SACHET] -->|every 10 min| DB
    DB --> API[FastAPI: /events /map /alerts]
    API --> UI[React dashboard]
```

Each Open-Meteo or METAR reading goes through these steps:

1. **Fetch.** Done by an adapter in `backend/app/ingestion/adapters/`.
2. **Normalise.** `normalizer.normalize_weather_event()` converts it to LUVIA's common event format.
3. **Validate.** `validator.validate_weather_event()` checks coordinates, humidity range, non-negative rain, and that the required values are present. METAR has no rainfall amount, so for METAR only temperature is required.
4. **Assess.** `live_pipeline.assess()`:
   - converts the readings into hazards using official thresholds: IMD rainfall categories, heat-wave and cold-wave limits, Beaufort wind scale and WMO weather codes. These are documented in `backend/app/ai/severity.py`.
   - looks up today's IMD warning for the city's district.
   - calls `severity.decide()` to produce the **severity**, **verification status**, **confidence** and readable **reasons** (stored in `events.risk_reasons`).
   - sets `event_type` from the worst hazard: `heavy_rainfall`, `thunderstorm`, `heat`, `cold_wave`, `strong_wind`, `snow`, otherwise `weather_observation`.
5. **Store.** `event_persistence.save_event()` writes `events`, `sources` and `locations` in one transaction. The raw readings are kept in `sources.raw_content` as evidence.
6. **Corroborate with METAR.** A METAR within ±60 min of the same city's Open-Meteo event is **attached as a second source** on that event, not stored as a new event. The two assessments are merged: severity and status take the stronger of the two. If both sources show the same hazard, a reason saying so is added.

**Verification rule** (from `severity.py`):

| Status | When |
|---|---|
| `verified` | An IMD **orange or red** warning is active today **and** a measurement in the same hazard family (rain, heat, wind, …) is at least medium. Two independent sources agree. |
| `needs_review` | High or critical severity with no corroboration, an orange or red IMD warning with no matching measurement, or a measurement matching a yellow IMD watch |
| `unverified` | Normal observations |

### New features

- **58-city registry** (`backend/app/ingestion/locations.py`). Each city stores:
  - its coordinates
  - its IMD district name, spelled **exactly** as in the IMD feed (e.g. `BANGLORE URBAN`, `AHMADABAD`, `KHORDHA` for Bhubaneswar)
  - its nearest airport code where one reports METAR (39 airports)
  - an IMD station ID slot, empty until whitelisting
- **Batched Open-Meteo adapter.** One request for all cities, with more weather variables and real rain totals for the last 1 h and 24 h. Forecast hours are excluded.
- **METAR adapter.** Converts knots to km/h, works out humidity from dewpoint, and maps METAR weather codes (e.g. `+TSRA`) to WMO codes.
- **SACHET adapter and `official_alerts` table.** It only downloads the CAP document for alerts it hasn't stored yet. CAP severity is mapped to LUVIA's scale: Extreme→critical, Severe→high, Moderate→medium, Minor→low.
- **IMD station adapter**, behind the `IMD_API_ENABLED` flag.
- **One scheduler for all sources** (`backend/app/services/ingestion_scheduler.py`). It starts with the API and runs IMD warnings first, so weather readings are checked against fresh alerts.
- **Command line for one-off runs:** `python -m backend.app.ingestion.run_live`.
- **API:**
  - `GET /events` and `GET /map` now accept `since_hours` (default 48; `0` = no limit), `source` (`all`, `live` or a source name) and `limit`. This stops the whole table being sent every 30 seconds.
  - New `GET /alerts`: active SACHET alerts. Filters: `active_only`, `severity`, `area`, `limit`.
  - Event responses now include `risk_reasons`.
- **Dashboard:**
  - Loads only live data from the last 48 h (`VITE_LIVE_WINDOW_HOURS`).
  - New **Disaster alerts** card under Regional Activity. It has an All / High / Other filter, compact rows that expand to show the full message, advice and the official CAP link, and a "Show more" button.
  - The "Weather observations" stat card now counts every live record. Hazard events no longer drop out of the count.

### Bugs fixed along the way

| Bug | Effect | Fix |
|---|---|---|
| `save_event()` always stored `severity = "unknown"` and `status = "unverified"` | Everything on the dashboard looked unknown or low | Saves the assessed severity, status, confidence and reasons (`event_persistence.py`) |
| **The IMD colour scale is inverted** in the feed: `4` = green, `3` = yellow, `2` = orange, `1` = red. Checked against live data: all 607 "No Warning" districts carry colour 4. | Yellow watches showed as orange "high" alerts. IMD analytics counted every district as severe. Fog watches could have marked events "verified". | Converted to an alert level in `services/imd_matching.py`, the `/imd-warnings/analytics` endpoint and `frontend/src/services/imdWarningService.js` |
| IMD matching grouped districts by `state`, but the feed leaves `state` **empty** for almost every district | IMD warnings never matched any event, in the backend enrich script or the frontend | Match on district name (`imd_matching.py`, `riskService.js`) |
| Open-Meteo and METAR were scheduled as separate parallel jobs | METARs sometimes ran before the city's Open-Meteo event was saved, creating duplicate standalone events | Run as one sequential `observations` job |
| The IMD unique constraint used by the upsert existed only on Neon (added by hand), not in the repo's SQL | A fresh database would fail every IMD insert | Added to `database/03_live_ingestion.sql` with the same index name |
| `run_enrich_events.py` imported `app.ai…` and only worked from inside `backend/` | Inconsistent run instructions | Now uses `backend.app…` and the shared matching module |

### Database changes

`database/03_live_ingestion.sql` can be re-run safely. It has been **applied to the Neon database**. It:

- adds `events.risk_reasons JSONB`
- adds a unique index `uq_imd_district_warning_snapshot` on `(district, issue_date, source_name)`
- adds an index `idx_sources_name_timestamp` to speed up the duplicate check
- creates a new `official_alerts` table for SACHET alerts

Old mock and archive rows are **kept**. They're hidden from the dashboard by `source=live`, not deleted.

### Configuration

| Variable | File | Default | Meaning |
|---|---|---|---|
| `LUVIA_INGESTION_ENABLED` | `.env` | `true` | Run the background ingestion jobs with the API. Set to `false` on extra Uvicorn workers so only one process ingests. |
| `IMD_API_ENABLED` | `.env` | `false` | Turn on the IMD station API, once whitelisted |
| `IMD_API_BASE` | `.env` | `https://api.imd.gov.in/api/v1` | IMD API base URL |
| `VITE_LIVE_WINDOW_HOURS` | `frontend/.env` | `48` | How many hours of live data the dashboard loads |
| `VITE_USE_MOCK_DATA` | `frontend/.env` | — | Must be `false` for live data |

### How to run

```bash
# One-off: every source, IMD warnings first
python -m backend.app.ingestion.run_live

# One source only: imd_warnings | observations | openmeteo | metar | sachet | imd_station
python -m backend.app.ingestion.run_live --source sachet

# API with scheduled ingestion
uv run uvicorn backend.app.main:app --reload

# Offline tests (no network, no database)
python -m pytest tests/test_live_ingestion.py tests/test_classifier.py tests/test_verification.py Chatbot/tests
```

### Files

**New**
- `backend/app/ingestion/locations.py`: city registry
- `backend/app/ingestion/adapters/metar_adapter.py`
- `backend/app/ingestion/adapters/sachet_adapter.py`
- `backend/app/ingestion/adapters/imd_station_adapter.py`
- `backend/app/ingestion/live_pipeline.py`: assess and store logic for every source
- `backend/app/ingestion/run_live.py`: command line
- `backend/app/services/imd_matching.py`: IMD colour conversion and district matching
- `backend/app/services/ingestion_scheduler.py`: replaces `imd_warning_scheduler.py`
- `backend/app/services/official_alert_persistence.py`
- `backend/app/api/alerts.py`: `GET /alerts`
- `database/03_live_ingestion.sql`
- `frontend/src/features/live-map/OfficialAlertsPanel.jsx`
- `tests/test_live_ingestion.py` and `tests/fixtures/`: 21 offline tests built on trimmed real responses

**Modified**
- `backend/app/ingestion/adapters/open_meteo_adapter.py`
- `backend/app/services/event_persistence.py`
- `backend/app/ingestion/validator.py`
- `backend/app/ingestion/run_open_meteo.py`
- `backend/app/ingestion/import_historical_weather.py`
- `backend/app/ingestion/run_enrich_events.py`
- `backend/app/api/events.py`
- `backend/app/api/map.py`
- `backend/app/api/imd_warnings.py`
- `backend/app/main.py`
- `frontend/src/services/eventService.js`
- `frontend/src/services/imdWarningService.js`
- `frontend/src/services/riskService.js`
- `frontend/src/constants/config.js`
- `frontend/src/features/live-map/LiveMapPage.jsx`
- `frontend/src/styles/risk-additions.css`
- `.env.example`
- `frontend/.env.example`

**Removed**
- `backend/app/services/imd_warning_scheduler.py`, replaced by `ingestion_scheduler.py`

### Pending actions and known limitations

- **IMD station API:** request whitelisting for the server's public IP at <https://city.imd.gov.in/citywx/api_request.php>, then send the confirmation email the form asks for. After approval:
  1. set `IMD_API_ENABLED=true`
  2. fill in `imd_station_id` in `locations.py`
  3. check one real response, and tighten `imd_station_adapter.parse_station_payload` if needed
- **METAR at night:** some airports (Srinagar, Jammu, Leh, Chandigarh, Agra, Vadodara, Siliguri) don't report at night. Those cities rely on Open-Meteo until morning.
- **First-run duplicates:** before the job-order fix, the first ingestion created some standalone METAR events (titles like "Chennai (VOMM)") alongside the city's Open-Meteo event. They drop out of the 48 h window by themselves, or they can be deleted.
- **Database growth:** about 58 events every 15 min, roughly 5,500 a day. *Resolved by the retention entry above.*
- **`tests/test_database_health.py::test_stored_events_can_be_read`** needs live data from the last 48 h, because `/events` now defaults to `since_hours=48`.
- **IMD analytics** (`/imd-warnings/analytics`) still adds up every stored issue date instead of only the latest. This was already the case.
- **Earlier code review backlog**, not yet addressed:
  - bugs in `analyze_events.py`
  - `/verify` mostly confirming events against their own data
  - the chatbot's per-request database engine and table discovery
  - a duplicate engine in `main.py`
  - `"latest"` versions in `package.json`
  - minified JSX files
  - no migration tool
  - README setup steps that are placeholders
