"""Small curated FAQ, used only when the AI model is unavailable (see assistant._fallback)."""

FAQ = {
    "heatwave": "A heatwave is a prolonged period of unusually high temperatures relative to the local climate. Follow official local advisories, hydrate, avoid peak afternoon heat, and check on vulnerable people.",
    "flood": "Flooding occurs when water inundates normally dry land. Move to higher ground, avoid walking or driving through floodwater, and follow official evacuation instructions.",
    "cyclone": "A tropical cyclone is an organized rotating storm system over warm tropical waters. Follow IMD bulletins, secure loose outdoor items, and evacuate if authorities instruct you to.",
    "safety": "For severe weather, prioritize official IMD and local-authority instructions. Keep alerts enabled, prepare essentials, avoid floodwater and exposed areas during lightning, and seek shelter when advised.",
    "verification": "Confirmed danger (status verified) = a real hazard confirmed by two independent sources (an IMD orange/red warning plus a matching measurement, or radar heavy rain plus measured rain). Sources agree (corroborated) = a routine reading that 2+ independent sources (airport, model, radar) agree on. Needs review = something serious that is not confirmed, or sources that disagree. Not confirmed = only one source, nothing to compare (not wrong). False alarm = a human reviewer rejected it; a reviewer can also confirm a report, which makes it Verified.",
    "severity": "LUVIA rates severity with official IMD thresholds, e.g. 24 h rain of 64.5 mm or more is medium (heavy), 115.6 mm high, 204.5 mm critical; 45 °C or more is high (heat wave). An IMD orange/red warning raises a reading to high/critical.",
}


def answer_faq(message: str) -> str:
    q = message.lower()
    for key, answer in FAQ.items():
        if key in q or (key == "safety" and any(x in q for x in ("precaution", "safe", "protect"))):
            return answer
    if "how does luvia" in q or "classif" in q:
        return FAQ["severity"]
    if "verif" in q or "corroborat" in q:
        return FAQ["verification"]
    return "I can help with current weather, forecasts, IMD warnings, disaster alerts, LUVIA's readings and weather safety. Ask about a place to get started."
