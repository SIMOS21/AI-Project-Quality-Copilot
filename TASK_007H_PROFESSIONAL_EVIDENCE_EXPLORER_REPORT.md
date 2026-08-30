# Task 007H — Professional Evidence Explorer & RAG Reliability

## Base utilisée

Task 007G — Professional Workspace Stabilization.

## Objectif

Renforcer le système RAG pour qu'il privilégie des preuves métier directement
exploitables, calcule correctement la période documentaire, élimine les doublons
et fragments OCR faibles, et expose une interface Recherche adaptée à un usage
d'audit et de décision.

## Fonctionnalités livrées

### Classement métier déterministe

Chaque passage récupéré est enrichi sans appel LLM avec :

- un score borné de pertinence métier ;
- un résumé extractif ;
- les termes de la question réellement retrouvés ;
- une catégorie de preuve ;
- des signaux de cycle de vie ;
- l'année fiable du document ;
- un score de bruit OCR/tableau.

Le classement combine la fusion RRF, le reranking éventuel, la couverture des
termes, la catégorie métier, la provenance et la qualité du texte.

### Années et périodes fiables

L'année n'est plus déduite d'une date quelconque contenue dans un passage. La
priorité devient :

1. nom du fichier ;
2. métadonnées d'extraction ;
3. première page ou en-tête du document.

Cela évite d'afficher une période 2018–2019 pour des rapports publiés en
2025–2026 qui citent simplement des dates historiques.

### Déduplication et filtrage du bruit

- suppression des passages presque identiques ;
- conservation des versions de plusieurs années lorsqu'elles montrent une
  évolution ;
- filtrage des fragments OCR très faibles lorsque d'autres preuves existent ;
- tolérance spécifique pour les vrais tableaux.

### Couverture documentaire et temporelle

Les résultats sont diversifiés par document et par année. Le backend retourne :

- nombre de doublons retirés ;
- nombre de fragments faibles filtrés ;
- période couverte ;
- distribution des statuts ;
- présence d'une évolution temporelle ;
- chronologie des preuves.

### Catégories et signaux métier

Catégories principales :

- marchés et contrats ;
- budget et finances ;
- délais et jalons ;
- gouvernance ;
- risques ;
- périmètre et restructuration ;
- climat et environnement ;
- objectifs et résultats ;
- actions et décisions.

Signaux détectés : prévu, atteint, en cours, retardé, annulé, restructuré et
risque signalé.

### Professional Evidence Explorer

La page Recherche comprend maintenant :

- filtres par document, année, catégorie et niveau de pertinence ;
- vues groupée par document et par passage ;
- résumés courts orientés métier ;
- termes correspondants et statuts ;
- chronologie des preuves ;
- indicateurs de déduplication et de nettoyage ;
- ouverture de la source à la page citée ;
- export CSV ;
- export Markdown d'un dossier de preuves.

### Cohérence entre Recherche, Chat et Agents

Le Chat et les Agents réutilisent les mêmes preuves classées, années,
catégories, résumés et signaux. Pour les modes professionnels du Chat, lorsqu'un
fournisseur retourne immédiatement « preuves insuffisantes » ou une réponse
sans jeton de citation alors que des sources existent, le backend produit
directement une synthèse déterministe sourcée au lieu de lancer un appel LLM de
réparation inutile. Une réponse arbitraire non fondée reste refusée.

## API

Aucun nouvel endpoint.

L'endpoint existant :

`POST /api/v1/projects/{project_id}/search`

retourne désormais les métadonnées 007H, notamment :

- `business_relevance` ;
- `evidence_summary` ;
- `matched_terms` ;
- `evidence_category` ;
- `status_signals` ;
- `document_year` ;
- `noise_score` ;
- `duplicates_removed` ;
- `low_quality_filtered` ;
- `period_start` / `period_end` ;
- `temporal_evolution_detected` ;
- `status_distribution` ;
- `timeline`.

## Migration

Aucune nouvelle migration.

Head Alembic conservé : `d9e7f4a2b610`.

## Fichiers principaux

- `backend/app/retrieval/evidence_analysis.py`
- `backend/app/retrieval/query_planner.py`
- `backend/app/services/retrieval_service.py`
- `backend/app/services/professional_evidence_service.py`
- `backend/app/services/chat_service.py`
- `backend/app/services/agent_service.py`
- `backend/app/schemas/retrieval.py`
- `backend/app/api/v1/retrieval.py`
- `frontend/app/(app)/projects/[projectId]/search/page.tsx`
- `frontend/types/domain.ts`
- `scripts/verify-task-007h.ps1`

## Validation réalisée

- compilation Python : réussie ;
- suite backend complète SQLite : **224 tests réussis, 3 ignorés** ;
- tests ciblés RAG/Recherche/Chat/Agents : inclus dans la suite complète ;
- parsing syntaxique TypeScript/TSX : **66 fichiers, aucune erreur** ;
- graphe Alembic : une seule tête ;
- head Alembic : `d9e7f4a2b610` ;
- SQL PostgreSQL hors ligne : **838 lignes générées** ;
- structure Compose : services db, Redis, backend, frontend et ClamAV détectés ;
- lignes Python supérieures à 120 caractères : aucune ;
- intégrité de l'archive et SHA-256 : à vérifier après packaging.

Les tests backend ont utilisé SQLite et deux modules temporaires de compatibilité
pour `pwdlib` et Redis, absents de l'environnement de validation. Ces modules ne
font pas partie du livrable.

## Validations restant à confirmer localement

- Docker Desktop et health checks réels ;
- PostgreSQL et pgvector réels ;
- Ruff et mypy ;
- ESLint et type-check complet ;
- build Next.js ;
- audit npm ;
- tests fonctionnels sur les dix PDF PACC Casablanca.

`npm ci` n'a pas pu être terminé dans l'environnement de préparation : le miroir
npm interne retourne HTTP 404 pour `yocto-queue@0.1.0`.

## Release

Frontend et backend : `007H`.
