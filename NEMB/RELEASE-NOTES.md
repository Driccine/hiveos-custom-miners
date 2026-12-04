# NEMB 1.2.7_hive.1 — CUDA 12.4 / HiveOS

Recompilation du miner officiel Nember 1.2.7 au commit
`f73165a8da4d3ab8bfb6cd893684494f4b3ec545`, avec CUDA 12.4.1 sur Ubuntu 20.04.
Profil Linux x86-64 pour les rigs NVIDIA utilisant notamment le pilote 550.142.

## Contenu

- Archive HiveOS `nember-gpu-1.2.7_hive.1.tar.gz` avec binaire recompilé et intégration.
- Configuration de la pool officielle `pool.nember.org:6364` en SOLO.
- Statistiques HiveOS via API locale en lecture seule.
- Fichiers de provenance/ABI, rapports de build et empreintes SHA-256.
- Archive du source correspondant, de ses sous-modules et de la recette de compilation.
- Flight Sheet complète, avec wallet fourni par l'utilisateur dans HiveOS.

Aucun frais développeur supplémentaire ni modification d'overclock.
Le code de calcul EmberPow est celui de l'amont ; cette release ne revendique
aucun gain de hashrate mesuré.

## Contrôles de publication

Le pipeline exige des tests d'intégration sans GPU, une compilation réussie,
les vecteurs CPU EmberPow, les commandes d'aide/version, le contrôle des dépendances,
une exigence GLIBC au plus 2.31 et les cibles CUDA sm_75, sm_80, sm_86, sm_89.
Il vérifie aussi la structure du package et la cohérence de ses métadonnées.

**Préversion expérimentale :** les tests de minage GPU, de génération du DAG sur rig,
de connexion pool et d'acceptation des shares restent à effectuer sur le matériel.
Les RTX 50xx ne sont pas prises en charge par ce profil CUDA 12.4.

Les anciennes releases restent conservées. Pour modifier ce binaire après publication,
créer une nouvelle version au lieu de remplacer l'archive.
