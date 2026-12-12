"""Ingestion : corpus -> chunks -> embeddings -> base vectorielle (Chroma).

Usage : python -m src.ingestion.build_index [--embedding lexical] [--chunk-size 800] [--overlap 100]
"""
from __future__ import annotations

import argparse
import time
from pathlib import Path

from src.config import get_settings
from src.rag.chunking import chunk_corpus
from src.rag.embeddings import get_embedder
from src.rag.store import VectorStore, index_name


def build_index(embedding: str, chunk_size: int, overlap: int,
                corpus_dir: Path | None = None, index_dir: Path | None = None) -> dict:
    s = get_settings()
    corpus_dir, index_dir = Path(corpus_dir or s.corpus_dir), Path(index_dir or s.index_dir)
    t0 = time.time()
    chunks = chunk_corpus(corpus_dir, chunk_size, overlap)
    if not chunks:
        raise RuntimeError(f"Aucun document dans {corpus_dir} (lancez python -m src.ingestion.fetch_corpus)")
    embedder = get_embedder(embedding)
    texts = [c.text for c in chunks]
    embedder.fit(texts)
    name = index_name(embedding, chunk_size, overlap)
    index_dir.mkdir(parents=True, exist_ok=True)
    if embedding == "lexical":
        embedder.save(index_dir / f"{name}.idf.npy")
    store = VectorStore(index_dir, name)
    store.rebuild(chunks, embedder.embed_documents(texts))
    return {"collection": name, "documents": len({c.source for c in chunks}), "chunks": len(chunks),
            "avg_chars": round(sum(len(t) for t in texts) / len(texts)), "seconds": round(time.time() - t0, 1)}


def main() -> None:
    s = get_settings()
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--embedding", default=s.embedding_model)
    ap.add_argument("--chunk-size", type=int, default=s.chunk_size)
    ap.add_argument("--overlap", type=int, default=s.chunk_overlap)
    a = ap.parse_args()
    print(build_index(a.embedding, a.chunk_size, a.overlap))


if __name__ == "__main__":
    main()
