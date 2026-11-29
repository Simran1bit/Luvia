# LUVIA — Multi-Source Weather Intelligence for India

> Live weather for 58 Indian cities, checked against independent sources, so you can see **what is happening**, **how serious it is**, and **how sure we are**.

LUVIA collects weather information from several trusted organisations every few minutes. It compares them with each other and decides how serious each situation is using official IMD limits. Everything is shown on one dashboard: a live map, incident list, charts, official warnings and an AI assistant.

Its main idea: **one source alone is not proof.** Like a journalist who wants two independent witnesses, LUVIA shows a danger as *confirmed* only when two independent sources agree.

![LUVIA architecture demo](luvia-architecture-demo.gif)

---

## Features

### Live Map (main page)
- **Live weather card** for your location or any searched place: current conditions, hourly forecast and today's IMD warning.
- **Official IMD district warnings**: one line with today's red / orange / yellow counts across India.
- **Five dashboard cards**: Weather readings · High priority · Needs review · **Double-checked** (e.g. *32 of 58* places where sources agree) · **Confirmed dangers** (e.g. *Leh · cold, Amritsar · fog*). Each card shows one short line, and an **ⓘ** button explains it.
- **City search with a drop-down** of every place LUVIA covers. Picking a city flies the map there and opens its details. Filters cover time range, event type, trust status and severity.
- **India live map** (Leaflet): one dot per place, coloured by severity, with a ring showing its trust status.
- **State activity** tiles, **Disaster alerts** (official NDMA SACHET alerts) and a **Recent incidents** list (one row per place, most important first, with its source count).
- **Incident details panel**:
  - **"Last 7 days" charts** with four tabs: Temperature · Rainfall · Air quality (CPCB AQI) · Wind gusts. Smooth line charts with LUVIA's hazard limits drawn as dashed lines.
  - **Why this is flagged**: every reason in plain words.
  - **"How sure are we?"**: the trust label, the sources behind it (*Airport · Model · Radar*), a **Re-check now** button that fetches fresh data from every source and compares them again, and a **Reviewer decision** (*It really happened* / *False alarm*, with a note).
  - City air quality, and the evidence from each source side by side.

### Analytics
Seven charts, each answering one question with a one-line takeaway:
- Flagged places over time
- How serious is it right now
- Can we trust the readings
- Which hazards were measured (including air pollution)
- Which states had trouble
- Today's IMD warnings
- IMD's 5-day trend

"How to read this chart" and "See the numbers" open on demand.

### Verification console
Readings that need review, confirmed dangers, readings **reviewed by a person**, and all records, each with the sources that back it.

### Ask LUVIA (chatbot)
- **Answers from LUVIA's database first** (IMD warnings, SACHET alerts, latest readings, measured hazards, air quality, live forecast).
- **Uses an AI with web search only when the database can't answer**, and every answer is labelled with where it came from.
- **A guardrail keeps it to weather and climate questions.** Runs on Groq (`openai/gpt-oss-120b`, falling back to `openai/gpt-oss-20b`).

---

## Where the data comes from

| Source | What it gives | Kind | How often |
|---|---|---|---|
| **Open-Meteo** | Current weather for 58 cities | Weather model (estimate) | every 15 min |
| **METAR** (aviationweather.gov) | Airport instruments: temperature, humidity, wind, visibility/fog. 51 of 58 cities have an airport within ~45 km | Real instruments | every 15 min |
| **IMD Doppler radar** | Rain near the city, read from IMD's radar images | Real instrument | every 15 min |
| **IMD district warnings** | Official colour warnings for ~750 districts, today + 4 days | Official forecast | every 30 min |
| **NDMA SACHET** | Official disaster alerts (CAP) | Official alerts | every 10 min |
| **Open-Meteo Air Quality (CAMS)** | PM2.5, PM10, NO₂, SO₂, O₃, CO → India's **CPCB AQI** | Model (estimate) | every 60 min |
| **Open-Meteo history** | Last 7 days per place, for the charts | Model (estimate) | when an incident is opened |

