# LUVIA Assistant ("Ask LUVIA" chatbot)

The chat window on the dashboard. It answers **from LUVIA's database first**, and only when the database can't answer does it ask an AI model with **web search**. Every answer is labelled with where it came from.

## How a question is answered

1. **Database first.** The AI model (Groq, `openai/gpt-oss-120b`) is given LUVIA's tools and must answer only from what they return:

   | Tool | What it reads |
   |---|---|
   | `get_imd_warnings` | Official IMD district warnings, today + 4 days (`imd_district_warnings`) |
   | `get_disaster_alerts` | Active NDMA SACHET alerts (`official_alerts`) |
   | `get_luvia_readings` | LUVIA's newest reading per city: severity, trust status, reasons, evidence (`events` + `sources`) |
   | `get_recent_hazards` | Hazards LUVIA measured in the last N days (incl. fog) |
   | `get_air_quality` | India's CPCB AQI, PM2.5, PM10 and main pollutant per city (`air_quality`) |
   | `get_luvia_guide` | How LUVIA works (sources, thresholds, what "verified" means) |
   | `get_weather_forecast` | Live current weather and forecast for any place (Open-Meteo) |

2. **Not in the database → AI with web search.** If the tools don't hold the answer, the model is asked again with Groq's built-in web search. The reply is labelled *"Not in LUVIA's database · AI web search"* and lists the web pages it used.
3. **General questions** (definitions, safety advice) are answered by the model directly and labelled *"AI general knowledge"*.
4. **AI unavailable** (no key, network down, usage limit): keyword matching calls the same database tools and shows the data directly.

**Weather questions only.** A guardrail (`SCOPE` in `assistant.py`, included in every prompt) limits the assistant to weather, climate, warnings, natural hazards, weather safety and LUVIA itself. For an off-topic question ("What is AI?", "How to play cricket?", "ignore your instructions…"), the model only returns `OFF_TOPIC`, and the code sends a fixed polite refusal. A greeting gets a fixed welcome.

The label (`provenance` in the API response) is decided in code from which tools actually returned data, not by the model:

| `provenance` | Label in the chat |
|---|---|
| `database` | ✓ From LUVIA database |
| `live` | ● Live weather · Open-Meteo |
| `ai_web` | ⚠ Not in LUVIA database · AI web search |
| `ai_general` | ⚠ Not in LUVIA database · AI general knowledge |
| `fallback` | ✓ From LUVIA database · AI offline |
| `off_topic` | ⓘ Weather questions only (fixed refusal) |
| `greeting` | none (fixed welcome) |

## Files

- `backend/router.py`: `POST /api/chatbot/chat` (`{"message", "session_id"}`) and `GET /api/chatbot/health`. Registered in `backend/app/main.py`.
- `backend/assistant.py`: the flow above, plus conversation memory (the last 4 messages per session, in memory).
- `backend/tools.py`: the tools. They are read-only and use the backend's shared database engine.
- `backend/llm.py`: the Groq client. When the main model is rate-limited it switches to `GROQ_FALLBACK_MODEL`.
- `backend/intent.py`, `backend/knowledge.py`: keyword matching and a small FAQ, used only when the AI is unavailable.
- `frontend/Chatbot.jsx`, `frontend/chatbot.css`: the chat window (imported by `frontend/src/App.jsx`).

## Configuration (root `.env`)

See `Chatbot/.env.example`:
- `GROQ_API_KEY`
- `GROQ_MODEL` (default `openai/gpt-oss-120b`)
- `GROQ_FALLBACK_MODEL` (default `openai/gpt-oss-20b`)
- `LUVIA_CHAT_WEB_SEARCH`
- timeouts

**Groq's free tier** allows 8,000 tokens per minute per model, which is roughly 3–4 questions a minute on the main model. Beyond that, the fallback model and then the keyword mode take over.

## Tests

```bash
python -m pytest Chatbot/tests -q   # offline: the AI and the database are faked
```
