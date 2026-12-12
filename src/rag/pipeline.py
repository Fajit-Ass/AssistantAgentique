"""Pipeline RAG complet : question -> recherche des k passages -> génération -> citations."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from src.agent.llm import LLMClient
from src.prompts import load_prompt
from src.rag.store import Passage, Retriever

REFUSAL_MARKER = "je ne trouve pas cette information"


def format_context(passages: list[Passage]) -> str:
    return "\n\n".join(f"[{i}] (source : {p.url} — {p.section})\n{p.text}" for i, p in enumerate(passages, 1))


@dataclass
class RagAnswer:
    question: str
    answer: str
    passages: list[Passage]
    cited: list[int] = field(default_factory=list)      # numéros [n] réellement cités et valides
    invalid_citations: list[int] = field(default_factory=list)
    refused: bool = False

    def sources(self) -> list[Passage]:
        return [self.passages[n - 1] for n in self.cited]

    def render(self) -> str:
        if not self.cited:
            return self.answer
        return self.answer.rstrip() + "\n\nSources :\n" + "\n".join(
            f"[{n}] {self.passages[n - 1].section} — {self.passages[n - 1].url}" for n in self.cited)


class RagPipeline:
    def __init__(self, retriever: Retriever, llm: LLMClient, k: int = 5,
                 system_version: int | None = None, generation_version: int | None = None):
        self.retriever, self.llm, self.k = retriever, llm, k
        self.system = load_prompt("rag_system", system_version)
        self.template = load_prompt("rag_generation", generation_version)

    def answer(self, question: str, passages: list[Passage] | None = None) -> RagAnswer:
        passages = passages if passages is not None else self.retriever.search(question, self.k)
        prompt = self.template.format(contexte=format_context(passages), question=question)
        resp = self.llm.chat(self.system, [{"role": "user", "content": prompt}], None, max_tokens=700)
        text = resp.text.strip()
        nums = [int(n) for n in re.findall(r"\[(\d+)\]", text)]
        valid = sorted({n for n in nums if 1 <= n <= len(passages)})
        invalid = sorted({n for n in nums if not 1 <= n <= len(passages)})
        return RagAnswer(question, text, passages, valid, invalid, REFUSAL_MARKER in text.lower())
