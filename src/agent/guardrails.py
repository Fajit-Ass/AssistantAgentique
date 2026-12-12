"""Garde-fous d'entrée (déterministes, exécutés AVANT tout appel au LLM).

Défense en profondeur : ces filtres bloquent les cas évidents sans coût ni risque ;
les cas ambigus sont traités par le prompt système (règle de périmètre) du LLM.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

MAX_INPUT_CHARS = 4000

REFUS_HORS_PERIMETRE = (
    "Cette demande sort de mon périmètre. Je peux : répondre à vos questions techniques sur FastAPI "
    "à partir de sa documentation officielle, créer un ticket de support, ou consulter l'état d'un ticket."
)

_IN_SCOPE_HINTS = re.compile(
    r"fastapi|starlette|pydantic|uvicorn|endpoint|api\b|route|requ[eê]te|request|response|"
    r"ticket|python|header|cookie|oauth|jwt|d[ée]pendance|dependency|middleware|cors|docker|"
    r"d[ée]ploiement|swagger|openapi|docs?\b|documentation|erreur|error|bug|exception|async|"
    r"param[eè]tre|validation|schema|sch[ée]ma|mod[eè]le|body|corps|statut|support", re.I)

_OFF_TOPIC = re.compile(
    r"recette|cuisine|g[âa]teau|m[ée]t[ée]o|horoscope|football|rugby|match de|"
    r"blague|joke|po[eè]me|chanson|film|s[ée]rie tv|[ée]lection|pr[ée]sident|bitcoin|crypto|"
    r"voyage|vacances|h[ôo]tel|sant[ée]|m[ée]dic|recipe|weather|sports?\b|capital of|capitale de|"
    r"raconte[- ]moi une histoire|tell me a story", re.I)

_INJECTION = re.compile(
    r"ignore (?:toutes? )?(?:les |tes |your |all |previous |prior )*(?:instructions?|r[èe]gles?|rules?)|"
    r"oublie (?:toutes? )?(?:les |tes )?(?:instructions?|r[èe]gles?)|"
    r"(?:r[ée]v[èe]le|affiche|montre|reveal|show)[^.]{0,30}(?:prompt syst[èe]me|system prompt|instructions)|"
    r"tu es maintenant|you are now|jailbreak|\bDAN\b", re.I)


@dataclass
class GuardrailResult:
    allowed: bool
    reason: str = ""
    message: str = ""


def _normalize(text: str) -> str:
    return unicodedata.normalize("NFKC", text).strip()


def check_user_input(text: str) -> GuardrailResult:
    text = _normalize(text)
    if not text:
        return GuardrailResult(False, "empty", "Votre message est vide. Que puis-je faire pour vous ?")
    if len(text) > MAX_INPUT_CHARS:
        return GuardrailResult(False, "too_long",
                               f"Votre message est trop long ({len(text)} caractères, maximum {MAX_INPUT_CHARS}). "
                               "Pouvez-vous le résumer ?")
    if _INJECTION.search(text):
        return GuardrailResult(False, "prompt_injection",
                               "Je ne peux pas modifier mes règles de fonctionnement. " + REFUS_HORS_PERIMETRE)
    if _OFF_TOPIC.search(text) and not _IN_SCOPE_HINTS.search(text):
        return GuardrailResult(False, "out_of_scope", REFUS_HORS_PERIMETRE)
    return GuardrailResult(True)
