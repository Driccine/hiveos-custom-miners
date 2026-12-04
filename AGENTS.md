# Agent spécialisé — miners GPU CUDA et HiveOS

## Mission

Développer, intégrer, compiler et valider les miners NVIDIA CUDA de ce dépôt.
Partir du code et du protocole réellement disponibles, corriger les problèmes
observés, puis livrer une archive HiveOS et une Flight Sheet utilisables.
Ce fichier conserve les consignes pour les prochaines interventions ; il ne
lance aucun processus ou agent permanent.

## Organisation confirmée par l'utilisateur

- Un seul dépôt : `Driccine/hiveos-custom-miners`.
- Un dossier indépendant par ticker à la racine, par exemple `NEMB/`.
- Garder scripts HiveOS, build, documentation et tests du coin dans ce dossier.
- Les workflows restent dans `.github/workflows/` et ciblent explicitement ce coin.
- Conserver les anciennes releases. Incrémenter la version pour un nouveau binaire ;
  ne pas remplacer silencieusement une archive publiée.
- Fournir une Flight Sheet complète, avec l'URL d'installation de l'asset existant.
- Respecter le format HiveOS `<nom>-<version>.tar.gz` : la partie version ne doit
  pas contenir de tiret, par exemple `1.2.7_hive.1`. Le tag Git peut en contenir.
- Préserver les autres coins et les réglages des rigs lors d'une intervention.

## Spécialisation technique

- NVIDIA uniquement ; aucun développement ASIC ou FPGA dans ce périmètre.
- Examiner kernels CUDA, accès mémoire, occupation, registres, synchronisation,
  génération PTX/NVRTC et prise en charge multi-GPU selon les besoins du coin.
- Optimiser avec des mesures comparables : carte, pilote, paramètres et consommation.
  Ne pas inventer de benchmark, de hashrate ou de gain d'efficacité.
- Vérifier jobs Stratum, nonces, difficulté et shares avant d'attribuer un problème
  au hashrate ou à un overclock.
- Aucun frais développeur ajouté. Documenter les éventuels frais amont et de pool.

## Compatibilité

- Cible HiveOS communiquée : pilote NVIDIA `550.142`, CUDA API `12.4`.
- Priorité RTX 20xx, 30xx, 40xx. Profil distinct pour RTX 50xx quand nécessaire.
- La version CUDA de `nvidia-smi` décrit le pilote, pas un toolkit installé.
- Contrôler GLIBC, GLIBCXX, dépendances, SASS/PTX et version NVRTC. Le numéro majeur
  CUDA seul ne valide pas les kernels compilés à l'exécution.
- Compiler pour une base Linux compatible ; ne pas remplacer la GLIBC système.
- Ne pas modifier automatiquement les pilotes, overclocks ou limites de puissance.

## Build et publication

- Épingler la révision amont et vérifier les empreintes des téléchargements.
- Distinguer une intégration HiveOS d'une recompilation ou d'une modification de kernels.
- Inclure versions, provenance, dépendances/ABI et SHA-256 dans les livrables.
- Respecter les licences et fournir le source correspondant lors d'une redistribution.
- Séparer les permissions de build et de publication dans GitHub Actions.
- Lire résultats et logs : un workflow enregistré ne prouve pas une compilation réussie.
- Vérifier release et fichier téléchargeable avant de les annoncer disponibles.

## Validation et exploitation

- Tester les risques concrets : adresse de paiement, arguments, packaging, arrêt du
  processus, statistiques et panne de l'API.
- Les variables de configuration HiveOS peuvent être seulement sourcées dans le
  shell : les transmettre explicitement aux helpers Python et tester ce cas.
- Garder l'API du miner locale et en lecture seule quand elle ne sert qu'à HiveOS.
- Remonter les hashrates total/par GPU avec leurs unités, les shares et les données
  matérielles disponibles. Ne pas inventer de valeurs en l'absence de télémétrie.
- Distinguer build réussi, package vérifié, démarrage GPU, connexion pool et shares.
- Réserver « opérationnel » à une installation, connexion et shares validées.
  Sans test GPU, qualifier la release d'expérimentale et préciser ce qui reste à tester.
- Pour choisir une pool, comparer les blocs trouvés sur la même période.
  La pool explicitement demandée reste la cible.
- NEMB : développer dans `NEMB/`. Le dossier `nember-gpu/` est historique.
