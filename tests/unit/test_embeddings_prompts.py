import numpy as np
import pytest

from src.prompts import available_versions, load_prompt
from src.rag.embeddings import LexicalEmbedder, get_embedder


def test_lexical_embedder_is_normalized_and_ranks_lexical_overlap():
    docs = ["background tasks run after the response", "path parameters and types", "cors middleware origins"]
    e = LexicalEmbedder()
    e.fit(docs)
    d = e.embed_documents(docs)
    assert np.allclose(np.linalg.norm(d, axis=1), 1.0, atol=1e-5)
    q = e.embed_query("how to run tasks after the response")
    assert int(np.argmax(d @ q)) == 0


def test_unknown_embedder():
    with pytest.raises(ValueError):
        get_embedder("inconnu")


def test_prompts_are_versioned_and_loadable():
    assert 1 in available_versions("agent_system")
    assert "{contexte}" in load_prompt("rag_generation", version=1)
    with pytest.raises(FileNotFoundError):
        load_prompt("agent_system", version=99)
