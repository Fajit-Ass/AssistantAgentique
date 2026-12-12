"""Téléchargement du corpus : documentation officielle de FastAPI.

Source : https://github.com/fastapi/fastapi (dossier docs/en/docs, licence MIT).
Les pages Markdown de la section « Tutorial - User Guide » sont téléchargées.
Les références de code `{* ../../docs_src/xxx.py hl[..] *}` utilisées par la doc
sont résolues en blocs de code (sinon les exemples seraient perdus).

Usage : python -m src.ingestion.fetch_corpus
"""
from __future__ import annotations

import re
import sys
from concurrent.futures import ThreadPoolExecutor

import requests

from src.config import get_settings

RAW = "https://raw.githubusercontent.com/fastapi/fastapi/master"
DOCS = f"{RAW}/docs/en/docs"

PAGES = [
    "tutorial/first-steps", "tutorial/path-params", "tutorial/query-params",
    "tutorial/body", "tutorial/query-params-str-validations",
    "tutorial/path-params-numeric-validations", "tutorial/query-param-models",
    "tutorial/body-multiple-params", "tutorial/body-fields", "tutorial/body-nested-models",
    "tutorial/schema-extra-example", "tutorial/extra-data-types", "tutorial/cookie-params",
    "tutorial/header-params", "tutorial/cookie-param-models", "tutorial/header-param-models",
    "tutorial/response-model", "tutorial/extra-models", "tutorial/response-status-code",
    "tutorial/request-forms", "tutorial/request-form-models", "tutorial/request-files",
    "tutorial/request-forms-and-files", "tutorial/handling-errors",
    "tutorial/path-operation-configuration", "tutorial/encoder", "tutorial/body-updates",
    "tutorial/dependencies/index", "tutorial/dependencies/classes-as-dependencies",
    "tutorial/dependencies/sub-dependencies",
    "tutorial/dependencies/dependencies-in-path-operation-decorators",
    "tutorial/dependencies/global-dependencies", "tutorial/dependencies/dependencies-with-yield",
    "tutorial/security/index", "tutorial/security/first-steps",
    "tutorial/security/get-current-user", "tutorial/security/simple-oauth2",
    "tutorial/security/oauth2-jwt", "tutorial/middleware", "tutorial/cors",
    "tutorial/sql-databases", "tutorial/bigger-applications", "tutorial/background-tasks",
    "tutorial/metadata", "tutorial/static-files", "tutorial/testing", "tutorial/debugging",
    "deployment/docker", "deployment/https",
]

INCLUDE_RE = re.compile(r"^\{\*\s*(\S+)(?:\s+(.*?))?\s*\*\}\s*$", re.MULTILINE)


def _get(url: str) -> str | None:
    r = requests.get(url, timeout=30)
    return r.text if r.status_code == 200 else None


def _resolve_includes(md: str, page: str) -> str:
    def repl(m: re.Match) -> str:
        rel = m.group(1)  # ex: ../../docs_src/query_params/tutorial001.py
        path = rel.replace("../../", "", 1) if rel.startswith("../../") else rel
        code = _get(f"{RAW}/{path}")
        if code is None:
            return ""
        lang = "python" if path.endswith(".py") else path.rsplit(".", 1)[-1]
        return f"```{lang}\n{code.rstrip()}\n```"

    return INCLUDE_RE.sub(repl, md)


def fetch_page(page: str) -> tuple[str, str | None]:
    md = _get(f"{DOCS}/{page}.md")
    if md is None:
        return page, None
    return page, _resolve_includes(md, page)


def main() -> int:
    out = get_settings().corpus_dir
    out.mkdir(parents=True, exist_ok=True)
    ok, missing = 0, []
    with ThreadPoolExecutor(max_workers=8) as ex:
        for page, md in ex.map(fetch_page, PAGES):
            if md is None:
                missing.append(page)
                continue
            target = out / f"{page.replace('/', '__')}.md"
            target.write_text(md, encoding="utf-8")
            ok += 1
    print(f"{ok} pages enregistrées dans {out}")
    if missing:
        print("Introuvables :", ", ".join(missing))
    return 0 if ok >= 30 else 1


if __name__ == "__main__":
    sys.exit(main())
