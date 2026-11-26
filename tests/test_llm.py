import json

import httpx
import pytest

from app.config import Settings
from app.llm import LLMClient, LLMError, extract_json_object


def make_settings(**overrides):
    values = {
        "llm_api_key": "test-key",
        "llm_retry": 0,
        "llm_timeout": 5.0,
    }
    values.update(overrides)
    return Settings(**values)


def test_extract_json_object_plain():
    assert extract_json_object('{"a": 1}') == {"a": 1}


def test_extract_json_object_with_fence_and_text():
    text = '```json\n{"a": 1}\n```\n以上是结果'
    assert extract_json_object(text) == {"a": 1}


def test_extract_json_object_invalid():
    with pytest.raises(ValueError):
        extract_json_object("not json")


def test_complete_json_success_and_ignores_reasoning_content():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer test-key"
        body = json.loads(request.content)
        assert body["model"] == "deepseek-flash"
        assert body["response_format"] == {"type": "json_object"}
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": '```json\n{"intent": "affirm"}\n```',
                            "reasoning_content": "thinking...",
                        }
                    }
                ]
            },
        )

    client = LLMClient(make_settings(), transport=httpx.MockTransport(handler))
    assert client.complete_json("system", "user") == {"intent": "affirm"}


def test_complete_json_retries_on_500(monkeypatch):
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] == 1:
            return httpx.Response(500, json={"error": "boom"})
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"ok": true}'}}]},
        )

    monkeypatch.setattr("app.llm.time.sleep", lambda _: None)
    client = LLMClient(
        make_settings(llm_retry=1), transport=httpx.MockTransport(handler)
    )
    assert client.complete_json("s", "u") == {"ok": True}
    assert calls["count"] == 2


def test_complete_json_does_not_retry_on_400(monkeypatch):
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        return httpx.Response(400, json={"error": "bad request"})

    monkeypatch.setattr("app.llm.time.sleep", lambda _: None)
    client = LLMClient(
        make_settings(llm_retry=2), transport=httpx.MockTransport(handler)
    )
    with pytest.raises(LLMError):
        client.complete_json("s", "u")
    assert calls["count"] == 1


def test_complete_json_requires_api_key():
    client = LLMClient(make_settings(llm_api_key=""))
    with pytest.raises(LLMError):
        client.complete_json("s", "u")
