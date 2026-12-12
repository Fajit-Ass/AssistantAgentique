"""Configuration centralisée (variables d'environnement / fichier .env)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    llm_provider: str = os.getenv("LLM_PROVIDER", "anthropic")
    llm_model: str = os.getenv("LLM_MODEL", "claude-sonnet-5-5")
    embedding_model: str = os.getenv("EMBEDDING_MODEL", "st:intfloat/multilingual-e5-small")
    chunk_size: int = int(os.getenv("CHUNK_SIZE", "1000"))
    chunk_overlap: int = int(os.getenv("CHUNK_OVERLAP", "150"))
    top_k: int = int(os.getenv("TOP_K", "5"))
    max_iterations: int = int(os.getenv("AGENT_MAX_ITERATIONS", "6"))
    memory_max_turns: int = int(os.getenv("MEMORY_MAX_TURNS", "10"))

    corpus_dir: Path = ROOT / "data" / "corpus"
    index_dir: Path = ROOT / "data" / "index"
    tickets_db: Path = Path(os.getenv("TICKETS_DB", ROOT / "data" / "tickets.db"))
    logs_dir: Path = ROOT / "logs"
    prompts_dir: Path = ROOT / "prompts"
    eval_dir: Path = ROOT / "data" / "eval"


def get_settings() -> Settings:
    return Settings()
