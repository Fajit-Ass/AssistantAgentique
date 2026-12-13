import json

from src.agent.agent import FALLBACK_LLM_DOWN, FALLBACK_MAX_ITER
from src.agent.llm import LLMError, LLMResponse, ScriptedLLM, ToolCall


def call(name, **args):
    return LLMResponse("", [ToolCall(f"id_{name}", name, args)])


def events(agent):
    return [json.loads(line) for line in agent.log.path.read_text(encoding="utf-8").splitlines()]


def test_search_then_answer_with_sources(make_agent):
    llm = ScriptedLLM([call("rechercher_documentation", question="background tasks"),
                       LLMResponse("Utilisez `BackgroundTasks.add_task()` [1].")])
    agent = make_agent(llm)
    res = agent.run("Comment lancer une tâche en arrière-plan avec FastAPI ?")
    assert res.stopped_reason == "answer" and res.iterations == 2
    assert "Sources :" in res.answer and "background-tasks" in res.answer
    tool_events = [e for e in events(agent) if e["event"] == "tool_call"]
    assert tool_events[0]["tool"] == "rechercher_documentation" and "duration_ms" in tool_events[0]


def test_invented_citation_is_not_listed_as_source(make_agent):
    llm = ScriptedLLM([call("rechercher_documentation", question="background tasks"), LLMResponse("Voir [1] et [7].")])
    res = make_agent(llm).run("Question FastAPI sur les tâches ?")
    assert "[1]" in res.answer.split("Sources :")[1] and "[7]" not in res.answer.split("Sources :")[1]


def test_out_of_scope_is_refused_without_calling_llm(make_agent):
    llm = ScriptedLLM([LLMResponse("ne doit pas être appelé")])
    agent = make_agent(llm)
    res = agent.run("Donne-moi une recette de crêpes")
    assert res.stopped_reason == "guardrail" and "périmètre" in res.answer and llm.calls == []
    assert any(e["event"] == "guardrail" for e in events(agent))


def test_validation_error_is_fed_back_and_agent_recovers(make_agent, tickets):
    bad = call("creer_ticket", titre="Erreur 422", description="Description suffisante ici", priorite="urgente")
    good = call("creer_ticket", titre="Erreur 422", description="Description suffisante ici", priorite="haute")
    llm = ScriptedLLM([bad, good, LLMResponse("Ticket #1 créé.")])
    agent = make_agent(llm)
    res = agent.run("Crée un ticket pour l'erreur 422, priorité haute")
    assert res.stopped_reason == "answer" and tickets.get(1)["priorite"] == "haute"
    tool_events = [e for e in events(agent) if e["event"] == "tool_call"]
    assert [e["status"] for e in tool_events] == ["error", "ok"] and tool_events[0]["error_type"] == "validation"
    # le LLM a bien reçu l'erreur comme observation
    assert any(m["role"] == "tool" and m["is_error"] for m in llm.calls[1]["messages"])


def test_tool_crash_does_not_stop_agent(make_agent):
    from tests.conftest import FakeRetriever
    llm = ScriptedLLM([call("rechercher_documentation", question="cors"), LLMResponse("La recherche est indisponible.")])
    res = make_agent(llm, retriever=FakeRetriever(fail=True)).run("Comment activer CORS dans FastAPI ?")
    assert res.stopped_reason == "answer" and "indisponible" in res.answer


def test_iteration_limit(make_agent):
    llm = ScriptedLLM([call("consulter_ticket")] * 10)
    agent = make_agent(llm, max_iterations=3)
    res = agent.run("Liste les tickets s'il te plaît")
    assert res.stopped_reason == "max_iterations" and res.iterations == 3 and res.answer == FALLBACK_MAX_ITER
    assert len(llm.calls) == 3


def test_llm_failure_is_retried_then_handled(make_agent):
    llm = ScriptedLLM([LLMError("429"), LLMError("429"), LLMResponse("Réponse après reprise.")])
    res = make_agent(llm).run("Comment tester une API FastAPI ?")
    assert res.answer == "Réponse après reprise."
    llm2 = ScriptedLLM([LLMError("500")] * 3)
    res2 = make_agent(llm2).run("Comment tester une API FastAPI ?")
    assert res2.stopped_reason == "llm_error" and res2.answer == FALLBACK_LLM_DOWN


def test_memory_is_kept_across_turns(make_agent):
    llm = ScriptedLLM([LLMResponse("Bonjour Yanis."), LLMResponse("Vous vous appelez Yanis.")])
    agent = make_agent(llm)
    agent.run("Bonjour, je m'appelle Yanis, j'ai une question sur FastAPI")
    agent.run("Quel est mon prénom ? (question sur FastAPI)")
    roles = [m["role"] for m in llm.calls[1]["messages"]]
    assert roles == ["user", "assistant", "user"]
    assert "Yanis" in llm.calls[1]["messages"][0]["content"]


def test_empty_llm_answer_is_replaced_and_memory_stays_valid(make_agent):
    llm = ScriptedLLM([LLMResponse(""), LLMResponse("ok")])
    agent = make_agent(llm)
    res = agent.run("Question FastAPI sur les routes ?")
    assert res.answer and agent.memory.messages[-1]["content"]  # pas de message assistant vide dans l'historique
