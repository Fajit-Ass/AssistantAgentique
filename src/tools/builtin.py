"""Les trois outils de l'agent : rechercher_documentation, creer_ticket, consulter_ticket."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

from src.rag.store import Passage, Retriever
from src.tools.registry import Tool, ToolError, ToolRegistry
from src.tools.tickets import PRIORITES, STATUTS, TicketRepository


# ----------------------------------------------------------------- schémas d'arguments
class RechercherArgs(BaseModel):
    question: str = Field(min_length=3, max_length=500,
                          description="Requête de recherche, de préférence en anglais, avec les termes techniques FastAPI précis.")
    k: int = Field(default=5, ge=1, le=10, description="Nombre de passages à retourner (1 à 10).")

    @field_validator("question")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 3:
            raise ValueError("la question est vide")
        return v


class CreerTicketArgs(BaseModel):
    titre: str = Field(min_length=5, max_length=120, description="Titre court et explicite du ticket (5 à 120 caractères).")
    description: str = Field(min_length=10, max_length=2000, description="Description détaillée du problème (10 à 2000 caractères).")
    priorite: Literal["basse", "normale", "haute", "critique"] = Field(description="Priorité : basse, normale, haute ou critique.")

    @field_validator("titre", "description")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()


class ConsulterTicketArgs(BaseModel):
    ticket_id: Optional[int] = Field(default=None, ge=1, description="Numéro du ticket à consulter. Omettre pour lister les tickets.")
    statut: Optional[Literal["ouvert", "en_cours", "resolu", "ferme"]] = Field(
        default=None, description="Filtre de statut pour la liste des tickets (ignoré si ticket_id est fourni).")


# ----------------------------------------------------------------- implémentations
class DocumentationSearch:
    """Outil de recherche : mémorise les passages numérotés pour citer les sources."""

    def __init__(self, retriever: Retriever):
        self.retriever = retriever
        self.registry: dict[int, Passage] = {}  # numéro de citation -> passage (unique sur la session)
        self._n = 0

    def __call__(self, args: RechercherArgs) -> str:
        try:
            passages = self.retriever.search(args.question, args.k)
        except Exception as e:  # noqa: BLE001
            raise ToolError(f"La base documentaire est indisponible ({type(e).__name__}: {e}).", "tool_error") from e
        if not passages:
            return "Aucun passage trouvé."
        lines = []
        for p in passages:
            self._n += 1
            self.registry[self._n] = p
            lines.append(f"[{self._n}] {p.section} (pertinence {p.score:.2f}) — {p.url}\n{p.text}")
        return "\n\n".join(lines)


def _fmt_ticket(t: dict) -> str:
    return (f"Ticket #{t['id']} | statut : {t['statut']} | priorité : {t['priorite']}\n"
            f"Titre : {t['titre']}\nDescription : {t['description']}\nCréé le {t['cree_le']} — modifié le {t['modifie_le']}")


def build_tools(retriever: Retriever, tickets: TicketRepository) -> tuple[ToolRegistry, DocumentationSearch]:
    search = DocumentationSearch(retriever)

    def creer(a: CreerTicketArgs) -> str:
        t = tickets.create(a.titre, a.description, a.priorite)
        return "Ticket créé.\n" + _fmt_ticket(t)

    def consulter(a: ConsulterTicketArgs) -> str:
        if a.ticket_id is not None:
            t = tickets.get(a.ticket_id)
            if t is None:
                raise ToolError(f"Ticket #{a.ticket_id} introuvable.", "not_found")
            return _fmt_ticket(t)
        rows = tickets.list(a.statut)
        if not rows:
            return "Aucun ticket" + (f" avec le statut « {a.statut} »." if a.statut else ".")
        return f"{len(rows)} ticket(s) :\n" + "\n".join(
            f"#{t['id']} [{t['statut']}] ({t['priorite']}) {t['titre']}" for t in rows)

    tools = [
        Tool("rechercher_documentation",
             "Recherche dans la documentation officielle de FastAPI les passages les plus pertinents pour une "
             "question technique. À appeler avant toute réponse technique.", RechercherArgs, search),
        Tool("creer_ticket",
             "Crée un ticket de support (titre, description, priorité). Le statut initial est « ouvert ».",
             CreerTicketArgs, creer),
        Tool("consulter_ticket",
             "Consulte l'état d'un ticket par son numéro, ou liste les tickets (filtre optionnel par statut).",
             ConsulterTicketArgs, consulter),
    ]
    return ToolRegistry(tools), search
