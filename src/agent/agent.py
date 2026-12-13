"""Agent : boucle de décision borne (raisonnement -> appel d'outil -> observation -> réponse)."""
from __future__ import annotations

import re
import time
import uuid
from dataclasses import dataclass, field

from src.agent.guardrails import check_user_input
from src.agent.llm import LLMClient, LLMError, LLMResponse
from src.agent.logger import JsonlLogger
from src.agent.memory import ConversationMemory
from src.prompts import load_prompt
from src.tools.builtin import DocumentationSearch
from src.tools.registry import ToolRegistry

FALLBACK_MAX_ITER = (
    "Je n'ai pas réussi à terminer le traitement de votre demande dans le nombre d'étapes autorisé. "
    "Pouvez-vous la reformuler ou la préciser ?"
)
FALLBACK_LLM_DOWN = (
    "Le service de génération est momentanément indisponible. Votre demande n'a pas pu être traitée ; "
    "veuillez réessayer dans un instant."
)


@dataclass
class AgentResult:
    answer: str
    iterations: int = 0
    tool_calls: list[dict] = field(default_factory=list)
    stopped_reason: str = "answer"   # answer | guardrail | max_iterations | llm_error


class Agent:
    def __init__(self, llm: LLMClient, tools: ToolRegistry, search: DocumentationSearch | None = None, *,
                 logger: JsonlLogger, max_iterations: int = 6, memory_max_turns: int = 10,
                 system_prompt: str | None = None, llm_retries: int = 2, sleep=time.sleep):
        self.llm, self.tools, self.search, self.log = llm, tools, search, logger
        self.max_iterations, self.llm_retries, self._sleep = max_iterations, llm_retries, sleep
        self.system_prompt = system_prompt or load_prompt("agent_system")
        self.memory = ConversationMemory(memory_max_turns)
        self.log.log("session_start", tools=tools.names(), max_iterations=max_iterations)

    @classmethod
    def new_session_id(cls) -> str:
        return uuid.uuid4().hex[:8]

    # ------------------------------------------------------------------ appel LLM avec reprise
    def _call_llm(self, iteration: int) -> LLMResponse:
        last: Exception | None = None
        for attempt in range(self.llm_retries + 1):
            t0 = time.perf_counter()
            try:
                resp = self.llm.chat(self.system_prompt, self.memory.messages, self.tools.specs())
                self.log.log("llm_call", iteration=iteration, attempt=attempt + 1,
                             duration_ms=int((time.perf_counter() - t0) * 1000),
                             n_tool_calls=len(resp.tool_calls), usage=resp.usage)
                return resp
            except LLMError as e:
                last = e
                self.log.log("llm_error", iteration=iteration, attempt=attempt + 1, error=str(e)[:300],
                             duration_ms=int((time.perf_counter() - t0) * 1000))
                if attempt < self.llm_retries:
                    self._sleep(2 ** attempt)
        raise last  # type: ignore[misc]

    def _with_sources(self, text: str) -> str:
        """Ajoute la liste des sources effectivement citées ([n]) dans la réponse."""
        if not self.search or not self.search.registry:
            return text
        cited = sorted({int(n) for n in re.findall(r"\[(\d+)\]", text) if int(n) in self.search.registry})
        if not cited:
            return text
        lines = [f"[{n}] {self.search.registry[n].section} — {self.search.registry[n].url}" for n in cited]
        return text.rstrip() + "\n\nSources :\n" + "\n".join(lines)

    # ------------------------------------------------------------------ boucle principale
    def run(self, user_text: str) -> AgentResult:
        t_start = time.perf_counter()
        self.log.log("user_message", content=user_text[:500])

        g = check_user_input(user_text)
        if not g.allowed:
            self.log.log("guardrail", reason=g.reason, action="refus", duration_ms=0)
            self.log.log("final_answer", stopped_reason="guardrail", iterations=0, answer=g.message)
            return AgentResult(g.message, 0, [], "guardrail")

        self.memory.start_turn(user_text)
        result = AgentResult("")
        for iteration in range(1, self.max_iterations + 1):
            result.iterations = iteration
            try:
                resp = self._call_llm(iteration)
            except LLMError:
                result.answer, result.stopped_reason = FALLBACK_LLM_DOWN, "llm_error"
                self.memory.add({"role": "assistant", "content": result.answer})
                break

            if not resp.tool_calls:  # le LLM a décidé de répondre
                text = resp.text.strip() or "Je n'ai pas de réponse à proposer."
                self.memory.add({"role": "assistant", "content": text})  # jamais de message assistant vide
                result.answer = self._with_sources(text)
                break
            self.memory.add({"role": "assistant", "content": resp.text,
                             "tool_calls": [{"id": c.id, "name": c.name, "arguments": c.arguments} for c in resp.tool_calls]})

            for call in resp.tool_calls:
                tr = self.tools.execute(call.name, call.arguments)
                self.log.log("tool_call", iteration=iteration, tool=call.name, arguments=call.arguments,
                             status="ok" if tr.ok else "error", error_type=tr.error_type,
                             result=tr.content, duration_ms=tr.duration_ms)
                result.tool_calls.append({"tool": call.name, "arguments": call.arguments, "ok": tr.ok})
                self.memory.add({"role": "tool", "tool_call_id": call.id, "name": call.name,
                                 "content": tr.content, "is_error": not tr.ok})
        else:
            result.answer, result.stopped_reason = FALLBACK_MAX_ITER, "max_iterations"
            self.log.log("max_iterations", limit=self.max_iterations)
            # garde l'historique cohérent : le dernier message doit être de l'assistant
            self.memory.add({"role": "assistant", "content": result.answer})

        self.log.log("final_answer", stopped_reason=result.stopped_reason, iterations=result.iterations,
                     answer=result.answer, duration_ms=int((time.perf_counter() - t_start) * 1000))
        return result
