"""Small environment-based configuration; no secrets are hard-coded."""
import os

GROQ_API_KEY = os.getenv("GROQ_API_KEY")
# llama-3.3-70b-versatile was retired by Groq (calls returned 404 model_not_found).
# gpt-oss-120b supports function tools (database lookups) and Groq's built-in web search.
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
# Used when the main model hits Groq's per-minute token limit (it has its own limit).
GROQ_FALLBACK_MODEL = os.getenv("GROQ_FALLBACK_MODEL", "openai/gpt-oss-20b")
# Wait at most this many seconds for a rate limit to clear before giving up on the AI.
LLM_MAX_RATE_WAIT = float(os.getenv("LUVIA_CHAT_MAX_RATE_WAIT", "8"))
GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"
# Web search for questions LUVIA's database cannot answer. Set to false to use the model's own knowledge only.
WEB_SEARCH = os.getenv("LUVIA_CHAT_WEB_SEARCH", "true").strip().lower() not in ("0", "false", "no")
OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
REQUEST_TIMEOUT = float(os.getenv("LUVIA_CHAT_TIMEOUT", "12"))
LLM_TIMEOUT = float(os.getenv("LUVIA_CHAT_LLM_TIMEOUT", "60"))
