# Task 007C.1 — Correctif final du rendu des preuves Agents

## Constat reproduit

La validation visuelle de Task 007C a confirmé les améliorations de sources,
traductions et cycle de vie des actions, mais deux défauts restaient visibles :

1. certains tableaux extraits de PDF étaient encore affichés avec leurs `|` ;
2. l'en-tête `sticky` apparaissait au milieu des captures pleine page et
   recouvrait temporairement un constat.

## Cause

Le premier parseur ne reconnaissait que les tableaux Markdown stricts séparés
par de vrais retours à la ligne et une ligne `---` valide. Or certaines preuves
historiques sont aplaties sur une seule ligne par l'extraction PDF ou utilisent
des séparateurs incomplets, des cellules vides, des caractères Unicode et des
retours à la ligne échappés.

## Correctifs

- normalisation des pipes Unicode, espaces insécables et caractères invisibles ;
- prise en charge des retours `\\n`, `\\r` et `\\r\\n` échappés ;
- acceptation des séparateurs courts ou Unicode (`-`, `–`, `—`, `_`) ;
- acceptation des cellules vides dans une ligne de séparation ;
- détection de tableaux sans ligne de séparation stricte lorsqu'au moins deux
  lignes tabulaires consécutives sont présentes ;
- reconstruction des tableaux PDF aplatis sur une seule ligne en détectant la
  série de cellules séparatrices puis le nombre de colonnes ;
- normalisation du nombre de cellules pour éviter les décalages d'affichage ;
- maintien du rendu React sûr, sans `dangerouslySetInnerHTML` ;
- en-tête statique sur ordinateur et toujours `sticky` sur mobile.

## Fichiers modifiés

- `frontend/lib/markdown.ts`
- `frontend/components/layout/app-shell.tsx`
- `README.md`

## Migration et API

- aucune nouvelle migration Alembic ;
- aucun changement d'endpoint ;
- aucun changement du modèle de données ;
- head attendu inchangé : `c8d4e6f1a205`.

## Validation réellement exécutée

- compilation TypeScript stricte isolée de `frontend/lib/markdown.ts` : réussie ;
- tests exécutables du parseur : 8 scénarios réussis ;
- tableaux Markdown standard : réussi ;
- séparateurs courts : réussi ;
- tableau sans séparateur : réussi ;
- retours à la ligne échappés : réussi ;
- tableaux PDF aplatis sur une ligne : réussi ;
- texte contenant un simple pipe non converti en tableau : réussi ;
- analyse syntaxique TypeScript/TSX des fichiers concernés : réussie ;
- compilation syntaxique Python du backend : réussie ;
- lecture YAML de Compose : réussie, services `db`, `redis`, `backend`, `frontend`;
- graphe statique des migrations : un seul head vérifié, `c8d4e6f1a205`.

## Validation locale restante

`npm ci` n'a pas pu terminer dans l'environnement de packaging, car le registre
interne ne contient pas l'archive `yocto-queue@0.1.0` (HTTP 404). Le type-check
complet, ESLint, le build Next.js et le test visuel avec les données PostgreSQL
doivent donc être confirmés sur le poste de développement via Docker.
