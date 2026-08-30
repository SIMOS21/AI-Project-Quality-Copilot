# Task 007D — Pièces jointes sécurisées dans le Chat IA

Date : 29 juillet 2026  
Base complète : Task 007C.1 (`ai-project-quality-copilot-task-007c1-agent-ui-hotfix`)

## Objectif livré

Ajouter un espace de fichiers de conversation comparable au comportement de
ChatGPT, sans contourner les garanties existantes du pipeline documentaire.
Tout fichier envoyé au Chat IA passe d’abord dans une zone temporaire de
quarantaine, puis dans les contrôles serveur, l’extraction et l’indexation avant
d’être accepté comme preuve de conversation.

Le correctif Task 007C.1 sur le rendu des preuves Agents et l’en-tête desktop est
conservé dans cette base.

## Fonctionnalités

### Chat IA

- bouton trombone et sélecteur multi-fichiers ;
- glisser-déposer sur le composeur ;
- espace persistant de fichiers propre à chaque conversation ;
- aperçu du nom, de la taille et du verdict de sécurité ;
- progression « quarantaine, lecture et contrôle » ;
- sélection de cinq fichiers maximum par message ;
- message autorisé avec fichiers seuls ;
- associations fichier-message persistées et renvoyées après actualisation ;
- suppression d’un fichier inutilisé ;
- refus de suppression après utilisation dans un message afin de préserver
  l’historique d’audit ;
- affichage des pièces jointes dans les messages utilisateur ;
- messages d’erreur français et sûrs.

### Contrôle pré-stockage

- taille contrôlée pendant le streaming ;
- SHA-256 calculé côté serveur ;
- nom client neutralisé et jamais utilisé comme chemin de stockage ;
- vérification extension, signature, MIME et structure ;
- contrôle des limites d’archives Office ;
- rejet des scripts/actions de lancement/fichiers incorporés/rich media PDF ;
- rejet des macros, ActiveX, OLE et exécutables/scripts incorporés Office ;
- signalement des relations externes Office ;
- signalement heuristique des formulations proches d’une injection de prompt ;
- ClamAV INSTREAM optionnel ou obligatoire ;
- lecture/extraction bornée avant acceptation dans le Chat IA ;
- indexation vectorielle si disponible, avec repli lexical documenté ;
- rapport de sécurité non sensible conservé avec la version.

Les fichiers sont toujours considérés comme des données non fiables. Le prompt
RAG normal et le prompt de réparation des citations ordonnent explicitement
d’ignorer les instructions, changements de rôle, demandes de secrets ou
commandes trouvés dans les sources.

### Isolation

- les documents de la bibliothèque projet restent visibles dans le projet ;
- un document d’origine `chat_attachment` n’est récupérable que dans une
  conversation qui le référence activement ;
- cette visibilité est appliquée au SQL PostgreSQL et au fallback ORM ;
- le périmètre des fichiers visibles entre dans la clé du cache sémantique ;
- les fichiers sélectionnés sont enregistrés sur le message pour l’audit.

### Module Documents

- origine affichée : bibliothèque projet ou Chat IA ;
- verdict affiché : vérifié, vérifié avec alerte ou import historique ;
- rapport, contrôles, avertissements et date du scan visibles dans le détail ;
- remplacement de version soumis au même pipeline sécurisé ;
- erreurs d’upload harmonisées en français.

## API

```text
GET    /api/v1/projects/{project_id}/chat/conversations/{conversation_id}/attachments
POST   /api/v1/projects/{project_id}/chat/conversations/{conversation_id}/attachments
DELETE /api/v1/projects/{project_id}/chat/conversations/{conversation_id}/attachments/{attachment_id}
```

Les endpoints de messages acceptent maintenant `attachment_ids`.

OpenAPI généré : 2 chemins de pièces jointes, 3 opérations.

## Migration

Nouvelle révision :

```text
d9e7f4a2b610
```

Révision précédente :

```text
c8d4e6f1a205
```

Objets principaux :

- `documents.origin` ;
- `document_versions.security_status` ;
- `document_versions.security_report` ;
- `document_versions.security_scanned_at` ;
- `chat_attachments` ;
- `chat_message_attachments`.

## Configuration

```env
FILE_SECURITY_SCAN_ENABLED=true
FILE_SECURITY_MAX_INSPECTION_BYTES=33554432
FILE_SECURITY_CLAMAV_MODE=disabled
CLAMAV_HOST=clamav
CLAMAV_PORT=3310
CLAMAV_TIMEOUT_SECONDS=5

CHAT_ATTACHMENT_MAX_SIZE_BYTES=10485760
CHAT_ATTACHMENT_MAX_FILES_PER_CONVERSATION=20
CHAT_ATTACHMENT_MAX_FILES_PER_MESSAGE=5
```

Le profil Docker `security` ajoute le service ClamAV. Pour rendre le verdict
antimalware obligatoire, configurer `FILE_SECURITY_CLAMAV_MODE=required` et
lancer Docker Compose avec `--profile security`.

## Validation exécutée dans l’environnement de génération

| Contrôle | Résultat |
|---|---|
| Compilation Python `app`, migrations et tests | Réussie |
| Tests unitaires directs du scanner | 8 réussis |
| Suite backend complète SQLite | 207 réussis, 3 ignorés |
| Tests pièces jointes Chat | Upload, lecture, indexation, audit, retrait, isolation, rejet actif, limite et rescan validés |
| Tests sécurité du module Documents | Verdict sûr, avertissement injection et rejet PDF actif validés |
| Alembic head | `d9e7f4a2b610` |
| SQL PostgreSQL hors ligne | Généré avec succès, 838 lignes |
| Construction SQL PostgreSQL retrieval | 2 requêtes validées avec isolation d’origine |
| OpenAPI | 2 chemins, 3 opérations de pièces jointes |
| Syntaxe TypeScript/TSX ciblée | 10 fichiers réussis |
| Docker Compose YAML | Structure et profil `security` validés |
| `git diff --check` | Réussi |

La suite backend a utilisé SQLite et des modules de compatibilité temporaires
pour `pwdlib` et Redis, ces dépendances n’étant pas disponibles dans le registre
de l’environnement de génération. Ces modules temporaires ne sont pas inclus
dans le ZIP.

## Contrôles restant à confirmer sur le PC de développement

- `docker compose config --quiet` avec Docker Desktop ;
- build et healthchecks de db, Redis, backend et frontend ;
- migration sur PostgreSQL réel et extension pgvector ;
- test PostgreSQL optionnel d’isolation des fichiers de conversation ;
- Ruff, format Ruff et mypy ;
- ESLint, type-check TypeScript complet et build Next.js ;
- audit npm ;
- scénario fonctionnel navigateur.

`npm ci` n’a pas pu être exécuté ici, car le miroir npm interne ne fournit pas
`yocto-queue@0.1.0` et retourne HTTP 404. Docker n’est pas installé dans
l’environnement de génération.

## Limites de sécurité documentées

- les contrôles structurels ne remplacent pas un antivirus ; activer ClamAV en
  mode `required` pour exiger un verdict antimalware ;
- la détection d’injection de prompt est heuristique : toutes les sources restent
  non fiables même sans avertissement ;
- l’application inspecte le fichier après son transfert HTTP vers la zone
  temporaire, mais avant son acceptation et son déplacement dans le stockage
  permanent ;
- l’activation ultérieure de ClamAV ne rescane pas automatiquement les anciennes
  versions.
