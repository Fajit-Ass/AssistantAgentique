from src.rag.evaluate import is_relevant, load_questions, markdown_table, parse_config, retrieval_metrics
from src.rag.store import Passage
from tests.conftest import FakeRetriever


def test_eval_dataset_conforms_to_spec():
    qs = load_questions()
    assert len(qs) == 20
    assert sum(1 for q in qs if not q["answerable"]) >= 5
    assert all(q["reference_answer"] for q in qs) and len({q["id"] for q in qs}) == 20
    assert all(q["relevant_sources"] for q in qs if q["answerable"])


def test_relevance_requires_page_and_keyword():
    q = {"relevant_sources": ["a.md"], "evidence_keywords": ["Depends"]}
    mk = lambda src, txt: Passage("i", txt, src, "t", "s", "u", 0.5)  # noqa: E731
    assert is_relevant(mk("a.md", "use depends(...)"), q)
    assert not is_relevant(mk("a.md", "rien"), q) and not is_relevant(mk("b.md", "Depends"), q)


def test_retrieval_metrics_values():
    q = [{"id": "q", "question": "?", "answerable": True, "relevant_sources": ["tutorial__background-tasks.md"],
          "evidence_keywords": ["add_task"], "reference_answer": "r"},
         {"id": "n", "question": "?", "answerable": False, "relevant_sources": [], "evidence_keywords": [], "reference_answer": "x"}]
    m, rows = retrieval_metrics(FakeRetriever(), q, 1)
    assert m["n_questions"] == 1 and m["hit_at_k"] == 1.0 and m["mrr"] == 1.0 and rows[0]["first_relevant_rank"] == 1


def test_parse_config_and_table():
    assert parse_config("st:intfloat/multilingual-e5-small:800:100:4") == {
        "embedding": "st:intfloat/multilingual-e5-small", "chunk_size": 800, "overlap": 100, "k": 4}
    cfg = parse_config("lexical:500:50:3")
    t = markdown_table([{"config": cfg, "index": {"chunks": 10}, "retrieval": {"hit_at_k": .5, "page_hit_at_k": 1, "precision_at_k": .3, "mrr": .4}}])
    assert "| lexical | 500 | 50 | 3 | 10 |" in t
