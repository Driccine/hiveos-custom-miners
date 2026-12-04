# Nember (NEMB) — NVIDIA CUDA et HiveOS

Intégration du miner officiel **Nember 1.2.7**, recompilé depuis le commit
[`f73165a8da4d3ab8bfb6cd893684494f4b3ec545`](https://github.com/nember-coin/nember-miner/tree/f73165a8da4d3ab8bfb6cd893684494f4b3ec545)
avec **CUDA 12.4.1 sur Ubuntu 20.04**. L'algorithme EmberPow est celui de l'amont ;
les kernels ne sont pas présentés comme une nouvelle optimisation.

## Profil livré

| Élément | Valeur |
| --- | --- |
| Version de l'intégration | `1.2.7_hive.1` |
| Nom dans HiveOS | `nember-gpu` |
| GPU ciblés | NVIDIA RTX 20xx, 30xx, 40xx — validation sur rig requise |
| Pilote Linux ciblé | `550.142` ; base du profil CUDA : `550.54.15` |
| Build | CUDA 12.4.1, Ubuntu 20.04, Linux x86-64 |
| GLIBC requise | **2.29 minimum** pour le binaire publié, mesuré dans `BUILD.json` |
| Algorithme | EmberPow |
| Pool demandée | `pool.nember.org:6364`, SOLO |
| Frais ajoutés par cette intégration | Aucun |
| RTX 50xx | Exclues de ce profil ; build CUDA/pilote distinct nécessaire |

Le binaire officiel publié par Nember utilise CUDA 12.8 et compile des kernels
avec NVRTC pendant le minage. Ce profil recompile également NVRTC en CUDA 12.4
pour éviter de demander du PTX plus récent au pilote 550.142. Une compilation
réussie ne remplace pas un essai du DAG et des shares sur les cartes réelles.

## Installation et Flight Sheet

Voir [FLIGHT-SHEET.md](FLIGHT-SHEET.md) pour les champs à copier.
**[Télécharger l'archive HiveOS 1.2.7_hive.1](https://github.com/Driccine/hiveos-custom-miners/releases/download/nember-v1.2.7-hive.1/nember-gpu-1.2.7_hive.1.tar.gz)** —
[release publiée](https://github.com/Driccine/hiveos-custom-miners/releases/tag/nember-v1.2.7-hive.1).
Le [workflow de fabrication et de publication](https://github.com/Driccine/hiveos-custom-miners/actions/runs/47414929711)
a réussi. Les 14 tests d'intégration, les vecteurs CPU EmberPow et les contrôles du
package sont validés ; le minage réel sur GPU et les shares restent à tester.

L'API de statistiques est limitée à `127.0.0.1:3333`, en lecture seule.
L'intégration ne change ni les pilotes, ni les overclocks, ni les power limits.
La configuration n'utilise aucun wallet de développement et n'ajoute aucun frais.

## Organisation

| Chemin | Rôle |
| --- | --- |
| `hiveos/` | Manifest, configuration, démarrage, statistiques et assemblage |
| `build/` | Recompilation CUDA, contrôles ABI et vérification de release |
| `tests/` | Configuration, statistiques et packaging, sans GPU |
| `FLIGHT-SHEET.md` | Configuration de la pool officielle |
| `RELEASE-NOTES.md` | Contenu et limites de la release |
| `../.github/workflows/nember-release.yml` | Build et publication GitHub Actions |

## Validation

Le workflow vérifie les scripts et tests HiveOS, compile le source épinglé,
exécute les vecteurs CPU EmberPow et les commandes d'aide/version, contrôle
les dépendances et la présence des architectures CUDA ciblées, puis assemble
l'archive et ses empreintes SHA-256. Les résultats sont joints à la release.

**Statut expérimental :** aucun GPU de rig n'est disponible sur le runner.
Le démarrage du minage sur GPU, la connexion de ce binaire à la pool et les shares
acceptées ne sont donc pas validés par cette compilation. La pool officielle
fonctionne en SOLO : des shares acceptées ne constituent pas une rémunération
proportionnelle régulière.

## Recompiler

Voir [build/README.md](build/README.md). Pour assembler le résultat :

```bash
bash NEMB/hiveos/build-package.sh /chemin/archive-cuda12.4.tar.gz SHA256 /chemin/sortie
```

Le script exige les métadonnées du build CUDA 12.4 au commit épinglé. Il refuse
l'archive amont CUDA 12.8 sous cette version de l'intégration.

## Sources et licences

- [Miner Nember officiel et pool](https://github.com/nember-coin/nember-miner/blob/f73165a8da4d3ab8bfb6cd893684494f4b3ec545/README.md).
- [Notes NVIDIA CUDA 12.4.1](https://docs.nvidia.com/cuda/archive/12.4.1/cuda-toolkit-release-notes/index.html).
- [Limites de la compatibilité CUDA et du PTX](https://docs.nvidia.com/deploy/cuda-compatibility/latest/minor-version-compatibility.html).

Le code amont est sous GPL-3.0. Les licences du miner, d'Ethash et des composants
CUDA concernés accompagnent le binaire ; le source épinglé et sa recette sont
fournis en archive séparée. Les dépendances téléchargées par Hunter restent
fixées par la configuration amont. L'ancien dossier `nember-gpu/` est historique ;
les développements de ce coin se font dans `NEMB/`.
