# Passer la plateforme sur Infra + App_versions

Le pas à pas complet est dans la version anglaise : [infra-cutover.md](../en/infra-cutover.md). En résumé, chaque
étape se vérifie et s'annule avant la suivante, dev en premier :

1. **Dépôts et réglages** : merger Infra avec un *merge commit* (un squash perdrait l'historique importé), rendre
   `CI gate` obligatoire, créer `App_versions` (public), l'App GitHub des versions, et les environnements GitHub
   **avant** le premier run (GitHub les crée sinon sans aucune protection).
2. **Terraform** : découper les états, voir [state-split.md](../../../terraform/docs/state-split.md).
3. **Première version** : poser le tag `infra-v1.0.0` à la main et vérifier qu'App_versions dit ce qui tourne.
4. **Machine Argo CD** : phases 5 et 6 puis 2, depuis un poste, avec le dossier `ansible/` d'Infra.
5. **Un environnement à la fois** dans `app_versions_envs` ; lire le diff d'Argo CD avant de synchroniser.
6. **Releases** : variable `INFRA_RELEASES` à `true`, puis première release staging et prod ([releases.md](releases.md)).
7. **Clôture** : retirer ce qui ne servait qu'à la bascule, puis archiver `ansible` et `Deploiment`.
