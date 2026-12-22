# Releases

`envs/<env>/versions.yaml` d'[App_versions](https://github.com/mairie360/App_versions) dit ce qu'un
environnement exécute : `infra:`, un tag `infra-vX.Y.Z` de ce dépôt, et une version par service.

| | Comment ça avance |
| --- | --- |
| dev, services | tout seul, quand un service publie son image dev |
| dev, `infra:` | tout seul après un merge ici : tag, Terraform, ansible, puis le fichier (`release-dev.yml`) |
| staging, prod | workflow *Release*, à la main, après approbation |
| un seul service de prod, en urgence | workflow *Hotfix*, à la main, après approbation |

## Faire une release

1. Promouvoir d'abord chaque service : son `promote-staging.yml` / `promote-prod.yml` joue ses contrôles et donne
   à l'image son tag `X.Y.Z-rc.N` / `X.Y.Z`. Un service non promu arrête la release.
2. Prendre le commit d'App_versions testé, 40 caractères. Pour la prod, ce doit être ce que staging exécute maintenant.
3. *Release* → environnement, commit. Lire le résumé du premier job : ce qui bouge, et ce qui reste à faire à
   la main (la racine Terraform du groupe, les phases de tout le groupe).
4. Approuver `promote-<env>` et, quand `infra:` bouge, le plan Terraform et les exécutions ansible.
5. Synchroniser l'Application dans Argo CD (staging et prod se synchronisent à la main).

Une release dont `infra:` ne bouge pas saute Terraform et ansible.

## Revenir en arrière

- **Services** : `git revert` du commit `chore(<env>): service versions` dans App_versions, puis synchroniser.
  Le schéma de la base ne recule pas : les releases ne font que l'étendre, les services précédents tournent dessus.
- **`infra:`** : jamais. On corrige dans une nouvelle version ; un tag plus ancien et un plan qui supprime sont refusés.

## Hotfix

Il change un seul service de prod, à partir de ce que la prod exécute, vers une version que son dépôt a
déjà publiée. Reporter ensuite le correctif sur dev et staging : la prochaine release prod prend les versions
de staging et ramènerait le bug.

## Quand ça s'arrête

| Message | Que faire |
| --- | --- |
| `no staging tag carries the image` | lancer `promote-staging.yml` de ce service |
| `only what staging runs now … can reach prod` | staging a bougé depuis ce commit : prendre le nouveau, une fois testé |
| `changed since the release was planned` | quelqu'un a modifié cet environnement entre-temps : recommencer |
| `is older than …, which the environment runs` | voir *Revenir en arrière* |
| Arrêt après Terraform ou ansible | rien n'a été écrit dans App_versions : corriger, puis relancer la même release ; les deux sont idempotents |
