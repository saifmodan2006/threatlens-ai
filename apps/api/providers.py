import logging
import os
from urllib.parse import quote

import httpx

from . import db  # noqa: F401 - Loads dotenv before reading settings.

log = logging.getLogger("threatlens.ai")
DEFAULTS = {"openai": "gpt-4.1-mini", "anthropic": "claude-sonnet-4-6", "gemini": "gemini-2.5-flash"}
KEYS = {"openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY", "gemini": "GEMINI_API_KEY"}


def interpretation(intent, metrics):
    provider = os.getenv("AI_PROVIDER", "none")
    if provider == "none" or os.getenv("AI_ALLOW_DATA_EGRESS", "false").lower() != "true":
        return None
    model = os.getenv("AI_MODEL") or DEFAULTS.get(provider)
    key = os.getenv(KEYS.get(provider, "OLLAMA_UNUSED_KEY"))
    if not model or (provider != "ollama" and not key):
        return None
    allowed = ("events", "threats", "critical_alerts", "active_incidents", "resolved_incidents", "previous_events", "previous_threats")
    values = {name: metrics[name] for name in allowed if isinstance(metrics.get(name), (int, float))}
    prompt = ("Give at most two short sentences about the defensive review priorities indicated by these numeric telemetry "
              "aggregates. State uncertainty, do not invent evidence, do not treat detections as confirmed, and take no action. "
              f"Analysis topic: {intent}. Counts: {values}.")
    try:
        with httpx.Client(timeout=7, follow_redirects=False) as client:
            if provider == "openai":
                response = client.post("https://api.openai.com/v1/chat/completions", headers={"Authorization": f"Bearer {key}"},
                                       json={"model": model, "messages": [{"role": "user", "content": prompt}], "max_completion_tokens": 220})
                response.raise_for_status()
                answer = response.json()["choices"][0]["message"]["content"]
            elif provider == "anthropic":
                response = client.post("https://api.anthropic.com/v1/messages", headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
                                       json={"model": model, "messages": [{"role": "user", "content": prompt}], "max_tokens": 220})
                response.raise_for_status()
                answer = response.json()["content"][0]["text"]
            elif provider == "gemini":
                endpoint = "https://generativelanguage.googleapis.com/v1beta/models/" + quote(model, safe="") + ":generateContent"
                response = client.post(endpoint, headers={"x-goog-api-key": key},
                                       json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"maxOutputTokens": 220}})
                response.raise_for_status()
                answer = response.json()["candidates"][0]["content"]["parts"][0]["text"]
            else:
                base = os.getenv("OLLAMA_BASE_URL") or "http://127.0.0.1:11434"
                response = client.post(base.rstrip("/") + "/api/generate", json={"model": model, "prompt": prompt, "stream": False,
                                                                                "options": {"num_predict": 220}})
                response.raise_for_status()
                answer = response.json()["response"]
            return {"provider": provider, "text": answer[:1800]} if isinstance(answer, str) and answer.strip() else None
    except (httpx.HTTPError, KeyError, TypeError, IndexError, ValueError):
        log.info("provider_unavailable provider=%s", provider)
        return None
