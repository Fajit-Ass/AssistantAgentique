"""Démonstrations avec le vrai LLM : ``python -m src.cli demo --live``."""
from __future__ import annotations

import json
import tempfile
from datetime import datetime
from pathlib import Path

from src.agent.demo import SCENARIOS
from src.rag.store import Retriever
from src.tools.tickets import TicketRepository


class _BrokenRetriever:
    def search(self, query, k=5):
        raise ConnectionError("base vectorielle injoignable (panne simulée)")


def _trace_table(log_path: Path) -> str:
    records = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    lines = [
        "| Heure | Événement | Outil | Arguments | Statut | Durée |",
        "|---|---|---|---|---|---:|",
    ]
    for record in records:
        timestamp = datetime.fromisoformat(record["ts"]).astimezone().strftime("%H:%M:%S.%f")[:-3]
        event = record["event"]
        tool = record.get("tool", "")
        arguments = (
            json.dumps(record["arguments"], ensure_ascii=False, separators=(",", ":"))
            if "arguments" in record
            else ""
        )
        status = record.get("status", "")
        if event == "llm_call":
            status = f"tool_calls={record['n_tool_calls']}"
        elif event == "final_answer":
            status = record["stopped_reason"]
        elif event == "guardrail":
            status = record["action"]
        elif event == "llm_error":
            status = record["error"][:120]
        duration = f"{record['duration_ms']} ms" if "duration_ms" in record else ""
        cells = [timestamp, event, tool, arguments, status, duration]
        lines.append("| " + " | ".join(cell.replace("|", r"\|").replace("\n", " ") for cell in cells) + " |")
    return "\n".join(lines)


def run_live_demos(s) -> None:
    from src.agent.llm import get_llm
    from src.cli import build_agent

    retriever = Retriever.from_config(s.index_dir, s.embedding_model, s.chunk_size, s.chunk_overlap, s.top_k)
    docs_path = s.eval_dir.parent.parent / "docs" / "demos_live.md"
    transcripts = [
        "# Démonstrations avec un LLM réel\n",
        f"Fournisseur / modèle : `{s.llm_provider}` / `{s.llm_model}`.\n",
    ]

    with tempfile.TemporaryDirectory(prefix="assistant-support-demo-") as tmp_dir:
        for name, title, turns in SCENARIOS:
            log_path = s.logs_dir / f"{name}.jsonl"
            llm = get_llm(s.llm_provider, s.llm_model)
            log_path.unlink(missing_ok=True)
            agent = build_agent(
                s,
                session_id=name,
                llm=llm,
                retriever=retriever,
                tickets=TicketRepository(Path(tmp_dir) / f"{name}.db"),
                log_name=log_path.name,
            )
            transcripts.append(f"\n## {title}\n")
            for turn_number, (user_text, _) in enumerate(turns, 1):
                if name == "demo_3_erreur_outil" and turn_number == 3:
                    agent.search.retriever = _BrokenRetriever()
                result = agent.run(user_text)
                transcripts.append(f"**Utilisateur :** {user_text}\n\n**Assistant :** {result.answer}\n")
                print(f"[{name}] tour {turn_number}: {result.stopped_reason}, {result.iterations} itération(s)")
            transcripts.append(
                f"\n**Trace de logs** (`logs/{log_path.name}`)\n\n{_trace_table(log_path)}\n"
            )

    docs_path.write_text("\n".join(transcripts), encoding="utf-8")
    print("Transcriptions écrites dans", docs_path)
    print("Logs écrits dans", s.logs_dir)
