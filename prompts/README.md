# Prompts versionnés

Convention : `<nom>.v<N>.md`. Le chargeur (`src/prompts.py`) prend par défaut la **version la
plus récente** ; on peut forcer une version (`load_prompt("rag_generation", version=1)`).
Chaque modification de comportement = **nouveau fichier de version** (jamais d'édition
silencieuse d'une version déjà évaluée), consignée ci-dessous, afin que les résultats de
`docs/evaluation.md` restent reproductibles.

| Fichier | Rôle |
|---|---|
| `agent_system.v1.md` | Prompt système de l'agent (périmètre, outils, règles de décision) |
| `rag_system.v1.md` | Prompt système de la génération RAG seule (évaluation A2) |
| `rag_generation.v1.md` | Gabarit de génération (contexte + question), variables `{contexte}` `{question}` |
| `judge.v1.md` | Prompt du LLM-juge (exactitude, fidélité) pour l'évaluation |

## Journal des versions

* **v1** – version initiale. Choix de conception :
  * réponse *uniquement* à partir du contexte fourni (réduction des hallucinations) ;
  * phrase de refus normalisée « Je ne trouve pas cette information dans la documentation
    FastAPI fournie. » (facilite la mesure automatique du comportement hors-corpus) ;
  * citations numérotées `[n]` obligatoires pour chaque affirmation technique ;
  * température 0 pour la reproductibilité.
* **v2** *(à créer après la première évaluation avec un vrai LLM)* : corriger les
  hallucinations observées (voir `docs/evaluation.md` § Hallucinations).
