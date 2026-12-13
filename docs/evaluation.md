# Évaluation du RAG (module A2)

Jeu d'évaluation : `data/eval/questions.jsonl` — 20 questions en anglais (langue du corpus) avec réponse de
référence : **15 avec réponse** dans le corpus, **5 sans réponse** (rate limiting, WebSockets, Prometheus,
AWS Lambda, Server-Sent Events — absents des 49 pages, vérifié par recherche textuelle).
Chaque question avec réponse indique les pages pertinentes (`relevant_sources`) et des mots-clés de preuve
(`evidence_keywords`).

## 1. Protocole

**Recherche** (sans LLM, `python -m src.rag.evaluate`), sur les 15 questions avec réponse. Un passage est
*pertinent* s'il vient d'une page listée dans `relevant_sources` **et** contient un mot-clé de preuve.

| Métrique | Définition |
|---|---|
| Hit@k | part des questions avec ≥ 1 passage pertinent dans les k premiers |
| Precision@k | part des k passages retournés qui sont pertinents (« taux de passages pertinents parmi les k premiers ») |
| MRR | moyenne de 1/rang du premier passage pertinent |
| PageHit@k | variante souple : ≥ 1 passage issu d'une page pertinente (sans mot-clé) |

**Génération** (`--with-llm`, 20 questions) : *exactitude* et *fidélité aux sources* (0/1, LLM-juge, prompt
`prompts/judge.v1.md`), *refus corrects* sur les 5 questions hors corpus, *faux refus* sur les 15 autres,
*citations valides*.

## 2. Résultats mesurés — recherche (embeddings lexicaux hors-ligne)

Mesures réelles (`data/eval/results/summary_lexical.md` + un JSON détaillé par configuration) :

| Embedding | Chunk | Overlap | k | #chunks | Hit@k | PageHit@k | Precision@k | MRR |
|---|---|---|---|---|---|---|---|---|
| lexical | 500 | 75 | 3 | 1581 | 0.73 | 1.00 | 0.42 | 0.61 |
| lexical | 500 | 75 | 5 | 1581 | 0.87 | 1.00 | 0.33 | 0.64 |
| lexical | 1000 | 150 | 3 | 852 | 0.73 | 1.00 | 0.38 | 0.62 |
| lexical | 1000 | 150 | 5 | 852 | 0.87 | 1.00 | 0.36 | 0.66 |
| lexical | 1500 | 200 | 5 | 676 | 0.87 | 1.00 | 0.36 | 0.68 |
| lexical | 1000 | 150 | 8 | 852 | 1.00 | 1.00 | 0.38 | 0.67 |

*Note de reproductibilité* : l'index HNSW de Chroma est approximatif ; deux exécutions peuvent différer
d'environ ±0,03 sur Precision/MRR.

**Lecture.**
* k est le levier principal : passer de k=3 à k=5 gagne 14 points de Hit@k (0,73 → 0,87), k=8 atteint 1,00 mais
  injecte plus de bruit dans le prompt (Precision@k quasi inchangée, ≈ 0,38).
* La taille de chunk a peu d'effet sur Hit@k ; les petits chunks (500) ont une meilleure Precision@3 mais
  fragmentent les explications et les blocs de code ; les grands (1500) donnent le meilleur MRR. **1000/150** est
  le compromis retenu (un chunk ≈ une sous-section complète).
* PageHit@k = 1,00 partout : la bonne *page* est toujours trouvée ; les échecs viennent du choix du passage dans
  la page (ex. q04 et q09 : le passage d'introduction est retrouvé, mais pas celui qui contient `add_task` /
  `Depends`) et de la formulation éloignée du texte (q05, q14, q15 : bon passage en rang 3-4). C'est une
  limite attendue d'un embedding purement lexical, qu'un modèle dense devrait réduire.

**Configuration retenue (pour la recherche)** : chunk 1000, recouvrement 150, **k = 5**.

## 3. Comportement de la recherche sur les questions sans réponse

Score de similarité du premier passage (cosinus, embeddings lexicaux) : moyenne **0,22** pour les questions avec
réponse (0,12 – 0,31) contre **0,14** pour les 5 questions hors corpus (0,10 – 0,24). Les distributions se
recouvrent (q19 « AWS Lambda » : 0,24, à cause de « first steps »/« deploy »). **Un seuil de similarité seul ne
suffit donc pas** à détecter l'absence de réponse : le refus repose sur la consigne de refus normalisée du prompt
(`rag_generation.v1.md`, §3), vérifiable automatiquement via la phrase « Je ne trouve pas cette information… ».

## 4. Génération — en attente de crédits LLM

> L'embedding dense E5 a été exécuté localement. Une tentative réelle avec `anthropic` / `claude-sonnet-5-5`
> a renvoyé `BadRequestError: 400 Your credit balance is too low to access the Anthropic API` pour chaque
> appel. L'évaluation `--with-llm` n'a donc pas été lancée : les métriques ci-dessous restent non mesurées,
> et aucune réponse ou valeur n'est extrapolée. Les traces de la tentative sont dans `docs/demos_live.md`
> et `logs/demo_*.jsonl`. Relancer la commande après ajout de crédits.

```bash
python -m src.rag.evaluate --with-llm \
  --config st:intfloat/multilingual-e5-small:500:75:5 \
  --config st:intfloat/multilingual-e5-small:1000:150:5 \
  --config lexical:1000:150:5
```

| Configuration | Hit@k | Precision@k | MRR | Exactitude | Fidélité | Refus corrects (5) | Faux refus (15) |
|---|---|---|---|---|---|---|---|
| e5-small, 500/75, k=5 | … | … | … | … | … | … | … |
| e5-small, 1000/150, k=5 | … | … | … | … | … | … | … |
| lexical, 1000/150, k=5 (référence) | … | … | … | … | … | … | … |

**Configuration finale retenue** : … (justifier avec le tableau ci-dessus).

### Hallucinations constatées et causes
Pour chaque réponse avec `fidelite = 0` ou `exactitude = 0` (champ `juge` dans
`data/eval/results/*.json`), recopier : question, extrait de la réponse, passage manquant ou trompeur,
cause (passage non retrouvé / passage tronqué / connaissance du modèle injectée malgré la consigne / question
hors corpus non refusée), correctif (nouvelle version de prompt `v2`, k, chunking).

| Question | Hallucination | Cause | Correctif |
|---|---|---|---|
| … | … | … | … |

### Questions sans réponse dans le corpus
Reporter le taux de refus correct (q16–q20) et, pour chaque non-refus, la réponse inventée.

## 5. Limites de l'évaluation

* 15 questions avec réponse : un écart de 1 question = 6,7 points ; les différences < 10 points ne sont pas significatives.
* Pertinence définie par mots-clés : peut sous-estimer un passage pertinent paraphrasé (d'où PageHit@k).
* LLM-juge : biais possibles ; vérifier à la main un échantillon des verdicts.
