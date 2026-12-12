import pytest

from src.rag.chunking import chunk_document, clean_markdown, page_url

MD = """# Titre { #titre }

Intro courte de la page, avec <dfn title="x">un terme</dfn> annoté.

## Première section { #a }

Paragraphe un. """ + "mot " * 120 + """

```python
print("code")
```

/// note | Détail

Texte d'admonition.

///

## Deuxième section

Contenu de la seconde section, suffisamment long pour être conservé.
"""


def test_clean_markdown_removes_mkdocs_syntax():
    out = clean_markdown(MD)
    assert "{ #" not in out and "<dfn" not in out and "///" not in out
    assert "Note (Détail) :" in out
    assert 'print("code")' in out  # le code n'est pas modifié


def test_chunks_respect_size_and_carry_context():
    chunks = chunk_document("tutorial__demo.md", MD, chunk_size=300, overlap=50)
    assert len(chunks) >= 3
    assert all(len(c.text) <= 300 + 80 for c in chunks)
    assert all(c.text.startswith("[") for c in chunks)  # préfixe « [Titre › Section] »
    assert any("Deuxième section" in c.section for c in chunks)
    assert len({c.id for c in chunks}) == len(chunks)


def test_code_block_not_split_when_it_fits():
    chunks = chunk_document("tutorial__demo.md", MD, chunk_size=400, overlap=50)
    assert any('print("code")' in c.text and "```python" in c.text for c in chunks)


def test_overlap_must_be_smaller_than_size():
    with pytest.raises(ValueError):
        chunk_document("x.md", MD, chunk_size=100, overlap=100)


def test_page_url():
    assert page_url("tutorial__query-params.md") == "https://fastapi.tiangolo.com/tutorial/query-params/"
    assert page_url("tutorial__dependencies__index.md") == "https://fastapi.tiangolo.com/tutorial/dependencies/"
