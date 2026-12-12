import pytest

from src.agent.agent import Agent
from src.agent.logger import JsonlLogger
from src.tools.builtin import build_tools
from src.tools.tickets import TicketRepository


class FakeRetriever:
    """Retriever factice (pas d'index nécessaire pour les tests unitaires)."""
    def __init__(self, passages=None, fail=False):
        from src.rag.store import Passage
        self.passages = passages if passages is not None else [
            Passage("p1", "[Background Tasks]\nUse BackgroundTasks.add_task()", "tutorial__background-tasks.md",
                    "Background Tasks", "Background Tasks", "https://fastapi.tiangolo.com/tutorial/background-tasks/", 0.9)]
        self.fail = fail

    def search(self, query, k=5):
        if self.fail:
            raise RuntimeError("index corrompu")
        return self.passages[:k]


@pytest.fixture
def tickets():
    return TicketRepository(":memory:")


@pytest.fixture
def make_agent(tmp_path, tickets):
    def _make(llm, retriever=None, max_iterations=4, **kw):
        registry, search = build_tools(retriever or FakeRetriever(), tickets)
        logger = JsonlLogger(tmp_path / "logs", "test", "t.jsonl")
        return Agent(llm, registry, search, logger=logger, max_iterations=max_iterations, sleep=lambda s: None, **kw)
    return _make
