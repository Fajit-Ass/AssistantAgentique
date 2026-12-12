"""Découpage du corpus Markdown en passages (chunks).

Stratégie retenue (justifiée dans docs/architecture.md et docs/evaluation.md) :
1. Découpage *structurel* : le Markdown est d'abord coupé par titres (#, ##, ###, ####)
   afin qu'un passage ne mélange jamais deux sujets.
2. Dans chaque section, le texte est découpé en « unités » (paragraphes, listes, blocs de
   code) qu'on ne sépare pas : un bloc de code reste intact tant qu'il tient dans un chunk.
3. Les unités sont regroupées jusqu'à `chunk_size` caractères, avec un recouvrement de
   `overlap` caractères (en unités entières) entre chunks consécutifs d'une même section.
4. Chaque chunk est préfixé par « [Titre de page › Section] » : ce contexte améliore
   fortement les embeddings (un paragraphe isolé comme « Il fonctionne aussi pour… » est
   incompréhensible sans son titre).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

DOC_BASE_URL = "https://fastapi.tiangolo.com/"

_HEADING_RE = re.compile(r"^(#{1,4})\s+(.*?)\s*(?:\{\s*#[\w\-]+\s*\})?\s*$")
_ANCHOR_RE = re.compile(r"\s*\{\s*#[\w\-]+\s*\}")
_DFN_RE = re.compile(r"<dfn[^>]*>(.*?)</dfn>", re.DOTALL)
_TAG_RE = re.compile(r"</?(?:dfn|abbr|sup|sub|br|img|a)[^>]*>")
_ADMON_RE = re.compile(r"^///\s*(\w+)(?:\s*\|\s*(.*))?$")
_TAB_RE = re.compile(r"^////\s*tab\s*\|\s*(.*)$")


@dataclass(frozen=True)
class Chunk:
    id: str
    text: str
    source: str       # nom du fichier du corpus, ex. tutorial__query-params.md
    title: str        # titre de la page
    section: str      # chemin de titres, ex. "Query Parameters › Defaults"
    url: str          # URL de la page officielle
    chunk_index: int


def page_url(source: str) -> str:
    page = source.removesuffix(".md").replace("__", "/")
    if page.endswith("/index"):
        page = page[: -len("index")]
    return DOC_BASE_URL + page + ("/" if not page.endswith("/") else "")


def clean_markdown(md: str) -> str:
    """Nettoie la syntaxe propre à MkDocs sans toucher au contenu des blocs de code."""
    out: list[str] = []
    in_code = False
    for line in md.splitlines():
        if line.lstrip().startswith("```"):
            in_code = not in_code
            out.append(line)
            continue
        if in_code:
            out.append(line)
            continue
        stripped = line.strip()
        if stripped in ("///", "////"):
            continue
        m = _TAB_RE.match(stripped)
        if m:
            out.append(f"Variante : {m.group(1)}")
            continue
        m = _ADMON_RE.match(stripped)
        if m:
            label = m.group(1).capitalize() + (f" ({m.group(2)})" if m.group(2) else "")
            out.append(f"{label} :")
            continue
        line = _ANCHOR_RE.sub("", line)
        line = _DFN_RE.sub(r"\1", line)
        line = _TAG_RE.sub("", line)
        out.append(line)
    return "\n".join(out)


def _split_sections(md: str) -> list[tuple[str, str]]:
    """Retourne [(chemin_de_titres, corps)] en respectant les blocs de code."""
    sections: list[tuple[str, str]] = []
    path: list[str] = []
    body: list[str] = []
    in_code = False

    def flush():
        text = "\n".join(body).strip()
        if text:
            sections.append((" › ".join(path), text))
        body.clear()

    for line in md.splitlines():
        if line.lstrip().startswith("```"):
            in_code = not in_code
        m = None if in_code else _HEADING_RE.match(line)
        if m:
            flush()
            level = len(m.group(1))
            path[:] = path[: level - 1] + [m.group(2).strip()]
        else:
            body.append(line)
    flush()
    return sections


def _split_long_line(lines: list[str], max_len: int) -> list[str]:
    """Coupe aux espaces toute ligne plus longue que max_len (long paragraphe sans retour à la ligne)."""
    out: list[str] = []
    for ln in lines:
        while len(ln) > max_len:
            cut = ln.rfind(" ", 0, max_len)
            cut = cut if cut > max_len // 2 else max_len
            out.append(ln[:cut].rstrip())
            ln = ln[cut:].lstrip()
        out.append(ln)
    return out


def _split_units(body: str, max_len: int) -> list[str]:
    """Paragraphes / blocs de code ; une unité trop longue est coupée par lignes."""
    units: list[str] = []
    cur: list[str] = []
    in_code = False
    for line in body.splitlines():
        if line.lstrip().startswith("```"):
            in_code = not in_code
            cur.append(line)
            if not in_code:  # fin de bloc de code => unité terminée
                units.append("\n".join(cur))
                cur = []
            continue
        if not in_code and not line.strip():
            if cur:
                units.append("\n".join(cur))
                cur = []
            continue
        cur.append(line)
    if cur:
        units.append("\n".join(cur))

    final: list[str] = []
    for u in units:
        if len(u) <= max_len:
            final.append(u)
            continue
        buf = ""
        for ln in _split_long_line(u.splitlines(), max_len):
            if buf and len(buf) + len(ln) + 1 > max_len:
                final.append(buf)
                buf = ln
            else:
                buf = f"{buf}\n{ln}" if buf else ln
        if buf:
            final.append(buf)
    return final


def _pack(units: list[str], chunk_size: int, overlap: int) -> list[str]:
    chunks: list[str] = []
    cur: list[str] = []
    cur_len = 0
    for u in units:
        add = len(u) + 2
        if cur and cur_len + add > chunk_size:
            chunks.append("\n\n".join(cur))
            # recouvrement : on garde les dernières unités dans la limite de `overlap`
            keep: list[str] = []
            kept = 0
            for prev in reversed(cur):
                if kept + len(prev) + 2 > overlap:
                    break
                keep.insert(0, prev)
                kept += len(prev) + 2
            cur, cur_len = keep, kept
        cur.append(u)
        cur_len += add
    if cur:
        tail = "\n\n".join(cur)
        # évite un dernier chunk uniquement composé du recouvrement
        if not chunks or tail != chunks[-1][-len(tail):]:
            chunks.append(tail)
    return chunks


def chunk_document(source: str, raw_md: str, chunk_size: int = 1000, overlap: int = 150) -> list[Chunk]:
    if overlap >= chunk_size:
        raise ValueError("overlap doit être strictement inférieur à chunk_size")
    md = clean_markdown(raw_md)
    first = next((ln for ln in md.splitlines() if ln.startswith("# ")), "# " + source)
    title = _ANCHOR_RE.sub("", first[2:]).strip()
    url = page_url(source)
    chunks: list[Chunk] = []
    for section, body in _split_sections(md):
        header = f"[{section or title}]"
        budget = max(200, chunk_size - len(header) - 1)
        for piece in _pack(_split_units(body, budget), budget, min(overlap, budget // 2)):
            if len(piece.strip()) < 40:
                continue
            idx = len(chunks)
            chunks.append(
                Chunk(
                    id=f"{source.removesuffix('.md')}::{idx}",
                    text=f"{header}\n{piece}",
                    source=source,
                    title=title,
                    section=section or title,
                    url=url,
                    chunk_index=idx,
                )
            )
    return chunks


def chunk_corpus(corpus_dir: Path, chunk_size: int = 1000, overlap: int = 150) -> list[Chunk]:
    chunks: list[Chunk] = []
    for path in sorted(Path(corpus_dir).glob("*.md")):
        chunks.extend(chunk_document(path.name, path.read_text(encoding="utf-8"), chunk_size, overlap))
    return chunks
