# Task 008 — Production / Deployment Readiness

## Base utilisée

Version cumulative 007O — Enterprise Acceptance & Hardening.

La Task 008 ne modifie ni le modèle métier ni le schéma PostgreSQL. Elle prépare
une exécution production-like reproductible, fail-closed et sauvegardable, sans
introduire de reverse proxy/TLS factice dans le dépôt.

## Objectifs

- Séparer clairement le mode développement du mode production.
- Refuser au démarrage les configurations production dangereuses.
- Ne jamais dépendre des secrets de démonstration committés dans les exemples.
- Déployer la même application via un profil Docker Compose production-like.
- Activer ClamAV en mode obligatoire et les quotas en fail-closed.
- Vérifier release frontend/backend, santé des services et migration Alembic.
- Ajouter un backup PostgreSQL + stockage documentaire avec SHA-256.
- Préserver le script 007O de campagne d’acceptation finale pour la fin de 009.

## Changements principaux

### 1. Release 008

Les marqueurs de release runtime passent à `008` dans le backend, Docker Compose,
le frontend build et les fichiers d’environnement d’exemple.

### 2. Hard gates de configuration production

`backend/app/core/config.py` applique un validateur uniquement lorsque
`ENVIRONMENT=production`.

Le backend refuse alors de démarrer si :

- `DEBUG=true` ;
- le secret JWT est trop court ou correspond à un placeholder ;
- CORS utilise `*` ou aucune origine explicite ;
- l’inspection des fichiers est désactivée ;
- ClamAV n’est pas en mode `required` ;
- la base utilise encore le credential par défaut `postgres/postgres` ;
- les quotas Chat sont désactivés ou configurés en fail-open ;
- l’orchestration Agent asynchrone est désactivée.

Le développement local conserve ses réglages pratiques actuels.

### 3. Profil Docker production-like

Nouveau fichier : `docker-compose.production.yml`.

Il surcharge la stack existante avec :

- `ENVIRONMENT=production` ;
- `DEBUG=false` ;
- secrets obligatoires via interpolation Compose ;
- ClamAV obligatoire ;
- quotas fail-closed ;
- cache Redis fail-closed ;
- rotation des logs Docker ;
- délais d’arrêt propres backend/worker/frontend ;
- build frontend aligné sur la release et l’URL API choisies.

PostgreSQL et Redis restent sans port hôte dans la configuration de base.

### 4. Génération d’environnement production

`scripts/setup-production-env.ps1` génère :

`deployment/production.env`

avec :

- mot de passe PostgreSQL aléatoire ;
- secret JWT aléatoire ;
- release 008 ;
- URL API et origine frontend configurables.

Les secrets générés ne sont jamais affichés dans le terminal et le fichier est
explicitement ignoré par Git.

### 5. Preflight production

`scripts/production-preflight.ps1` vérifie avant tout démarrage :

- présence des clés obligatoires ;
- force minimale des secrets ;
- absence de placeholders ;
- CORS JSON explicite ;
- configuration ClamAV fail-closed ;
- quotas obligatoires et quota fail-open désactivé ;
- orchestration Agent asynchrone obligatoire ;
- clés API présentes lorsqu’un provider IA externe est sélectionné ;
- absence de variables de processus qui écraseraient silencieusement le fichier
  `production.env` ;
- validité du Docker Compose fusionné.

### 6. Déploiement contrôlé

`scripts/deploy-production.ps1` :

1. exécute le preflight ;
2. construit backend, worker et frontend ;
3. démarre le profil `security` ;
4. attend DB, Redis, ClamAV, backend, worker et frontend ;
5. vérifie l’unicité du head Alembic ;
6. vérifie que la DB est au head ;
7. vérifie `/health/ready` et la release backend `008` ;
8. vérifie le header `X-AQC-Release: 008` du frontend.

### 7. Backup non destructif

`scripts/backup-production.ps1` sauvegarde les données autoritatives :

- `database.dump` via `pg_dump -Fc` ;
- `raw-storage.tar.gz` pour les fichiers documentaires bruts ;
- `manifest.json` avec SHA-256 et release.

Redis est volontairement exclu du backup : il contient cache et état de queue,
pas la source de vérité métier.

`scripts/verify-backup.ps1` vérifie ensuite les fichiers et leurs SHA-256 sans
restaurer ni modifier la base.

Aucun script de restauration automatique destructif n’est ajouté avant la
campagne finale ; le runbook explique la portée de la sauvegarde.

## Sécurité et limites explicites

Ce profil est une stack production-like single-host. Il ne prétend pas fournir
un edge Internet TLS. Pour une exposition Internet réelle, un reverse proxy ou
load balancer HTTPS géré par l’organisation et des règles firewall sont requis.
Cette limite est documentée dans `deployment/README.md` plutôt que masquée par
une configuration TLS incomplète.

## Migration

Aucune nouvelle migration Alembic.

Head conservé :

`b3c8d7e6f5a4`

## Validation réalisée dans l’environnement de génération

- `python -m compileall` sur backend/app et backend/tests : OK.
- Test direct du validateur `Settings` : configuration production sûre acceptée.
- Cas dangereux testés directement : debug, secret JWT de développement,
  wildcard CORS, ClamAV optionnel, credential DB par défaut, quotas désactivés/fail-open et Agent synchrone : tous refusés.
- Parsing YAML des deux fichiers Docker Compose : OK.
- Graphe Alembic analysé : un seul head `b3c8d7e6f5a4`.
- Scripts PowerShell 008 : ASCII-only et contrôle statique de parenthèses,
  accolades et chaînes : OK.
- Aucun changement fonctionnel frontend TypeScript/TSX ; uniquement alignement
  de release/build.

Le test pytest complet n’a pas été relancé dans l’environnement isolé car une
dépendance backend (`pwdlib`) n’y est pas installée. Le test Docker réel est
volontairement réservé à la campagne finale demandée après 009.

## Fichiers ajoutés

- `docker-compose.production.yml`
- `deployment/production.env.example`
- `deployment/README.md`
- `scripts/setup-production-env.ps1`
- `scripts/production-preflight.ps1`
- `scripts/deploy-production.ps1`
- `scripts/backup-production.ps1`
- `scripts/verify-backup.ps1`
- `scripts/verify-task-008.ps1`
- `backend/tests/test_production_config.py`

## Fichiers modifiés

- `.env.example`
- `.gitignore`
- `backend/.env.example`
- `backend/app/core/config.py`
- `backend/tests/test_health.py`
- `backend/tests/test_acceptance.py`
- `docker-compose.yml`
- `frontend/.env.example`
- `frontend/Dockerfile`
- `scripts/setup-env.ps1`
- `scripts/check-dev.ps1`

## Suite

Task 009 : documentation finale, architecture, scénario de démonstration,
checklist de soutenance et guide opérateur. Ensuite seulement : campagne globale
Docker/PostgreSQL/Redis/ClamAV/RAG/Agents/Actions/Reports/Acceptance avec le
script `scripts/final-acceptance.ps1`.
