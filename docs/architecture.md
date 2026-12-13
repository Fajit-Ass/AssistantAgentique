# Architecture

## Vue d'ensemble

```
Utilisateur ─► CLI (src/cli.py) ─► Agent.run()
                                     │ 1. garde-fous d'entrée (vide, trop long, injection, hors périmètre)
                                     │ 2. boucle bornée (≤ 6 itérations)
                                     │      LLM (tool calling) ─► décision
                                     │        ├─ rechercher_documentation ─► Retriever ─► Chroma (cosinus)
                                     │        ├─ creer_ticket            ─► SQLite
                                     │        └─ consulter_ticket        ─► SQLite
                                     │      observation (succès OU erreur) renvoyée au LLM
                                     │ 3. réponse + liste des sources effectivement citées
                                     └► logs/*.jsonl (chaque étape)
```

## Choix de conception

| Sujet | Choix | Justification |
|---|---|---|
| Orchestration | Implémentation manuelle (~120 lignes) | Le sujet l'autorise ; boucle, bornes, reprises et logs sont explicites et testables sans framework |
| Fournisseurs LLM | Interface `LLMClient` (Anthropic, OpenAI, Mistral, Ollama) + `ScriptedLLM` de test | Pas de verrouillage ; tests déterministes sans réseau |
| Base vectorielle | ChromaDB persistante, distance cosinus | Simple, locale, métadonnées (source, section, URL) pour les citations |
| Embeddings | `multilingual-e5-small` (dense, local) ; `lexical` (TF-IDF haché) comme référence hors-ligne | Questions en français sur une doc anglaise ⇒ multilingue ; le lexical sert de baseline reproductible |
| Découpage | Par titres puis par paragraphes/blocs de code, 1000 car., recouvrement 150, préfixe `[Page › Section]` | Un chunk ne mélange pas deux sujets ; le code reste intact ; le préfixe donne du contexte à l'embedding |
| Outils | Schéma + validation Pydantic uniques (une seule source de vérité) | Le LLM voit le même contrat que celui qui est appliqué |
| Erreurs d'outil | Jamais d'exception : `ToolResult(ok=False)` renvoyé au LLM | L'agent se corrige (ex. priorité invalide) ou explique la panne |
| Mémoire | Historique complet de la session, borné par tours | Ne casse jamais une paire appel/résultat d'outil |
| Citations | `[n]` numérotés sur toute la session ; seules les sources réellement citées et valides sont listées | Évite les sources inventées |
| Prompts | Fichiers versionnés `prompts/<nom>.v<N>.md` | Traçabilité des évaluations |
| Tickets | SQLite : id, titre, description, priorité (basse/normale/haute/critique), statut (ouvert/en_cours/resolu/ferme), dates | Statuts modifiables via `python -m src.cli tickets --set` |

## Menaces prises en compte

* **Injection de prompt** (message utilisateur ou contenu de la documentation) : filtre d'entrée + consigne du prompt
  système d'ignorer toute instruction venant d'un message ou d'un résultat d'outil.
* **Arguments malveillants ou malformés** : validation de type/longueur/énumération ; SQL paramétré.
* **Boucle infinie / coût** : nombre d'itérations borné, longueur d'entrée bornée, `max_tokens` borné.
