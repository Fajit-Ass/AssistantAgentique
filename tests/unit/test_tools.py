import pytest

from src.tools.builtin import build_tools
from tests.conftest import FakeRetriever


@pytest.fixture
def reg(tickets):
    return build_tools(FakeRetriever(), tickets)[0]


GOOD = {"titre": "Erreur 422 sur /items", "description": "L'endpoint renvoie 422 pour un corps valide", "priorite": "haute"}


def test_creer_ticket_ok(reg, tickets):
    r = reg.execute("creer_ticket", GOOD)
    assert r.ok and "Ticket #1" in r.content
    t = tickets.get(1)
    assert t["statut"] == "ouvert" and t["priorite"] == "haute"


@pytest.mark.parametrize("patch,needle", [
    ({"priorite": "urgente"}, "priorite"),
    ({"titre": "abc"}, "titre"),
    ({"description": "court"}, "description"),
    ({"titre": "x" * 500}, "titre"),
])
def test_creer_ticket_rejects_invalid_arguments(reg, tickets, patch, needle):
    r = reg.execute("creer_ticket", {**GOOD, **patch})
    assert not r.ok and r.error_type == "validation" and needle in r.content
    assert tickets.list() == []  # rien n'a été écrit


def test_missing_argument(reg):
    r = reg.execute("creer_ticket", {"titre": "Titre valide"})
    assert not r.ok and "description" in r.content and "priorite" in r.content


def test_consulter_ticket(reg):
    reg.execute("creer_ticket", GOOD)
    assert "statut : ouvert" in reg.execute("consulter_ticket", {"ticket_id": 1}).content
    assert "1 ticket(s)" in reg.execute("consulter_ticket", {}).content
    assert "Aucun ticket" in reg.execute("consulter_ticket", {"statut": "ferme"}).content


def test_consulter_ticket_not_found_and_invalid_id(reg):
    r = reg.execute("consulter_ticket", {"ticket_id": 42})
    assert not r.ok and r.error_type == "not_found" and "introuvable" in r.content
    assert reg.execute("consulter_ticket", {"ticket_id": -3}).error_type == "validation"
    assert reg.execute("consulter_ticket", {"ticket_id": "abc"}).error_type == "validation"


def test_sql_injection_is_stored_as_plain_text(reg, tickets):
    reg.execute("creer_ticket", {**GOOD, "titre": "x'); DROP TABLE tickets;--"})
    assert tickets.get(1)["titre"].startswith("x')")
    assert len(tickets.list()) == 1


def test_unknown_tool_and_bad_json(reg):
    assert reg.execute("supprimer_tout", {}).error_type == "unknown_tool"
    assert reg.execute("creer_ticket", "{pas du json").error_type == "validation"
    assert reg.execute("creer_ticket", ["liste"]).error_type == "validation"


def test_search_tool_numbers_passages_and_handles_failure(tickets):
    reg, search = build_tools(FakeRetriever(), tickets)
    r = reg.execute("rechercher_documentation", {"question": "background tasks"})
    assert r.ok and r.content.startswith("[1]") and 1 in search.registry
    reg2, _ = build_tools(FakeRetriever(fail=True), tickets)
    r2 = reg2.execute("rechercher_documentation", {"question": "background tasks"})
    assert not r2.ok and "indisponible" in r2.content  # pas d'exception propagée
    assert reg.execute("rechercher_documentation", {"question": "  "}).error_type == "validation"
