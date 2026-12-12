"""Abstraction des fournisseurs de LLM avec tool calling.

Format de messages neutre (converti pour chaque fournisseur) :
  {"role": "user", "content": str}
  {"role": "assistant", "content": str, "tool_calls": [{"id", "name", "arguments"}]}
  {"role": "tool", "tool_call_id", "name", "content", "is_error": bool}

Fournisseurs : anthropic, openai, mistral (API compatible OpenAI), ollama (local, API compatible OpenAI).
`ScriptedLLM` est un double de test déterministe (tests unitaires + démonstrations hors-ligne).
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict  # JSON Schema


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict


@dataclass
class LLMResponse:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage: dict = field(default_factory=dict)


class LLMError(Exception):
    """Erreur d'appel au fournisseur (réseau, quota, clé invalide…)."""


class LLMClient:
    def chat(self, system: str, messages: list[dict], tools: list[ToolSpec] | None = None,
             max_tokens: int = 1024) -> LLMResponse:
        raise NotImplementedError


# --------------------------------------------------------------------------- Anthropic
class AnthropicLLM(LLMClient):
    def __init__(self, model: str, api_key: str | None = None):
        import anthropic

        self.model = model
        self.client = anthropic.Anthropic(api_key=api_key or os.getenv("ANTHROPIC_API_KEY"))

    @staticmethod
    def _convert(messages: list[dict]) -> list[dict]:
        out: list[dict] = []
        for m in messages:
            if m["role"] == "user":
                out.append({"role": "user", "content": m["content"]})
            elif m["role"] == "assistant":
                blocks: list[dict] = []
                if m.get("content"):
                    blocks.append({"type": "text", "text": m["content"]})
                for tc in m.get("tool_calls", []):
                    blocks.append({"type": "tool_use", "id": tc["id"], "name": tc["name"], "input": tc["arguments"]})
                out.append({"role": "assistant", "content": blocks})
            elif m["role"] == "tool":
                block = {"type": "tool_result", "tool_use_id": m["tool_call_id"], "content": m["content"]}
                if m.get("is_error"):
                    block["is_error"] = True
                if out and out[-1]["role"] == "user" and isinstance(out[-1]["content"], list):
                    out[-1]["content"].append(block)  # tous les résultats d'un tour dans un seul message
                else:
                    out.append({"role": "user", "content": [block]})
        return out

    def chat(self, system, messages, tools=None, max_tokens=1024) -> LLMResponse:
        kwargs: dict[str, Any] = dict(model=self.model, system=system, max_tokens=max_tokens,
                                      messages=self._convert(messages))
        if tools:
            kwargs["tools"] = [{"name": t.name, "description": t.description, "input_schema": t.parameters}
                               for t in tools]
        try:
            r = self.client.messages.create(**kwargs)
        except Exception as e:  # noqa: BLE001
            raise LLMError(f"{type(e).__name__}: {e}") from e
        text = "".join(b.text for b in r.content if b.type == "text")
        calls = [ToolCall(b.id, b.name, dict(b.input)) for b in r.content if b.type == "tool_use"]
        return LLMResponse(text, calls, {"input_tokens": r.usage.input_tokens, "output_tokens": r.usage.output_tokens})


# --------------------------------------------------------------------------- OpenAI-compatible
class OpenAICompatibleLLM(LLMClient):
    """OpenAI, Mistral et Ollama exposent la même API de chat + tool calling."""

    def __init__(self, model: str, api_key: str | None, base_url: str | None = None, new_token_param: bool = False):
        from openai import OpenAI

        self.model, self.new_token_param = model, new_token_param
        self.client = OpenAI(api_key=api_key or "none", base_url=base_url)

    @staticmethod
    def _convert(system: str, messages: list[dict]) -> list[dict]:
        out: list[dict] = [{"role": "system", "content": system}]
        for m in messages:
            if m["role"] == "user":
                out.append({"role": "user", "content": m["content"]})
            elif m["role"] == "assistant":
                msg: dict[str, Any] = {"role": "assistant", "content": m.get("content") or None}
                if m.get("tool_calls"):
                    msg["tool_calls"] = [
                        {"id": tc["id"], "type": "function",
                         "function": {"name": tc["name"], "arguments": json.dumps(tc["arguments"])}}
                        for tc in m["tool_calls"]
                    ]
                out.append(msg)
            elif m["role"] == "tool":
                content = ("ERREUR : " if m.get("is_error") else "") + m["content"]
                out.append({"role": "tool", "tool_call_id": m["tool_call_id"], "content": content})
        return out

    def chat(self, system, messages, tools=None, max_tokens=1024) -> LLMResponse:
        kwargs: dict[str, Any] = dict(model=self.model, messages=self._convert(system, messages))
        kwargs["max_completion_tokens" if self.new_token_param else "max_tokens"] = max_tokens
        if not self.new_token_param:
            kwargs["temperature"] = 0
        if tools:
            kwargs["tools"] = [{"type": "function", "function": {"name": t.name, "description": t.description,
                                                                 "parameters": t.parameters}} for t in tools]
        try:
            r = self.client.chat.completions.create(**kwargs)
        except Exception as e:  # noqa: BLE001
            raise LLMError(f"{type(e).__name__}: {e}") from e
        msg = r.choices[0].message
        calls = []
        for tc in msg.tool_calls or []:
            try:
                args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                args = {"__raw__": tc.function.arguments}  # sera rejeté par la validation d'arguments
            calls.append(ToolCall(tc.id, tc.function.name, args))
        usage = {"input_tokens": getattr(r.usage, "prompt_tokens", 0), "output_tokens": getattr(r.usage, "completion_tokens", 0)}
        return LLMResponse(msg.content or "", calls, usage)


# --------------------------------------------------------------------------- Test double
class ScriptedLLM(LLMClient):
    """Rejoue une liste d'étapes. Chaque étape est un LLMResponse ou une fonction (messages) -> LLMResponse
    ou une Exception à lever. Sert aux tests et à `python -m src.cli demo --offline`."""

    def __init__(self, steps: list[LLMResponse | Callable[[list[dict]], LLMResponse] | Exception]):
        self.steps, self.calls = list(steps), []

    def chat(self, system, messages, tools=None, max_tokens=1024) -> LLMResponse:
        self.calls.append({"system": system, "messages": json.loads(json.dumps(messages, default=str)),
                           "tools": [t.name for t in tools or []]})
        if not self.steps:
            return LLMResponse("(fin du scénario)")
        step = self.steps.pop(0)
        if isinstance(step, Exception):
            raise step
        return step(messages) if callable(step) else step


def get_llm(provider: str, model: str) -> LLMClient:
    provider = provider.lower()
    if provider == "anthropic":
        return AnthropicLLM(model)
    if provider == "openai":
        return OpenAICompatibleLLM(model, os.getenv("OPENAI_API_KEY"), new_token_param=True)
    if provider == "mistral":
        return OpenAICompatibleLLM(model, os.getenv("MISTRAL_API_KEY"), "https://api.mistral.ai/v1")
    if provider == "ollama":
        return OpenAICompatibleLLM(model, "ollama", os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1"))
    raise ValueError(f"Fournisseur LLM inconnu : {provider!r} (anthropic | openai | mistral | ollama)")
