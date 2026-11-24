from __future__ import annotations

import json
import re
import time
from typing import Any

import httpx

from app.config import Settings


class LLMError(RuntimeError):
    pass


def extract_json_object(text: str) -> dict[str, Any]:
    cleaned = (text or "").strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("no JSON object found")
    return json.loads(cleaned[start : end + 1])


class LLMClient:
    def __init__(
        self,
        settings: Settings,
        transport: httpx.BaseTransport | None = None,
    ):
        self._settings = settings
        self._client = httpx.Client(
            timeout=settings.llm_timeout, transport=transport
        )

    def complete_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        if not self._settings.llm_api_key:
            raise LLMError("LLM_API_KEY is not configured")

        url = f"{self._settings.llm_base_url.rstrip('/')}/chat/completions"
        payload = {
            "model": self._settings.llm_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": self._settings.llm_temperature,
            "max_tokens": self._settings.llm_max_tokens,
            "response_format": {"type": "json_object"},
        }
        headers = {
            "Authorization": f"Bearer {self._settings.llm_api_key}",
            "Content-Type": "application/json",
        }

        last_error: Exception | None = None
        for attempt in range(self._settings.llm_retry + 1):
            try:
                response = self._client.post(url, headers=headers, json=payload)
                if response.status_code >= 500:
                    raise LLMError(f"LLM server error: {response.status_code}")
                if response.status_code >= 400:
                    raise LLMError(f"LLM client error: {response.status_code}")
                data = response.json()
                message = data["choices"][0]["message"]
                content = message.get("content") or ""
                return extract_json_object(content)
            except (httpx.HTTPError, LLMError, ValueError, KeyError, IndexError, TypeError) as exc:
                last_error = exc
                if isinstance(exc, LLMError) and "client error" in str(exc):
                    break
                if attempt < self._settings.llm_retry:
                    time.sleep(min(2**attempt, 4))

        raise LLMError(str(last_error) if last_error else "LLM call failed")