All sources are free and need no API key, apart from the chatbot's Groq key.

---

## How LUVIA decides

**Severity** uses official limits, for example:
- heavy rain ≥ 64.5 mm in 24 h
- heat wave ≥ 40 °C
- cold ≤ 4 °C
- strong wind ≥ 62 km/h
- fog ≤ 500 m visibility (from airports)

An IMD orange or red warning for the district raises a place to high.

**Trust:** every reading is compared across independent sources (model vs airport vs radar: temperature, humidity, wind, rain or no rain).

| Label | Meaning |
|---|---|
| **Confirmed danger** | A real danger confirmed by **two independent sources** (IMD warning + measurement, radar + measured rain, or the model and an airport both measuring it), or by a reviewer |
| **Sources agree** | Normal weather that 2 or more independent sources agree on |
| **Needs review** | Something serious that isn't confirmed yet, or sources that disagree |
| **Not confirmed** | Only one source, or a minor difference. Not wrong, just not double-checked |
| **False alarm** | A reviewer marked it as not real (automatic checks never override a reviewer) |

The full explanation, with real examples, is in **[docs/HOW_LUVIA_WORKS.md](docs/HOW_LUVIA_WORKS.md)**.

---

## Architecture

```mermaid
flowchart LR
    subgraph Sources
      OM[Open-Meteo] --- MT[METAR airports] --- RD[IMD radar]
      IW[IMD warnings] --- SA[NDMA SACHET] --- AQ[Air quality CAMS]
    end
    Sources --> SCH["Scheduler (APScheduler)<br/>ingestion adapters"]
    SCH --> SEV["Severity<br/>(IMD limits)"]
    SEV --> COR["Cross-check<br/>(independent sources)"]
    COR --> DB[("PostgreSQL + PostGIS<br/>(Neon)")]
    DB --> API["FastAPI"]
    API --> UI["React dashboard<br/>Map · Analytics · Verification"]
    API --> BOT["Ask LUVIA chatbot<br/>DB tools → Groq LLM"]
    UI -. "Re-check now / reviewer" .-> API
```

- The **backend** runs the ingestion jobs in the background while the API is up. It is fine for it to run only some of the time: the charts mark the gaps.
- A **nightly retention job** (03:30 IST) thins old routine readings and keeps important ones for a year.

## Technology

| Area | Technologies |
|---|---|
| Backend | Python 3.14, FastAPI, Uvicorn, SQLAlchemy, APScheduler, Pillow (radar images) |
| Database | PostgreSQL + PostGIS (hosted on Neon) |
| Frontend | React 19, Vite, React Router, Leaflet / react-leaflet, Recharts, lucide-react |
| Chatbot | Groq API (`gpt-oss-120b` / `gpt-oss-20b`) with function tools and web search |
| Tooling | `uv`, pytest, Git |

---

## Project structure

```text
luvia/
├── backend/app/
│   ├── main.py              # FastAPI app; starts the ingestion scheduler
│   ├── api/                 # /events /map /analytics /verify /imd-warnings /alerts /air-quality
│   ├── ingestion/           # adapters (Open-Meteo, METAR, radar, IMD, SACHET, air quality),
│   │                        # live_pipeline.py, locations.py (58 cities), CLI runners
│   ├── ai/                  # severity.py (IMD limits), corroboration.py (cross-checks)
│   └── services/            # persistence, scheduler, retention, IMD matching
├── Chatbot/                 # "Ask LUVIA": backend (router, assistant, tools) + frontend widget
├── frontend/                # React + Vite dashboard (src/features, src/components, src/services)
├── database/                # SQL schema: 01_schema … 04_air_quality
├── tests/                   # offline backend tests
├── docs/HOW_LUVIA_WORKS.md  # plain-language guide to everything
└── CHANGELOG.md             # every change, explained simply
```

---

## Getting started

