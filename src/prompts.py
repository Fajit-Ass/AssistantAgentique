"""Chargement des prompts versionnés du dossier prompts/ (convention <nom>.v<N>.md)."""
from __future__ import annotations

import re
from pathlib import Path

from src.config import get_settings


def available_versions(name: str, prompts_dir: Path | None = None) -> list[int]:
    d = Path(prompts_dir or get_settings().prompts_dir)
    versions = []
    for p in d.glob(f"{name}.v*.md"):
        m = re.fullmatch(rf"{re.escape(name)}\.v(\d+)\.md", p.name)
        if m:
            versions.append(int(m.group(1)))
    return sorted(versions)


def load_prompt(name: str, version: int | None = None, prompts_dir: Path | None = None) -> str:
    d = Path(prompts_dir or get_settings().prompts_dir)
    versions = available_versions(name, d)
    if not versions:
        raise FileNotFoundError(f"Aucun prompt '{name}' dans {d}")
    v = version if version is not None else versions[-1]
    if v not in versions:
        raise FileNotFoundError(f"Prompt '{name}' version {v} introuvable (disponibles : {versions})")
    return (d / f"{name}.v{v}.md").read_text(encoding="utf-8").strip()
