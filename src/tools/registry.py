"""Registre d'outils : schéma JSON pour le LLM, validation stricte des arguments, exécution sûre."""
from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any, Callable

from pydantic import BaseModel, ValidationError

from src.agent.llm import ToolSpec


@dataclass
class ToolResult:
    ok: bool
    content: str            # texte renvoyé au LLM (observation)
    error_type: str | None = None   # validation | unknown_tool | tool_error | not_found | ...
    duration_ms: int = 0


@dataclass
class Tool:
    name: str
    description: str
    args_model: type[BaseModel]
    func: Callable[[Any], str]

    def spec(self) -> ToolSpec:
        schema = self.args_model.model_json_schema()
        schema.pop("title", None)
        for prop in schema.get("properties", {}).values():
            prop.pop("title", None)
        return ToolSpec(self.name, self.description, schema)


class ToolError(Exception):
    """Erreur « métier » attendue (ex. ticket introuvable) : message lisible par le LLM."""

    def __init__(self, message: str, error_type: str = "tool_error"):
        super().__init__(message)
        self.error_type = error_type


def _format_validation_error(e: ValidationError) -> str:
    parts = []
    for err in e.errors():
        loc = ".".join(str(x) for x in err["loc"]) or "arguments"
        parts.append(f"- {loc} : {err['msg']}")
    return "Arguments invalides, corrigez l'appel :\n" + "\n".join(parts)


class ToolRegistry:
    def __init__(self, tools: list[Tool]):
        self._tools = {t.name: t for t in tools}

    def specs(self) -> list[ToolSpec]:
        return [t.spec() for t in self._tools.values()]

    def names(self) -> list[str]:
        return list(self._tools)

    def execute(self, name: str, raw_args: Any) -> ToolResult:
        """Ne lève JAMAIS d'exception : toute erreur devient un ToolResult(ok=False)."""
        t0 = time.perf_counter()

        def done(ok: bool, content: str, etype: str | None = None) -> ToolResult:
            return ToolResult(ok, content, etype, int((time.perf_counter() - t0) * 1000))

        tool = self._tools.get(name)
        if tool is None:
            return done(False, f"Outil inconnu : {name!r}. Outils disponibles : {', '.join(self._tools)}.", "unknown_tool")
        if isinstance(raw_args, str):
            try:
                raw_args = json.loads(raw_args or "{}")
            except json.JSONDecodeError:
                return done(False, "Les arguments ne sont pas un JSON valide.", "validation")
        if not isinstance(raw_args, dict):
            return done(False, "Les arguments doivent être un objet JSON.", "validation")
        try:
            args = tool.args_model.model_validate(raw_args)
        except ValidationError as e:
            return done(False, _format_validation_error(e), "validation")
        try:
            return done(True, tool.func(args))
        except ToolError as e:
            return done(False, str(e), e.error_type)
        except Exception as e:  # noqa: BLE001 – l'agent ne doit jamais s'interrompre sur une erreur d'outil
            return done(False, f"Erreur interne de l'outil {name} ({type(e).__name__}) : {e}", "tool_error")
