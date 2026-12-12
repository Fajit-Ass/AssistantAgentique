"""Tests d'intégration : vrai corpus, vraie base vectorielle (embeddings lexicaux hors-ligne), vraie base SQLite,
LLM remplacé par un ScriptedLLM déterministe."""
import json

import pytest

from src.agent.agent import Agent
from src.agent.llm import LLMResponse, ScriptedLLM, ToolCall
from src.agent.logger import JsonlLogger
from src.config import get_settings
from src.ingestion.build_index import build_index
from src.rag.pipeline import RagPipeline
from src.rag.store import Retriever
from src.tools.builtin import build_tools
from src.tools.tickets import TicketRepository


@pytest.fixture(scope="module")
def retriever(tmp_path_factory):
    idx = tmp_path_factory.mktemp("index")
    info = build_index("lexical", 1000, 150, index_dir=idx)
    assert info["documents"] >= 30  # exigence du sujet : corpus d'au moins 30 pages
    return Retriever.from_config(idx, "lexical", 1000, 150, k=5)


def test_corpus_has_at_least_30_pages():
    assert len(list(get_settings().corpus_dir.glob("*.md"))) >= 30


def test_search_returns_relevant_cited_passages(retriever):
    res = retriever.search("How to add CORSMiddleware and allow_origins?", 3)
    assert res and res[0].source == "tutorial__cors.md"
    assert res[0].url.startswith("https://fastapi.tiangolo.com/") and 0 < res[0].score <= 1


def test_rag_pipeline_answers_with_valid_citations_and_detects_refusal(retriever):
    ok = RagPipeline(retriever, ScriptedLLM([LLMResponse("Utilisez CORSMiddleware [1] et [9].")]), k=3).answer("cors ?")
    assert ok.cited == [1] and ok.invalid_citations == [9] and "Sources :" in ok.render() and not ok.refused
    no = RagPipeline(retriever, ScriptedLLM([LLMResponse("Je ne trouve pas cette information dans la documentation FastAPI fournie.")]), k=3).answer("rate limiting ?")
    assert no.refused and no.cited == [] and "Sources" not in no.render()


def test_full_agent_flow_with_real_tools_and_persistent_tickets(tmp_path, retriever):
    db = tmp_path / "tickets.db"
    llm = ScriptedLLM([
        LLMResponse("", [ToolCall("a", "rechercher_documentation", {"question": "CORSMiddleware allow_origins"})]),
        LLMResponse("Ajoutez `CORSMiddleware` [1]."),
        LLMResponse("", [ToolCall("b", "creer_ticket", {"titre": "Question CORS en production", "description": "Besoin d'aide pour configurer CORS en production.", "priorite": "normale"})]),
        LLMResponse("Ticket créé."),
    ])
    registry, search = build_tools(retriever, TicketRepository(db))
    agent = Agent(llm, registry, search, logger=JsonlLogger(tmp_path / "logs", "it", "it.jsonl"), max_iterations=4)
    r1 = agent.run("Comment configurer CORS dans FastAPI ?")
    assert "cors" in r1.answer.lower() and "tutorial/cors" in r1.answer
    agent.run("Crée un ticket pour mon problème de CORS, priorité normale")
    # persistance : une nouvelle connexion retrouve le ticket
    assert TicketRepository(db).get(1)["statut"] == "ouvert"
    log = [json.loads(line) for line in (tmp_path / "logs" / "it.jsonl").read_text(encoding="utf-8").splitlines()]
    tools_called = [e["tool"] for e in log if e["event"] == "tool_call"]
    assert tools_called == ["rechercher_documentation", "creer_ticket"]
    assert all({"arguments", "result", "duration_ms", "status"} <= set(e) for e in log if e["event"] == "tool_call")
