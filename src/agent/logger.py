"""Journalisation structurée (JSON Lines) : une ligne par étape de l'agent.

Champs communs : ts, session_id, seq, event. Selon l'événement : iteration, tool, arguments,
status, result, duration_ms, error_type, usage…
Fichier : logs/session_<AAAAMMJJ-HHMMSS>_<id>.jsonl
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

MAX_RESULT_CHARS = 600


class JsonlLogger:
    def __init__(self, logs_dir: Path | str, session_id: str, filename: str | None = None):
        self.session_id = session_id
        self.seq = 0
        d = Path(logs_dir)
        d.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        self.path = d / (filename or f"session_{stamp}_{session_id}.jsonl")

    def log(self, event: str, **fields) -> dict:
        self.seq += 1
        rec = {"ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
               "session_id": self.session_id, "seq": self.seq, "event": event, **fields}
        if isinstance(rec.get("result"), str) and len(rec["result"]) > MAX_RESULT_CHARS:
            rec["result"] = rec["result"][:MAX_RESULT_CHARS] + f"… [tronqué, {len(rec['result'])} caractères]"
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return rec
