# Tests de staging avant la prod (MAIR-1492)

**En place** : la barrière de la release prod. **Pas en place** : tout ce qui produit ses résultats. La
barrière ne fait donc qu'avertir tant que la variable `STAGING_TESTS_REQUIRED` d'Infra n'est pas à `true`.

## Le contrat

`staging` exécute les versions d'un commit d'App_versions, le dernier à avoir modifié
`envs/staging/versions.yaml`. Les tests écrivent des statuts **sur ce commit** :

| Contexte | Écrit par |
| --- | --- |
| `staging-tests/<image>`, un par service du fichier sauf `database` et `liquibase-migrations` | le workflow du dépôt de ce service |
| `staging-tests/e2e` | les parcours utilisateur, lancés depuis ce dépôt |

Le statut le plus récent d'un contexte l'emporte. `scripts/staging_results.py` les lit dans *Release* vers la
prod et refuse la release s'il en manque un, ou si l'un est en attente ou en échec. Une nouvelle version sur
staging est un nouveau commit : les résultats précédents ne valent jamais pour elle.

## Ce qui reste à construire

1. **L'accès** : une interface WireGuard dédiée sur la machine de staging (pas celle de `phase1b`), un pair pour
   la CI, un entrypoint Traefik privé lié à cette adresse, un pare-feu limité à lui, et la route vers la base
   derrière une variable désactivée par défaut.
2. **« L'image est appliquée »** : une notification Argo CD qui pose `deployed/staging` sur le commit
   d'App_versions, plus une vérification active de la version servie. Aucun service n'expose sa version aujourd'hui.
3. **Les suites** : un workflow réutilisable dans `mairie360/CICD` appelé par chaque service (smoke,
   intégration, ZAP actif quand la base est ouverte, k6), les parcours ici, un jeu de données de staging et sa
   remise à zéro.
4. **La CI des services** avec une base mockée (APIs) ou une API mockée (BFF). Leurs stacks docker-compose avec
   une vraie base restent jusqu'à ce que 1 à 3 tournent : les retirer avant ne laisserait aucun test d'intégration.

Passer `STAGING_TESTS_REQUIRED` à `true` une fois chaque contexte ci-dessus écrit par un vrai run.
