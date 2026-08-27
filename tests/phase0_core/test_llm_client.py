"""Build Phase 0 — model-agnostic LLM interface.

Local-first (plan §2/§6): validation errors must fire before any optional dependency is
imported, so misconfiguration is diagnosable even on a box without llama-cpp-python or
anthropic installed. The OpenAI-compatible adapter is exercised end-to-end since it's
stdlib-only by design (no optional dependency to gate the test on).
"""

from __future__ import annotations

import json
from urllib.error import HTTPError

import pytest

from zacca_dcs.config import LLMProvider, Settings
from zacca_dcs.core.llm import (
    AnthropicClient,
    LocalLlamaCppClient,
    OpenAICompatibleClient,
    build_client,
)


def test_local_client_requires_a_model_path() -> None:
    with pytest.raises(ValueError, match="ZACCA_LLM_MODEL"):
        LocalLlamaCppClient(model_path="")


def test_anthropic_client_requires_an_api_key() -> None:
    with pytest.raises(ValueError, match="ZACCA_LLM_API_KEY"):
        AnthropicClient(api_key="", model="claude-sonnet-5")


def test_anthropic_client_requires_a_model() -> None:
    with pytest.raises(ValueError, match="ZACCA_LLM_MODEL"):
        AnthropicClient(api_key="sk-test", model="")


def test_openai_compatible_client_requires_a_base_url() -> None:
    with pytest.raises(ValueError, match="ZACCA_LLM_BASE_URL"):
        OpenAICompatibleClient(base_url="", api_key="", model="llama-3")


def test_build_client_rejects_unknown_provider() -> None:
    settings = Settings(llm_provider=LLMProvider.LOCAL, llm_model="")
    settings.llm_provider = "not-a-real-provider"  # type: ignore[assignment]
    with pytest.raises(ValueError, match="unknown LLM provider"):
        build_client(settings)


def test_build_client_dispatches_to_local_by_default() -> None:
    settings = Settings(llm_model="/models/does-not-matter.gguf")
    with pytest.raises(ImportError, match="llama-cpp-python"):
        build_client(settings)


def test_openai_compatible_complete_builds_request_and_parses_tool_calls(monkeypatch) -> None:
    captured: dict = {}

    class _FakeResponse:
        def __init__(self, body: bytes) -> None:
            self._body = body

        def read(self) -> bytes:
            return self._body

        def __enter__(self):
            return self

        def __exit__(self, *exc) -> None:
            return None

    def _fake_urlopen(request, timeout=60):
        captured["url"] = request.full_url
        captured["headers"] = dict(request.headers)
        captured["body"] = json.loads(request.data.decode("utf-8"))
        response_body = {
            "choices": [
                {
                    "message": {
                        "content": None,
                        "tool_calls": [
                            {
                                "function": {
                                    "name": "retrieve_ledger_history",
                                    "arguments": '{"borrower_id": "b-1"}',
                                }
                            }
                        ],
                    }
                }
            ]
        }
        return _FakeResponse(json.dumps(response_body).encode("utf-8"))

    monkeypatch.setattr("urllib.request.urlopen", _fake_urlopen)

    client = OpenAICompatibleClient(base_url="http://localhost:8000/v1", api_key="secret", model="llama-3")
    tools = [{"type": "function", "function": {"name": "retrieve_ledger_history", "description": "d", "parameters": {}}}]
    response = client.complete([{"role": "user", "content": "hi"}], tools=tools, temperature=0.1)

    assert captured["url"] == "http://localhost:8000/v1/chat/completions"
    assert captured["headers"]["Authorization"] == "Bearer secret"
    assert captured["body"]["model"] == "llama-3"
    assert captured["body"]["tools"] == tools
    assert response.text == ""
    assert response.tool_calls == [{"name": "retrieve_ledger_history", "arguments": {"borrower_id": "b-1"}}]


def test_openai_compatible_complete_propagates_http_errors(monkeypatch) -> None:
    def _fake_urlopen(request, timeout=60):
        raise HTTPError(request.full_url, 500, "boom", hdrs=None, fp=None)  # type: ignore[arg-type]

    monkeypatch.setattr("urllib.request.urlopen", _fake_urlopen)

    client = OpenAICompatibleClient(base_url="http://localhost:8000/v1", api_key="", model="llama-3")
    with pytest.raises(HTTPError):
        client.complete([{"role": "user", "content": "hi"}])
