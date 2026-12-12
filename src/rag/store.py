"""Base vectorielle (ChromaDB persistante, distance cosinus) et recherche."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

import chromadb
import numpy as np

from src.rag.chunking import Chunk
from src.rag.embeddings import Embedder, get_embedder


@dataclass(frozen=True)
class Passage:
    id: str
    text: str
    source: str
    title: str
    section: str
    url: str
    score: float  # similarité cosinus (1 = identique)


def index_name(embedding: str, chunk_size: int, overlap: int) -> str:
    """Nom de collection Chroma (3-63 caractères) propre à une configuration."""
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", embedding).strip("-")[:28]
    h = hashlib.md5(embedding.encode()).hexdigest()[:6]
    return f"fastapi-{slug}-{h}-c{chunk_size}-o{overlap}"


class VectorStore:
    def __init__(self, index_dir: Path, name: str):
        Path(index_dir).mkdir(parents=True, exist_ok=True)
        self.client = chromadb.PersistentClient(path=str(index_dir))
        self.name = name

    def rebuild(self, chunks: list[Chunk], embeddings: np.ndarray) -> None:
        try:
            self.client.delete_collection(self.name)
        except Exception:
            pass
        col = self.client.create_collection(self.name, metadata={"hnsw:space": "cosine"})
        for i in range(0, len(chunks), 500):
            part = chunks[i : i + 500]
            col.add(
                ids=[c.id for c in part],
                documents=[c.text for c in part],
                embeddings=embeddings[i : i + 500].tolist(),
                metadatas=[
                    {"source": c.source, "title": c.title, "section": c.section, "url": c.url,
                     "chunk_index": c.chunk_index}
                    for c in part
                ],
            )

    def collection(self):
        return self.client.get_collection(self.name)

    def count(self) -> int:
        return self.collection().count()

    def query(self, embedding: np.ndarray, k: int) -> list[Passage]:
        res = self.collection().query(query_embeddings=[embedding.tolist()], n_results=k)
        out: list[Passage] = []
        for id_, doc, meta, dist in zip(
            res["ids"][0], res["documents"][0], res["metadatas"][0], res["distances"][0]
        ):
            out.append(Passage(id_, doc, meta["source"], meta["title"], meta["section"], meta["url"],
                               round(1.0 - float(dist), 4)))
        return out


class Retriever:
    """Embedding de la question + recherche des k passages les plus proches."""

    def __init__(self, embedder: Embedder, store: VectorStore, k: int = 5):
        self.embedder, self.store, self.k = embedder, store, k

    @classmethod
    def from_config(cls, index_dir: Path, embedding: str, chunk_size: int, overlap: int, k: int = 5) -> "Retriever":
        name = index_name(embedding, chunk_size, overlap)
        embedder = get_embedder(embedding)
        idf = Path(index_dir) / f"{name}.idf.npy"
        if embedding == "lexical":
            if not idf.exists():
                raise FileNotFoundError(f"Index introuvable ({name}). Lancez : python -m src.cli ingest")
            embedder.load(idf)
        store = VectorStore(index_dir, name)
        try:
            store.count()
        except Exception as e:
            raise FileNotFoundError(f"Index introuvable ({name}). Lancez : python -m src.cli ingest") from e
        return cls(embedder, store, k)

    def search(self, query: str, k: int | None = None) -> list[Passage]:
        return self.store.query(self.embedder.embed_query(query), k or self.k)
