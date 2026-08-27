"""Model-agnostic LLM interface (Build Phase 0).

One thin adapter so the agent core is indifferent to whether it runs against a local
quantized model (the precondition for local-agent mode, plan §2/§6) or a hosted
provider. Add a concrete adapter per provider under this module as needed.

Tool-call contract every adapter normalises onto (`LLMResponse.tool_calls`):
    [{"name": "<tool name>", "arguments": {<kwargs dict>}}, ...]
`ToolRegistry.specs()` advertises tools in the OpenAI/llama.cpp function-calling shape;
adapters for providers with a different native shape (e.g. Anthropic) reshape at the
boundary so the rest of the agent core never has to know.
"""

from __future__ import annotations

import json
import urllib.request
from dataclasses import dataclass
from typing import Any, Protocol

from zacca_dcs.config import LLMProvider, Settings, get_settings


@dataclass
class LLMResponse:
    text: str
    tool_calls: list[dict[str, Any]]
    raw: Any


class LLMClient(Protocol):
    """Every provider adapter satisfies this. Keep it minimal."""

    def complete(
        self,
        messages: list[dict[str, str]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.2,
    ) -> LLMResponse: ...


class LocalLlamaCppClient:
    """CPU-based open-weight model served through llama.cpp — no GPU, no data leaving
    the box. This is the technical precondition for local-agent mode (one-pager: 'the
    agent runs entirely on the lender's own infrastructure ... no GPU procurement
    required')."""

    def __init__(self, model_path: str, *, n_ctx: int = 4096) -> None:
        if not model_path:
            raise ValueError(
                "ZACCA_LLM_MODEL must be a path to a local GGUF model file for the "
                "'local' provider"
            )
        try:
            from llama_cpp import Llama
        except ImportError as exc:
            raise ImportError(
                "llama-cpp-python is required for the local provider. "
                "Install with `pip install llama-cpp-python`."
            ) from exc
        self._llm = Llama(model_path=model_path, n_ctx=n_ctx, verbose=False)

    def complete(
        self,
        messages: list[dict[str, str]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.2,
    ) -> LLMResponse:
        response = self._llm.create_chat_completion(
            messages=messages, tools=tools or None, temperature=temperature
        )
        message = response["choices"][0]["message"]
        tool_calls = [
            {
                "name": call["function"]["name"],
                "arguments": json.loads(call["function"]["arguments"] or "{}"),
            }
            for call in (message.get("tool_calls") or [])
        ]
        return LLMResponse(text=message.get("content") or "", tool_calls=tool_calls, raw=response)


class AnthropicClient:
    """Hosted-mode adapter over the Anthropic Messages API."""

    def __init__(self, api_key: str, model: str) -> None:
        if not api_key:
            raise ValueError("ZACCA_LLM_API_KEY is required for the 'anthropic' provider")
        if not model:
            raise ValueError("ZACCA_LLM_MODEL is required for the 'anthropic' provider")
        try:
            import anthropic
        except ImportError as exc:
            raise ImportError(
                "the anthropic package is required for the 'anthropic' provider. "
                "Install with `pip install anthropic`."
            ) from exc
        self._client = anthropic.Anthropic(api_key=api_key)
        self._model = model

    def complete(
        self,
        messages: list[dict[str, str]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.2,
    ) -> LLMResponse:
        system: str | None = None
        anthropic_messages: list[dict[str, Any]] = []
        for message in messages:
            if message["role"] == "system":
                system = message["content"]
            elif message["role"] == "tool":
                anthropic_messages.append(
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "tool_result",
                                "tool_use_id": message.get("tool_call_id", message.get("name", "")),
                                "content": message["content"],
                            }
                        ],
                    }
                )
            else:
                anthropic_messages.append({"role": message["role"], "content": message["content"]})

        anthropic_tools = [
            {
                "name": tool["function"]["name"],
                "description": tool["function"]["description"],
                "input_schema": tool["function"]["parameters"],
            }
            for tool in (tools or [])
        ]

        response = self._client.messages.create(
            model=self._model,
            max_tokens=1024,
            temperature=temperature,
            system=system,
            messages=anthropic_messages,
            tools=anthropic_tools or None,
        )
        text = "".join(block.text for block in response.content if block.type == "text")
        tool_calls = [
            {"name": block.name, "arguments": block.input}
            for block in response.content
            if block.type == "tool_use"
        ]
        return LLMResponse(text=text, tool_calls=tool_calls, raw=response)


class OpenAICompatibleClient:
    """Adapter for any OpenAI-chat-completions-compatible endpoint (vLLM, Ollama, etc).

    Dependency-free by design (stdlib `urllib`) — this provider exists precisely so a
    lender's own inference endpoint can be pointed at without pulling in an extra SDK.
    """

    def __init__(self, base_url: str, api_key: str, model: str) -> None:
        if not base_url:
            raise ValueError("ZACCA_LLM_BASE_URL is required for the 'openai-compatible' provider")
        if not model:
            raise ValueError("ZACCA_LLM_MODEL is required for the 'openai-compatible' provider")
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model

    def complete(
        self,
        messages: list[dict[str, str]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.2,
    ) -> LLMResponse:
        body: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "temperature": temperature,
        }
        if tools:
            body["tools"] = tools

        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"

        request = urllib.request.Request(
            f"{self._base_url}/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=60) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        choice = data["choices"][0]["message"]
        tool_calls = [
            {
                "name": call["function"]["name"],
                "arguments": json.loads(call["function"]["arguments"] or "{}"),
            }
            for call in (choice.get("tool_calls") or [])
        ]
        return LLMResponse(text=choice.get("content") or "", tool_calls=tool_calls, raw=data)


def build_client(settings: Settings | None = None) -> LLMClient:
    """Factory: pick an adapter from settings (local | anthropic | openai-compatible).

    Local-first per plan §2/§6 — it's what local-agent mode depends on — but the choice
    is entirely settings-driven so hosted mode is just a different `.env`.
    """
    settings = settings or get_settings()

    if settings.llm_provider is LLMProvider.LOCAL:
        return LocalLlamaCppClient(model_path=settings.llm_model)
    if settings.llm_provider is LLMProvider.ANTHROPIC:
        return AnthropicClient(api_key=settings.llm_api_key, model=settings.llm_model)
    if settings.llm_provider is LLMProvider.OPENAI_COMPATIBLE:
        return OpenAICompatibleClient(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key,
            model=settings.llm_model,
        )
    raise ValueError(f"unknown LLM provider: {settings.llm_provider!r}")
