"""Interface en ligne de commande.

  python -m src.cli fetch                      # télécharge le corpus FastAPI
  python -m src.cli ingest [--embedding ...]   # construit l'index vectoriel
  python -m src.cli search "question"          # recherche documentaire seule (sans LLM)
  python -m src.cli ask "question"             # RAG simple (recherche + LLM + sources)
  python -m src.cli chat                       # agent conversationnel (tool calling, mémoire)
  python -m src.cli tickets [--statut ouvert] [--set ID STATUT]
  python -m src.cli demo --offline             # rejoue les 3 démonstrations sans API (LLM scripté)
  python -m src.cli demo --live                # rejoue les 3 démonstrations avec le LLM configuré
"""
from __future__ import annotations

import argparse
import sys

from src.config import get_settings


def _retriever(s, k=None):
    from src.rag.store import Retriever
    return Retriever.from_config(s.index_dir, s.embedding_model, s.chunk_size, s.chunk_overlap, k or s.top_k)


def cmd_search(a, s):
    for i, p in enumerate(_retriever(s, a.k).search(a.question), 1):
        print(f"[{i}] score={p.score:.3f}  {p.section}\n    {p.url}\n    {p.text[:200].replace(chr(10), ' ')}…\n")


def cmd_ask(a, s):
    from src.agent.llm import get_llm
    from src.rag.pipeline import RagPipeline
    ans = RagPipeline(_retriever(s, a.k), get_llm(s.llm_provider, s.llm_model), a.k).answer(a.question)
    print(ans.render())


def build_agent(s, session_id=None, llm=None, retriever=None, tickets=None, log_name=None):
    from src.agent.agent import Agent
    from src.agent.llm import get_llm
    from src.agent.logger import JsonlLogger
    from src.tools.builtin import build_tools
    from src.tools.tickets import TicketRepository
    sid = session_id or Agent.new_session_id()
    registry, search = build_tools(retriever or _retriever(s), tickets or TicketRepository(s.tickets_db))
    return Agent(llm or get_llm(s.llm_provider, s.llm_model), registry, search,
                 logger=JsonlLogger(s.logs_dir, sid, log_name), max_iterations=s.max_iterations,
                 memory_max_turns=s.memory_max_turns)


def cmd_chat(a, s):
    agent = build_agent(s)
    print(f"Assistant Support (FastAPI) — session {agent.log.session_id} — logs : {agent.log.path}")
    print("Tapez 'exit' pour quitter.\n")
    while True:
        try:
            q = input("Vous > ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if q.lower() in {"exit", "quit", "q"}:
            break
        print(f"\nAssistant > {agent.run(q).answer}\n")


def cmd_tickets(a, s):
    from src.tools.tickets import TicketRepository
    repo = TicketRepository(s.tickets_db)
    if a.set:
        t = repo.update_status(int(a.set[0]), a.set[1])
        print("Ticket introuvable." if t is None else f"Ticket #{t['id']} -> {t['statut']}")
        return
    for t in repo.list(a.statut, 100):
        print(f"#{t['id']} [{t['statut']}] ({t['priorite']}) {t['titre']}")


def cmd_demo(a, s):
    if a.live:
        from src.agent.demo_live import run_live_demos
        run_live_demos(s)
    else:
        from src.agent.demo import run_offline_demos
        run_offline_demos(s)


def main(argv=None):
    s = get_settings()
    ap = argparse.ArgumentParser(prog="assistant-support", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("fetch")
    p = sub.add_parser("ingest"); p.add_argument("--embedding", default=s.embedding_model)
    p.add_argument("--chunk-size", type=int, default=s.chunk_size); p.add_argument("--overlap", type=int, default=s.chunk_overlap)
    p = sub.add_parser("search"); p.add_argument("question"); p.add_argument("-k", type=int, default=s.top_k)
    p = sub.add_parser("ask"); p.add_argument("question"); p.add_argument("-k", type=int, default=s.top_k)
    sub.add_parser("chat")
    p = sub.add_parser("tickets"); p.add_argument("--statut"); p.add_argument("--set", nargs=2, metavar=("ID", "STATUT"))
    p = sub.add_parser("demo")
    demo_mode = p.add_mutually_exclusive_group(required=True)
    demo_mode.add_argument("--offline", action="store_true")
    demo_mode.add_argument("--live", action="store_true")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "fetch":
            from src.ingestion.fetch_corpus import main as fetch; return fetch()
        if a.cmd == "ingest":
            from src.ingestion.build_index import build_index
            print(build_index(a.embedding, a.chunk_size, a.overlap)); return 0
        {"search": cmd_search, "ask": cmd_ask, "chat": cmd_chat, "tickets": cmd_tickets, "demo": cmd_demo}[a.cmd](a, s)
    except FileNotFoundError as e:
        print(f"Erreur : {e}", file=sys.stderr); return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
