# Task 007G — Stabilisation fonctionnelle de l’espace professionnel

## Objectif

Garantir que les interfaces professionnelles de Task 007F sont réellement
intégrées et déployées, détecter toute image Docker ou page navigateur obsolète,
préserver les missions en cours de rédaction et éviter qu’un Chat retourne
« preuves insuffisantes » lorsque le moteur a réellement retrouvé des sources
auditables.

## Base utilisée

Task 007F — Professional Decision Workspace.

## Changements principaux

- Release `007G` commune au frontend, backend et Docker.
- Release exposée par `GET /api/v1/health` et par l’en-tête HTTP
  `X-AQC-Release` du frontend.
- Affichage des versions UI/API dans l’application et alerte explicite en cas
  d’incompatibilité.
- En-têtes HTTP sans cache sur les routes applicatives pour réduire les risques
  d’ancienne interface chargée depuis le navigateur.
- Reconstruction frontend/backend sans cache avec
  `scripts/start-dev.ps1 -ForceRebuild`.
- Vérification automatique des fichiers professionnels et des releases
  déployées avec `scripts/verify-task-007g.ps1`.
- Mise à niveau automatique des marqueurs de release dans les fichiers `.env`
  locaux sans remplacer les secrets ni les autres valeurs locales.
- Brouillon de mission Agent conservé dans la session du navigateur.
- Progression explicite pendant la recherche des preuves et la préparation du
  dossier de décision.
- Fallback Chat déterministe, sourcé et anti-hallucination uniquement lorsque
  la récupération professionnelle a réellement trouvé des preuves mais que le
  fournisseur renvoie une réponse insuffisante ou des citations invalides.
- Nombre de preuves retenues affiché dans l’interface Chat.

## Fichiers ajoutés

- `frontend/lib/release.ts`
- `scripts/verify-task-007g.ps1`
- `TASK_007G_STABILIZATION_REPORT.md`

## API

Aucun nouveau chemin d’API. La réponse de l’endpoint existant
`GET /api/v1/health` contient désormais le champ `release`.

## Migration

Aucune nouvelle migration. Head attendu : `d9e7f4a2b610`.

## Validations réalisées

- Compilation syntaxique Python : réussie.
- Tests backend répartis en groupes disjoints : **218 réussis, 3 ignorés**.
- Tests ciblés Task 007G (health, comparaison temporelle, fallback Chat sûr) :
  **9 réussis**.
- Parsing TypeScript/TSX : **67 fichiers, 0 diagnostic de syntaxe**.
- Docker Compose analysé statiquement : services `db`, `redis`, `backend` et
  `frontend` présents ; release `007G` injectée dans les deux applications.
- Graphe Alembic : une seule tête, `d9e7f4a2b610`.
- Recherche de secrets évidents : aucun secret réel détecté.

## Validations restant à confirmer sur le poste Windows

- build Docker réel frontend/backend ;
- migration sur PostgreSQL/pgvector réels ;
- ESLint et type-check TypeScript complets ;
- build Next.js de production ;
- Ruff, mypy et audit npm ;
- vérification fonctionnelle dans le navigateur.

Le build npm complet n’a pas pu être reproduit dans l’environnement de
préparation, car le miroir de paquets disponible renvoyait des erreurs HTTP 404
sur certaines archives. Docker n’y était pas disponible non plus.