**You need:**
- Python 3.14 and [`uv`](https://docs.astral.sh/uv/)
- Node.js 20+
- a PostgreSQL database with PostGIS (for example a free Neon project)

### 1. Backend

```bash
uv sync                                   # install Python dependencies (pyproject.toml)
cp .env.example .env                      # then set DATABASE_URL (and GROQ_API_KEY for the chatbot)
```

Create the tables once, in order:

```sql
CREATE EXTENSION IF NOT EXISTS postgis;
-- then run database/01_schema.sql, 02_imd_warnings.sql, 03_live_ingestion.sql, 04_air_quality.sql
```

Start the API (the ingestion jobs start with it):

```bash
uv run uvicorn backend.app.main:app --reload
```

The API docs are at http://127.0.0.1:8000/docs.

### 2. Frontend

```bash
cd frontend
npm install
cp .env.example .env        # set VITE_USE_MOCK_DATA=false to use the real backend
npm run dev                 # http://localhost:5173
```

With `VITE_USE_MOCK_DATA=true` (the default), the dashboard runs on synthetic demo data with no backend.

### Useful commands

```bash
uv run python -m backend.app.ingestion.run_live                 # fetch every source once
uv run python -m backend.app.ingestion.run_live --source metar  # just one source
uv run python -m backend.app.ingestion.run_retention            # show what retention would delete
uv run python -m backend.app.ingestion.run_retention --apply    # apply it
uv run pytest tests Chatbot/tests                               # 86 offline tests (no database or AI needed)
```

### Main settings (`.env`)

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | PostgreSQL / Neon connection string |
| `LUVIA_INGESTION_ENABLED` | `false` runs the API without the background jobs |
| `GROQ_API_KEY`, `GROQ_MODEL`, `GROQ_FALLBACK_MODEL`, `LUVIA_CHAT_WEB_SEARCH` | Chatbot |
| `LUVIA_RETENTION_ENABLED`, `LUVIA_RETAIN_*` | Data retention policy |
| `IMD_API_ENABLED`, `IMD_API_BASE` | IMD station API (only after IMD whitelists the server) |

**Never commit `.env` files or keys.**

---

## API at a glance

| Endpoint | What it does |
|---|---|
| `GET /events?since_hours=48&source=live` | Readings with severity, trust status, reasons and source names |
| `GET /events/{id}` | One reading with all its source records |
| `GET /map`, `GET /analytics` | Map points and summary numbers |
| `GET /imd-warnings`, `GET /alerts` | Official IMD district warnings and NDMA SACHET alerts |
| `GET /air-quality?place=` | Latest CPCB AQI per city |
| `POST /verify?event_id=` | **Re-check now**: fetch fresh data for that city from every source and compare again |
| `POST /verify/review` | Reviewer decision: `confirm`, `false_alarm` or `clear` (undo), with an optional note |
| `POST /api/chatbot/chat` | Ask LUVIA |

---

## Limits (honest)

- Open-Meteo and the air-quality data are **model estimates**, not ground stations. The airport and the radar are the real instruments.
- 7 cities (Pune, Shimla, Gangtok, Port Blair, Kanpur, Prayagraj, Jodhpur) have **no airport station** nearby that publishes data.
- Radar is read from IMD's **images**, and only stations whose images can be read reliably are used.
- IMD's own station API needs IP whitelisting by IMD, and is off until then.
- "Confirmed danger" is small on calm days **by design**. The trust level of the data is the **Double-checked** number.

## Documentation

- **[docs/HOW_LUVIA_WORKS.md](docs/HOW_LUVIA_WORKS.md)**: the full guide, in plain language: every source, page, card, chart, rule and word on the site.
- **[CHANGELOG.md](CHANGELOG.md)**: every change, with "what was the problem / how we fixed it / how it works now".
- **[Chatbot/README.md](Chatbot/README.md)**: how the assistant answers.

## Disclaimer

LUVIA is a student project and a decision-support tool. It does **not** replace official IMD or NDMA warnings or emergency services. For safety decisions, always follow official sources.

## Acknowledgements

Built as a BCA summer training project on multi-source weather intelligence and verification. Data from IMD, NDMA SACHET, Open-Meteo (incl. CAMS air quality) and aviationweather.gov (METAR). Map tiles © OpenStreetMap contributors.
