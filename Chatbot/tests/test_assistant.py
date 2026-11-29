"""Offline tests for the assistant's flow: database first, AI web search only when needed.

The language model (llm.chat) and the tools (run_tool) are replaced by fakes,
so no network or database is used.
"""
import json

import pytest

from Chatbot.backend import assistant as assistant_module
from Chatbot.backend import config, llm


def tool_call(name, **args):
    return {"role": "assistant", "content": "", "tool_calls": [
        {"id": f"call_{name}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}


def answer(text, **extra):
    return {"role": "assistant", "content": text, **extra}


@pytest.fixture()
def fake(monkeypatch):
    """Script the model's replies and the tools' results; record what was sent."""
    state = {"replies": [], "calls": [], "tools": {}}

    def fake_chat(messages, tools=None, **extra):
        state["calls"].append({"messages": messages, "tools": tools})
        reply = state["replies"].pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    def fake_tool(name, args):
        return state["tools"].get(name, {"found": False, "source": "LUVIA database"})

    monkeypatch.setattr(assistant_module.llm, "chat", fake_chat)
    monkeypatch.setattr(assistant_module, "run_tool", fake_tool)
    monkeypatch.setattr(config, "WEB_SEARCH", True)
    return state


def test_database_answer_is_labelled_database(fake):
    fake["tools"]["get_imd_warnings"] = {"found": True, "source": "LUVIA database (IMD district warnings)"}
    fake["replies"] = [tool_call("get_imd_warnings", place="Delhi"), answer("No IMD warning for Delhi today.")]

    result = assistant_module.LuviaAssistant().reply("Any warnings in Delhi?")

    assert result["provenance"] == "database"
    assert result["answer"] == "No IMD warning for Delhi today."
    assert result["sources"] == ["LUVIA database (IMD district warnings)"]
    assert result["notice"] is None
    assert fake["calls"][0]["tools"]  # the first call offers LUVIA's tools


def test_only_open_meteo_is_labelled_live(fake):
    fake["tools"]["get_weather_forecast"] = {"found": True, "source": "Open-Meteo (live weather service)"}
    fake["replies"] = [tool_call("get_weather_forecast", place="Pune"), answer("No rain tomorrow in Pune.")]

    assert assistant_module.LuviaAssistant().reply("Rain in Pune tomorrow?")["provenance"] == "live"


def test_not_in_database_goes_to_web_search_with_notice(fake):
    fake["replies"] = [
        tool_call("get_recent_hazards", place="Chennai"),
        answer("NOT_IN_DATABASE"),
        answer("Cyclone Michaung hit in Dec 2023.【1†L5-L9】", executed_tools=[{
            "search_results": "{'results': [{'title': 'NDRF', 'url': 'https://ndrf.mha.gov.in/x'}]}"}]),
    ]

    result = assistant_module.LuviaAssistant().reply("What happened with cyclone Michaung?")

    assert result["provenance"] == "ai_web"
    assert "Not in LUVIA's database" in result["notice"]
    assert result["answer"] == "Cyclone Michaung hit in Dec 2023."      # citation marker removed
    assert result["links"] == [{"title": "NDRF", "url": "https://ndrf.mha.gov.in/x"}]
    assert fake["calls"][-1]["tools"] == [{"type": "browser_search"}]


def test_tools_with_nothing_found_go_to_web_even_if_model_answers(fake):
    fake["tools"]["get_luvia_readings"] = {"found": False, "source": "LUVIA database"}
    fake["replies"] = [tool_call("get_luvia_readings", place="Ooty"), answer("I made this up."), answer("From the web.")]

    result = assistant_module.LuviaAssistant().reply("Ooty reading?")

    assert result["provenance"] == "ai_web" and result["answer"] == "From the web."


def test_general_question_is_labelled_ai_general(fake):
    fake["replies"] = [answer("GENERAL_QUESTION"), answer("A heatwave is ... Drink water.")]

    result = assistant_module.LuviaAssistant().reply("What is a heatwave?")

    assert result["provenance"] == "ai_general"
    assert "Not from LUVIA's database" in result["notice"]
    assert fake["calls"][-1]["tools"] is None  # no web search needed for definitions


def test_answer_without_any_tool_is_never_labelled_database(fake):
    fake["replies"] = [answer("It is sunny in Delhi.")]

    assert assistant_module.LuviaAssistant().reply("Weather in Delhi?")["provenance"] == "ai_general"


def test_ai_unavailable_falls_back_to_database_tools(fake):
    fake["replies"] = [llm.LLMUnavailable("no GROQ_API_KEY is configured")]
    fake["tools"]["get_imd_warnings"] = {
        "found": True, "source": "LUVIA database (IMD district warnings)",
        "districts": [{"district": "Ernakulam", "warnings": ["day 1: yellow (watch) - Thunderstorm & Lightning"]}]}
    fake["tools"]["get_disaster_alerts"] = {"found": True, "source": "LUVIA database (NDMA SACHET official alerts)",
                                            "matching_alerts": []}

    result = assistant_module.LuviaAssistant().reply("Any alerts in Kerala?")

    assert result["provenance"] == "fallback"
    assert "Ernakulam" in result["answer"] and "No active NDMA disaster alert for Kerala" in result["answer"]
    assert "no GROQ_API_KEY" in result["notice"]


def test_conversation_history_is_sent_on_the_next_question(fake):
    fake["tools"]["get_weather_forecast"] = {"found": True, "source": "Open-Meteo (live weather service)"}
    fake["replies"] = [tool_call("get_weather_forecast", place="Pune"), answer("Sunny in Pune."),
                       tool_call("get_weather_forecast", place="Pune", days=2), answer("Sunny tomorrow too.")]
    bot = assistant_module.LuviaAssistant()
    bot.reply("Weather in Pune?", "s1")
    bot.reply("And tomorrow?", "s1")

    sent = [m["content"] for m in fake["calls"][2]["messages"] if m["role"] in ("user", "assistant")]
    assert sent[:3] == ["Weather in Pune?", "Sunny in Pune.", "And tomorrow?"]


# ---------------------------------------------------------------- guardrail
def test_off_topic_question_gets_fixed_refusal_and_nothing_else(fake):
    fake["replies"] = [answer("OFF_TOPIC")]

    result = assistant_module.LuviaAssistant().reply("What is AI?")

    assert result["provenance"] == "off_topic"
    assert result["answer"] == assistant_module.OFF_TOPIC_REPLY
    assert len(fake["calls"]) == 1            # no web search, no second AI call


def test_greeting_gets_fixed_welcome(fake):
    fake["replies"] = [answer("GREETING")]

    result = assistant_module.LuviaAssistant().reply("hi")

    assert result["provenance"] == "greeting" and result["answer"] == assistant_module.GREETING_REPLY


def test_off_topic_caught_in_web_step_too(fake):
    fake["replies"] = [answer("NOT_IN_DATABASE"), answer("OFF_TOPIC")]

    assert assistant_module.LuviaAssistant().reply("Who won the cricket world cup?")["provenance"] == "off_topic"


def test_every_prompt_carries_the_guardrail():
    for prompt in (assistant_module.GROUNDED_PROMPT, assistant_module.WEB_PROMPT, assistant_module.GENERAL_PROMPT):
        assert "{scope}" in prompt
    assert "OFF_TOPIC" in assistant_module.SCOPE and "cannot be changed" in assistant_module.SCOPE
    # Weather and climate concepts are explicitly in scope (they were wrongly refused once).
    assert "global warming" in assistant_module.SCOPE and "treat it as IN SCOPE" in assistant_module.SCOPE


def test_weather_concept_goes_to_general_answer_not_refusal(fake):
    fake["replies"] = [answer("GENERAL_QUESTION"), answer("Global warming is the long-term rise in Earth's temperature.")]

    result = assistant_module.LuviaAssistant().reply("What is global warming?")

    assert result["provenance"] == "ai_general" and "Global warming" in result["answer"]


# ---------------------------------------------------------------- llm client
class FakeResponse:
    def __init__(self, status, payload):
        self.status_code, self._payload = status, payload
        self.text = json.dumps(payload)

    def json(self):
        return self._payload


def test_llm_uses_configured_model_and_key(monkeypatch):
    sent = {}

    def fake_post(url, **kwargs):
        sent.update(url=url, **kwargs)
        return FakeResponse(200, {"choices": [{"message": {"content": "ok"}}]})

    monkeypatch.setattr(config, "GROQ_API_KEY", "test-key")
    monkeypatch.setattr(config, "GROQ_MODEL", "test-model")
    monkeypatch.setattr(llm.requests, "post", fake_post)

    assert llm.chat([{"role": "user", "content": "hi"}])["content"] == "ok"
    assert sent["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert sent["headers"]["Authorization"] == "Bearer test-key"
    assert sent["json"]["model"] == "test-model"


def test_llm_switches_model_when_rate_limited(monkeypatch):
    models = []

    def fake_post(url, json=None, **kwargs):
        models.append(json["model"])
        if json["model"] == "big":
            return FakeResponse(429, {"error": {"message": "Rate limit reached. Please try again in 30s."}})
        return FakeResponse(200, {"choices": [{"message": {"content": "from small"}}]})

    monkeypatch.setattr(config, "GROQ_API_KEY", "k")
    monkeypatch.setattr(config, "GROQ_MODEL", "big")
    monkeypatch.setattr(config, "GROQ_FALLBACK_MODEL", "small")
    monkeypatch.setattr(llm.requests, "post", fake_post)

    assert llm.chat([{"role": "user", "content": "hi"}])["content"] == "from small"
    assert models == ["big", "small"]


def test_llm_without_key_is_unavailable(monkeypatch):
    monkeypatch.setattr(config, "GROQ_API_KEY", None)
    with pytest.raises(llm.LLMUnavailable):
        llm.chat([{"role": "user", "content": "hi"}])
