"""Modèles d'embedding.

Deux implémentations derrière la même interface :

* ``st:<modèle>`` – embeddings denses via *sentence-transformers* (exécutés localement).
  Recommandé : ``st:intfloat/multilingual-e5-small`` (multilingue : questions en français
  sur une documentation en anglais).
* ``lexical`` – embeddings *hors-ligne* de type TF-IDF haché (aucun téléchargement de
  modèle). Sert de référence (baseline) pour les évaluations et pour les tests
  reproductibles sans réseau. Il ne gère pas le multilingue.
"""
from __future__ import annotations

import math
import re
import zlib
from pathlib import Path

import numpy as np

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_STOP = frozenset(
    "a an and are as at be by for from has have how i in is it its of on or that the this "
    "to was what when where which who why will with you your can do does not if then so "
    "than they them their there these those into also any all more most other some such".split()
)


class Embedder:
    name: str

    def fit(self, texts: list[str]) -> None:  # utile uniquement pour 'lexical'
        pass

    def save(self, path: Path) -> None:
        pass

    def load(self, path: Path) -> None:
        pass

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        raise NotImplementedError

    def embed_query(self, text: str) -> np.ndarray:
        raise NotImplementedError


def _stem(tok: str) -> str:
    if len(tok) > 4 and tok.endswith("ies"):
        return tok[:-3] + "y"
    if len(tok) > 4 and tok.endswith("ing"):
        return tok[:-3]
    if len(tok) > 3 and tok.endswith("ed"):
        return tok[:-2]
    if len(tok) > 3 and tok.endswith("s") and not tok.endswith("ss"):
        return tok[:-1]
    return tok


def tokenize(text: str) -> list[str]:
    toks = [_stem(t) for t in _TOKEN_RE.findall(text.lower()) if t not in _STOP]
    return toks + [f"{a}_{b}" for a, b in zip(toks, toks[1:])]  # bigrammes


class LexicalEmbedder(Embedder):
    """TF-IDF (tf sous-linéaire, idf lissé) projeté par hachage dans `dim` dimensions."""

    def __init__(self, dim: int = 4096):
        self.name = "lexical"
        self.dim = dim
        self.idf = np.ones(dim, dtype=np.float32)

    def _bucket(self, tok: str) -> int:
        return zlib.crc32(tok.encode()) % self.dim

    def _counts(self, text: str) -> dict[int, int]:
        counts: dict[int, int] = {}
        for t in tokenize(text):
            b = self._bucket(t)
            counts[b] = counts.get(b, 0) + 1
        return counts

    def fit(self, texts: list[str]) -> None:
        df = np.zeros(self.dim, dtype=np.float32)
        for t in texts:
            for b in self._counts(t):
                df[b] += 1
        n = len(texts)
        self.idf = (np.log((n + 1) / (df + 1)) + 1.0).astype(np.float32)

    def save(self, path: Path) -> None:
        np.save(path, self.idf)

    def load(self, path: Path) -> None:
        self.idf = np.load(path)

    def _vec(self, text: str) -> np.ndarray:
        v = np.zeros(self.dim, dtype=np.float32)
        for b, c in self._counts(text).items():
            v[b] = (1.0 + math.log(c)) * self.idf[b]
        n = np.linalg.norm(v)
        return v / n if n else v

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        return np.stack([self._vec(t) for t in texts])

    def embed_query(self, text: str) -> np.ndarray:
        return self._vec(text)


class SentenceTransformerEmbedder(Embedder):
    def __init__(self, model_name: str):
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as e:  # pragma: no cover
            raise RuntimeError(
                "sentence-transformers n'est pas installé : `pip install -e .[local-embeddings]` "
                "ou utilisez EMBEDDING_MODEL=lexical"
            ) from e
        self.name = f"st:{model_name}"
        self.model = SentenceTransformer(model_name)
        self._e5 = "e5" in model_name.lower()  # les modèles E5 exigent des préfixes

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        if self._e5:
            texts = ["passage: " + t for t in texts]
        return self.model.encode(texts, normalize_embeddings=True, batch_size=32, show_progress_bar=False)

    def embed_query(self, text: str) -> np.ndarray:
        return self.model.encode(
            ("query: " + text) if self._e5 else text, normalize_embeddings=True, show_progress_bar=False
        )


def get_embedder(spec: str) -> Embedder:
    if spec == "lexical":
        return LexicalEmbedder()
    if spec.startswith("st:"):
        return SentenceTransformerEmbedder(spec[3:])
    raise ValueError(f"Modèle d'embedding inconnu : {spec!r} (attendu : 'lexical' ou 'st:<modèle>')")
