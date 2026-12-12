"""Protocole d'évaluation du RAG (module A2).

Métriques de RECHERCHE (sans LLM, 100 % reproductibles) sur les questions avec réponse :
  * Hit@k       : part des questions pour lesquelles AU MOINS un passage pertinent figure dans les k premiers ;
  * Precision@k : part des k passages retournés qui sont pertinents (= « taux de passages pertinents
                  parmi les k premiers ») ;
  * MRR         : inverse du rang du premier passage pertinent ;
  * PageHit@k   : métrique plus souple – au moins un passage issu d'une page pertinente (sans exiger le mot-clé).
  Un passage est PERTINENT s'il provient d'une page listée dans `relevant_sources` ET contient au moins
  un des `evidence_keywords` (évite de compter un passage hors sujet d'une page pertinente).

Métriques de GÉNÉRATION (avec LLM, option --with-llm), sur les 20 questions :
  * exactitude  : la réponse est cohérente avec la réponse de référence (LLM-juge, 0/1) ;
  * fidélité    : toutes les affirmations sont soutenues par les passages fournis (LLM-juge, 0/1) ;
  * refus correct (questions hors corpus) : le système répond « je ne trouve pas » au lieu d'inventer ;
  * faux refus (questions avec réponse)   : le système refuse alors que la réponse était disponible ;
  * citations valides : part des réponses (non refus) citant au moins une source existante.

Usage :
  python -m src.rag.evaluate --config lexical:500:75:3 --config lexical:1000:150:5
  python -m src.rag.evaluate --config st:intfloat/multilingual-e5-small:1000:150:5 --with-llm
  (format d'une configuration : <embedding>:<chunk_size>:<overlap>:<k>)
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from src.config import get_settings
from src.ingestion.build_index import build_index
from src.rag.pipeline import RagPipeline
from src.rag.store import Passage, Retriever, index_name


def load_questions(path: Path | None = None) -> list[dict]:
    path = path or get_settings().eval_dir / "questions.jsonl"
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def is_relevant(p: Passage, q: dict) -> bool:
    if p.source not in q["relevant_sources"]:
        return False
    kws = q.get("evidence_keywords") or []
    return not kws or any(k.lower() in p.text.lower() for k in kws)


def retrieval_metrics(retriever: Retriever, questions: list[dict], k: int) -> tuple[dict, list[dict]]:
    rows, hits, precs, rr, page_hits = [], [], [], [], []
    for q in (x for x in questions if x["answerable"]):
        passages = retriever.search(q["question"], k)
        flags = [is_relevant(p, q) for p in passages]
        rank = next((i + 1 for i, f in enumerate(flags) if f), None)
        page_hits.append(1.0 if any(p.source in q["relevant_sources"] for p in passages) else 0.0)
        hits.append(1.0 if rank else 0.0)
        precs.append(sum(flags) / k)
        rr.append(1.0 / rank if rank else 0.0)
        rows.append({"id": q["id"], "first_relevant_rank": rank, "relevant_in_top_k": sum(flags),
                     "top_sources": [p.source.removesuffix(".md") for p in passages]})
    n = len(hits)
    return {"n_questions": n, "hit_at_k": round(sum(hits) / n, 3), "precision_at_k": round(sum(precs) / n, 3),
            "mrr": round(sum(rr) / n, 3),
            "page_hit_at_k": round(sum(page_hits) / n, 3)}, rows


def _parse_json(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.DOTALL)
    try:
        return json.loads(m.group(0)) if m else {}
    except json.JSONDecodeError:
        return {}


def generation_metrics(retriever, questions, k, llm) -> tuple[dict, list[dict]]:
    from src.prompts import load_prompt
    pipe = RagPipeline(retriever, llm, k)
    judge_tpl = load_prompt("judge")
    rows = []
    for q in questions:
        ans = pipe.answer(q["question"])
        prompt = (judge_tpl.replace("{question}", q["question"]).replace("{reference}", q["reference_answer"])
                  .replace("{reponse}", ans.answer).replace("{contexte}", "\n\n".join(p.text for p in ans.passages)))
        verdict = _parse_json(llm.chat("Tu es un évaluateur rigoureux.", [{"role": "user", "content": prompt}], None, 300).text)
        rows.append({"id": q["id"], "answerable": q["answerable"], "answer": ans.answer, "refused": ans.refused,
                     "cited": ans.cited, "invalid_citations": ans.invalid_citations,
                     "exactitude": verdict.get("exactitude"), "fidelite": verdict.get("fidelite"),
                     "juge": verdict.get("commentaire", "")})
    def mean(xs): xs = [x for x in xs if x is not None]; return round(sum(xs) / len(xs), 3) if xs else None
    ans_rows = [r for r in rows if r["answerable"]]
    no_rows = [r for r in rows if not r["answerable"]]
    non_refused = [r for r in rows if not r["refused"]]
    return {
        "exactitude": mean([r["exactitude"] for r in rows]),
        "exactitude_avec_reponse": mean([r["exactitude"] for r in ans_rows]),
        "fidelite": mean([r["fidelite"] for r in rows]),
        "refus_correct_hors_corpus": mean([1.0 if r["refused"] else 0.0 for r in no_rows]),
        "faux_refus": mean([1.0 if r["refused"] else 0.0 for r in ans_rows]),
        "citations_valides": mean([1.0 if (r["cited"] and not r["invalid_citations"]) else 0.0 for r in non_refused]),
    }, rows


def parse_config(spec: str) -> dict:
    emb, size, overlap, k = spec.rsplit(":", 3)
    return {"embedding": emb, "chunk_size": int(size), "overlap": int(overlap), "k": int(k)}


def run(configs: list[dict], with_llm: bool = False, out_dir: Path | None = None) -> list[dict]:
    s = get_settings()
    out_dir = Path(out_dir or s.eval_dir / "results")
    out_dir.mkdir(parents=True, exist_ok=True)
    questions = load_questions()
    llm = None
    if with_llm:
        from src.agent.llm import get_llm
        llm = get_llm(s.llm_provider, s.llm_model)
    summaries = []
    for cfg in configs:
        info = build_index(cfg["embedding"], cfg["chunk_size"], cfg["overlap"])
        retriever = Retriever.from_config(s.index_dir, cfg["embedding"], cfg["chunk_size"], cfg["overlap"], cfg["k"])
        ret, ret_rows = retrieval_metrics(retriever, questions, cfg["k"])
        summary = {"config": cfg, "index": info, "retrieval": ret}
        details = {"retrieval": ret_rows}
        if llm:
            gen, gen_rows = generation_metrics(retriever, questions, cfg["k"], llm)
            summary["generation"], details["generation"] = gen, gen_rows
            summary["llm"] = f"{s.llm_provider}:{s.llm_model}"
        name = re.sub(r"[^a-zA-Z0-9]+", "_", f"{cfg['embedding']}_c{cfg['chunk_size']}_o{cfg['overlap']}_k{cfg['k']}")
        (out_dir / f"{name}.json").write_text(json.dumps({**summary, "details": details}, ensure_ascii=False, indent=2), encoding="utf-8")
        summaries.append(summary)
    return summaries


def markdown_table(summaries: list[dict]) -> str:
    gen = any("generation" in s for s in summaries)
    head = "| Embedding | Chunk | Overlap | k | #chunks | Hit@k | PageHit@k | Precision@k | MRR |" + (" Exactitude | Fidélité | Refus corrects (hors corpus) | Faux refus |" if gen else "")
    lines = [head, "|" + "---|" * (head.count("|") - 1)]
    for s in summaries:
        c, r = s["config"], s["retrieval"]
        row = f"| {c['embedding']} | {c['chunk_size']} | {c['overlap']} | {c['k']} | {s['index']['chunks']} | {r['hit_at_k']:.2f} | {r['page_hit_at_k']:.2f} | {r['precision_at_k']:.2f} | {r['mrr']:.2f} |"
        if gen:
            g = s.get("generation", {})
            row += f" {g.get('exactitude')} | {g.get('fidelite')} | {g.get('refus_correct_hors_corpus')} | {g.get('faux_refus')} |"
        lines.append(row)
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", action="append", help="<embedding>:<chunk>:<overlap>:<k> (répétable)")
    ap.add_argument("--with-llm", action="store_true", help="évalue aussi la génération (nécessite une clé API ou Ollama)")
    a = ap.parse_args()
    configs = [parse_config(c) for c in a.config] if a.config else [
        parse_config("lexical:500:75:3"), parse_config("lexical:1000:150:5")]
    print(markdown_table(run(configs, a.with_llm)))


if __name__ == "__main__":
    main()
