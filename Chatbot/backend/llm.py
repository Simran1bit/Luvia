"""Thin client for Groq's OpenAI-compatible chat API (no SDK needed).

Groq's free tier limits tokens per minute per model (8,000/min for
gpt-oss-120b). When the main model is rate-limited, the call is retried on the
smaller fallback model, which has its own separate limit.
"""
from __future__ import annotations

import re
import time

import requests

from . import config


class LLMUnavailable(Exception):
    """The language model could not be used. ``str(exc)`` is safe to show to users."""


def _detail(response) -> str:
    try:
        return response.json()["error"]["message"]
    except (ValueError, KeyError, TypeError):
        return response.text[:200]


def _post(model: str, body: dict):
    try:
        return requests.post(
            config.GROQ_API_URL,
            headers={"Authorization": f"Bearer {config.GROQ_API_KEY}"},
            json={**body, "model": model},
            timeout=config.LLM_TIMEOUT,
        )
    except requests.RequestException as exc:
        raise LLMUnavailable("the AI service could not be reached") from exc


def chat(messages: list[dict], tools: list[dict] | None = None, **extra) -> dict:
    """One chat completion; returns the assistant message dict."""
    if not config.GROQ_API_KEY:
        raise LLMUnavailable("no GROQ_API_KEY is configured")
    body = {"messages": messages, "temperature": 0.2, "reasoning_effort": "low", **extra}
    if tools:
        body["tools"] = tools

    models = list(dict.fromkeys(m for m in (config.GROQ_MODEL, config.GROQ_FALLBACK_MODEL) if m))
    wait = None
    for attempt in range(2):                       # second pass only after a short rate-limit wait
        for model in models:
            response = _post(model, body)
            if response.status_code == 429:
                match = re.search(r"try again in ([\d.]+)(ms|s)", _detail(response))
                if match:
                    seconds = float(match.group(1)) / (1000 if match.group(2) == "ms" else 1)
                    wait = seconds if wait is None else min(wait, seconds)
                continue                           # try the next model
            if response.status_code >= 400:
                raise LLMUnavailable(f"the AI service returned an error ({response.status_code})")
            try:
                return response.json()["choices"][0]["message"]
            except (ValueError, KeyError, IndexError, TypeError) as exc:
                raise LLMUnavailable("the AI service sent an unexpected reply") from exc
        if attempt == 0 and wait is not None and wait <= config.LLM_MAX_RATE_WAIT:
            time.sleep(wait + 0.3)
            continue
        break
    raise LLMUnavailable("the AI service's free usage limit was reached; try again in a minute")
