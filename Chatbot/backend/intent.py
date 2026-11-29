"""Keyword intent parsing, used only when the AI model is unavailable (see assistant._fallback)."""
from backend.app.ingestion.locations import INDIAN_LOCATIONS

# LUVIA's 58 cities and their states, longest first so "New Delhi" wins over "Delhi".
_NAMES = {loc["location_name"] for loc in INDIAN_LOCATIONS} | {loc["state"] for loc in INDIAN_LOCATIONS}
LOCATIONS = sorted(_NAMES | {"Delhi", "Bangalore", "India"}, key=len, reverse=True)
CATEGORIES = ["flood", "floods", "rain", "rainfall", "heatwave", "heat waves", "cyclone", "storm", "drought", "landslide", "thunderstorm"]


def parse_intent(message: str, previous: dict | None = None):
    q = message.lower().strip()
    location = next((x for x in LOCATIONS if x.lower() in q), None) or (previous or {}).get("location")
    category = next((x for x in sorted(CATEGORIES, key=len, reverse=True) if x in q), None) or (previous or {}).get("category")
    if any(x in q for x in ("warning", "alert", "advisory")): intent = "warnings"
    elif any(x in q for x in ("forecast", "tomorrow", "next day", "next 3 days")): intent = "forecast"
    elif any(x in q for x in ("current weather", "weather in", "temperature", "raining", "rain right now", "is it raining", "weather")): intent = "weather"
    elif any(x in q for x in ("what is", "what are", "define", "how does luvia", "how are events", "precaution", "safety", "stay safe")): intent = "knowledge"
    elif any(x in q for x in ("compare", "most events", "statistics", "trend", "how many")): intent = "analytics"
    elif any(x in q for x in ("event", "flood", "heatwave", "cyclone", "landslide", "drought", "severe weather", "occurred")): intent = "events"
    elif any(x in q for x in ("tell me more", "more about", "that event", "this event")): intent = "event_detail"
    else: intent = "help"
    return {"intent": intent, "location": location, "category": category}
