"""Mémoire de conversation (durée d'une session), bornée en nombre de tours."""
from __future__ import annotations


class ConversationMemory:
    """Conserve l'historique des messages. Un « tour » commence à chaque message utilisateur
    et inclut les appels/résultats d'outils qui suivent ; on ne coupe jamais au milieu d'un tour
    (sinon un `tool_result` se retrouverait sans son `tool_use`, ce que les API refusent)."""

    def __init__(self, max_turns: int = 10):
        self.max_turns = max_turns
        self.messages: list[dict] = []

    def add(self, message: dict) -> None:
        self.messages.append(message)

    def start_turn(self, user_text: str) -> None:
        self.messages.append({"role": "user", "content": user_text})
        self._trim()

    def _trim(self) -> None:
        user_idx = [i for i, m in enumerate(self.messages) if m["role"] == "user"]
        if len(user_idx) > self.max_turns:
            self.messages = self.messages[user_idx[-self.max_turns]:]

    def __len__(self) -> int:
        return len(self.messages)
