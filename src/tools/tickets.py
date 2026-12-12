"""Persistance des tickets de support (SQLite locale)."""
from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

PRIORITES = ("basse", "normale", "haute", "critique")
STATUTS = ("ouvert", "en_cours", "resolu", "ferme")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    titre TEXT NOT NULL,
    description TEXT NOT NULL,
    priorite TEXT NOT NULL CHECK (priorite IN ('basse','normale','haute','critique')),
    statut TEXT NOT NULL DEFAULT 'ouvert' CHECK (statut IN ('ouvert','en_cours','resolu','ferme')),
    cree_le TEXT NOT NULL,
    modifie_le TEXT NOT NULL
)
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class TicketRepository:
    def __init__(self, db_path: Path | str):
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._memory_conn = sqlite3.connect(":memory:") if self.db_path == ":memory:" else None
        with closing(self._connect()) as c, c:
            c.execute(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        conn = self._memory_conn or sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return _NoClose(conn) if self._memory_conn else conn

    def create(self, titre: str, description: str, priorite: str) -> dict:
        now = _now()
        with closing(self._connect()) as c, c:  # requêtes paramétrées : pas d'injection SQL
            cur = c.execute(
                "INSERT INTO tickets (titre, description, priorite, statut, cree_le, modifie_le) "
                "VALUES (?, ?, ?, 'ouvert', ?, ?)", (titre, description, priorite, now, now))
            ticket_id = cur.lastrowid
        return self.get(ticket_id)  # type: ignore[return-value]

    def get(self, ticket_id: int) -> dict | None:
        with closing(self._connect()) as c:
            row = c.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
        return dict(row) if row else None

    def list(self, statut: str | None = None, limit: int = 20) -> list[dict]:
        sql, params = "SELECT * FROM tickets", []
        if statut:
            sql += " WHERE statut = ?"
            params.append(statut)
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(limit)
        with closing(self._connect()) as c:
            return [dict(r) for r in c.execute(sql, params).fetchall()]

    def update_status(self, ticket_id: int, statut: str) -> dict | None:
        if statut not in STATUTS:
            raise ValueError(f"Statut invalide : {statut!r} (valeurs : {', '.join(STATUTS)})")
        with closing(self._connect()) as c, c:
            c.execute("UPDATE tickets SET statut = ?, modifie_le = ? WHERE id = ?", (statut, _now(), ticket_id))
        return self.get(ticket_id)


class _NoClose:
    """Empêche `closing()` de fermer la connexion partagée en mode :memory: (tests)."""

    def __init__(self, conn): self._c = conn
    def __getattr__(self, n): return getattr(self._c, n)
    def __enter__(self): return self._c.__enter__()
    def __exit__(self, *a): return self._c.__exit__(*a)
    def close(self): pass
